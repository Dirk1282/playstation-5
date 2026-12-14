"""The dashboard card: served by the integration and loaded by the Home Assistant frontend on its own."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

CARD_FILE = Path(__file__).parent / "www" / "ps5-card.js"
CARD_URL = f"/{DOMAIN}_static/ps5-card.js"


async def async_register_card(hass: HomeAssistant) -> None:
    """Once per start, so no dashboard resource has to be added by hand."""
    # Without long caching: the browser asks whether the file changed, also after a manual update
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=False)])
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
