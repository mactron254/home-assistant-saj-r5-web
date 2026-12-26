"""Tests for the event of the faults, as automations receive it."""

from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.saj_local_web.const import DOMAIN
from custom_components.saj_local_web.faults import FaultCategory
from homeassistant.components.event import ATTR_EVENT_TYPE
from homeassistant.const import (
    EVENT_STATE_CHANGED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import CoreState, Event, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from .common import (
    LOG,
    NOON,
    SERIAL_NUMBER,
    STATUS,
    SUN_JUST_LOW,
    MockInverter,
    fault_log,
    get_state,
    poll,
    poll_at,
    setup_entry,
)

OLD_FAULT = "2026-06-15 10:00:00"

# Home Assistant is 7 hours behind UTC in the summer of San Diego.
OFFSET = "-07:00"


def event_state(hass: HomeAssistant) -> str:
    """Return the state of the entity: the moment of its last event."""
    state = get_state(hass, "fault", Platform.EVENT)
    assert state is not None
    return state.state


@pytest.fixture
async def received(hass: HomeAssistant) -> list[Event[Any]]:
    """Return what an automation for every kind of fault has received."""
    entity = er.async_get(hass).async_get_or_create(
        Platform.EVENT, DOMAIN, f"{SERIAL_NUMBER}_fault"
    )
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "mode": "queued",
                "triggers": {
                    "trigger": "event.received",
                    "target": {"entity_id": entity.entity_id},
                    "options": {"event_type": [*FaultCategory]},
                },
                "actions": {
                    "event": "fault_received",
                    "event_data": {
                        "type": "{{ trigger.to_state.attributes.event_type }}",
                        "time": "{{ trigger.to_state.attributes.time }}",
                        "codes": "{{ trigger.to_state.attributes.codes }}",
                    },
                },
            }
        },
    )
    events: list[Event[Any]] = async_capture_events(hass, "fault_received")
    return events


@pytest.fixture
async def running(
    hass: HomeAssistant,
    received: list[Event[Any]],
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> MockConfigEntry:
    """Return the entry of an inverter whose log has been read for the first time."""
    mock_inverter.pages[LOG] = fault_log(OLD_FAULT, "2026-06-15 09:00:00")
    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)
    return mock_config_entry


def times(received: list[Event[Any]]) -> list[str]:
    """Return the time of day of each fault received, and forget them."""
    result = [
        event.data["time"].removeprefix("2026-06-15T").removesuffix(OFFSET)
        for event in received
    ]
    received.clear()
    return result


async def test_event(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The entity after a power cut, which the inverter logs twice."""
    log = mock_inverter.pages[LOG]
    mock_inverter.pages[LOG] = "n"
    with patch("custom_components.saj_local_web.PLATFORMS", [Platform.EVENT]):
        await setup_entry(hass, mock_config_entry)
        await poll(hass, noon)
        assert event_state(hass) == STATE_UNKNOWN

        assert isinstance(log, str)
        entries = log.split(";")
        mock_inverter.pages[LOG] = ";".join([entries[0], *entries[3:5]])
        await poll(hass, noon, 20)

        await snapshot_platform(
            hass, entity_registry, snapshot, mock_config_entry.entry_id
        )


@pytest.mark.parametrize(
    ("words", "category"),
    [
        ("0,1073741824,0", FaultCategory.INSULATION),
        ("0,67108864,0", FaultCategory.RESIDUAL_CURRENT),
        ("0,58720256,0", FaultCategory.GRID_OUTAGE),
        ("0,1024,0", FaultCategory.GRID_VOLTAGE),
        ("0,131072,0", FaultCategory.GRID_FREQUENCY),
        ("0,4,0", FaultCategory.TEMPERATURE),
        ("0,0,67108864", FaultCategory.PV_INPUT),
        ("0,1,0", FaultCategory.INTERNAL),
    ],
)
async def test_type_of_each_category(
    hass: HomeAssistant,
    received: list[Event[Any]],
    running: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
    words: str,
    category: FaultCategory,
) -> None:
    """The type of the event is the category of the fault."""
    mock_inverter.pages[LOG] = f"0;2026-06-15 12:05:00,{words}"

    await poll(hass, freezer, 20)

    assert [event.data["type"] for event in received] == [category]


async def test_first_reading(
    hass: HomeAssistant, received: list[Event[Any]], running: MockConfigEntry
) -> None:
    """The faults that were already in the log are not new."""
    assert received == []
    assert event_state(hass) == STATE_UNKNOWN
    assert (last := get_state(hass, "last_fault"))
    assert last.state == "2026-06-15T17:00:00+00:00"


async def test_new_faults(
    hass: HomeAssistant,
    received: list[Event[Any]],
    running: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
) -> None:
    """There is one event for each new fault, from old to new, and only once."""
    await poll(hass, freezer, 20)
    assert times(received) == []

    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:05:00", OLD_FAULT)
    await poll(hass, freezer, 19)
    assert times(received) == []
    await poll(hass, freezer)
    assert times(received) == ["12:05:00"]

    mock_inverter.pages[LOG] = fault_log(
        # The last one is logged twice, and so it is only one.
        "2026-06-15 12:17:01",
        "2026-06-15 12:17:00",
        "2026-06-15 12:15:00",
        "2026-06-15 12:12:00",
        "2026-06-15 12:05:00",
        OLD_FAULT,
    )
    await poll(hass, freezer, 20)
    assert times(received) == ["12:12:00", "12:15:00", "12:17:00"]

    # The page has moved, and starts in the middle of the last fault.
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:17:01")
    await poll(hass, freezer, 40)
    assert times(received) == []


async def test_first_fault_of_the_inverter(
    hass: HomeAssistant,
    received: list[Event[Any]],
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The log was empty, so its first fault is new."""
    mock_inverter.pages[LOG] = "n"
    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)

    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:05:00")
    await poll(hass, noon, 20)

    assert times(received) == ["12:05:00"]


