"""Tests for the sensors, as Home Assistant shows them."""

from datetime import UTC
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from pytest_homeassistant.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.saj_local_web.sensor import (
    CHANNEL_SENSORS,
    LAST_FAULT,
    RUNNING_STATE,
    SENSORS,
)
from homeassistant.components.energy.data import SolarSourceType, async_get_manager
from homeassistant.components.energy.validate import async_validate
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from .common import (
    LOG,
    MISSING,
    NEXT_MORNING,
    NIGHT,
    NOON,
    SERIAL_NUMBER,
    SUN_JUST_LOW,
    MockInverter,
    fault_log,
    get_state,
    poll,
    poll_at,
    setup_entry,
)

ALL_KEYS = [
    description.key
    for description in (*SENSORS, *CHANNEL_SENSORS, RUNNING_STATE, LAST_FAULT)
]
CHANNELS = {description.key for description in CHANNEL_SENSORS}
# The ones of the inverter of the tests: two solar inputs without strings, three phases.
ITS_CHANNELS = {
    *(f"pv{pv}_{kind}" for pv in (1, 2) for kind in ("power", "voltage", "current")),
    *(f"line{line}_{kind}" for line in (1, 2, 3) for kind in ("voltage", "current")),
}
COUNTERS = {
    "total_generated": "19877.09",
    "today_generated": "0.5",
    "total_running_time": "17266.8",
    "today_running_time": "2.1",
    "co2_emission_reduction": "15603.5",
}


def states(hass: HomeAssistant) -> dict[str, str]:
    """Return the state of each sensor that exists and is enabled."""
    return {key: state.state for key in ALL_KEYS if (state := get_state(hass, key))}


def channels(hass: HomeAssistant) -> set[str]:
    """Return the channels that have a sensor."""
    return states(hass).keys() & CHANNELS


