"""PS Plus (PSN cloud), additional profiles on this PS5 (#3), daily limit reached."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .cloud import PART_PRESENCE, PART_PROFILE, PSNCoordinator, PSNProfile, live_profiles
from .coordinator import STATE_ON, PS5ConfigEntry, PS5Coordinator
from .entity import PlayTimeEntity, PSNEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: PS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([LimitReachedSensor(coordinator, coordinator.playtime, "limit_reached")])
    if coordinator.psn:
        psn = coordinator.psn
        async_add_entities([PSPlusSensor(coordinator, psn, "ps_plus")])
        for profile in live_profiles(entry, psn.profiles):
            async_add_entities(
                [
                    ProfileOnConsoleSensor(coordinator, psn, "on_console", profile),
                    LimitReachedSensor(coordinator, coordinator.profile_playtime[profile.subentry_id], "limit_reached"),
                ],
                config_subentry_id=profile.subentry_id,
            )


class LimitReachedSensor(PlayTimeEntity, BinarySensorEntity):
    """The daily limit is used up. Off without a limit and again from midnight."""

    @property
    def is_on(self) -> bool:
        return self._tracker.limit_reached


class PSPlusSensor(PSNEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _part = PART_PROFILE

    @property
    def is_on(self) -> bool | None:
        value = self.psn_data.profile.get("isPlus")
        return bool(value) if value is not None else None


class ProfileOnConsoleSensor(PSNEntity, BinarySensorEntity):
    """The profile is on a PS5 (PSN presence) while this console is on: the same rule its play time counts by.

    PSN does not say which PS5, so a friend on their own PS5 counts too while this one happens to be on.
    """

    _part = PART_PRESENCE

    def __init__(self, coordinator: PS5Coordinator, psn: PSNCoordinator, key: str, profile: PSNProfile) -> None:
        super().__init__(coordinator, psn, key, profile)
        self._console = coordinator

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._console.async_add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        # Really measured, not the expected state of a command in progress (like the play time)
        return self._console.last_actual == STATE_ON and self.psn_data.on_ps5
