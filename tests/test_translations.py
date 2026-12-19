"""Test translated entity names."""

import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import async_get_platforms
from pytest_homeassistant.common import MockConfigEntry

from custom_components.moonraker.const import DOMAIN

from .const import MOCK_CONFIG

TRANSLATIONS = Path(__file__).parents[1] / "custom_components/moonraker/translations"
PLACEHOLDER = re.compile(r"\{(\w+)\}")
# Every translation with entity strings, so a new one is checked automatically
ENTITY_LANGUAGES = sorted(
    path.stem
    for path in TRANSLATIONS.glob("*.json")
    if path.stem != "en" and "entity" in json.loads(path.read_text())
)


@pytest.fixture(name="bypass_connect_client", autouse=True)
def bypass_connect_client_fixture():
    """Skip calls to get data from API."""
    with patch("custom_components.moonraker.MoonrakerApiClient.start"):
        yield


def _entity_strings(language):
    """Return the entity names and states of a translation, by path."""
    entity = json.loads((TRANSLATIONS / f"{language}.json").read_text())["entity"]
    strings = {}
    for platform, keys in entity.items():
        for key, value in keys.items():
            strings[(platform, key)] = value["name"]
            for state, text in value.get("state", {}).items():
                strings[(platform, key, state)] = text
    return strings


def test_entity_languages_found():
    """Test the translations with entity strings are found."""
    assert {"es", "fr", "nl"} <= set(ENTITY_LANGUAGES)


@pytest.mark.parametrize("language", ENTITY_LANGUAGES)
def test_entity_translations_match_english(language):
    """Test a translation has every English entity string and its placeholders."""
    english = _entity_strings("en")
    translated = _entity_strings(language)

    assert translated.keys() == english.keys()
    for key, name in english.items():
        assert set(PLACEHOLDER.findall(translated[key])) == set(
            PLACEHOLDER.findall(name)
        ), key


async def test_entity_placeholders_match_strings(hass):
    """Test entities only pass the placeholders their name uses."""
    english = _entity_strings("en")
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    checked = 0
    for platform in async_get_platforms(hass, DOMAIN):
        for entity in platform.entities.values():
            if entity.translation_key is None:
                continue
            name = english[(platform.domain, entity.translation_key)]
            placeholders = entity.translation_placeholders or {}
            assert set(placeholders) == set(PLACEHOLDER.findall(name)), entity.entity_id
            checked += 1
    assert checked


async def test_entity_names_translated(hass):
    """Test entity names follow the Home Assistant language."""
    hass.config.language = "nl"
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    # New entities get their entity ID in the Home Assistant language too
    names = {
        ("sensor", "test_state"): "mainsail Printerstatus",
        ("sensor", "test_extruder_temp"): "mainsail Extruder temperatuur",
        ("sensor", "test_temperature_fan_fan_temp_speed"): "mainsail Fan Temp snelheid",
        ("button", "test_emergency_stop"): "mainsail Noodstop",
        ("number", "test_heater_bed_target"): "mainsail Bed doeltemperatuur",
        ("camera", "test_thumbnail"): "mainsail Miniatuur",
    }
    registry = er.async_get(hass)
    for (platform, unique_id), name in names.items():
        entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
        assert hass.states.get(entity_id).attributes["friendly_name"] == name


async def test_existing_entity_ids_kept_when_translated(hass):
    """Test translated names don't change the entity IDs of existing entities."""
    hass.config.language = "nl"
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "test_state",
        suggested_object_id="mainsail_printer_state",
        config_entry=config_entry,
    )
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get_entity_id("sensor", DOMAIN, "test_state") == (
        "sensor.mainsail_printer_state"
    )
    assert (
        hass.states.get("sensor.mainsail_printer_state").attributes["friendly_name"]
        == "mainsail Printerstatus"
    )
