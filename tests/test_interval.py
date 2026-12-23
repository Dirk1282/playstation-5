"""How often the PSN cloud is asked: every minute while the console is on, every 15 minutes while it is not."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ps5 import psn
from custom_components.ps5.cloud import CLOUD_INTERVAL, FAILED_ROUNDS, IDLE_AFTER, IDLE_INTERVAL
from custom_components.ps5.protocol import PS5Status

from .conftest import Console, status
from .test_cloud import ACCOUNT, _setup, mock_psn
from .test_profiles import _setup as _setup_with_profile, mock_all

PRESENCE_URL = psn.PRESENCE_URL.format(account_id=ACCOUNT)
SLOW_URLS = [url.format(account_id=ACCOUNT) for url in (psn.TROPHY_URL, psn.PROFILE_URL, psn.GAMES_URL)]


def _count(mock: AiohttpClientMocker, url: str) -> int:
    return sum(str(call[1]).split("?")[0] == url for call in mock.mock_calls)


async def _poll(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """One local status poll of the console."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


async def _pass(hass: HomeAssistant, freezer: FrozenDateTimeFactory, span: timedelta) -> None:
    """Let time pass with Home Assistant's own timers."""
    freezer.tick(span)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize("answer", [status(False), None], ids=["rest", "off"])
async def test_idle_rounds(
    hass: HomeAssistant,
    console: Console,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    answer: PS5Status | None,
) -> None:
    """Not on: no request in between, then a full round, so trophies are not older than before."""
    console.answer = answer
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    assert entry.runtime_data.psn.update_interval == IDLE_INTERVAL
    mock_psn(aioclient_mock)
    for _ in range(14):
        await _pass(hass, freezer, timedelta(minutes=1))
    assert _count(aioclient_mock, PRESENCE_URL) == 0
    await _pass(hass, freezer, timedelta(minutes=1, seconds=5))
    assert [_count(aioclient_mock, url) for url in (PRESENCE_URL, *SLOW_URLS)] == [1, 1, 1, 1]
    await _pass(hass, freezer, IDLE_INTERVAL + timedelta(seconds=5))
    assert [_count(aioclient_mock, url) for url in (PRESENCE_URL, *SLOW_URLS)] == [2, 2, 2, 2]


async def test_every_minute_while_on(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    console.answer = status(True)
    mock_psn(aioclient_mock)
    await _setup(hass)
    mock_psn(aioclient_mock)
    for _ in range(5):
        await _pass(hass, freezer, timedelta(seconds=62))
    assert _count(aioclient_mock, PRESENCE_URL) == 5


async def test_switching_on_asks_at_once(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """The game does not wait for the next idle round; the polls after that ask nothing extra."""
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    mock_psn(aioclient_mock)
    await _poll(hass, entry)  # still in rest mode
    assert _count(aioclient_mock, PRESENCE_URL) == 0
    console.answer = status(True)
    await _poll(hass, entry)
    assert [_count(aioclient_mock, url) for url in (PRESENCE_URL, *SLOW_URLS)] == [1, 1, 1, 1]
    assert entry.runtime_data.psn.update_interval == CLOUD_INTERVAL
    await _poll(hass, entry)
    assert _count(aioclient_mock, PRESENCE_URL) == 1


async def test_a_while_after_switching_off(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    """The online status and late trophies still arrive within a minute after switching off."""
    console.answer = status(True)
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    await _poll(hass, entry)
    console.answer = status(False)
    await _poll(hass, entry)
    await coordinator.async_refresh()
    assert coordinator.update_interval == CLOUD_INTERVAL
    freezer.tick(IDLE_AFTER - 5)
    await coordinator.async_refresh()
    assert coordinator.update_interval == CLOUD_INTERVAL
    freezer.tick(10)
    await coordinator.async_refresh()
    assert coordinator.update_interval == IDLE_INTERVAL


async def test_failures_are_retried_in_a_minute(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Also while idle, otherwise three failed rounds would take 45 minutes."""
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    with patch.object(coordinator.client, "presence", side_effect=psn.PSNError("down")):
        for _ in range(FAILED_ROUNDS + 1):
            await coordinator.async_refresh()
            assert coordinator.update_interval == CLOUD_INTERVAL
    mock_psn(aioclient_mock)
    await coordinator.async_refresh()  # the full round that failed is made up for
    assert [_count(aioclient_mock, url) for url in SLOW_URLS] == [1, 1, 1]
    assert coordinator.update_interval == IDLE_INTERVAL
    with patch.object(coordinator.client, "trophies", side_effect=psn.PSNError("down")):
        for _ in range(FAILED_ROUNDS - 1):
            await coordinator.async_refresh()
            assert coordinator.update_interval == CLOUD_INTERVAL
        await coordinator.async_refresh()  # down for longer: no more hurry
        assert coordinator.update_interval == IDLE_INTERVAL


async def test_failed_profile_is_retried_in_a_minute(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all(aioclient_mock)
    entry = await _setup_with_profile(hass)
    coordinator = entry.runtime_data.psn
    assert coordinator.update_interval == IDLE_INTERVAL
    mock_all(aioclient_mock, presence_status=500)
    await coordinator.async_refresh()
    assert coordinator.update_interval == CLOUD_INTERVAL
    mock_all(aioclient_mock)
    await coordinator.async_refresh()
    assert coordinator.update_interval == IDLE_INTERVAL


async def test_expired_login_is_not_asked_every_minute(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_psn(aioclient_mock, token_status=400)
    entry = await _setup(hass)
    assert not entry.runtime_data.psn.last_update_success
    assert entry.runtime_data.psn.update_interval == IDLE_INTERVAL
