"""The automation blueprints in blueprints/, run in Home Assistant with stand-ins for console and TV."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from datetime import datetime, timedelta
from pathlib import Path
import re
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.blueprint import models
from homeassistant.components.blueprint.schemas import BLUEPRINT_SCHEMA
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from homeassistant.util import yaml as yaml_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

FOLDER = Path(__file__).parent.parent / "blueprints" / "automation" / "ps5"
POWER = "switch.ps5_power"
TV = "media_player.tv"
LEFT = "sensor.kid_left"
REACHED = "binary_sensor.kid_limit_reached"
KID = "binary_sensor.kid_on_this_ps5"
TZ = ZoneInfo("Europe/Berlin")


@pytest.fixture(autouse=True)
def blueprint_folder() -> Iterator[None]:
    def load(self: models.DomainBlueprints, path: str) -> models.Blueprint:
        data = yaml_util.load_yaml_dict(str(FOLDER / path))
        return models.Blueprint(data, expected_domain="automation", path=path, schema=BLUEPRINT_SCHEMA)

    with patch.object(models.DomainBlueprints, "_load_blueprint", load):
        yield


@pytest.fixture(autouse=True)
async def stop_automations(hass: HomeAssistant) -> AsyncIterator[None]:
    """Their time triggers would be left over after the test."""
    yield
    if entities := hass.states.async_entity_ids("automation"):
        await hass.services.async_call("automation", "turn_off", {"entity_id": entities}, blocking=True)


async def _settle() -> None:
    """Let an automation run up to its next wait; async_block_till_done would wait for its end."""
    for _ in range(30):
        await asyncio.sleep(0)


async def _automation(hass: HomeAssistant, path: str, inputs: dict[str, Any]) -> None:
    config = {"use_blueprint": {"path": path, "input": inputs}}
    assert await async_setup_component(hass, "automation", {"automation": config})
    await hass.async_block_till_done()
    # A faulty one would be set up as "unavailable"
    assert [s.state for s in hass.states.async_all("automation")] == ["on"]


async def _set(hass: HomeAssistant, entity_id: str, state: Any, **attributes: Any) -> None:
    hass.states.async_set(entity_id, str(state), attributes)
    await hass.async_block_till_done()


async def _at(hass: HomeAssistant, freezer: FrozenDateTimeFactory, moment: datetime) -> None:
    freezer.move_to(moment)
    async_fire_time_changed(hass, moment)
    await hass.async_block_till_done()


def test_links() -> None:
    """Every blueprint names its own address, and the README links each of them."""
    readme = (FOLDER.parents[2] / "README.md").read_text()
    files = sorted(FOLDER.glob("*.yaml"))
    assert len(files) == 3
    for file in files:
        url = yaml_util.load_yaml_dict(str(file))["blueprint"]["source_url"]
        assert url.endswith(f"/blob/main/blueprints/automation/ps5/{file.name}")
        assert url.replace(":", "%3A").replace("/", "%2F") in readme


# --- TV input ---


@pytest.fixture
def tv(hass: HomeAssistant) -> dict[str, list[ServiceCall]]:
    return {name: async_mock_service(hass, "media_player", name) for name in ("turn_on", "select_source", "turn_off")}


async def test_tv_input(hass: HomeAssistant, tv: dict[str, list[ServiceCall]]) -> None:
    await _set(hass, POWER, "off")
    await _set(hass, TV, "off")
    off = [{"action": "media_player.turn_off", "target": {"entity_id": TV}}]
    await _automation(hass, "tv_input.yaml", {"power": POWER, "tv": TV, "source": "HDMI 2", "when_off": off})
    hass.states.async_set(POWER, "on")
    await _settle()
    assert len(tv["turn_on"]) == 1 and not tv["select_source"]
    await _set(hass, TV, "on", source="HDMI 1")
    assert [c.data["source"] for c in tv["select_source"]] == ["HDMI 2"]
    await _set(hass, TV, "on", source="HDMI 1")  # somebody watches something else now
    await _set(hass, POWER, "off")
    assert not tv["turn_off"]
    await _set(hass, TV, "on", source="HDMI 2")
    await _set(hass, POWER, "on")
    assert len(tv["turn_on"]) == 1 and len(tv["select_source"]) == 1  # already on the right input
    await _set(hass, POWER, "off")
    assert len(tv["turn_off"]) == 1


# --- Daily limit ---


async def test_daily_limit(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    turn_off = async_mock_service(hass, "switch", "turn_off")
    warnings = async_mock_service(hass, "test", "warn")
    last = async_mock_service(hass, "test", "last")
    await _set(hass, POWER, "on")
    await _set(hass, KID, "on")
    await _set(hass, REACHED, "off")
    await _set(hass, LEFT, 30)
    await _automation(
        hass,
        "daily_limit.yaml",
        {
            "power": POWER,
            "playing": KID,
            "remaining": LEFT,
            "limit_reached": REACHED,
            "warn_minutes": 10,
            "warn_actions": [{"action": "test.warn", "data": {"text": "{{ left }} min"}}],
            "limit_actions": [{"action": "test.last"}],
            "grace": 2,
        },
    )
    for left in (11, 10, 9):
        await _set(hass, LEFT, left)
    assert [c.data["text"] for c in warnings] == ["10 min"]  # once
    await _set(hass, LEFT, 0)
    hass.states.async_set(REACHED, "on")
    await _settle()
    assert len(last) == 1 and not turn_off
    freezer.tick(timedelta(minutes=2, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [c.data["entity_id"] for c in turn_off] == [[POWER]]
    # Switched on again on the same day
    await _set(hass, KID, "off")
    hass.states.async_set(KID, "on")
    await _settle()
    freezer.tick(timedelta(minutes=2, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(turn_off) == 2
    # The limit is raised during the grace period
    await _set(hass, KID, "off")
    hass.states.async_set(KID, "on")
    await _settle()
    hass.states.async_set(REACHED, "off")
    freezer.tick(timedelta(minutes=2, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(turn_off) == 2


async def test_daily_limit_only_while_playing(hass: HomeAssistant) -> None:
    """A profile's limit does not switch the console off for somebody else, and no limit never does."""
    turn_off = async_mock_service(hass, "switch", "turn_off")
    warnings = async_mock_service(hass, "test", "warn")
    await _set(hass, POWER, "on")
    await _set(hass, KID, "off")
    await _set(hass, REACHED, "off")
    await _set(hass, LEFT, "unknown")
    inputs = {"power": POWER, "playing": KID, "remaining": LEFT, "limit_reached": REACHED, "grace": 0}
    await _automation(hass, "daily_limit.yaml", {**inputs, "warn_actions": [{"action": "test.warn"}]})
    await _set(hass, KID, "on")  # without a limit
    await _set(hass, KID, "off")
    await _set(hass, LEFT, 5)
    await _set(hass, REACHED, "on")
    assert not turn_off and not warnings


