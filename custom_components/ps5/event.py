"""Trophy earned: an event per new trophy of the console's account and of each additional PSN profile."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .cloud import PART_TROPHIES, PSNData, live_profiles
from .coordinator import PS5ConfigEntry
from .entity import PSNEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: PS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if psn := coordinator.psn:
        async_add_entities([TrophyEvent(coordinator, psn, "trophy")])
        for profile in live_profiles(entry, psn.profiles):
            async_add_entities(
                [TrophyEvent(coordinator, psn, "trophy", profile)], config_subentry_id=profile.subentry_id
            )


class TrophyEvent(PSNEntity, EventEntity):
    """The event type is the trophy's grade, so automations can react to a platinum only."""

    _part = PART_TROPHIES
    _attr_event_types = ["platinum", "gold", "silver", "bronze"]  # noqa: RUF012
    # Data the events were already fired for: it stays the same object while Sony is not reachable for a moment
    _fired: PSNData | None = None

    @callback
    def _handle_coordinator_update(self) -> None:
        data = self._source
        if data is not None and data is not self._fired:
            self._fired = data
            for trophy in data.new_trophies:
                if trophy.get("grade") in self.event_types:
                    self._trigger_event(
                        str(trophy["grade"]),
                        {k: trophy.get(k) for k in ("name", "description", "game", "icon_url", "earned_at", "rarity")},
                    )
                    self.async_write_ha_state()
        super()._handle_coordinator_update()
