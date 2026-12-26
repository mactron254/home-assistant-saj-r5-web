"""Tests for the migration of what the first version of the integration left."""

from collections.abc import Callable, Iterable
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.saj_local_web.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    label_registry as lr,
)

from .common import (
    HOST,
    INFO,
    NEW_HOST,
    NEXT_MORNING,
    NIGHT,
    OTHER_SERIAL_NUMBER,
    SERIAL_NUMBER,
    STATUS,
    MockInverter,
    get_state,
    poll_at,
    setup_entry,
)

# Sensors of the first version, in its order, with the name that Home Assistant gave
# them: it had no texts, so it was the one of the device class, if there was any.
_CHANNELS = (("voltage", "Voltage"), ("current", "Current"))
OLD_SENSORS: dict[str, str | None] = {
    "total_generated": "Energy",
    "total_running_time": None,
    "today_generated": "Energy",
    "today_running_time": None,
    "grid_connected_power": "Power",
    "grid_connected_frequency": "Frequency",
    "running_state": None,
    "device_temperature": "Temperature",
    "bus_voltage": "Voltage",
    "co2_emission_reduction": "Weight",
    **{f"pv{pv}_{kind}": name for pv in (1, 2, 3) for kind, name in _CHANNELS},
    **{
        f"pv{pv}_strcurr{string}": "Current"
        for pv in (1, 2, 3)
        for string in (1, 2, 3, 4)
    },
    **{f"line{line}_{kind}": name for line in (1, 2, 3) for kind, name in _CHANNELS},
}
OPTIONAL = [key for key in OLD_SENSORS if key.startswith("pv3") or "strcurr" in key]

# Entity of an optional channel, for the tests that change it.
PV3_VOLTAGE = "sensor.192_0_2_10_voltage_4"


class OldVersion:
    """What the first version left in Home Assistant."""

    def __init__(self, hass: HomeAssistant, host: str = HOST, **data: Any) -> None:
        """Add the config entry, as if it had never been started."""
        self.entry = MockConfigEntry(
            domain=DOMAIN,
            title=host,
            unique_id=host.lower(),
            version=1,
            data={CONF_HOST: host, "path": "/", **data},
        )
        self.entry.add_to_hass(hass)
        self._devices = dr.async_get(hass)
        self._entities = er.async_get(hass)

    def start(self, identifier: str) -> dr.DeviceEntry:
        """Start it. Its entities move to the device that it finds."""
        device = self._devices.async_get_or_create(
            config_entry_id=self.entry.entry_id,
            identifiers={(DOMAIN, identifier)},
            manufacturer="SAJ",
            name=self.entry.title,
        )
        for key, name in OLD_SENSORS.items():
            self._entities.async_get_or_create(
                Platform.SENSOR,
                DOMAIN,
                f"{self.entry.entry_id}_{key}",
                config_entry=self.entry,
                device_id=device.id,
                disabled_by=er.RegistryEntryDisabler.INTEGRATION
                if key in OPTIONAL
                else None,
                has_entity_name=True,
                object_id_base=name,
                original_name=name,
                translation_key=key,
            )
        return device

    def start_by_day(self) -> dr.DeviceEntry:
        """Start it with the inverter on."""
        return self.start(SERIAL_NUMBER)

    def start_at_night(self) -> dr.DeviceEntry:
        """Start it with the inverter off."""
        return self.start(self.entry.entry_id)


