"""The dashboard card: served and loaded with the frontend, and its entity keys exist in this integration."""

from __future__ import annotations

import json
from pathlib import Path
import re
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.ps5.const import DOMAIN

COMPONENT = Path(__file__).parent.parent / "custom_components" / "ps5"
CARD = (COMPONENT / "www" / "ps5-card.js").read_text(encoding="utf-8")


async def test_card_served_and_loaded(hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator) -> None:
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_url:
        assert await async_setup_component(hass, DOMAIN, {})
    (_, url), _ = add_url.call_args
    version = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))["version"]
    assert url == f"/ps5_static/ps5-card.js?v={version}"

    client = await hass_client_no_auth()
    response = await client.get(url)
    assert response.status == 200
    assert "javascript" in response.headers["Content-Type"]
    assert await response.text() == CARD


async def test_works_without_frontend(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, DOMAIN, {})
    assert "http" not in hass.config.components


def _keys(name: str) -> list[str]:
    match = re.search(rf"const {name} = \[(.*?)\];", CARD, re.DOTALL)
    assert match
    return re.findall(r'"([^"]+)"', match[1])


@pytest.mark.parametrize("name", ["CONSOLE_KEYS", "PROFILE_KEYS"])
def test_entity_keys_exist(name: str) -> None:
    """The card finds entities by translation key: renaming one here must not break it silently."""
    entities = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))["entity"]
    keys = _keys(name)
    assert keys
    for key in keys:
        domain, translation_key = key.split(".")
        assert translation_key in entities[domain], key


def test_all_used_keys_are_listed() -> None:
    listed = {*_keys("CONSOLE_KEYS"), *_keys("PROFILE_KEYS")}
    code = CARD.split("const STYLE", 1)[0].split("const GRADES", 1)[1] + CARD.split("class PS5Card", 1)[1]
    used = set(re.findall(r'"((?:sensor|binary_sensor|switch|number|update|image)\.[a-z_]+)"', code))
    assert used
    assert used <= listed


def test_texts_in_both_languages() -> None:
    english, german = (
        set(re.findall(r"^    (\w+):", CARD.split(f"\n  {code}: {{", 1)[1].split("\n  },", 1)[0], re.MULTILINE))
        for code in ("en", "de")
    )
    assert english == german
    assert "play_time" in english
