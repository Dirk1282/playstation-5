"""Daily play time limit of the console and of each additional PSN profile (0 = no limit)."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .cloud import live_profiles
from .coordinator import PS5ConfigEntry
from .entity import PlayTimeEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: PS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([DailyLimitNumber(coordinator, coordinator.playtime, "daily_limit")])
    if coordinator.psn:
        for profile in live_profiles(entry, coordinator.psn.profiles):
            async_add_entities(
                [DailyLimitNumber(coordinator, coordinator.profile_playtime[profile.subentry_id], "daily_limit")],
                config_subentry_id=profile.subentry_id,
            )


class DailyLimitNumber(PlayTimeEntity, NumberEntity):
    """Stored with the play time itself. Reaching it switches nothing off, that is up to an automation."""

    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 24 * 60
    _attr_native_step = 5

    @property
    def native_value(self) -> int:
        return self._tracker.limit

    async def async_set_native_value(self, value: float) -> None:
        await self._tracker.async_set_limit(int(value))