async def go_to_sleep(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, inverter: MockInverter
) -> None:
    """Let the inverter turn itself off at sunset."""
    await poll_at(hass, freezer, SUN_JUST_LOW)
    inverter.awake = False
    await poll(hass, freezer, 3)


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "mock_inverter")
async def test_sensors(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Everything that an inverter that is awake shows."""
    with patch("custom_components.saj_local_web.PLATFORMS", [Platform.SENSOR]):
        await setup_entry(hass, mock_config_entry)
        await poll(hass, noon)

        await snapshot_platform(
            hass, entity_registry, snapshot, mock_config_entry.entry_id
        )


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_every_channel(
    hass: HomeAssistant,
    snapshot: SnapshotAssertion,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """An inverter with all that the protocol allows, with the names in Spanish."""
    hass.config.language = "es"
    mock_inverter.set_status(
        pv3_voltage=2000,
        pv3_current=100,
        **{f"pv{pv}_strcurr{string}": 50 for pv in (1, 2, 3) for string in range(1, 5)},
    )

    await setup_entry(hass, mock_config_entry)

    assert channels(hass) == CHANNELS
    names = {
        key: state.name for key in sorted(ALL_KEYS) if (state := get_state(hass, key))
    }
    assert len(set(names.values())) == len(ALL_KEYS)
    assert names == snapshot


async def test_disabled_by_default(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """What few people need is there, but the user has to enable it."""
    mock_inverter.set_status(pv1_strcurr1=183)

    await setup_entry(hass, mock_config_entry)

    prefix = f"{SERIAL_NUMBER}_"
    assert {
        entity.unique_id.removeprefix(prefix): entity.disabled_by
        for entity in er.async_entries_for_config_entry(
            entity_registry, mock_config_entry.entry_id
        )
        if entity.disabled_by
    } == dict.fromkeys(
        ("bus_voltage", "pv1_strcurr1", "wifi_signal"),
        er.RegistryEntryDisabler.INTEGRATION,
    )


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_asleep(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """At night there is no power, the energy stays and the rest is unavailable."""
    freezer.move_to(NOON)
    await setup_entry(hass, mock_config_entry)
    before = states(hass)

    await go_to_sleep(hass, freezer, mock_inverter)

    # The third solar input, that it does not have, does not appear with a zero.
    assert states(hass) == {
        **dict.fromkeys(before, STATE_UNAVAILABLE),
        **COUNTERS,
        "grid_connected_power": "0",
        "pv1_power": "0",
        "pv2_power": "0",
        "total_pv_power": "0",
        "running_state": "sleeping",
        "last_fault": "2026-11-29T00:22:25+00:00",
    }


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_unavailable(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """By day, without answer, nothing is known. Not even that the power is zero."""
    await setup_entry(hass, mock_config_entry)
    before = states(hass)
    mock_inverter.awake = False

    await poll(hass, noon, 3)

    assert states(hass) == dict.fromkeys(before, STATE_UNAVAILABLE)

    mock_inverter.awake = True
    await poll(hass, noon)
    assert states(hass).keys() == before.keys()
    assert STATE_UNAVAILABLE not in states(hass).values()


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_missing_value(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """What the inverter does not say once is unknown, and the energy is kept."""
    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)
    before = states(hass)
    assert STATE_UNKNOWN not in before.values()

    mock_inverter.set_status(
        device_temperature=MISSING,
        pv2_current=MISSING,
        line3_voltage=9999,  # 999.9 V is not possible.
        total_generated=MISSING,
    )
    await poll(hass, noon)
    assert states(hass) == before | dict.fromkeys(
        (
            "device_temperature",
            "pv2_current",
            "pv2_power",
            "total_pv_power",
            "line3_voltage",
        ),
        STATE_UNKNOWN,
    )

    mock_inverter.set_status()
    await poll(hass, noon)
    assert states(hass) == before


# Channels


async def test_single_phase_with_one_solar_input(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """What the inverter does not have has no sensors, by day or by night."""
    freezer.move_to(NOON)
    mock_inverter.set_status(
        **dict.fromkeys(
            (
                f"{channel}_{kind}"
                for channel in ("pv2", "line2", "line3")
                for kind in ("voltage", "current")
            ),
            MISSING,
        )
    )
    its_channels = {
        *(f"pv1_{kind}" for kind in ("power", "voltage", "current")),
        *(f"line1_{kind}" for kind in ("voltage", "current")),
    }

    await setup_entry(hass, mock_config_entry)
    assert channels(hass) == its_channels
    assert states(hass)["total_pv_power"] == states(hass)["pv1_power"] == "755.1"

    await go_to_sleep(hass, freezer, mock_inverter)
    assert channels(hass) == its_channels

    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert channels(hass) == its_channels


async def test_channel_that_appears_later(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """It is added without a restart, only once, and stays if it is missing again."""
    await setup_entry(hass, mock_config_entry)
    assert channels(hass) == ITS_CHANNELS

    mock_inverter.set_status(pv3_voltage=2000, pv3_current=150)
    await poll(hass, noon, 2)
    pv3 = {"pv3_power", "pv3_voltage", "pv3_current"}
    assert channels(hass) == ITS_CHANNELS | pv3
    assert {key: states(hass)[key] for key in pv3} == {
        "pv3_power": "300.0",
        "pv3_voltage": "200.0",
        "pv3_current": "1.5",
    }
    assert states(hass)["total_pv_power"] == "1317.5"

    mock_inverter.set_status()
    await poll(hass, noon)
    assert {states(hass)[key] for key in pv3} == {STATE_UNKNOWN}
    assert states(hass)["total_pv_power"] == "1017.5"

    # Home Assistant rejects a sensor that is added twice, with an error in the log.
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


async def test_start_asleep_with_the_registry(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """A restart at night brings back the same sensors, with nothing lost."""
    freezer.move_to(NOON)
    await setup_entry(hass, mock_config_entry)
    await go_to_sleep(hass, freezer, mock_inverter)
    before = states(hass)
    assert channels(hass) == ITS_CHANNELS

    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert states(hass) == before

    # In the morning they are the same sensors, and not others.
    mock_inverter.awake = True
    await poll_at(hass, freezer, NEXT_MORNING)
    assert states(hass).keys() == before.keys()
    assert states(hass)["pv1_voltage"] == "206.3"


async def test_start_asleep_without_the_registry(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The channels wait for the inverter to say, in the morning, which ones it has."""
    freezer.move_to(NIGHT)
    mock_inverter.awake = False

    await setup_entry(hass, mock_config_entry)
    assert channels(hass) == set()
    assert states(hass) == {
        **dict.fromkeys(COUNTERS, STATE_UNKNOWN),
        "grid_connected_power": "0",
        "total_pv_power": "0",
        "grid_connected_frequency": STATE_UNAVAILABLE,
        "device_temperature": STATE_UNAVAILABLE,
        "running_state": "sleeping",
        "last_fault": STATE_UNKNOWN,
    }

    mock_inverter.awake = True
    await poll_at(hass, freezer, NEXT_MORNING)
    assert channels(hass) == ITS_CHANNELS
    assert states(hass)["pv2_power"] == "262.4"
    assert states(hass)["total_pv_power"] == "1017.5"


# Total solar power


async def test_no_solar_inputs(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """Without inputs there is nothing to add, which is not the same as 0 W."""
    mock_inverter.set_status(
        **{
            f"pv{pv}_{kind}": MISSING
            for pv in (1, 2)
            for kind in ("voltage", "current")
        }
    )

    await setup_entry(hass, mock_config_entry)

    assert states(hass)["total_pv_power"] == STATE_UNKNOWN
    assert states(hass)["grid_connected_power"] == "993.0"


@pytest.mark.parametrize("asleep", [False, True])
async def test_update_from_a_version_without_a_sensor(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    asleep: bool,
) -> None:
    """A new sensor appears after the update, at any time, and the rest is the same."""
    freezer.move_to(NOON)
    old_sensors = [item for item in SENSORS if item.key != "total_pv_power"]
    with patch("custom_components.saj_local_web.sensor.SENSORS", old_sensors):
        await setup_entry(hass, mock_config_entry)
        if asleep:
            await go_to_sleep(hass, freezer, mock_inverter)
        before = states(hass)
        assert "total_pv_power" not in before
        assert await hass.config_entries.async_unload(mock_config_entry.entry_id)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert states(hass) == before | {"total_pv_power": "0" if asleep else "1017.5"}


# Last fault


@pytest.mark.parametrize(
    ("inverter_time", "expected"),
    [
        pytest.param("2026-01-15 12:00:00", "2026-01-15T11:00:00+00:00", id="winter"),
        pytest.param("2026-06-15 12:00:00", "2026-06-15T10:00:00+00:00", id="summer"),
        # On 29 March, at 2:00 it was 3:00.
        pytest.param(
            "2026-03-29 01:59:00", "2026-03-29T00:59:00+00:00", id="before spring"
        ),
        pytest.param(
            "2026-03-29 02:30:00", "2026-03-29T01:30:00+00:00", id="does not exist"
        ),
        pytest.param(
            "2026-03-29 03:00:00", "2026-03-29T01:00:00+00:00", id="after spring"
        ),
        # On 25 October, at 3:00 it was 2:00 again.
        pytest.param(
            "2026-10-25 02:30:00", "2026-10-25T00:30:00+00:00", id="happens twice"
        ),
        pytest.param(
            "2026-10-25 03:00:00", "2026-10-25T02:00:00+00:00", id="after autumn"
        ),
    ],
)
async def test_last_fault_in_local_time(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    inverter_time: str,
    expected: str,
) -> None:
    """The offset is the one of the day of the fault, and not the one of today."""
    await hass.config.async_set_time_zone("Europe/Madrid")
    mock_inverter.pages[LOG] = fault_log(inverter_time)

    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)

    assert states(hass)["last_fault"] == expected


async def test_no_fault(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """An inverter that has never failed has no last fault."""
    mock_inverter.pages[LOG] = "n"

    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)

    assert (fault := get_state(hass, "last_fault"))
    assert fault.state == STATE_UNKNOWN
    assert "codes" not in fault.attributes


# Energy dashboard


@pytest.mark.parametrize("key", ["today_generated", "total_generated"])
async def test_energy_dashboard(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    key: str,
) -> None:
    """It accepts both sensors, and adds the same energy with any of them."""
    freezer.move_to(NOON)
    assert await async_setup_component(hass, "energy", {})
    await setup_entry(hass, mock_config_entry)
    sensor = get_state(hass, key)
    assert sensor is not None
    source: SolarSourceType = {
        "type": "solar",
        "stat_energy_from": sensor.entity_id,
        "config_entry_solar_forecast": None,
    }
    await (await async_get_manager(hass)).async_update(
        {"energy_sources": [source], "device_consumption": []}
    )

    # 1.5 kWh more in the afternoon, and 2 kWh on the next day. In the morning, before
    # it works, the inverter says that it has never produced anything.
    mock_inverter.set_status(total_generated=1987859, today_generated=200)
    await poll(hass, freezer)
    await go_to_sleep(hass, freezer, mock_inverter)
    mock_inverter.awake = True
    mock_inverter.set_status(running_state=1, total_generated=0, today_generated=0)
    await poll_at(hass, freezer, NEXT_MORNING)
    mock_inverter.set_status(total_generated=1988059, today_generated=200)
    await poll(hass, freezer)

    await async_wait_recording_done(hass)
    for moment in (NOON, NEXT_MORNING):
        do_adhoc_statistics(hass, start=moment.astimezone(UTC))
    await async_wait_recording_done(hass)

    assert (await async_validate(hass)).as_dict()["energy_sources"] == [[]]
    statistics = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        NOON,
        None,
        {sensor.entity_id},
        "5minute",
        None,
        {"sum"},
    )
    assert [row["sum"] for row in statistics[sensor.entity_id]] == pytest.approx(
        [1.5, 3.5]
    )
