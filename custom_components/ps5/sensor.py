"""Status (an / Ruhemodus / aus) und laufendes Spiel."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .cloud import (
    PART_GAMES,
    PART_PRESENCE,
    PART_PROFILE,
    PART_TROPHIES,
    Player,
    PSNCoordinator,
    PSNData,
    PSNProfile,
    live_profiles,
)
from .coordinator import STATE_OFF, STATE_ON, STATE_REST, PS5ConfigEntry, PS5Coordinator
from .entity import PlayTimeEntity, PS5Entity, PSNEntity
from .playtime import Period, PlayTimeTracker, games_minutes, minutes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: PS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [PS5StatusSensor(coordinator), PS5GameSensor(coordinator)]
    tracker = coordinator.playtime
    entities += [
        *_play_time_sensors(coordinator, tracker),
        OnSinceSensor(coordinator, tracker, "on_since"),
        LastSessionSensor(coordinator, tracker, "last_session"),
    ]
    if coordinator.psn:
        entities.append(ActivePlayerSensor(coordinator, coordinator.psn))
        entities.append(PlayTimeSensor(coordinator, tracker, "playtime_game_today", "day", in_game=True))
        entities += [PSNSensor(coordinator, coordinator.psn, d) for d in PSN_SENSORS]
        entities.append(PSNLatestTrophySensor(coordinator, coordinator.psn, "latest_trophy"))
        entities.append(PSNGameTotalSensor(coordinator, coordinator.psn, "game_total"))
        entities.append(PSNGameProgressSensor(coordinator, coordinator.psn, "game_progress"))
        entities.append(PSNTokenExpirySensor(coordinator, coordinator.psn, "psn_token_expires"))
    async_add_entities(entities)
    if coordinator.psn:
        psn = coordinator.psn
        for profile in live_profiles(entry, psn.profiles):
            tracker = coordinator.profile_playtime[profile.subentry_id]
            async_add_entities(
                [
                    PSNProfileGameSensor(coordinator, psn, "game", profile),
                    *(PSNSensor(coordinator, psn, d, profile) for d in PSN_SENSORS),
                    PSNLatestTrophySensor(coordinator, psn, "latest_trophy", profile),
                    PSNGameTotalSensor(coordinator, psn, "game_total", profile),
                    PSNGameProgressSensor(coordinator, psn, "game_progress", profile),
                    *_play_time_sensors(coordinator, tracker),
                ],
                config_subentry_id=profile.subentry_id,
            )


class PS5StatusSensor(PS5Entity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(self, coordinator: PS5Coordinator) -> None:
        super().__init__(coordinator, "status")
        self._attr_options = [STATE_ON, STATE_REST, STATE_OFF]

    @property
    def native_value(self) -> str:
        return self.coordinator.data.state

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"changing": self.coordinator.data.transition}


def cloud_game(coordinator: PS5Coordinator) -> dict[str, Any]:
    """Laufendes Spiel aus der PSN-Cloud, aber nur solange die PS5 lokal an ist (die PS5 meldet es selbst nicht).

    The owner's game, or that of an additional profile while the owner is not on a PS5.
    """
    psn = coordinator.psn
    return psn.console_game if psn is not None and coordinator.data.is_on else {}


class PS5GameSensor(PS5Entity, SensorEntity):
    """Laufendes Spiel: lokal (falls die Konsole es meldet) oder aus der PSN-Cloud."""

    def __init__(self, coordinator: PS5Coordinator) -> None:
        super().__init__(coordinator, "game")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.coordinator.psn:
            self.async_on_remove(self.coordinator.psn.async_add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.app_name or cloud_game(self.coordinator).get("titleName")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        game = cloud_game(self.coordinator)
        return {
            "title_id": self.coordinator.data.title_id or game.get("npTitleId"),
            "format": game.get("format"),
            "cover": game.get("conceptIconUrl") or game.get("npTitleIconUrl"),
        }


class ActivePlayerSensor(PS5Entity, SensorEntity):
    """Who plays on this console: the owner or an additional profile that PSN shows on a PS5 while this one is on."""

    def __init__(self, coordinator: PS5Coordinator, psn: PSNCoordinator) -> None:
        super().__init__(coordinator, "active_player")
        self._psn = psn

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._psn.async_add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return super().available and self._psn.last_update_success and self._psn.data is not None

    @property
    def _players(self) -> list[Player]:
        return self._psn.players if self.coordinator.data.is_on else []

    @property
    def native_value(self) -> str | None:
        players = self._players
        return players[0].name if players else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        players = self._players
        return {
            "game": players[0].data.game.get("titleName") if players else None,
            "players": [player.name for player in players],
        }


ONLINE_STATES = ["offline", "availabletoplay", "availabletocommunicate", "busy"]


@dataclass(frozen=True, kw_only=True)
class PSNSensorDescription(SensorEntityDescription):
    value_fn: Callable[[PSNData], StateType | datetime]
    # Part of Sony's data the value comes from (an additional profile may hide it)
    part: str


def _trophy(key: str) -> Callable[[PSNData], StateType | datetime]:
    return lambda d: (d.trophies.get("earnedTrophies") or {}).get(key)


def _online(d: PSNData) -> str | None:
    value = str(d.presence.get("availability") or "").lower().replace("unavailable", "offline")
    return value if value in ONLINE_STATES else None


def _expires(coordinator: PSNCoordinator) -> datetime | None:
    expires = coordinator.client.refresh_expires_at
    return dt_util.utc_from_timestamp(expires) if expires else None


PSN_SENSORS: tuple[PSNSensorDescription, ...] = (
    PSNSensorDescription(
        key="online_status",
        device_class=SensorDeviceClass.ENUM,
        options=ONLINE_STATES,
        value_fn=_online,
        part=PART_PRESENCE,
    ),
    PSNSensorDescription(
        key="last_online",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: (
            dt_util.parse_datetime(str(d.presence["lastAvailableDate"]))
            if d.presence.get("lastAvailableDate")
            else None
        ),
        part=PART_PRESENCE,
    ),
    PSNSensorDescription(
        key="trophy_level",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.trophies.get("trophyLevel"),
        part=PART_TROPHIES,
    ),
    PSNSensorDescription(
        key="trophy_progress",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.trophies.get("progress"),
        part=PART_TROPHIES,
    ),
    PSNSensorDescription(
        key="trophies_platinum", state_class=SensorStateClass.TOTAL, value_fn=_trophy("platinum"), part=PART_TROPHIES
    ),
    PSNSensorDescription(
        key="trophies_gold", state_class=SensorStateClass.TOTAL, value_fn=_trophy("gold"), part=PART_TROPHIES
    ),
    PSNSensorDescription(
        key="trophies_silver", state_class=SensorStateClass.TOTAL, value_fn=_trophy("silver"), part=PART_TROPHIES
    ),
    PSNSensorDescription(
        key="trophies_bronze", state_class=SensorStateClass.TOTAL, value_fn=_trophy("bronze"), part=PART_TROPHIES
    ),
    PSNSensorDescription(
        key="online_id",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.profile.get("onlineId"),
        part=PART_PROFILE,
    ),
)


class PSNSensor(PSNEntity, SensorEntity):
    entity_description: PSNSensorDescription

    def __init__(
        self,
        coordinator: PS5Coordinator,
        psn: PSNCoordinator,
        description: PSNSensorDescription,
        profile: PSNProfile | None = None,
    ) -> None:
        super().__init__(coordinator, psn, description.key, profile)
        self.entity_description = description
        self._part = description.part

    @property
    def native_value(self) -> StateType | datetime:
        return self.entity_description.value_fn(self.psn_data)


class PSNProfileGameSensor(PSNEntity, SensorEntity):
    """Game of an additional PSN profile (#3), wherever it plays: the platform is an attribute."""

    _part = PART_PRESENCE

    @property
    def native_value(self) -> str | None:
        return self.psn_data.game.get("titleName")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.psn_data
        game = data.game
        return {
            "title_id": game.get("npTitleId"),
            "format": game.get("format"),
            "cover": data.cover_url,
            "platform": data.platform,
        }


class PSNLatestTrophySensor(PSNEntity, SensorEntity):
    """Most recently earned trophy: its name as the state, details and icon as attributes (#2)."""

    _part = PART_TROPHIES

    @property
    def _trophy(self) -> dict[str, Any]:
        return self.psn_data.latest_trophy

    @property
    def native_value(self) -> str | None:
        name = self._trophy.get("name")
        return str(name)[:255] if name else None

    @property
    def entity_picture(self) -> str | None:
        return self._trophy.get("icon_url") or None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        trophy = self._trophy
        return {key: trophy.get(key) for key in ("description", "grade", "game", "icon_url", "earned_at", "rarity")}


def _hours(seconds: int | None) -> float | None:
    return round(seconds / 3600, 2) if seconds is not None else None


class PSNGameTotalSensor(PSNEntity, SensorEntity):
    """Sony's total play time in the running game, or in the last played one while none is running."""

    _part = PART_GAMES
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_display_precision = 1
    _unrecorded_attributes = frozenset({"games"})

    @property
    def native_value(self) -> float | None:
        return _hours(self.psn_data.game_stats.get("seconds"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.psn_data
        stats = data.game_stats
        # The ten last played games; PS4 and PS5 version of a game are two entries at Sony
        games: dict[str, float] = {}
        for title in (data.games.get("titles") or [])[:10]:
            if title["name"] and title["seconds"] is not None:
                games[title["name"]] = round(games.get(title["name"], 0.0) + title["seconds"] / 3600, 1)
        return {
            "game": data.game.get("titleName") or stats.get("name"),
            **{key: stats.get(key) for key in ("title_id", "play_count", "first_played", "last_played")},
            "games": games,
        }


class PSNGameProgressSensor(PSNEntity, SensorEntity):
    """Share of the trophies earned in the running (else last played) game, weighted by Sony."""

    _part = PART_TROPHIES
    _attr_native_unit_of_measurement = PERCENTAGE

    @property
    def native_value(self) -> int | None:
        return self.psn_data.title_progress.get("progress")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        progress = self.psn_data.title_progress
        return {key: progress.get(key) for key in ("game", "earned", "available")}


class PSNTokenExpirySensor(PSNEntity, SensorEntity):
    """Wann das gespeicherte PSN-Erneuerungs-Token abläuft (dann neues NPSSO über die Reparatur)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        return True  # gerade bei abgelaufenem Token soll man das Datum sehen

    @property
    def native_value(self) -> datetime | None:
        return _expires(self.coordinator)


def _play_time_sensors(coordinator: PS5Coordinator, tracker: PlayTimeTracker) -> list[SensorEntity]:
    """The same for the console and for each additional profile."""
    return [
        PlayTimeSensor(coordinator, tracker, "playtime_today", "day"),
        PlayTimeSensor(coordinator, tracker, "playtime_week", "week"),
        PlayTimeSensor(coordinator, tracker, "playtime_month", "month"),
        RemainingSensor(coordinator, tracker, "playtime_remaining"),
    ]


class PlayTimeSensor(PlayTimeEntity, SensorEntity):
    """Minutes the console was on (or a game ran) today / this week / this month."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    # Counter that starts again at midnight / Monday / the 1st: total with last_reset
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 0

    def __init__(
        self,
        coordinator: PS5Coordinator,
        tracker: PlayTimeTracker,
        key: str,
        period: Literal["day", "week", "month"],
        *,
        in_game: bool = False,
    ) -> None:
        super().__init__(coordinator, tracker, key)
        self._period_key = period
        self._in_game = in_game

    @property
    def _period(self) -> Period:
        tracker = self._tracker
        return {"day": tracker.day, "week": tracker.week, "month": tracker.month}[self._period_key]

    @property
    def native_value(self) -> int:
        period = self._period
        return minutes(period.in_game if self._in_game else period.on)

    @property
    def last_reset(self) -> datetime:
        return dt_util.start_of_local_day(self._period.start)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        period = self._period
        attrs: dict[str, Any] = {"games": games_minutes(period.games)}
        if not self._in_game and self.coordinator.psn:
            attrs["in_game"] = minutes(period.in_game)
        return attrs


class RemainingSensor(PlayTimeEntity, SensorEntity):
    """Minutes left of the daily limit, unknown without a limit."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0

    @property
    def native_value(self) -> int | None:
        return self._tracker.remaining


class OnSinceSensor(PlayTimeEntity, SensorEntity):
    """When the console was switched on, unknown while it is not on."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        session = self._tracker.session
        return session.start if session else None


class LastSessionSensor(PlayTimeEntity, SensorEntity):
    """How long the console was on the last time, from switching on to switching off."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0

    @property
    def native_value(self) -> int | None:
        session = self._tracker.last_session
        return minutes(session.seconds) if session else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        session = self._tracker.last_session
        return {"start": session.start if session else None, "end": session.seen if session else None}
