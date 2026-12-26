"""Tests for the basics of the integration."""

import ast
import json
from pathlib import Path
import re
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.saj_local_web.const import DOMAIN
from custom_components.saj_local_web.event import FAULT
from custom_components.saj_local_web.sensor import (
    CHANNEL_SENSORS,
    LAST_FAULT,
    RUNNING_STATE,
    SENSORS,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.loader import async_get_integration

from .common import (
    INFO,
    SERIAL_NUMBER,
    MockInverter,
    get_state,
    poll,
    replace_fields,
    setup_entry,
)

INTEGRATION = Path(__file__).parents[1] / "custom_components" / DOMAIN


async def test_home_assistant_loads_the_manifest(hass: HomeAssistant) -> None:
    """Home Assistant accepts the manifest, which needs no library."""
    integration = await async_get_integration(hass, DOMAIN)

    assert integration.domain == DOMAIN
    assert str(integration.version) == "1.0.0"
    assert integration.requirements == []
    assert integration.integration_type == "device"
    assert integration.iot_class == "local_polling"


@pytest.mark.parametrize(
    "module", ["api", "counters", "exceptions", "faults", "models"]
)
def test_client_does_not_depend_on_home_assistant(module: str) -> None:
    """The client can be used and tested without Home Assistant."""
    tree = ast.parse((INTEGRATION / f"{module}.py").read_text())
    imported = {
        name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for name in (
            [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else [alias.name for alias in node.names]
        )
    }

    assert not [name for name in imported if name.startswith("homeassistant")]


def placeholders(texts: Any, path: str = "") -> dict[str, set[str]]:
    """Return the placeholders of each text of a translation file."""
    if isinstance(texts, str):
        return {path: set(re.findall(r"{(\w+)}", texts))}
    return {
        key: value
        for name, inner in texts.items()
        for key, value in placeholders(inner, f"{path}.{name}").items()
    }


def test_translations_have_the_same_texts() -> None:
    """Every text is in both languages, with the same placeholders."""
    english, spanish = (
        json.loads((INTEGRATION / "translations" / f"{language}.json").read_text())
        for language in ("en", "es")
    )

    assert placeholders(english) == placeholders(spanish)


@pytest.mark.parametrize("language", ["en", "es"])
def test_entities_have_texts(language: str) -> None:
    """Every entity has a name, and every state that is a word has its own."""
    texts = json.loads((INTEGRATION / "translations" / f"{language}.json").read_text())
    sensors = texts["entity"]["sensor"]
    descriptions = (*SENSORS, *CHANNEL_SENSORS, RUNNING_STATE, LAST_FAULT)

    assert sensors.keys() == {item.translation_key for item in descriptions}
    for item in descriptions:
        name = sensors[item.translation_key]["name"]
        assert name.format(**(item.translation_placeholders or {}))
    assert [*sensors["running_state"]["state"]] == RUNNING_STATE.options

    assert texts["entity"]["event"].keys() == {FAULT.translation_key}
    fault = texts["entity"]["event"]["fault"]["state_attributes"]
    assert [*fault["event_type"]["state"]] == FAULT.event_types
    last_fault = sensors["last_fault"]["state_attributes"]
    assert last_fault["category"]["state"] == fault["event_type"]["state"]


async def test_unload(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """Once unloaded it asks nothing else, and keeps what was saved."""
    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)
    mock_inverter.requests.clear()

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await poll(hass, noon, 3)

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    assert mock_inverter.requests == []
    assert f"{DOMAIN}.{mock_config_entry.entry_id}" in hass_storage
    assert (sensor := get_state(hass, "total_generated"))
    assert sensor.state == STATE_UNAVAILABLE


async def test_remove(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    device_registry: dr.DeviceRegistry,
    issue_registry: ir.IssueRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    info_csv: str,
) -> None:
    """Nothing is left: neither the store, nor the notice, nor the device."""
    entry_id = mock_config_entry.entry_id
    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)
    mock_inverter.awake = False
    await poll(hass, noon)
    mock_inverter.awake = True
    mock_inverter.pages[INFO] = replace_fields(info_csv, {0: "R5X0000J0000X00002"})
    await poll(hass, noon)
    device = (DOMAIN, SERIAL_NUMBER)
    assert f"{DOMAIN}.{entry_id}" in hass_storage
    assert len(issue_registry.issues) == 1
    assert device_registry.async_get_device_by_identifier(device, entry_id)

    await hass.config_entries.async_remove(entry_id)

    assert f"{DOMAIN}.{entry_id}" not in hass_storage
    assert not issue_registry.issues
    assert device_registry.async_get_device_by_identifier(device, entry_id) is None
