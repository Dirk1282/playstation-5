"""Spiel-Cover und Avatar (Bild-URLs aus der PSN-Cloud, nur wenn eingerichtet)."""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .cloud import PART_PRESENCE, PART_PROFILE, PSNCoordinator, PSNData, PSNProfile, cover_url, live_profiles
from .coordinator import PS5ConfigEntry, PS5Coordinator
from .entity import PSNEntity
from .sensor import cloud_game

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: PS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if coordinator.psn:
        psn = coordinator.psn
        async_add_entities(
            [
                PSNImage(
                    hass,
                    coordinator,
                    psn,
                    "game_cover",
                    # The console's game like the game sensor: only while the PS5 is on (PSN may still list a game
                    # in rest mode), and an additional profile's if the owner is not playing
                    lambda _: cover_url(cloud_game(coordinator)),
                ),
                PSNImage(hass, coordinator, psn, "avatar", lambda d: d.avatar_url, part=PART_PROFILE),
            ]
        )
        for profile in live_profiles(entry, psn.profiles):
            # An additional profile's game wherever it plays, like its game sensor (#3)
            async_add_entities(
                [
                    PSNImage(hass, coordinator, psn, "game_cover", lambda d: d.cover_url, profile, PART_PRESENCE),
                    PSNImage(hass, coordinator, psn, "avatar", lambda d: d.avatar_url, profile, PART_PROFILE),
                ],
                config_subentry_id=profile.subentry_id,
            )


class PSNImage(PSNEntity, ImageEntity):
    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: PS5Coordinator,
        psn: PSNCoordinator,
        key: str,
        url_fn: Callable[[PSNData], str | None],
        profile: PSNProfile | None = None,
        part: str | None = None,
    ) -> None:
        PSNEntity.__init__(self, coordinator, psn, key, profile)
        ImageEntity.__init__(self, hass)
        self._url_fn = url_fn
        self._part = part
        self._attr_image_url = url_fn(self.psn_data) if psn.data else None
        if self._attr_image_url:
            # sonst steht das Bild bis zur ersten Änderung auf „unbekannt“
            self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        url = self._url_fn(self.psn_data) if self.coordinator.data else None
        if url != self._attr_image_url:
            self._attr_image_url = url
            self._attr_image_last_updated = dt_util.utcnow()
            self._cached_image = None
        super()._handle_coordinator_update()
