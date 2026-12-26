"""Tests for the base entity and the device of the inverter."""

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.saj_local_web.const import DOMAIN
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .common import (
    HOST,
    INFO,
    NIGHT,
    SERIAL_NUMBER,
    WIFI,
    MockInverter,
    poll,
    replace_fields,
    setup_entry,
)


def get_device(registry: dr.DeviceRegistry, entry: MockConfigEntry) -> dr.DeviceEntry:
    """Return the device of the inverter."""
    device = registry.async_get_device_by_identifier(
        (DOMAIN, SERIAL_NUMBER), entry.entry_id
    )
    assert device is not None
    return device


async def test_entity(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The entity is identified by the serial number and belongs to the inverter."""
    await setup_entry(hass, mock_config_entry)

    entity_id = entity_registry.async_get_entity_id(
        Platform.SENSOR, DOMAIN, f"{SERIAL_NUMBER}_total_generated"
    )
    assert entity_id == "sensor.saj_r5_total_energy"
    assert (entity := entity_registry.async_get(entity_id))
    assert entity.has_entity_name
    assert entity.device_id == get_device(device_registry, mock_config_entry).id


async def test_device(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The device has all that the inverter says of itself."""
    await setup_entry(hass, mock_config_entry)

    device = get_device(device_registry, mock_config_entry)
    assert device.name == "SAJ R5"
    assert device.manufacturer == "SAJ"
    assert device.model == "R5"
    assert device.serial_number == SERIAL_NUMBER
    assert device.sw_version == "3.063"
    assert device.configuration_url == f"http://{HOST}"
    assert device.connections == set()

    await poll(hass, noon)
    device = get_device(device_registry, mock_config_entry)
    assert device.connections == {(dr.CONNECTION_NETWORK_MAC, "02:00:00:00:00:02")}
    assert device.model == "R5"


async def test_device_after_a_firmware_update(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    info_csv: str,
) -> None:
    """After a silence the firmware may be another one."""
    await setup_entry(hass, mock_config_entry)

    mock_inverter.awake = False
    await poll(hass, noon)
    mock_inverter.awake = True
    mock_inverter.pages[INFO] = replace_fields(info_csv, {7: "3064"})
    await poll(hass, noon)

    assert get_device(device_registry, mock_config_entry).sw_version == "3.064"


async def test_device_without_mac(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    wifi_csv: str,
) -> None:
    """A MAC address that is not valid is not saved."""
    mock_inverter.pages[WIFI] = replace_fields(wifi_csv, {13: "N/A"})

    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)

    assert get_device(device_registry, mock_config_entry).connections == set()


async def test_device_at_night(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """A restart at night does not forget what was known by day."""
    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)
    before = get_device(device_registry, mock_config_entry)

    noon.move_to(NIGHT)
    mock_inverter.awake = False
    await hass.config_entries.async_reload(mock_config_entry.entry_id)

    after = get_device(device_registry, mock_config_entry)
    assert after.id == before.id
    assert after.model == "R5"
    assert after.sw_version == "3.063"
    assert after.connections == before.connections


async def test_device_in_a_first_start_at_night(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The device already has its name, and the rest comes in the morning."""
    noon.move_to(NIGHT)
    mock_inverter.awake = False

    await setup_entry(hass, mock_config_entry)

    device = get_device(device_registry, mock_config_entry)
    assert (device.name, device.manufacturer) == ("SAJ R5", "SAJ")
    assert device.serial_number == SERIAL_NUMBER
    assert device.model is None


@pytest.mark.parametrize(
    ("credentials", "header"),
    [
        ({}, None),
        ({CONF_USERNAME: "user", CONF_PASSWORD: "secret"}, "Basic dXNlcjpzZWNyZXQ="),
    ],
)
async def test_credentials(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_inverter: MockInverter,
    credentials: dict[str, str],
    header: str | None,
) -> None:
    """The credentials of the config entry are used."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=SERIAL_NUMBER,
        version=2,
        data={CONF_HOST: HOST, **credentials},
    )

    await setup_entry(hass, entry)

    assert [
        headers.get("Authorization") for *_, headers in aioclient_mock.mock_calls
    ] == [header, header]
