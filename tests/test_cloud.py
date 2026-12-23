"""PSN-Cloud: Spiel/Trophäen/Profil, Token-Erneuerung, Reparatur bei Ablauf, Optionen; Firmware-Update."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from unittest.mock import patch

import aiohttp
from aiohttp import web
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import aiohttp_client, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.ps5 import psn
from custom_components.ps5.cloud import FAILED_ROUNDS, LATEST_RETRIES, PSNCoordinator, async_exchange_npsso, issue_id
from custom_components.ps5.const import DOMAIN
from custom_components.ps5.firmware import INFO_URL, FirmwareCoordinator, local_version, parse_info_page

from .conftest import ENTRY_DATA, MAC, Console, status

ACCOUNT = "1234567890123456789"
CLOUD_DATA = {**ENTRY_DATA, "psn_account_id": ACCOUNT, "psn_refresh_token": "refresh-1", "psn_refresh_expires": None}

PRESENCE = {
    "basicPresence": {
        "availability": "availableToPlay",
        "lastAvailableDate": "2026-10-13T18:00:00.000Z",
        "primaryPlatformInfo": {"onlineStatus": "online", "platform": "PS5"},
        "gameTitleInfoList": [
            {
                "npTitleId": "PPSA28000_00",
                "titleName": "EA SPORTS FC 26",
                "format": "PS5",
                "conceptIconUrl": "https://image.api.playstation.com/fc26.png",
            }
        ],
    }
}
TROPHIES = {
    "trophyLevel": 312,
    "progress": 45,
    "earnedTrophies": {"platinum": 7, "gold": 80, "silver": 200, "bronze": 900},
}
PROFILE = {
    "onlineId": "Testspieler_42",
    "isPlus": True,
    "avatars": [{"size": "s", "url": "s.png"}, {"size": "xl", "url": "xl.png"}],
}
NP_ID = "NPWR99999_00"
TITLES = {
    "trophyTitles": [
        {
            "npServiceName": "trophy2",
            "npCommunicationId": NP_ID,
            "trophyTitleName": "Example Racer",
            "trophyTitlePlatform": "PS5",
            "lastUpdatedDateTime": "2026-11-28T20:15:00Z",
        }
    ],
    "totalItemCount": 40,
}
EARNED = {
    "trophies": [
        {"trophyId": 0, "earned": False, "trophyType": "platinum", "trophyEarnedRate": "1.2"},
        {
            "trophyId": 3,
            "earned": True,
            "earnedDateTime": "2026-11-28T20:14:00Z",
            "trophyType": "gold",
            "trophyEarnedRate": "4.7",
        },
        {
            "trophyId": 1,
            "earned": True,
            "earnedDateTime": "2026-11-20T09:00:00Z",
            "trophyType": "bronze",
            "trophyEarnedRate": "80.0",
        },
    ]
}
TITLE_TROPHIES = {
    "trophies": [
        {
            "trophyId": 1,
            "trophyType": "bronze",
            "trophyName": "First Lap",
            "trophyDetail": "Finish a race",
            "trophyIconUrl": "https://image.api.playstation.com/t1.png",
        },
        {
            "trophyId": 3,
            "trophyType": "gold",
            "trophyName": "Welcome to the Coast",
            "trophyDetail": "Reach the coast for the first time",
            "trophyIconUrl": "https://image.api.playstation.com/t3.png",
        },
    ]
}
GAMES = {
    "titles": [
        {  # last played, but not first in the list
            "titleId": "PPSA28000_00",
            "name": "EA SPORTS FC 26",
            "localizedName": "EA SPORTS FC 26",
            "playCount": 61,
            "playDuration": "PT102H30M",
            "firstPlayedDateTime": "2026-09-26T17:00:00.000Z",
            "lastPlayedDateTime": "2026-11-28T21:00:00.000Z",
        },
        {
            "titleId": "PPSA01325_00",
            "name": "ASTRO BOT",
            "playCount": 12,
            "playDuration": "PT15H20M30S",
            "firstPlayedDateTime": "2026-10-01T10:00:00.000Z",
            "lastPlayedDateTime": "2026-11-30T19:00:00.000Z",
        },
        {"titleId": "CUSA00000_00", "name": "Demo", "playCount": 1, "playDuration": None},
    ],
    "totalItemCount": 3,
}
PROGRESS = {
    "titles": [
        {
            "npTitleId": "PPSA28000_00",
            "trophyTitles": [
                {
                    "npCommunicationId": NP_ID,
                    "trophyTitleName": "EA SPORTS FC 26",
                    "progress": 38,
                    "earnedTrophies": {"platinum": 0, "gold": 1, "silver": 5, "bronze": 12},
                    "definedTrophies": {"platinum": 1, "gold": 3, "silver": 14, "bronze": 25},
                }
            ],
        }
    ]
}
MENU = {"basicPresence": {**PRESENCE["basicPresence"], "gameTitleInfoList": []}}
INFO_PAGE = (
    "<html><h2>Neueste Updates</h2><p>Version: 26.06-14.20.00</p><p>Wir haben die Stabilität verbessert.</p>"
    "<h3>Frühere Systemsoftware-Updates</h3><p>Version: 26.06-14.10.00</p><p>Alt.</p></html>"
)


def mock_psn(
    mock: AiohttpClientMocker,
    *,
    token_status: int = 200,
    presence: dict[str, Any] = PRESENCE,
    refresh_expires_in: int | None = 5_184_000,
    trophies: dict[str, Any] = TROPHIES,
    titles: dict[str, Any] | None = None,
    titles_status: int = 200,
) -> None:
    mock.clear_requests()
    token = {"access_token": "acc", "expires_in": 3600, "refresh_token": "refresh-2"}
    if refresh_expires_in is not None:
        token["refresh_token_expires_in"] = refresh_expires_in
    mock.post(psn.TOKEN_URL, status=token_status, json=token)
    mock.get(psn.PRESENCE_URL.format(account_id=ACCOUNT), json=presence)
    mock.get(psn.TROPHY_URL.format(account_id=ACCOUNT), json=trophies)
    mock.get(psn.PROFILE_URL.format(account_id=ACCOUNT), json=PROFILE)
    mock.get(psn.TITLES_URL.format(account_id=ACCOUNT), status=titles_status, json=TITLES if titles is None else titles)
    mock.get(psn.EARNED_URL.format(account_id=ACCOUNT, np_id=NP_ID), json=EARNED)
    mock.get(psn.TITLE_TROPHIES_URL.format(np_id=NP_ID), json=TITLE_TROPHIES)
    mock.get(psn.GAMES_URL.format(account_id=ACCOUNT), json=GAMES)
    mock.get(psn.TITLE_PROGRESS_URL.format(account_id=ACCOUNT), json=PROGRESS)
    mock.get(INFO_URL.format(locale="en-us"), text=INFO_PAGE)
    mock.get("https://image.api.playstation.com/fc26.png", content=b"png")


async def _setup(hass: HomeAssistant, data: dict[str, Any] = CLOUD_DATA) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="PS5-123", unique_id=MAC, data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    # Cloud und Sony-Update-Seite werden im Hintergrund geholt
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def test_setup_does_not_wait_for_cloud(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Das Setup ist fertig, bevor Sony geantwortet hat; die Cloud-Entitäten sind bis dahin nicht verfügbar."""
    mock_psn(aioclient_mock)
    gate = asyncio.Event()  # Sony antwortet erst, wenn der Test das Tor öffnet
    original_psn, original_fw = PSNCoordinator._async_update_data, FirmwareCoordinator._async_update_data

    async def slow_psn(self: PSNCoordinator) -> Any:
        await gate.wait()
        return await original_psn(self)

    async def slow_fw(self: FirmwareCoordinator) -> Any:
        await gate.wait()
        return await original_fw(self)

    with (
        patch.object(PSNCoordinator, "_async_update_data", slow_psn),
        patch.object(FirmwareCoordinator, "_async_update_data", slow_fw),
    ):
        entry = MockConfigEntry(domain=DOMAIN, title="PS5-123", unique_id=MAC, data=CLOUD_DATA)
        entry.add_to_hass(hass)
        async with asyncio.timeout(2):
            assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get("switch.ps5_123_power").state == "off"  # lokal sofort da
        trophies = hass.states.get("sensor.ps5_123_trophy_level")
        assert trophies is not None and trophies.state == "unavailable"
        assert hass.states.get("binary_sensor.ps5_123_playstation_plus").state == "unavailable"
        assert hass.states.get("image.ps5_123_avatar").state == "unavailable"
        assert hass.states.get("update.ps5_123_system_software").state == "off"  # neueste Version noch unbekannt
        gate.set()
        await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"
    assert hass.states.get("binary_sensor.ps5_123_playstation_plus").state == "on"
    assert hass.states.get("update.ps5_123_system_software").state == "on"