# --- Bedtime ---


async def _bedtime(hass: HomeAssistant, freezer: FrozenDateTimeFactory, **inputs: Any) -> dict[str, list[ServiceCall]]:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(datetime(2026, 12, 14, 18, 0, tzinfo=TZ))  # Monday
    calls = {"off": async_mock_service(hass, "switch", "turn_off"), "warn": async_mock_service(hass, "test", "warn")}
    await _set(hass, POWER, "on")
    await _automation(hass, "bedtime.yaml", {"power": POWER, "warn_actions": [{"action": "test.warn"}], **inputs})
    return calls


async def test_bedtime(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    calls = await _bedtime(hass, freezer, days=["mon"])
    await _at(hass, freezer, datetime(2026, 12, 14, 20, 45, tzinfo=TZ))
    assert len(calls["warn"]) == 1 and not calls["off"]
    await _at(hass, freezer, datetime(2026, 12, 14, 21, 0, tzinfo=TZ))
    assert len(calls["off"]) == 1
    for day, hour, count in ((15, 2, 2), (15, 8, 2), (15, 22, 2)):  # Monday's night, in the morning, Tuesday evening
        await _set(hass, POWER, "off")
        freezer.move_to(datetime(2026, 12, day, hour, 0, tzinfo=TZ))
        await _set(hass, POWER, "on")
        assert len(calls["off"]) == count, (day, hour)
    await _at(hass, freezer, datetime(2026, 12, 16, 20, 45, tzinfo=TZ))
    assert len(calls["warn"]) == 1


async def test_bedtime_after_midnight(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Bedtime 00:30 on Tuesday, the warning comes on Monday evening; switching on later is allowed."""
    times = {"warn_at": "23:50:00", "bedtime": "00:30:00", "morning": "06:00:00"}
    calls = await _bedtime(hass, freezer, days=["tue"], keep_off=False, **times)
    await _at(hass, freezer, datetime(2026, 12, 14, 23, 50, tzinfo=TZ))
    assert len(calls["warn"]) == 1
    await _at(hass, freezer, datetime(2026, 12, 15, 0, 30, tzinfo=TZ))
    assert len(calls["off"]) == 1
    await _set(hass, POWER, "off")
    freezer.move_to(datetime(2026, 12, 15, 1, 0, tzinfo=TZ))
    await _set(hass, POWER, "on")
    assert len(calls["off"]) == 1


# --- Examples in the README ---


async def test_readme_examples(hass: HomeAssistant) -> None:
    readme = (FOLDER.parents[2] / "README.md").read_text()
    blocks = [yaml_util.parse_yaml(text) for text in re.findall(r"```yaml\n(.*?)```", readme, re.DOTALL)]
    automations = [
        {**b, "alias": f"example {i}"} for i, b in enumerate(blocks) if isinstance(b, dict) and "triggers" in b
    ]
    assert len(automations) == 2
    messages = async_mock_service(hass, "notify", "persistent_notification")
    event = "event.playstation_5_trophy_earned"
    trophy = {"name": "Champion", "game": "Example Racer"}
    await _set(hass, event, "2026-11-30T18:00:00.000+00:00", event_type="gold", **trophy)
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()
    assert [s.state for s in hass.states.async_all("automation")] == ["on", "on"]
    await _set(hass, event, "2026-11-30T18:01:00.000+00:00", event_type="gold", **trophy)
    assert not messages
    await _set(hass, event, "2026-11-30T18:02:00.000+00:00", event_type="platinum", **trophy)
    assert [c.data["message"] for c in messages] == ["Champion in Example Racer"]