async def test_restart(
    hass: HomeAssistant,
    received: list[Event[Any]],
    running: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
) -> None:
    """After a restart the last event is still there, and it is not sent again.

    A fault while Home Assistant was off is sent: a power cut turns off both.
    """
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:05:00", OLD_FAULT)
    await poll(hass, freezer, 20)
    assert times(received) == ["12:05:00"]
    before = get_state(hass, "fault", Platform.EVENT)
    assert before is not None

    await hass.config_entries.async_reload(running.entry_id)
    await poll(hass, freezer)
    assert times(received) == []
    after = get_state(hass, "fault", Platform.EVENT)
    assert after is not None
    assert after.state == before.state
    assert after.attributes == before.attributes

    await hass.config_entries.async_unload(running.entry_id)
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:11:00", "2026-06-15 12:05:00")
    await hass.config_entries.async_setup(running.entry_id)
    await poll(hass, freezer)
    assert times(received) == ["12:11:00"]


async def test_home_assistant_is_starting(
    hass: HomeAssistant,
    received: list[Event[Any]],
    running: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
) -> None:
    """The automations are the last to start: the faults wait for them."""
    await hass.config_entries.async_unload(running.entry_id)
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:05:00", OLD_FAULT)
    mock_inverter.requests.clear()
    hass.set_state(CoreState.starting)
    await hass.config_entries.async_setup(running.entry_id)
    await poll(hass, freezer, 5)
    assert LOG not in mock_inverter.requests
    assert times(received) == []

    hass.set_state(CoreState.running)
    await poll(hass, freezer)
    assert times(received) == ["12:05:00"]


async def test_failure_after_a_new_fault(
    hass: HomeAssistant,
    received: list[Event[Any]],
    running: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
) -> None:
    """A failure that is tolerated keeps the last data, but not its new faults."""
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:05:00", OLD_FAULT)
    await poll(hass, freezer, 20)
    assert times(received) == ["12:05:00"]

    mock_inverter.awake = False
    await poll(hass, freezer, 2)
    assert event_state(hass) != STATE_UNAVAILABLE
    await poll(hass, freezer)
    assert event_state(hass) == STATE_UNAVAILABLE
    assert times(received) == []


async def test_credentials_rejected_after_a_new_fault(
    hass: HomeAssistant,
    received: list[Event[Any]],
    running: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
) -> None:
    """The entity is told of the failure with the data that has the new fault."""
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:05:00", OLD_FAULT)
    await poll(hass, freezer, 20)
    assert times(received) == ["12:05:00"]
    before = event_state(hass)
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    mock_inverter.pages[STATUS] = 401
    await poll(hass, freezer)

    assert running.runtime_data.data.new_faults
    assert [
        event.data["new_state"].state
        for event in changes
        if event.data["new_state"].domain == Platform.EVENT
    ] == [STATE_UNAVAILABLE]
    assert times(received) == []

    # Sending it again would not be seen until now, as a last event that has moved.
    mock_inverter.set_status()
    assert await async_setup_component(hass, "homeassistant", {})
    await hass.services.async_call(
        "homeassistant",
        "update_entity",
        {"entity_id": changes[0].data["entity_id"]},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert event_state(hass) == before
    assert times(received) == []


async def test_fault_found_when_it_is_available_again(
    hass: HomeAssistant,
    received: list[Event[Any]],
    running: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
) -> None:
    """Automations ignore what comes right after being unavailable, but not this."""
    mock_inverter.awake = False
    await poll(hass, freezer, 20)
    assert event_state(hass) == STATE_UNAVAILABLE

    mock_inverter.awake = True
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:01:00", OLD_FAULT)
    await poll(hass, freezer)

    assert times(received) == ["12:01:00"]


async def test_asleep(
    hass: HomeAssistant,
    received: list[Event[Any]],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """At night the last event can still be seen."""
    freezer.move_to(NOON)
    await setup_entry(hass, mock_config_entry)
    await poll(hass, freezer)
    mock_inverter.pages[LOG] = fault_log("2026-12-01 10:00:00")
    await poll(hass, freezer, 20)
    before = get_state(hass, "fault", Platform.EVENT)
    assert before is not None
    assert before.attributes[ATTR_EVENT_TYPE] == FaultCategory.GRID_OUTAGE
    # In winter the clock has another offset.
    assert before.attributes["time"] == "2026-12-01T10:00:00-08:00"

    await poll_at(hass, freezer, SUN_JUST_LOW)
    mock_inverter.awake = False
    await poll(hass, freezer, 3)

    assert (running_state := get_state(hass, "running_state"))
    assert running_state.state == "sleeping"
    assert get_state(hass, "fault", Platform.EVENT) == before
    assert len(received) == 1