async def test_cloud_values(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    console.answer = status(True)  # PS5 an, meldet lokal aber kein Spiel
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    state = hass.states.get
    assert state("sensor.ps5_123_game").state == "EA SPORTS FC 26"
    assert state("sensor.ps5_123_game").attributes["title_id"] == "PPSA28000_00"
    mp = state("media_player.ps5_123")
    assert mp.state == "playing" and mp.attributes["media_title"] == "EA SPORTS FC 26"
    assert mp.attributes["entity_picture"]
    assert state("sensor.ps5_123_online_status").state == "availabletoplay"
    assert state("sensor.ps5_123_trophy_level").state == "312"
    assert state("sensor.ps5_123_platinum_trophies").state == "7"
    assert state("binary_sensor.ps5_123_playstation_plus").state == "on"
    assert state("sensor.ps5_123_online_id").state == "Testspieler_42"
    assert state("sensor.ps5_123_last_online").state.startswith("2026-10-13T18:00")
    assert state("image.ps5_123_game_cover").state not in ("unavailable", "unknown")
    assert state("image.ps5_123_avatar").state not in ("unavailable", "unknown")
    # Erneuertes Token wurde im Eintrag abgelegt, Ablauf als Sensor sichtbar
    assert entry.data["psn_refresh_token"] == "refresh-2"
    assert entry.data["psn_refresh_expires"] > time.time() + 50 * 86400
    assert state("sensor.ps5_123_psn_login_expires").state != "unknown"


async def test_game_only_while_ps5_on(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_psn(aioclient_mock)
    await _setup(hass)  # PS5 im Ruhemodus → kein Spiel, auch wenn PSN noch eins meldet
    assert hass.states.get("sensor.ps5_123_game").state == "unknown"
    assert hass.states.get("media_player.ps5_123").state == "off"


async def test_token_expired_creates_repair(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker, hass_client: ClientSessionGenerator
) -> None:
    mock_psn(aioclient_mock, token_status=400)
    entry = await _setup(hass)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id))
    assert issue is not None and issue.is_fixable
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "unavailable"
    assert hass.states.get("switch.ps5_123_power").state == "off"  # lokal läuft weiter

    # Reparatur: neues NPSSO einfügen
    assert await async_setup_component(hass, "repairs", {})
    await hass.async_block_till_done()
    aioclient_mock.clear_requests()
    aioclient_mock.get(psn.AUTHORIZE_URL, status=302, headers={"Location": "x://r?code=c"})
    aioclient_mock.post(
        psn.TOKEN_URL, json={"access_token": "a", "refresh_token": "neu", "refresh_token_expires_in": 100}
    )
    aioclient_mock.get(psn.ACCOUNT_URL, json={"accountId": ACCOUNT})
    client = await hass_client()
    resp = await client.post("/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": issue_id(entry.entry_id)})
    flow = await resp.json()
    assert flow["step_id"] == "confirm"
    resp = await client.post(f"/api/repairs/issues/fix/{flow['flow_id']}", json={"npsso": "frisch"})
    assert (await resp.json())["type"] == "create_entry"
    assert entry.data["psn_refresh_token"] == "neu"
    assert entry.data["psn_npsso"] == "frisch"  # bleibt für die automatische Erneuerung
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    await hass.async_block_till_done()