async def update(hass: HomeAssistant, old: OldVersion) -> None:
    """Start Home Assistant with this version."""
    await hass.config_entries.async_setup(old.entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture
def old(hass: HomeAssistant) -> OldVersion:
    """Return the first version, with the address as most users wrote it."""
    return OldVersion(hass)


def registered(
    hass: HomeAssistant, entry: MockConfigEntry
) -> dict[str, er.RegistryEntry]:
    """Return the entities of the config entry by unique ID."""
    return {
        entity.unique_id: entity
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
    }


def assert_migrated(
    hass: HomeAssistant,
    old: OldVersion,
    before: dict[str, er.RegistryEntry],
    *,
    kept: tuple[str, ...] = (),
) -> dr.DeviceEntry:
    """Check the whole result of a migration, and return the device."""
    entry = old.entry
    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 2
    assert entry.unique_id == SERIAL_NUMBER
    assert entry.title == "SAJ R5"
    assert "path" not in entry.data

    # Same entities, with the same entity_id, which is where the history is.
    after = registered(hass, entry)
    for unique_id, entity in before.items():
        key = unique_id.partition("_")[2]
        migrated = after.get(f"{SERIAL_NUMBER}_{key}")
        if key in OPTIONAL and key not in kept:
            assert migrated is None
        else:
            assert migrated is not None
            assert (migrated.id, migrated.entity_id) == (entity.id, entity.entity_id)
    # The rest are the ones that this version adds.
    assert all(unique_id.startswith(f"{SERIAL_NUMBER}_") for unique_id in after)

    [device] = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.identifiers == {(DOMAIN, SERIAL_NUMBER)}
    assert device.name == "SAJ R5"
    assert all(entity.device_id == device.id for entity in after.values())
    return device


def test_old_version_is_like_the_real_one(hass: HomeAssistant, old: OldVersion) -> None:
    """The names that the real first version gave, in a Home Assistant like this."""
    old.start_by_day()

    entities = {
        unique_id.partition("_")[2]: entity
        for unique_id, entity in registered(hass, old.entry).items()
    }
    assert len(entities) == 34
    assert {
        key: entities[key].entity_id
        for key in ("total_generated", "today_generated", "running_state")
    } == {
        "total_generated": "sensor.192_0_2_10_energy",
        "today_generated": "sensor.192_0_2_10_energy_2",
        "running_state": "sensor.192_0_2_10_3",
    }
    assert entities["pv3_voltage"].entity_id == PV3_VOLTAGE
    assert entities["line3_current"].entity_id == "sensor.192_0_2_10_current_18"


async def test_serial_number_in_the_registry(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """The usual case: the first version was started by day."""
    old_device = old.start_by_day()
    before = registered(hass, old.entry)

    await update(hass, old)

    assert assert_migrated(hass, old, before).id == old_device.id
    assert old.entry.data == {CONF_HOST: HOST}
    # Only what any start needs.
    assert mock_inverter.requests == [INFO, STATUS]


async def test_serial_number_in_the_inverter(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """The first version was only started at night, so it never knew the serial."""
    old_device = old.start_at_night()
    before = registered(hass, old.entry)

    await update(hass, old)

    assert assert_migrated(hass, old, before).id == old_device.id
    assert mock_inverter.requests == [INFO, INFO, STATUS]


@pytest.mark.parametrize(
    "found",
    [
        pytest.param(["<html>"], id="noise"),
        pytest.param([OTHER_SERIAL_NUMBER, SERIAL_NUMBER], id="replaced"),
        pytest.param(
            [OTHER_SERIAL_NUMBER, "R5X0000J0000X00003"], id="replaced with it off"
        ),
        pytest.param(["<html>", "", SERIAL_NUMBER[:12], SERIAL_NUMBER], id="all"),
    ],
)
async def test_doubtful_serial_number_in_the_registry(
    hass: HomeAssistant,
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
    found: list[str],
) -> None:
    """With several inverters, or with noise, the one that answers is the good one."""
    roof = area_registry.async_create("Roof").id
    device_registry.async_update_device(old.start(found[0]).id, area_id=roof)
    for identifier in found[1:]:
        old.start(identifier)
    before = registered(hass, old.entry)

    await update(hass, old)

    assert assert_migrated(hass, old, before).area_id == roof
    assert mock_inverter.requests == [INFO, INFO, STATUS]


async def test_never_started(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """There is nothing to migrate but the config entry."""
    await update(hass, old)

    assert_migrated(hass, old, {})


async def test_at_night(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """With the serial number in the registry the inverter is not needed."""
    freezer.move_to(NIGHT)
    mock_inverter.awake = False
    old.start_by_day()
    before = registered(hass, old.entry)

    await update(hass, old)

    assert_migrated(hass, old, before)


async def test_at_night_without_serial_number(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """Without the serial number it waits, touching nothing, until the morning."""
    freezer.move_to(NIGHT)
    mock_inverter.awake = False
    old.start_at_night()
    before = registered(hass, old.entry)

    await update(hass, old)

    assert old.entry.state is ConfigEntryState.SETUP_RETRY
    assert old.entry.error_reason_translation_key == "migration_waiting"
    assert old.entry.version == 1
    assert old.entry.unique_id == HOST
    assert registered(hass, old.entry) == before

    mock_inverter.awake = True
    await poll_at(hass, freezer, NEXT_MORNING)

    assert_migrated(hass, old, before)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (401, "auth_failed"),
        (404, "invalid_response"),
        ("<html></html>", "invalid_response"),
    ],
)
async def test_way_out_when_the_inverter_cannot_be_read(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
    info_csv: str,
    answer: str | int,
    reason: str,
) -> None:
    """The entry can be reconfigured before it is migrated, and then it goes on."""
    old.start_at_night()
    before = registered(hass, old.entry)
    mock_inverter.pages[INFO] = answer
    await update(hass, old)
    assert old.entry.state is ConfigEntryState.SETUP_RETRY
    assert old.entry.error_reason_translation_key == reason
    assert old.entry.version == 1

    result = await old.entry.start_reconfigure_flow(hass)
    mock_inverter.pages[INFO] = info_csv
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: NEW_HOST}
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert_migrated(hass, old, before)
    assert old.entry.data == {CONF_HOST: NEW_HOST}


async def test_two_devices(
    hass: HomeAssistant,
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    label_registry: lr.LabelRegistry,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """The device of the night joins the one of the day, with what the user set."""
    roof = area_registry.async_create("Roof").id
    sun = label_registry.async_create("Sun").label_id
    energy = label_registry.async_create("Energy").label_id
    day_device = old.start_by_day()
    device_registry.async_update_device(day_device.id, labels={sun})
    night_device = old.start_at_night()
    device_registry.async_update_device(
        night_device.id, area_id=roof, labels={energy}, name_by_user="Inverter"
    )
    # A helper made by the user hangs from the same device.
    helper_entry = MockConfigEntry(domain="utility_meter")
    helper_entry.add_to_hass(hass)
    helper = entity_registry.async_get_or_create(
        Platform.SENSOR,
        "utility_meter",
        "daily",
        config_entry=helper_entry,
        device_id=night_device.id,
    )
    disabled_helper = entity_registry.async_get_or_create(
        Platform.SENSOR,
        "utility_meter",
        "monthly",
        config_entry=helper_entry,
        device_id=night_device.id,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    before = registered(hass, old.entry)

    await update(hass, old)

    device = assert_migrated(hass, old, before)
    assert device.id == day_device.id
    assert device.area_id == roof
    assert device.labels == {sun, energy}
    assert device.name_by_user == "Inverter"
    for entity_id in (helper.entity_id, disabled_helper.entity_id):
        assert (after := entity_registry.async_get(entity_id))
        assert after.device_id == day_device.id


async def test_device_of_the_day_wins(
    hass: HomeAssistant,
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """If the user changed both devices, the one that stays keeps its own."""
    roof = area_registry.async_create("Roof").id
    garage = area_registry.async_create("Garage").id
    device_registry.async_update_device(
        old.start_by_day().id, area_id=roof, name_by_user="Day"
    )
    device_registry.async_update_device(
        old.start_at_night().id, area_id=garage, name_by_user="Night"
    )
    before = registered(hass, old.entry)

    await update(hass, old)

    device = assert_migrated(hass, old, before)
    assert device.area_id == roof
    assert device.name_by_user == "Day"


async def test_changes_of_the_user(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """What the user renamed, disabled or enabled stays as it was."""
    old.start_by_day()
    entity_registry.async_update_entity(
        "sensor.192_0_2_10_energy",
        new_entity_id="sensor.solar_total",
        name="Solar total",
        icon="mdi:solar-power",
    )
    entity_registry.async_update_entity(
        "sensor.192_0_2_10_weight", disabled_by=er.RegistryEntryDisabler.USER
    )
    entity_registry.async_update_entity(PV3_VOLTAGE, disabled_by=None)
    before = registered(hass, old.entry)

    await update(hass, old)

    assert_migrated(hass, old, before, kept=("pv3_voltage",))
    after = registered(hass, old.entry)
    total = after[f"{SERIAL_NUMBER}_total_generated"]
    assert total.entity_id == "sensor.solar_total"
    assert total.name == "Solar total"
    assert total.icon == "mdi:solar-power"
    weight = after[f"{SERIAL_NUMBER}_co2_emission_reduction"]
    assert weight.disabled_by is er.RegistryEntryDisabler.USER
    assert after[f"{SERIAL_NUMBER}_pv3_voltage"].disabled_by is None


@pytest.mark.parametrize(
    "changes",
    [
        {"aliases": [er.COMPUTED_NAME, "Third roof"]},
        {"area_id": "roof", "name": "Third roof"},
        {"categories": {"helpers": "solar"}},
        {"device_class": "power"},
        {"disabled_by": er.RegistryEntryDisabler.USER},
        {"hidden_by": er.RegistryEntryHider.USER},
        {"icon": "mdi:flash"},
        {"labels": {"sun"}},
        {"name": "Third roof"},
        {"new_entity_id": "sensor.third_roof_voltage"},
        {"options": {"sensor": {"display_precision": 1}}},
    ],
    ids=lambda changes: next(iter(changes)),
)
async def test_optional_channel_changed_by_the_user(
    hass: HomeAssistant,
    area_registry: ar.AreaRegistry,
    entity_registry: er.EntityRegistry,
    label_registry: lr.LabelRegistry,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
    changes: dict[str, Any],
) -> None:
    """A disabled channel is only deleted if the user has never touched it."""
    area_registry.async_create("Roof")
    label_registry.async_create("Sun")
    old.start_by_day()
    options = changes.get("options")
    if options:
        entity_registry.async_update_entity_options(
            PV3_VOLTAGE, "sensor", options["sensor"]
        )
    else:
        entity_registry.async_update_entity(PV3_VOLTAGE, **changes)
    before = registered(hass, old.entry)

    await update(hass, old)

    assert_migrated(hass, old, before, kept=("pv3_voltage",))
    after = registered(hass, old.entry)[f"{SERIAL_NUMBER}_pv3_voltage"]
    changed = before[f"{old.entry.entry_id}_pv3_voltage"]
    assert after.extended_dict | {"modified_at": 0, "unique_id": 0} == (
        changed.extended_dict | {"modified_at": 0, "unique_id": 0}
    )


async def test_deleted_channel_that_appears_later(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """If the inverter does have the channel, it gets back its old entity_id."""
    old.start_by_day()
    await update(hass, old)
    assert entity_registry.async_get(PV3_VOLTAGE) is None

    entity = entity_registry.async_get_or_create(
        Platform.SENSOR,
        DOMAIN,
        f"{SERIAL_NUMBER}_pv3_voltage",
        config_entry=old.entry,
    )

    assert entity.entity_id == PV3_VOLTAGE


@pytest.mark.parametrize(
    "host", [f"http://{HOST}", f"HTTP://{HOST}/", f"http://{HOST}/status.html"]
)
async def test_host_written_as_url(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
    host: str,
) -> None:
    """The first version accepted a whole URL, and used it as the title."""
    old = OldVersion(hass, host)
    old.start_by_day()
    before = registered(hass, old.entry)

    await update(hass, old)

    assert_migrated(hass, old, before)
    assert old.entry.data == {CONF_HOST: HOST}


async def test_title_and_credentials_are_kept(
    hass: HomeAssistant, noon: FrozenDateTimeFactory, mock_inverter: MockInverter
) -> None:
    """The user may have changed the title, and the inverter may want credentials."""
    credentials = {CONF_USERNAME: "user", CONF_PASSWORD: "secret"}
    old = OldVersion(hass, **credentials)
    old.start_by_day()
    hass.config_entries.async_update_entry(old.entry, title="Roof")
    old.start_by_day()

    await update(hass, old)

    assert old.entry.state is ConfigEntryState.LOADED
    assert old.entry.title == "Roof"
    assert old.entry.data == {CONF_HOST: HOST, **credentials}


@pytest.mark.parametrize(
    "start",
    [
        pytest.param(OldVersion.start_by_day, id="serial in the registry"),
        pytest.param(OldVersion.start_at_night, id="serial in the inverter"),
    ],
)
async def test_two_entries_of_the_same_inverter(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
    start: Callable[[OldVersion], dr.DeviceEntry],
) -> None:
    """Only one can go on. The other one is not touched, and the user decides."""
    other = OldVersion(hass, f"http://{HOST}/")
    start(old)
    start(other)
    before = registered(hass, old.entry)
    other_before = registered(hass, other.entry)

    # Home Assistant sets up both at the same time.
    await update(hass, old)

    assert_migrated(hass, old, before)
    assert other.entry.state is ConfigEntryState.MIGRATION_ERROR
    assert other.entry.error_reason_translation_key == "already_configured"
    assert other.entry.error_reason_translation_placeholders == {"name": "SAJ R5"}
    assert other.entry.version == 1
    assert registered(hass, other.entry) == other_before

    # The user prefers the other one, deletes this one and restarts.
    await hass.config_entries.async_remove(old.entry.entry_id)
    await hass.config_entries.async_retry_migration(other.entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert_migrated(hass, other, other_before)


def _save_entry(hass: HomeAssistant, old: OldVersion) -> None:
    """Save the config entry, but not the registries, as a power cut would do."""
    hass.config_entries.async_update_entry(
        old.entry,
        data={CONF_HOST: HOST},
        title="SAJ R5",
        unique_id=SERIAL_NUMBER,
        version=2,
    )


def _save_entities(
    hass: HomeAssistant, old: OldVersion, keys: Iterable[str] = OLD_SENSORS
) -> None:
    """Save the entities."""
    registry = er.async_get(hass)
    day = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, SERIAL_NUMBER), old.entry.entry_id
    )
    assert day is not None
    for key in keys:
        entity_id = registry.async_get_entity_id(
            Platform.SENSOR, DOMAIN, f"{old.entry.entry_id}_{key}"
        )
        assert entity_id is not None
        registry.async_update_entity(
            entity_id, device_id=day.id, new_unique_id=f"{SERIAL_NUMBER}_{key}"
        )
        if key in OPTIONAL:
            registry.async_remove(entity_id)


def _save_half_of_the_entities(hass: HomeAssistant, old: OldVersion) -> None:
    """Save some entities and not others."""
    _save_entities(hass, old, list(OLD_SENSORS)[::2])


def _save_devices(hass: HomeAssistant, old: OldVersion) -> None:
    """Save the devices: only one is left, already with its new name."""
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    entry_id = old.entry.entry_id
    day = devices.async_get_device_by_identifier((DOMAIN, SERIAL_NUMBER), entry_id)
    night = devices.async_get_device_by_identifier((DOMAIN, entry_id), entry_id)
    assert day is not None
    assert night is not None
    devices.async_update_device(day.id, name="SAJ R5")
    # The file of the entities still has them, in a device that no longer exists.
    file = er.async_entries_for_config_entry(entities, entry_id)
    devices.async_remove_device(night.id)
    entities.deleted_entities.clear()
    for entity in file:
        entities.entities[entity.entity_id] = entity


@pytest.mark.parametrize(
    "saved",
    [
        pytest.param((_save_entry,), id="only the entry"),
        pytest.param((_save_entry, _save_entities), id="entry and entities"),
        pytest.param((_save_entry, _save_devices), id="entry and devices"),
        pytest.param((_save_entities,), id="only the entities"),
        pytest.param((_save_half_of_the_entities,), id="half of the entities"),
        pytest.param((_save_devices,), id="only the devices"),
        pytest.param((_save_entities, _save_devices), id="all but the entry"),
    ],
)
async def test_interrupted(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
    saved: tuple[Callable[[HomeAssistant, OldVersion], None], ...],
) -> None:
    """Home Assistant saves each thing at a time of its own, and may be cut short."""
    old.start_by_day()
    old.start_at_night()
    before = registered(hass, old.entry)
    for save in saved:
        save(hass, old)

    await update(hass, old)

    assert_migrated(hass, old, before)


async def test_done_only_once(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """The next starts change nothing, not even the disabled channels of this version."""
    old.start_by_day()
    await update(hass, old)
    entity_registry.async_get_or_create(
        Platform.SENSOR,
        DOMAIN,
        f"{SERIAL_NUMBER}_pv1_strcurr1",
        config_entry=old.entry,
        disabled_by=er.RegistryEntryDisabler.INTEGRATION,
    )
    after = registered(hass, old.entry)

    await hass.config_entries.async_reload(old.entry.entry_id)

    assert old.entry.state is ConfigEntryState.LOADED
    assert registered(hass, old.entry) == after


async def test_entry_of_a_newer_version(
    hass: HomeAssistant, noon: FrozenDateTimeFactory, mock_inverter: MockInverter
) -> None:
    """An entry saved by a later 2.x version is used as it is."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="SAJ R5",
        unique_id=SERIAL_NUMBER,
        version=2,
        minor_version=2,
        data={CONF_HOST: HOST, "future": True},
    )

    await setup_entry(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.data == {CONF_HOST: HOST, "future": True}


async def test_new_entities_take_the_place_of_the_old_ones(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """The entity_id that the user knows shows the values of this version."""
    old.start_by_day()
    old_ids = {
        unique_id.partition("_")[2]: entity.entity_id
        for unique_id, entity in registered(hass, old.entry).items()
    }

    await update(hass, old)

    for key in OLD_SENSORS:
        if key in OPTIONAL:
            assert get_state(hass, key) is None
        else:
            assert (state := get_state(hass, key))
            assert state.entity_id == old_ids[key]
            assert state.state not in {STATE_UNAVAILABLE, STATE_UNKNOWN}
    assert (total := hass.states.get("sensor.192_0_2_10_energy"))
    assert total.state == "19877.09"

    # What the first version did not have.
    assert (power := get_state(hass, "pv1_power"))
    assert power.entity_id == "sensor.saj_r5_solar_input_1_power"
    assert (fault := get_state(hass, "fault", Platform.EVENT))
    assert fault.entity_id == "event.saj_r5_fault"


async def test_update_at_night(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    old: OldVersion,
    mock_inverter: MockInverter,
) -> None:
    """The old sensors are there from the start, and the new ones in the morning."""
    freezer.move_to(NIGHT)
    mock_inverter.awake = False
    old.start_by_day()

    await update(hass, old)

    assert (voltage := get_state(hass, "pv1_voltage"))
    assert voltage.entity_id == "sensor.192_0_2_10_voltage_2"
    assert voltage.state == STATE_UNAVAILABLE
    assert "restored" not in voltage.attributes
    assert get_state(hass, "pv1_power") is None

    mock_inverter.awake = True
    await poll_at(hass, freezer, NEXT_MORNING)

    assert (voltage := get_state(hass, "pv1_voltage"))
    assert voltage.entity_id == "sensor.192_0_2_10_voltage_2"
    assert voltage.state == "206.3"
    assert (power := get_state(hass, "pv1_power"))
    assert power.state == "755.1"
