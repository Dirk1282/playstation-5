"""Entitäten, Zustände, Aufwecken/Ruhemodus mit Übergangszustand, Diagnose."""

from __future__ import annotations

import asyncio
from dataclasses import replace

from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ps5.const import DOMAIN, MISSED_POLLS
from custom_components.ps5.diagnostics import async_get_config_entry_diagnostics
from custom_components.ps5.protocol import PS5AuthError, PS5Error

from .conftest import Console, status

MP = "media_player.ps5_123"
SW = "switch.ps5_123_power"
STATUS = "sensor.ps5_123_status"
GAME = "sensor.ps5_123_game"


async def _refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def _fully_off(hass: HomeAssistant, entry: MockConfigEntry, console: Console) -> None:
    """No answer for so many polls in a row that the console counts as off."""
    console.answer = None
    for _ in range(MISSED_POLLS):
        await _refresh(hass, entry)


async def test_states(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    assert hass.states.get(MP).state == "off"
    assert hass.states.get(SW).state == STATE_OFF
    assert hass.states.get(STATUS).state == "rest"
    console.answer = status(True, ("ASTRO BOT", "PPSA01325"))
    await _refresh(hass, setup)
    mp = hass.states.get(MP)
    assert mp.state == "playing" and mp.attributes["media_title"] == "ASTRO BOT"
    assert mp.attributes["app_id"] == "PPSA01325"
    assert hass.states.get(GAME).state == "ASTRO BOT"
    assert hass.states.get(SW).state == STATE_ON
    console.answer = status(True)
    await _refresh(hass, setup)
    assert hass.states.get(MP).state == "on"
    await _fully_off(hass, setup, console)  # komplett aus / nicht im Netz
    assert hass.states.get(MP).state == "off"
    assert hass.states.get(STATUS).state == "off"
    assert hass.states.get(GAME).state == "unknown"


async def test_turn_on_shows_transition(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert console.calls == ["wakeup"]
    assert hass.states.get(SW).state == STATE_ON  # sofort, obwohl die PS5 noch Ruhemodus meldet
    assert hass.states.get(STATUS).attributes["changing"] is True
    await _refresh(hass, setup)
    assert hass.states.get(SW).state == STATE_ON  # bleibt, bis die PS5 nachzieht
    console.answer = status(True)
    await _refresh(hass, setup)
    assert hass.states.get(STATUS).attributes["changing"] is False
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert console.calls == ["wakeup"]  # schon an: nichts senden


async def test_turn_off(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    console.answer = status(True)
    await _refresh(hass, setup)
    await hass.services.async_call("media_player", "turn_off", {ATTR_ENTITY_ID: MP}, blocking=True)
    assert console.calls == ["standby"]
    assert hass.states.get(MP).state == "off"
    console.answer = None  # manche Konsolen verschwinden im Ruhemodus ganz: gilt auch als erledigt
    await _refresh(hass, setup)
    assert hass.states.get(STATUS).attributes["changing"] is False


async def test_transition_times_out(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("custom_components.ps5.coordinator.TRANSITION_SECONDS", -1)
    await hass.services.async_call("media_player", "turn_on", {ATTR_ENTITY_ID: MP}, blocking=True)
    await _refresh(hass, setup)  # PS5 blieb im Ruhemodus → echter Zustand zählt
    assert hass.states.get(MP).state == "off"


async def test_standby_transient_error_retries(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Belegt/Verbindung weg (z. B. kurz nach dem Aufwachen): kein Fehler, HA versucht es im Hintergrund nochmal."""
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (0, 0))
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5Error("Connection lost")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert hass.states.get(SW).state == STATE_OFF  # zeigt den Zielzustand
    await hass.async_block_till_done(wait_background_tasks=True)
    assert console.calls.count("standby") == 3  # 1 + 2 Wiederholungen, alle fehlgeschlagen


async def test_standby_retry_succeeds(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (0, 0))
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5Error("belegt")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    console.standby_error = None  # zweiter Versuch klappt
    await hass.async_block_till_done(wait_background_tasks=True)
    assert console.calls == ["standby", "standby"]


async def test_standby_not_linked_starts_reauth(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5AuthError("80108b02")
    with pytest.raises(HomeAssistantError, match="no longer knows"):
        await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


async def test_wakeup_os_error(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    async def broken(host: str, regist_key: str) -> None:
        raise OSError("Netz weg")

    from unittest.mock import patch

    with (
        patch("custom_components.ps5.coordinator.async_wakeup", broken),
        pytest.raises(HomeAssistantError),
    ):
        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)


async def test_diagnostics(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    hass.config_entries.async_update_entry(
        setup, data={**setup.data, "psn_account_id": "9876543210987654321", "psn_refresh_token": "geheimes-token"}
    )
    data = await async_get_config_entry_diagnostics(hass, setup)
    text = str(data)
    assert data["state"] == "rest"
    for secret in (
        "6162636431323334",
        "1234567890123456789",
        "9876543210987654321",
        "geheimes-token",
        "192.0.2.50",
        "AABBCCDDEEFF",
    ):
        assert secret not in text


async def test_unload(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(setup.entry_id)


async def test_transition_lasts_while_retrying(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Die 45 s Übergang sind kürzer als die Wiederholungskette (210 s): solange sie läuft, bleibt „aus“ stehen."""
    monkeypatch.setattr("custom_components.ps5.coordinator.TRANSITION_SECONDS", -1)
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (0,))
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5Error("belegt")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    console.standby_gate = asyncio.Event()  # die Wiederholung bleibt im Senden hängen
    await asyncio.sleep(0)
    assert setup.runtime_data.retrying
    await _refresh(hass, setup)  # Übergang abgelaufen, PS5 meldet weiter „an“
    assert hass.states.get(SW).state == STATE_OFF
    assert hass.states.get(STATUS).attributes["changing"] is True
    console.standby_error = None
    console.standby_gate.set()  # Wiederholung klappt
    await hass.async_block_till_done(wait_background_tasks=True)
    assert console.calls == ["standby", "standby"]
    console.answer = status(False)
    await _refresh(hass, setup)
    assert hass.states.get(STATUS).attributes["changing"] is False


async def test_all_retries_fail_ends_transition(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (0,))
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5Error("belegt")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert hass.states.get(SW).state == STATE_OFF
    await hass.async_block_till_done(wait_background_tasks=True)
    assert console.calls == ["standby", "standby"]
    # alle Versuche durch: der echte Zustand zählt wieder, ohne auf die 45 s zu warten
    assert hass.states.get(SW).state == STATE_ON
    assert hass.states.get(STATUS).attributes["changing"] is False


async def test_second_turn_off_replaces_retry_chain(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zweimal „aus“ darf nur eine Wiederholungskette laufen lassen."""
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (5, 5))
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5Error("belegt")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    coordinator = setup.runtime_data
    first = coordinator._retry_task
    assert first is not None and coordinator.retrying
    # PS5 meldet sich weiter als „an“ und der Übergang ist (aus Sicht der Entität) vorbei
    coordinator._expected = None
    await _refresh(hass, setup)
    assert hass.states.get(SW).state == STATE_ON
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    await asyncio.sleep(0)
    assert first.cancelled()
    assert coordinator.retrying and coordinator._retry_task is not first
    assert console.calls == ["standby", "standby"]
    # Entladen räumt die laufende Kette ab
    assert await hass.config_entries.async_unload(setup.entry_id)
    await hass.async_block_till_done()
    assert not coordinator.retrying


async def test_retry_stops_when_console_fully_off(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Am Netzschalter ganz ausgeschaltet (keine DDP-Antwort mehr): keine weiteren Ruhemodus-Versuche."""
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (0, 0))
    console.answer = status(True)
    await _refresh(hass, setup)
    await _fully_off(hass, setup, console)  # PS5 antwortet nicht mehr, last_status meldet aber noch „an“
    await setup.runtime_data._standby_retry()
    assert console.calls == []


async def test_retry_not_linked_starts_reauth(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Link deleted on the PS5 while retrying rest mode: start reauth, stop retrying, show the real state again."""
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (0, 0))
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5Error("busy")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    console.standby_error = PS5AuthError("80108b02")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert console.calls == ["standby", "standby"]  # no further attempt after the auth error
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]
    assert not setup.runtime_data.retrying
    # the command definitely failed: the console's real state counts again, without waiting 45 s
    assert hass.states.get(SW).state == STATE_ON
    assert hass.states.get(STATUS).attributes["changing"] is False


async def test_turn_on_cancels_retry_chain(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turned on again while rest mode is being retried: the chain stops and does not send rest mode again."""
    monkeypatch.setattr("custom_components.ps5.coordinator.RETRY_DELAYS", (0.05, 0.05))
    console.answer = status(True)
    await _refresh(hass, setup)
    console.standby_error = PS5Error("busy")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert setup.runtime_data.retrying
    console.standby_error = None  # the next retry would succeed and put the console to sleep
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert console.calls == ["standby", "wakeup"]
    assert not setup.runtime_data.retrying
    assert hass.states.get(SW).state == STATE_ON


WAKE = "input_button.wake_ps5"


async def _wake_entity(hass: HomeAssistant, entry: MockConfigEntry) -> list[str]:
    """Set an input_button as wake entity (#4) and return the list its presses are written to."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "input_button", {"input_button": {"wake_ps5": {}}})
    hass.config_entries.async_update_entry(entry, options={"wake_entity": WAKE})
    await hass.async_block_till_done()
    presses: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        lambda event: presses.append(event.data["entity_id"]) if event.data["entity_id"] == WAKE else None,
    )
    return presses


async def test_wake_entity_when_fully_off(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    """#4: a console that does not answer is woken through the wake entity, not over the network."""
    presses = await _wake_entity(hass, setup)
    await _fully_off(hass, setup, console)
    assert hass.states.get(STATUS).state == "off"
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    await hass.async_block_till_done()
    assert presses == [WAKE]
    assert console.calls == []
    assert hass.states.get(SW).state == STATE_ON
    assert hass.states.get(STATUS).attributes["changing"] is True
    await _refresh(hass, setup)
    await hass.services.async_call("media_player", "turn_on", {ATTR_ENTITY_ID: MP}, blocking=True)
    await hass.async_block_till_done()
    assert presses == [WAKE]  # already starting: not pressed a second time
    console.answer = status(True)
    await _refresh(hass, setup)
    assert hass.states.get(STATUS).attributes["changing"] is False


async def test_wake_entity_transition_lasts_longer(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#4: starting from fully off takes longer than waking from rest mode, the transition waits for it."""
    import time

    await _wake_entity(hass, setup)
    console.answer = None
    await hass.services.async_call("media_player", "turn_on", {ATTR_ENTITY_ID: MP}, blocking=True)
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 100)
    await _refresh(hass, setup)
    assert hass.states.get(SW).state == STATE_ON
    monkeypatch.setattr(time, "monotonic", lambda: now + 130)
    await _refresh(hass, setup)
    assert hass.states.get(SW).state == STATE_OFF


async def test_wake_entity_not_used_from_rest_mode(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console
) -> None:
    """#4: in rest mode the console answers, the network wake-up stays."""
    presses = await _wake_entity(hass, setup)
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    await hass.async_block_till_done()
    assert console.calls == ["wakeup"]
    assert presses == []


async def test_fully_off_without_wake_entity(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    """Without the option: the network wake-up is sent anyway, but an error instead of a false "on"."""
    await _fully_off(hass, setup, console)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert err.value.translation_key == "console_off"
    assert console.calls == ["wakeup"]
    assert hass.states.get(SW).state == STATE_OFF
    assert hass.states.get(STATUS).attributes["changing"] is False


async def test_short_dropout_keeps_state(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    """A few unanswered polls are a network dropout: no "off" and "on" again that would trigger automations."""
    console.answer = status(True)
    await _refresh(hass, setup)
    states: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        lambda event: states.append(event.data["new_state"].state) if event.data["entity_id"] == SW else None,
    )
    for _ in range(2):  # an answer in between starts the count again
        console.answer = None
        for _ in range(MISSED_POLLS - 1):
            await _refresh(hass, setup)
        console.answer = status(True)
        await _refresh(hass, setup)
    assert states == []
    await _fully_off(hass, setup, console)
    assert states == [STATE_OFF]
    assert hass.states.get(STATUS).state == "off"


async def test_turn_on_during_dropout(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    """Just unplugged, still shown as on: switching on is not skipped as "already on"."""
    console.answer = status(True)
    await _refresh(hass, setup)
    console.answer = None
    await _refresh(hass, setup)
    assert hass.states.get(SW).state == STATE_ON
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert console.calls == ["wakeup"]


def _device_firmware(hass: HomeAssistant, entry: MockConfigEntry) -> str | None:
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return device.sw_version


async def test_firmware_survives_start_while_off(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    """Home Assistant starts while the console is fully off: the known system software stays."""
    assert _device_firmware(hass, setup) == "14.10.00.03"
    console.answer = None
    assert await hass.config_entries.async_reload(setup.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "off"
    assert _device_firmware(hass, setup) == "14.10.00.03"
    assert hass.states.get("update.ps5_123_system_software").attributes["installed_version"] == "14.10.00"


async def test_firmware_update_reaches_device(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    """The PS5 installed an update: the device shows it without a reload."""
    console.answer = replace(status(True), system_version="14200001")
    await _refresh(hass, setup)
    assert _device_firmware(hass, setup) == "14.20.00.01"
    console.answer = replace(status(True), system_version="")  # an answer without a version changes nothing
    await _refresh(hass, setup)
    assert _device_firmware(hass, setup) == "14.20.00.01"


async def test_wake_entity_script(hass: HomeAssistant, setup: MockConfigEntry, console: Console) -> None:
    """#4: a script as wake entity is started."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(
        hass, "script", {"script": {"wake_ps5": {"sequence": [{"event": "ps5_wake_test"}]}}}
    )
    events: list[str] = []
    hass.bus.async_listen("ps5_wake_test", lambda event: events.append(event.event_type))
    hass.config_entries.async_update_entry(setup, options={"wake_entity": "script.wake_ps5"})
    console.answer = None
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    await hass.async_block_till_done()
    assert events == ["ps5_wake_test"]
    assert console.calls == []


@pytest.mark.parametrize("entity_id", ["button.gone", "light.wrong_kind"])
async def test_wake_entity_unavailable(
    hass: HomeAssistant, setup: MockConfigEntry, console: Console, entity_id: str
) -> None:
    """#4: a wake entity that is gone (or cannot be pressed) is an error that names it, nothing is sent."""
    hass.states.async_set("light.wrong_kind", "off")
    hass.config_entries.async_update_entry(setup, options={"wake_entity": entity_id})
    await _fully_off(hass, setup, console)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SW}, blocking=True)
    assert err.value.translation_key == "wake_entity_unavailable"
    assert err.value.translation_placeholders == {"entity": entity_id}
    assert console.calls == []
    assert hass.states.get(SW).state == STATE_OFF


async def test_wake_entity_option_does_not_reload(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    """#4: the option is read when switching on, saving it keeps the loaded entry."""
    coordinator = setup.runtime_data
    hass.config_entries.async_update_entry(setup, options={"wake_entity": WAKE})
    await hass.async_block_till_done()
    assert setup.runtime_data is coordinator
    assert (await async_get_config_entry_diagnostics(hass, setup))["wake_entity"] is True
    assert WAKE not in str(await async_get_config_entry_diagnostics(hass, setup))