async def test_expiring_soon_warns(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    mock_psn(aioclient_mock, refresh_expires_in=3 * 86400)
    entry = await _setup(hass)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id))
    assert issue is not None and issue.translation_key == "psn_token_expiring"


NPSSO_DATA = {**CLOUD_DATA, "psn_npsso": "gespeichert"}


def _calls(mock: AiohttpClientMocker, url: str) -> int:
    url = url.format(account_id=ACCOUNT)
    return sum(1 for call in mock.mock_calls if str(call[1]).split("?")[0] == url)


def _authorize_calls(mock: AiohttpClientMocker) -> int:
    return sum(1 for call in mock.mock_calls if str(call[1]).startswith(psn.AUTHORIZE_URL))


async def test_no_early_warning_with_npsso(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Sony verlängert das Erneuerungs-Token nicht (~10 Tage fest): mit NPSSO keine Reparatur nach 3 Tagen."""
    mock_psn(aioclient_mock, refresh_expires_in=5 * 86400)
    entry = await _setup(hass, NPSSO_DATA)
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    assert _authorize_calls(aioclient_mock) == 0  # noch nicht fällig


async def test_renews_via_npsso_before_expiry(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_psn(aioclient_mock)
    aioclient_mock.get(psn.AUTHORIZE_URL, status=302, headers={"Location": "x://r?code=c"})
    entry = await _setup(hass, {**NPSSO_DATA, "psn_refresh_expires": time.time() + 86400})
    assert _authorize_calls(aioclient_mock) == 1
    assert entry.data["psn_refresh_token"] == "refresh-2"
    assert entry.data["psn_refresh_expires"] > time.time() + 50 * 86400
    assert entry.data["psn_npsso"] == "gespeichert"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"


async def test_expired_token_rescued_by_npsso(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Erneuerungs-Token schon abgelaufen (HA lange aus): das NPSSO holt ein neues, keine Reparatur."""
    mock_psn(aioclient_mock, token_status=400)
    fresh = {"access_token": "acc", "expires_in": 3600, "refresh_token": "aus-npsso", "refresh_token_expires_in": 9e5}
    with patch("custom_components.ps5.cloud.async_token_from_npsso", return_value=fresh) as renew:
        entry = await _setup(hass, NPSSO_DATA)
    renew.assert_awaited_once()
    assert entry.data["psn_refresh_token"] == "aus-npsso"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"


async def test_npsso_rejected_asks_once(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Sony lehnt das gespeicherte NPSSO ab: Reparatur, die Cloud läuft bis zum Ablauf weiter, kein Dauerversuch."""
    mock_psn(aioclient_mock, refresh_expires_in=86400)
    aioclient_mock.get(psn.AUTHORIZE_URL, status=302, headers={"Location": "x://r?error=x"})
    entry = await _setup(hass, {**NPSSO_DATA, "psn_refresh_expires": time.time() + 86400})
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id))
    assert issue is not None and issue.translation_key == "psn_token_expiring"
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"
    await entry.runtime_data.psn.async_refresh()
    assert _authorize_calls(aioclient_mock) == 1


async def test_npsso_unreachable_retries(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Sony beim NPSSO-Tausch nicht erreichbar: nach einer Pause wieder versuchen, Reparatur erst am letzten Tag."""
    mock_psn(aioclient_mock, refresh_expires_in=2 * 86400)
    aioclient_mock.get(psn.AUTHORIZE_URL, exc=aiohttp.ClientError("weg"))
    entry = await _setup(hass, {**NPSSO_DATA, "psn_refresh_expires": time.time() + 2 * 86400})
    coordinator = entry.runtime_data.psn
    await coordinator.async_refresh()
    assert _authorize_calls(aioclient_mock) == 1  # not every minute
    coordinator._renew_not_before = 0
    await coordinator.async_refresh()
    assert _authorize_calls(aioclient_mock) == 2
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    coordinator.client.refresh_expires_at = time.time() + 3600
    await coordinator.async_refresh()
    issue = issues.async_get_issue(DOMAIN, issue_id(entry.entry_id))
    assert issue is not None and issue.translation_key == "psn_token_expiring"


@pytest.mark.parametrize(
    ("http_status", "location", "rejected"),
    [
        (302, "x://r?error=login_required", True),
        (302, "https://login.invalid/signin", True),
        (400, None, True),
        (302, "x://r?error=server_error", False),
        (302, "x://r?error=temporarily_unavailable", False),
        (200, None, False),
        (403, None, False),
        (429, None, False),
        (503, None, False),
    ],
)
async def test_npsso_rejected_or_sony_down(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, http_status: int, location: str | None, rejected: bool
) -> None:
    """Only an answer about the token itself is a rejected NPSSO, not an outage, block or rate limit."""
    aioclient_mock.get(psn.AUTHORIZE_URL, status=http_status, headers={"Location": location} if location else {})
    with pytest.raises(psn.PSNError) as err:
        await psn.async_token_from_npsso(async_get_clientsession(hass), "npsso")
    assert isinstance(err.value, psn.PSNTokenError) is rejected


async def test_expired_while_sony_down_asks_nothing(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Token expired and Sony down: no repair for a new NPSSO, the stored one works again later."""
    mock_psn(aioclient_mock, token_status=400)
    aioclient_mock.get(psn.AUTHORIZE_URL, status=503)
    entry = await _setup(hass, NPSSO_DATA)
    coordinator = entry.runtime_data.psn
    await coordinator.async_refresh()
    assert _authorize_calls(aioclient_mock) == 1
    assert not coordinator.last_update_success
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    mock_psn(aioclient_mock)
    aioclient_mock.get(psn.AUTHORIZE_URL, status=302, headers={"Location": "x://r?code=c"})
    coordinator._renew_not_before = 0
    coordinator.client.refresh_expires_at = time.time() - 60
    await coordinator.async_refresh()
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"


async def test_short_outage_keeps_values(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Single failed rounds do not interrupt the running game; a longer outage does."""
    console.answer = status(True)
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    with patch.object(coordinator.client, "presence", side_effect=psn.PSNError("down")):
        for _ in range(FAILED_ROUNDS - 1):
            await coordinator.async_refresh()
            assert hass.states.get("media_player.ps5_123").state == "playing"
            assert hass.states.get("sensor.ps5_123_game").state == "EA SPORTS FC 26"
            assert hass.states.get("sensor.ps5_123_online_status").state == "availabletoplay"
        await coordinator.async_refresh()
        assert hass.states.get("media_player.ps5_123").state == "on"
        assert hass.states.get("sensor.ps5_123_online_status").state == "unavailable"
    await coordinator.async_refresh()
    assert hass.states.get("media_player.ps5_123").state == "playing"
    with patch.object(coordinator.client, "presence", side_effect=psn.PSNError("down")):
        await coordinator.async_refresh()  # a success in between starts the count again
    assert hass.states.get("media_player.ps5_123").state == "playing"


async def test_trophies_down_keeps_game(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Only Sony's trophy service fails: game, online status and PS Plus stay, the trophies follow on recovery."""
    console.answer = status(True)
    mock_psn(aioclient_mock)
    with patch.object(psn.PSNClient, "trophies", side_effect=psn.PSNError("HTTP 503")):
        entry = await _setup(hass)
        assert hass.states.get("sensor.ps5_123_game").state == "EA SPORTS FC 26"
        assert hass.states.get("binary_sensor.ps5_123_playstation_plus").state == "on"
        assert hass.states.get("sensor.ps5_123_trophy_level").state == "unavailable"
        assert hass.states.get("sensor.ps5_123_latest_trophy").state == "unavailable"
    coordinator = entry.runtime_data.psn
    await coordinator.async_refresh()  # not a trophy round, but after a failure they are fetched right away
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"
    assert hass.states.get("sensor.ps5_123_latest_trophy").state == "Welcome to the Coast"
    with (
        patch.object(psn.PSNClient, "trophies", side_effect=psn.PSNError("HTTP 503")),
        patch("custom_components.ps5.cloud._LOGGER") as log,
    ):
        coordinator._round = 0
        for _ in range(FAILED_ROUNDS - 1):
            await coordinator.async_refresh()
            assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"
        await coordinator.async_refresh()
        await coordinator.async_refresh()
        assert log.warning.call_count == 1
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "unavailable"
    assert hass.states.get("sensor.ps5_123_game").state == "EA SPORTS FC 26"
    mock_psn(aioclient_mock)
    await coordinator.async_refresh()  # down for longer: no request every minute any more
    assert _calls(aioclient_mock, psn.TROPHY_URL) == 0
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "unavailable"
    coordinator._round = 0
    await coordinator.async_refresh()
    assert hass.states.get("sensor.ps5_123_latest_trophy").state == "Welcome to the Coast"


async def test_options_enable_and_disable(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_psn(aioclient_mock)
    entry = await _setup(hass, ENTRY_DATA)
    assert hass.states.get("sensor.ps5_123_trophy_level") is None  # ohne Cloud keine Cloud-Sensoren

    aioclient_mock.get(psn.AUTHORIZE_URL, status=302, headers={"Location": "x://r?code=c"})
    aioclient_mock.post(
        psn.TOKEN_URL, json={"access_token": "a", "refresh_token": "r1", "refresh_token_expires_in": 9e6}
    )
    aioclient_mock.get(psn.ACCOUNT_URL, json={"accountId": ACCOUNT})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"npsso": '{"npsso":"abc"}'})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.data["psn_npsso"] == "abc"
    assert entry.data["psn_refresh_token"] in ("r1", "refresh-2")
    assert hass.states.get("sensor.ps5_123_trophy_level") is not None

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"disable_cloud": True})
    await hass.async_block_till_done()
    assert "psn_refresh_token" not in entry.data
    assert "psn_npsso" not in entry.data


async def test_options_errors(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    mock_psn(aioclient_mock)
    entry = await _setup(hass, ENTRY_DATA)
    aioclient_mock.get(psn.AUTHORIZE_URL, status=302, headers={"Location": "x://r?error=x"})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"npsso": "alt"})
    assert result["errors"] == {"npsso": "invalid_npsso"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"  # nichts geändert


async def test_firmware_update(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    mock_psn(aioclient_mock)
    await _setup(hass, ENTRY_DATA)
    update = hass.states.get("update.ps5_123_system_software")
    assert update.state == "on"  # 14.10.00 installiert, 14.20.00 verfügbar
    assert update.attributes["installed_version"] == "14.10.00"
    assert update.attributes["latest_version"] == "14.20.00"
    assert "Stabilität" in update.attributes["release_summary"]


def test_parse_info_page() -> None:
    fw = parse_info_page(INFO_PAGE, "u")
    assert fw is not None and (fw.version, fw.label) == ("14.20.00", "26.06-14.20.00")
    assert fw.notes == "Wir haben die Stabilität verbessert."
    assert parse_info_page("<p>nichts</p>", "u") is None
    assert local_version("14.10.00.03") == "14.10.00"
    assert local_version(None) is None


async def test_firmware_page_errors(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """Sony-Seite kaputt, ohne Versionsnummer oder nicht erreichbar: übersetzter Fehler, installiert bleibt sichtbar."""
    entry = await _setup(hass, ENTRY_DATA)
    coordinator = FirmwareCoordinator(hass, entry)
    url = INFO_URL.format(locale="en-us")
    for kwargs, key in (
        ({"status": 503}, "firmware_unreachable"),
        ({"text": "<p>Wartung</p>"}, "firmware_no_version"),
        ({"exc": aiohttp.ClientError()}, "firmware_unreachable"),
    ):
        aioclient_mock.clear_requests()
        aioclient_mock.get(url, **kwargs)
        with pytest.raises(UpdateFailed) as err:
            await coordinator._async_update_data()
        assert err.value.translation_key == key
    update = hass.states.get("update.ps5_123_system_software")
    assert update.attributes["installed_version"] == "14.10.00"


async def test_npsso_exchange_keeps_no_sony_cookies(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, socket_enabled: None
) -> None:
    """Sony's login cookies must not stick in HA's shared session.

    A real local server stands in for Sony and sets the npsso cookie like a login does. aiohttp lets a stored cookie
    win over the Cookie header we send, so with a cookie jar a new NPSSO (repair, second console with another
    account) would quietly reach Sony as the old one.
    """
    sent: list[str] = []

    async def authorize(request: web.Request) -> web.Response:
        sent.append(request.headers.get("Cookie", ""))
        npsso = request.headers.get("Cookie", "").removeprefix("npsso=")
        resp = web.Response(status=302, headers={"Location": "x://r?code=c"})
        resp.set_cookie("npsso", npsso, path="/")
        return resp

    async def token(request: web.Request) -> web.Response:
        return web.json_response({"access_token": "acc", "expires_in": 3600, "refresh_token": "refresh-2"})

    async def account(request: web.Request) -> web.Response:
        return web.json_response({"accountId": ACCOUNT})

    app = web.Application()
    app.router.add_get("/authorize", authorize)
    app.router.add_post("/token", token)
    app.router.add_get("/account", account)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = runner.addresses[0][1]
    base = f"http://localhost:{port}"
    monkeypatch.setattr(psn, "AUTHORIZE_URL", f"{base}/authorize")
    monkeypatch.setattr(psn, "TOKEN_URL", f"{base}/token")
    monkeypatch.setattr(psn, "ACCOUNT_URL", f"{base}/account")
    # HA's mDNS/DNS resolver does not run in the test loop; "localhost" (not an IP) so the jar would keep the cookie
    monkeypatch.setattr(aiohttp_client, "_async_get_or_create_resolver", lambda hass: aiohttp.ThreadedResolver())
    try:
        # Setup or options with one NPSSO, later the repair with a new one
        assert (await async_exchange_npsso(hass, "a" * 64))[0] == ACCOUNT
        assert (await async_exchange_npsso(hass, "b" * 64))[0] == ACCOUNT
        # Renewal by the cloud coordinator uses its own session as well
        entry = MockConfigEntry(domain=DOMAIN, title="PS5-123", unique_id=MAC, data=CLOUD_DATA)
        entry.add_to_hass(hass)
        coordinator = PSNCoordinator(hass, entry)
        await psn.async_token_from_npsso(coordinator.client._session, "c" * 64)
        await psn.async_token_from_npsso(coordinator.client._session, "d" * 64)
    finally:
        await runner.cleanup()
    assert sent == ["npsso=" + c * 64 for c in "abcd"]
    assert not list(async_get_clientsession(hass).cookie_jar)


async def test_game_while_appearing_offline(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Profile set to "appear offline": Sony still lists the running game, only the status says offline (#1)."""
    console.answer = status(True)
    hidden = {
        "basicPresence": {
            **PRESENCE["basicPresence"],
            "availability": "unavailable",
            "primaryPlatformInfo": {"onlineStatus": "offline", "platform": "PS5"},
        }
    }
    mock_psn(aioclient_mock, presence=hidden)
    await _setup(hass)
    state = hass.states.get
    assert state("sensor.ps5_123_online_status").state == "offline"
    assert state("sensor.ps5_123_game").state == "EA SPORTS FC 26"
    assert state("media_player.ps5_123").attributes["media_title"] == "EA SPORTS FC 26"
    assert state("image.ps5_123_game_cover").state not in ("unavailable", "unknown")


async def test_no_cover_while_ps5_off(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Without the online status as a hint, the local console state decides: in rest mode no game cover."""
    mock_psn(aioclient_mock)
    await _setup(hass)  # PS5 in rest mode
    assert hass.states.get("image.ps5_123_game_cover").state == "unknown"


def _title_calls(mock: AiohttpClientMocker) -> int:
    return sum(1 for call in mock.mock_calls if str(call[1]).startswith(psn.TITLES_URL.format(account_id=ACCOUNT)))


async def test_latest_trophy(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """Name as state, details as attributes, icon as picture: the newest earned trophy of the newest title (#2)."""
    mock_psn(aioclient_mock)
    await _setup(hass)
    state = hass.states.get("sensor.ps5_123_latest_trophy")
    assert state.state == "Welcome to the Coast"
    assert state.attributes["description"] == "Reach the coast for the first time"
    assert state.attributes["grade"] == "gold"
    assert state.attributes["game"] == "Example Racer"
    assert state.attributes["icon_url"] == "https://image.api.playstation.com/t3.png"
    assert state.attributes["entity_picture"] == "https://image.api.playstation.com/t3.png"
    assert state.attributes["earned_at"] == "2026-11-28T20:14:00Z"
    assert state.attributes["rarity"] == 4.7
    calls = [str(c[1]) for c in aioclient_mock.mock_calls]
    assert any("npServiceName=trophy2" in c and "/users/" in c and NP_ID in c for c in calls)


@pytest.mark.parametrize(
    ("language", "country", "sent"), [("en-GB", "GB", "GB"), ("fr", None, "US"), ("de", None, "DE"), ("de", "AT", "AT")]
)
async def test_texts_in_ha_language(
    hass: HomeAssistant,
    console: Console,
    aioclient_mock: AiohttpClientMocker,
    language: str,
    country: str | None,
    sent: str,
) -> None:
    """Game titles and trophy texts are requested in the language and country of Home Assistant (#2)."""
    hass.config.language, hass.config.country = language, country
    mock_psn(aioclient_mock)
    aioclient_mock.get(INFO_URL.format(locale="de-de"), text=INFO_PAGE)
    await _setup(hass)
    for url in (
        psn.PRESENCE_URL.format(account_id=ACCOUNT),
        psn.TITLES_URL.format(account_id=ACCOUNT),
        psn.TITLE_TROPHIES_URL.format(np_id=NP_ID),
    ):
        headers = [c[3] for c in aioclient_mock.mock_calls if str(c[1]).startswith(url)]
        assert headers
        assert all(h["Accept-Language"] == psn.text_language(language) and h["Country"] == sent for h in headers)


def test_text_language() -> None:
    assert psn.text_language("de") == "de,de;q=0.9,en;q=0.8"
    assert psn.text_language("pt-BR") == "pt-BR,pt;q=0.9,en;q=0.8"
    assert psn.text_language("en") == "en,en;q=0.9"


async def test_latest_trophy_only_when_counts_change(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """The three extra requests run only in a trophy round whose counts differ from the last fetch."""
    mock_psn(aioclient_mock, presence=MENU)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    assert _title_calls(aioclient_mock) == 1
    await coordinator.async_refresh()  # ordinary minute: no trophy request at all
    coordinator._round = 0
    await coordinator.async_refresh()  # trophy round, same counts
    assert _title_calls(aioclient_mock) == 1
    more = {**TROPHIES, "earnedTrophies": {**TROPHIES["earnedTrophies"], "gold": 81}}
    mock_psn(aioclient_mock, presence=MENU, trophies=more)
    coordinator._round = 0
    await coordinator.async_refresh()
    assert _title_calls(aioclient_mock) == 1  # counts changed → fetched again (calls were cleared)
    assert hass.states.get("sensor.ps5_123_latest_trophy").state == "Welcome to the Coast"


async def test_latest_trophy_failure_keeps_rest(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Sony failing on the trophy list leaves the other values alone; the next trophy round tries again."""
    console.answer = status(True)  # every minute only while the console is on
    mock_psn(aioclient_mock, presence=MENU, titles_status=500)
    entry = await _setup(hass)
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"
    assert hass.states.get("sensor.ps5_123_latest_trophy").state == "unknown"
    coordinator = entry.runtime_data.psn
    mock_psn(aioclient_mock, presence=MENU)
    await coordinator.async_refresh()  # not a trophy round: no retry yet
    assert _title_calls(aioclient_mock) == 0
    coordinator._round = 0
    await coordinator.async_refresh()
    assert hass.states.get("sensor.ps5_123_latest_trophy").state == "Welcome to the Coast"


# --- Trophy event, trophy progress, total play time ---

EVENT = "event.ps5_123_trophy_earned"
TOTAL = "sensor.ps5_123_total_play_time_in_game"
IN_GAME = "sensor.ps5_123_trophy_progress_in_game"


def _more_trophies(gold: int) -> dict[str, Any]:
    return {**TROPHIES, "earnedTrophies": {**TROPHIES["earnedTrophies"], "gold": gold}}


def _earned(*trophies: tuple[int, str, str]) -> dict[str, Any]:
    new = [
        {"trophyId": i, "earned": True, "earnedDateTime": when, "trophyType": grade, "trophyEarnedRate": "5.0"}
        for i, when, grade in trophies
    ]
    return {"trophies": EARNED["trophies"] + new}


def _events(hass: HomeAssistant) -> list[tuple[str, str]]:
    events: list[tuple[str, str]] = []

    @callback
    def changed(event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if event.data["entity_id"] == EVENT and new and (old is None or old.state != new.state):
            events.append((new.attributes["event_type"], new.attributes["earned_at"]))

    hass.bus.async_listen("state_changed", changed)
    return events


async def test_trophy_event(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """New trophies while a game runs: one event each in the order earned, within a minute, never twice."""
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    assert hass.states.get(EVENT).state == "unknown"  # what was earned before the start is no event
    events = _events(hass)
    await coordinator.async_refresh()
    assert events == []
    mock_psn(aioclient_mock, trophies=_more_trophies(81))
    earned = _earned((4, "2026-11-30T18:05:00Z", "platinum"), (5, "2026-11-30T18:04:59Z", "gold"))
    with patch.object(psn, "EARNED_URL", psn.EARNED_URL + "/new"):
        aioclient_mock.get(psn.EARNED_URL.format(account_id=ACCOUNT, np_id=NP_ID), json=earned)
        await coordinator.async_refresh()  # an ordinary minute
    assert events == [("gold", "2026-11-30T18:04:59Z"), ("platinum", "2026-11-30T18:05:00Z")]
    state = hass.states.get(EVENT)
    assert state.attributes["game"] == "Example Racer" and state.attributes["rarity"] == 5.0
    assert hass.states.get("sensor.ps5_123_latest_trophy").attributes["grade"] == "platinum"
    with patch.object(coordinator.client, "presence", side_effect=psn.PSNError("down")):
        await coordinator.async_refresh()  # the last values stay, the events do not come again
    await coordinator.async_refresh()
    assert len(events) == 2


async def test_trophy_event_waits_for_the_list(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Sony's counts may be ahead of its list: look again, but only a few times."""
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    events = _events(hass)
    mock_psn(aioclient_mock, trophies=_more_trophies(81))
    await coordinator.async_refresh()
    assert events == []
    with patch.object(psn, "EARNED_URL", psn.EARNED_URL + "/new"):
        earned = _earned((4, "2026-11-30T18:05:00Z", "gold"))
        aioclient_mock.get(psn.EARNED_URL.format(account_id=ACCOUNT, np_id=NP_ID), json=earned)
        await coordinator.async_refresh()
    assert events == [("gold", "2026-11-30T18:05:00Z")]
    mock_psn(aioclient_mock, trophies=_more_trophies(82))
    for _ in range(6):
        await coordinator.async_refresh()
    assert _title_calls(aioclient_mock) == 1 + LATEST_RETRIES
    assert len(events) == 1


async def test_older_game_on_top_repeats_no_event(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """Sony lists another game first whose newest trophy is older: the latest trophy stays, no event comes twice."""
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    events = _events(hass)
    other = {"trophyTitles": [{**TITLES["trophyTitles"][0], "npCommunicationId": "NPWR11111_00"}]}
    mock_psn(aioclient_mock, trophies=_more_trophies(81), titles=other)
    older = {"trophies": [{**EARNED["trophies"][1], "earnedDateTime": "2026-10-01T12:00:00Z"}]}
    aioclient_mock.get(psn.EARNED_URL.format(account_id=ACCOUNT, np_id="NPWR11111_00"), json=older)
    aioclient_mock.get(psn.TITLE_TROPHIES_URL.format(np_id="NPWR11111_00"), json=TITLE_TROPHIES)
    for _ in range(4):
        await coordinator.async_refresh()
    latest = "sensor.ps5_123_latest_trophy"
    assert hass.states.get(latest).attributes["earned_at"] == "2026-11-28T20:14:00Z"
    mock_psn(aioclient_mock, trophies=_more_trophies(82))
    for _ in range(4):
        await coordinator.async_refresh()
    assert events == []


async def test_first_trophy_ever(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """No trophy known so far: only the newest one is reported, not a whole old list."""
    none = {"trophyLevel": 1, "progress": 0, "earnedTrophies": {"platinum": 0, "gold": 0, "silver": 0, "bronze": 0}}
    mock_psn(aioclient_mock, trophies=none, titles={"trophyTitles": []})
    entry = await _setup(hass)
    events = _events(hass)
    mock_psn(aioclient_mock)
    await entry.runtime_data.psn.async_refresh()
    assert events == [("gold", "2026-11-28T20:14:00Z")]


async def test_trophies_every_minute_only_in_game(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    console.answer = status(True)  # every minute only while the console is on
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    aioclient_mock.mock_calls.clear()
    for _ in range(3):
        await coordinator.async_refresh()
    assert _calls(aioclient_mock, psn.TROPHY_URL) == 3
    assert _calls(aioclient_mock, psn.TITLES_URL) == _calls(aioclient_mock, psn.TITLE_PROGRESS_URL) == 0
    assert _calls(aioclient_mock, psn.GAMES_URL) == 0
    mock_psn(aioclient_mock, presence=MENU)
    for _ in range(3):
        await coordinator.async_refresh()
    assert _calls(aioclient_mock, psn.TROPHY_URL) == 0


async def test_total_play_time(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """Sony's hours in the running game, else in the last played one."""
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    state = hass.states.get(TOTAL)
    assert state.state == "102.5" and state.attributes["unit_of_measurement"] == "h"
    assert state.attributes["game"] == "EA SPORTS FC 26" and state.attributes["play_count"] == 61
    assert state.attributes["games"] == {"ASTRO BOT": 15.3, "EA SPORTS FC 26": 102.5}
    mock_psn(aioclient_mock, presence=MENU)
    await entry.runtime_data.psn.async_refresh()
    state = hass.states.get(TOTAL)
    assert state.state == "15.34" and state.attributes["game"] == "ASTRO BOT"
    # A game Sony does not list yet
    new = {"basicPresence": {**PRESENCE["basicPresence"], "gameTitleInfoList": [{"titleName": "Brand New"}]}}
    mock_psn(aioclient_mock, presence=new)
    await entry.runtime_data.psn.async_refresh()
    state = hass.states.get(TOTAL)
    assert state.state == "unknown" and state.attributes["game"] == "Brand New"


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("PT228H56M33S", 824193), ("PT45S", 45), ("PT18H", 64800), ("P1DT2H", 93600), ("PT1M2.5S", 62)]
    + [(text, None) for text in (None, "", "PT", "P", "unsinn")],
)
def test_duration(text: str | None, seconds: int | None) -> None:
    assert psn.duration_seconds(text) == seconds


async def test_trophy_progress(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """Fetched when the game or the counts change; an error keeps the value of the same game."""
    console.answer = status(True)  # every minute only while the console is on
    mock_psn(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data.psn
    state = hass.states.get(IN_GAME)
    assert state.state == "38" and state.attributes["unit_of_measurement"] == "%"
    assert state.attributes["game"] == "EA SPORTS FC 26"
    assert state.attributes["earned"]["bronze"] == 12 and state.attributes["available"]["bronze"] == 25
    with patch.object(coordinator.client, "title_progress", side_effect=psn.PSNError("down")) as fetch:
        mock_psn(aioclient_mock, trophies=_more_trophies(81))
        await coordinator.async_refresh()
        await coordinator.async_refresh()
        assert fetch.call_count == 1  # retried in the next slow round
        assert hass.states.get(IN_GAME).state == "38"
        mock_psn(aioclient_mock, presence=MENU, trophies=_more_trophies(81))
        await coordinator.async_refresh()  # now the last played game, the old value would be wrong
        assert hass.states.get(IN_GAME).state == "unknown"
    coordinator._round = 0
    await coordinator.async_refresh()
    assert hass.states.get(IN_GAME).state == "38"


@pytest.mark.parametrize("answer", [{"status": 404}, {"json": {"titles": [{"trophyTitles": []}]}}])
async def test_trophy_progress_without_trophies(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, answer: dict[str, Any]
) -> None:
    aioclient_mock.get(psn.TITLE_PROGRESS_URL.format(account_id=ACCOUNT), **answer)
    client = psn.PSNClient(async_get_clientsession(hass), ACCOUNT, "refresh", lambda _: None)
    client.store({"access_token": "acc", "expires_in": 3600})
    assert await client.title_progress("PPSA00000_00") == {}


async def test_games_list_down(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """Only the list of played games fails: everything else stays."""
    with patch.object(psn.PSNClient, "games", side_effect=psn.PSNNotVisibleError("HTTP 403")):
        mock_psn(aioclient_mock)
        await _setup(hass)
    assert hass.states.get(TOTAL).state == "unavailable"
    assert hass.states.get(IN_GAME).state == "38"
    assert hass.states.get("sensor.ps5_123_trophy_level").state == "312"


async def test_latest_trophy_none_yet(
    hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker
) -> None:
    """A fresh account without trophy titles: the sensor stays unknown."""
    mock_psn(aioclient_mock, titles={"trophyTitles": [], "totalItemCount": 0})
    await _setup(hass)
    state = hass.states.get("sensor.ps5_123_latest_trophy")
    assert state.state == "unknown" and state.attributes["grade"] is None


async def test_latest_trophy_ps4_title(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """PS4 titles need npServiceName=trophy; a title without earned trophies gives nothing."""
    titles = {"trophyTitles": [{**TITLES["trophyTitles"][0], "npServiceName": "trophy"}]}
    aioclient_mock.get(psn.TITLES_URL.format(account_id=ACCOUNT), json=titles)
    aioclient_mock.get(
        psn.EARNED_URL.format(account_id=ACCOUNT, np_id=NP_ID), json={"trophies": [{"trophyId": 0, "earned": False}]}
    )
    client = psn.PSNClient(async_get_clientsession(hass), ACCOUNT, "refresh", lambda _: None)
    client.store({"access_token": "acc", "expires_in": 3600})
    assert await client.recent_trophies() == []
    last_call = str(aioclient_mock.mock_calls[-1][1])
    assert "npServiceName=trophy" in last_call and "trophy2" not in last_call
    assert psn._rate("n/a") is None


async def test_options_wake_entity(hass: HomeAssistant, console: Console, aioclient_mock: AiohttpClientMocker) -> None:
    """#4: the wake entity is stored, survives the PSN cloud being switched on or off, and can be emptied."""
    mock_psn(aioclient_mock)
    entry = await _setup(hass, ENTRY_DATA)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "wake_entity" in {str(key) for key in result["data_schema"].schema}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"wake_entity": "button.wake_ps5"})
    assert result["type"] == "create_entry"
    assert entry.options == {"wake_entity": "button.wake_ps5"}

    # A rejected token shows the form again, with the entity just chosen
    aioclient_mock.get(psn.AUTHORIZE_URL, status=302, headers={"Location": "x://r?error=x"})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"npsso": "alt", "wake_entity": "script.wake_ps5"}
    )
    assert result["errors"] == {"npsso": "invalid_npsso"}
    suggested = {str(key): key.description for key in result["data_schema"].schema}["wake_entity"]
    assert suggested == {"suggested_value": "script.wake_ps5"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"wake_entity": "script.wake_ps5"})
    assert entry.options == {"wake_entity": "script.wake_ps5"}

    # Opened again it suggests the stored entity; an emptied field removes it
    result = await hass.config_entries.options.async_init(entry.entry_id)
    suggested = {str(key): key.description for key in result["data_schema"].schema}["wake_entity"]
    assert suggested == {"suggested_value": "script.wake_ps5"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert entry.options == {}
