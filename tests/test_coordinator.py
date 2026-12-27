"""Tests for what Home Assistant shows of an inverter that sleeps at night."""

from datetime import datetime
import logging
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.saj_local_web.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .common import (
    INFO,
    LOG,
    NEXT_DAWN,
    NEXT_MORNING,
    NIGHT,
    NOON,
    STATUS,
    SUN_JUST_HIGH,
    SUN_JUST_LOW,
    WIFI,
    MockInverter,
    get_state,
    poll,
    poll_at,
    replace_fields,
    setup_entry,
)

# The WiFi signal is disabled by default.
pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")

HTML_PAGE = "<html><body>Login</body></html>"

LAST_FAULT = "2026-11-28T16:22:25"
# The same one in UTC, as Home Assistant shows it.
LAST_FAULT_STATE = "2026-11-29T00:22:25+00:00"

AWAKE = {
    "running_state": "normal",
    "total_generated": "19877.09",
    "today_generated": "0.5",
    "grid_connected_power": "993.0",
    "pv1_power": "755.1",
    "line1_voltage": "236.5",
}
ASLEEP = {
    "running_state": "sleeping",
    "total_generated": "19877.09",
    "today_generated": "0.5",
    "grid_connected_power": "0",
    "pv1_power": "0",
    "line1_voltage": STATE_UNAVAILABLE,
}
# In its first start at night, it is not known yet which channels it has.
ASLEEP_FIRST_START = {
    key: value
    for key, value in ASLEEP.items()
    if key not in {"pv1_power", "line1_voltage"}
}
UNAVAILABLE = dict.fromkeys(AWAKE, STATE_UNAVAILABLE)


def state(hass: HomeAssistant, key: str) -> str:
    """Return the state of a sensor."""
    sensor = get_state(hass, key)
    assert sensor is not None
    return sensor.state


def states(hass: HomeAssistant) -> dict[str, str]:
    """Return the states of the main sensors, without the ones that do not exist."""
    return {key: sensor.state for key in AWAKE if (sensor := get_state(hass, key))}


def messages(caplog: pytest.LogCaptureFixture) -> list[tuple[str, str]]:
    """Return what the integration has written in the log."""
    return [
        (record.levelname, record.message)
        for record in caplog.records
        if record.name.startswith("custom_components.saj_local_web")
    ]


def stored(entry: MockConfigEntry, **data: Any) -> dict[str, Any]:
    """Return what the integration saved on the afternoon of the tests."""
    return {
        f"{DOMAIN}.{entry.entry_id}": {
            "version": 1,
            "minor_version": 1,
            "key": f"{DOMAIN}.{entry.entry_id}",
            "data": {
                "day": "2026-06-15",
                "counters": {"total_generated": 19877.09, "today_generated": 0.5},
                "fault_log_read": True,
                "last_fault": {"time": LAST_FAULT, "codes": [11]},
                **data,
            },
        }
    }


@pytest.fixture
async def running(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> MockConfigEntry:
    """Return the config entry of an inverter that is awake."""
    await setup_entry(hass, mock_config_entry)
    assert states(hass) == AWAKE
    mock_inverter.requests.clear()
    return mock_config_entry


@pytest.fixture
async def sleeping(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
) -> MockConfigEntry:
    """Return the config entry of an inverter that has just gone to sleep."""
    await poll_at(hass, freezer, SUN_JUST_LOW)
    mock_inverter.awake = False
    await poll(hass, freezer, 3)
    assert states(hass) == ASLEEP
    mock_inverter.requests.clear()
    return running


# Start


async def test_start_by_day(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The inverter is identified and read. What is not urgent waits for later."""
    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert states(hass) == AWAKE
    assert state(hass, "wifi_signal") == STATE_UNKNOWN
    assert mock_inverter.requests == [INFO, STATUS]

    mock_inverter.requests.clear()
    await poll(hass, noon)
    assert state(hass, "wifi_signal") == "-62"
    assert state(hass, "last_fault") == LAST_FAULT_STATE
    assert mock_inverter.requests == [STATUS, WIFI, LOG]


async def test_start_by_day_without_answer(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """By day it should answer, so Home Assistant tries again until it does."""
    mock_inverter.awake = False
    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.error_reason_translation_key == "cannot_connect"

    mock_inverter.awake = True
    await poll(hass, noon)
    assert states(hass) == AWAKE


async def test_start_at_night(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """At night it starts with what was saved."""
    freezer.move_to(NIGHT)
    hass_storage |= stored(mock_config_entry)
    mock_inverter.awake = False

    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert states(hass) == ASLEEP_FIRST_START
    assert state(hass, "last_fault") == LAST_FAULT_STATE

    # It is asleep from the start: the next failures are not the first ones.
    mock_inverter.requests.clear()
    await poll(hass, freezer, seconds=120)
    assert mock_inverter.requests == [INFO]
    await poll(hass, freezer, 3)
    assert mock_inverter.requests == [INFO]
    await poll(hass, freezer)
    assert mock_inverter.requests == [INFO] * 2
    assert states(hass) == ASLEEP_FIRST_START


async def test_start_on_another_night(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """What was saved as of today is no longer of today."""
    freezer.move_to(NIGHT)
    hass_storage |= stored(mock_config_entry, day="2026-06-14", last_fault=None)
    mock_inverter.awake = False

    await setup_entry(hass, mock_config_entry)

    assert states(hass) == ASLEEP_FIRST_START | {"today_generated": "0"}
    assert state(hass, "last_fault") == STATE_UNKNOWN


async def test_start_at_night_with_nothing_saved(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """With nothing saved it also starts, but does not invent the energy."""
    freezer.move_to(NIGHT)
    mock_inverter.awake = False

    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert states(hass) == ASLEEP_FIRST_START | {
        "total_generated": STATE_UNKNOWN,
        "today_generated": STATE_UNKNOWN,
    }
    assert state(hass, "last_fault") == STATE_UNKNOWN

    mock_inverter.awake = True
    await poll_at(hass, freezer, NEXT_MORNING)
    assert states(hass) == AWAKE


async def test_start_while_it_waits_for_the_grid(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """With nothing saved, the energy is unknown until it can be trusted."""
    mock_inverter.set_status(running_state=1, total_generated=0, today_generated=0)

    await setup_entry(hass, mock_config_entry)
    assert states(hass) == AWAKE | {
        "running_state": "waiting",
        "total_generated": STATE_UNKNOWN,
        "today_generated": STATE_UNKNOWN,
    }

    mock_inverter.set_status()
    await poll(hass, noon)
    assert states(hass) == AWAKE


# Failures


@pytest.mark.parametrize("page", [None, 500, HTML_PAGE, "3,1987709,172668"])
async def test_two_failures_change_nothing(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    page: str | int | None,
) -> None:
    """No answer, or a wrong one, is tolerated twice in a row. Then it starts again."""
    good = mock_inverter.pages[STATUS]
    for _ in range(3):
        if page is None:
            mock_inverter.awake = False
        else:
            mock_inverter.pages[STATUS] = page
        await poll(hass, freezer)
        assert states(hass) == AWAKE
        await poll(hass, freezer)
        assert states(hass) == AWAKE

        mock_inverter.awake = True
        mock_inverter.pages[STATUS] = good
        await poll(hass, freezer)
        assert states(hass) == AWAKE


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (NOON, UNAVAILABLE),
        (SUN_JUST_HIGH, UNAVAILABLE),
        (SUN_JUST_LOW, ASLEEP),
        (NIGHT, ASLEEP),
    ],
)
async def test_third_failure_depends_on_the_sun(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    moment: datetime,
    expected: dict[str, str],
) -> None:
    """Without answer for the third time, it sleeps only if there is no sun."""
    freezer.move_to(moment)
    await setup_entry(hass, mock_config_entry)
    mock_inverter.awake = False

    await poll(hass, freezer, 2)
    assert states(hass) == AWAKE

    await poll(hass, freezer)
    assert states(hass) == expected


async def test_unavailable_by_day_and_back(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A cut by day never shows zeros, and it is logged once."""
    caplog.set_level(logging.INFO)
    caplog.clear()
    mock_inverter.awake = False
    await poll(hass, freezer, 20)
    assert states(hass) == UNAVAILABLE

    mock_inverter.awake = True
    await poll(hass, freezer)
    assert states(hass) == AWAKE
    assert messages(caplog) == [
        ("INFO", "SAJ R5 is unavailable: The inverter at 192.0.2.10 does not answer"),
        ("INFO", "Fetching SAJ R5 data recovered"),
    ]


async def test_wrong_answers_are_not_sleep(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """An inverter that answers is not asleep, even if the sun is low."""
    await poll_at(hass, freezer, SUN_JUST_LOW)
    mock_inverter.pages[STATUS] = HTML_PAGE

    await poll(hass, freezer, 2)
    assert states(hass) == AWAKE

    await poll(hass, freezer)
    assert states(hass) == UNAVAILABLE


async def test_start_with_a_wrong_answer(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The first answer must be good."""
    mock_inverter.pages[STATUS] = HTML_PAGE

    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.error_reason_translation_key == "invalid_response"


async def test_credentials_rejected_at_startup(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """Trying again does not help if the credentials are wrong."""
    mock_inverter.pages[INFO] = 401

    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert mock_config_entry.error_reason_translation_key == "auth_failed"


async def test_credentials_rejected_later(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """It stops at once, and does not insist with the wrong credentials."""
    mock_inverter.pages[STATUS] = 401

    await poll(hass, freezer, 5)

    assert states(hass) == UNAVAILABLE
    assert mock_inverter.requests == [STATUS]


# Night


async def test_asks_less_while_it_sleeps(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sleeping: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """Every 2 minutes, with a single request."""
    await poll(hass, freezer, 3)
    assert mock_inverter.requests == []

    await poll(hass, freezer)
    assert mock_inverter.requests == [INFO]

    await poll(hass, freezer, 5, seconds=120)
    assert mock_inverter.requests == [INFO] * 6
    assert states(hass) == ASLEEP


async def test_new_day_while_it_sleeps(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, sleeping: MockConfigEntry
) -> None:
    """At midnight the energy of today goes to zero, and the total stays."""
    await poll_at(hass, freezer, NIGHT.replace(minute=59))
    assert states(hass) == ASLEEP

    await poll(hass, freezer, seconds=120)
    assert states(hass) == ASLEEP | {"today_generated": "0"}


async def test_wakes_up(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sleeping: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """In the morning it is identified and read, and does not count energy twice."""
    await poll_at(hass, freezer, NEXT_DAWN)
    assert states(hass) == ASLEEP | {"today_generated": "0"}

    # It turns on: first it answers anything, then with every counter at zero, and then
    # it waits for the sun with the real ones. The last two are what a real R5 does.
    mock_inverter.awake = True
    good = mock_inverter.pages[INFO]
    mock_inverter.pages[INFO] = ""
    await poll(hass, freezer, 3, seconds=120)
    assert states(hass) == ASLEEP | {"today_generated": "0"}

    mock_inverter.pages[INFO] = good
    mock_inverter.set_status(
        running_state=0, grid_connected_power=0, total_generated=0, today_generated=0
    )
    mock_inverter.requests.clear()
    await poll(hass, freezer, seconds=120)
    assert mock_inverter.requests == [INFO, STATUS, WIFI, LOG]
    assert states(hass) == AWAKE | {
        "running_state": "not_connected",
        "today_generated": "0",
        "grid_connected_power": "0.0",
    }

    mock_inverter.set_status(running_state=1, grid_connected_power=0, today_generated=0)
    await poll(hass, freezer)
    assert states(hass) == AWAKE | {
        "running_state": "waiting",
        "today_generated": "0",
        "grid_connected_power": "0.0",
    }

    # And then it works, asked every 30 seconds again.
    mock_inverter.set_status(total_generated=1987712, today_generated=3)
    await poll(hass, freezer)
    assert states(hass) == AWAKE | {
        "total_generated": "19877.12",
        "today_generated": "0.03",
    }


async def test_wakes_up_with_the_energy_of_yesterday(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sleeping: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """The energy of yesterday is not counted again as energy of today."""
    await poll_at(hass, freezer, NEXT_DAWN)
    mock_inverter.awake = True
    await poll(hass, freezer, seconds=120)
    await poll(hass, freezer, 5)
    assert states(hass) == AWAKE | {"today_generated": "0"}

    mock_inverter.set_status(total_generated=1987712, today_generated=3)
    await poll(hass, freezer)
    assert states(hass) == AWAKE | {
        "total_generated": "19877.12",
        "today_generated": "0.03",
    }


async def test_only_logs_the_changes(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """There is one message when it goes to sleep and another when it wakes up."""
    caplog.set_level(logging.INFO)
    caplog.clear()
    await poll_at(hass, freezer, SUN_JUST_LOW)
    mock_inverter.awake = False
    await poll(hass, freezer, 3)
    await poll(hass, freezer, 10, seconds=120)
    await poll_at(hass, freezer, NEXT_DAWN)
    mock_inverter.awake = True
    await poll(hass, freezer, seconds=120)
    await poll(hass, freezer, 25)

    assert messages(caplog) == [
        ("INFO", "SAJ R5 is asleep until there is sun again"),
        ("INFO", "SAJ R5 is awake"),
    ]


async def test_does_not_wake_up(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sleeping: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """With the sun high it is no longer asleep: there is something wrong."""
    await poll_at(hass, freezer, NEXT_MORNING)
    assert states(hass) == UNAVAILABLE

    # If it goes on like this, at night there is nothing strange again.
    await poll_at(hass, freezer, NEXT_MORNING.replace(hour=23))
    assert states(hass) == ASLEEP | {"today_generated": "0"}


# Counters


async def test_counter_that_drops_for_a_moment(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """Home Assistant never sees the zero, which would count all the energy again."""
    mock_inverter.set_status(total_generated=0, today_generated=0)
    await poll(hass, freezer)
    assert states(hass) == AWAKE

    mock_inverter.set_status(total_generated=1987710, today_generated=51)
    await poll(hass, freezer)
    assert states(hass) == AWAKE | {
        "total_generated": "19877.1",
        "today_generated": "0.51",
    }


async def test_absurd_jump(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """A jump that makes no sense is only true if the inverter keeps saying it."""
    mock_inverter.set_status(total_generated=2997709)

    await poll(hass, freezer, 9)
    assert states(hass) == AWAKE

    await poll(hass, freezer)
    assert states(hass) == AWAKE | {"total_generated": "29977.09"}


@pytest.mark.parametrize(
    ("number", "name"), [(3, "error"), (1, "waiting"), (9, STATE_UNKNOWN)]
)
async def test_state_that_is_not_normal(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    number: int,
    name: str,
) -> None:
    """The counters are not trusted, but the rest is shown."""
    mock_inverter.set_status(
        running_state=number, total_generated=1987800, grid_connected_power=0
    )

    await poll(hass, freezer, 15)

    assert states(hass) == AWAKE | {
        "running_state": name,
        "grid_connected_power": "0.0",
    }


async def test_missing_values(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """What the inverter does not say is unknown, except the energy, which stays."""
    mock_inverter.set_status(
        line1_voltage=65535, total_generated=65535, today_generated=65535
    )

    await poll(hass, freezer)

    assert states(hass) == AWAKE | {"line1_voltage": STATE_UNKNOWN}


# Identity


@pytest.fixture
def another_inverter(info_csv: str) -> str:
    """Return the identity of another inverter."""
    return replace_fields(info_csv, {0: "R5X0000J0000X00002"})


async def test_start_with_another_inverter(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    another_inverter: str,
) -> None:
    """It does not start with the data of another inverter."""
    mock_inverter.pages[INFO] = another_inverter

    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.error_reason_translation_key == "wrong_inverter"
    assert mock_inverter.requests == [INFO]
    assert len(issue_registry.issues) == 1


async def test_another_inverter_takes_the_address(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    another_inverter: str,
) -> None:
    """After a silence, the inverter that answers may be another one."""
    issue_id = f"wrong_inverter_{running.entry_id}"
    good = mock_inverter.pages[INFO]

    mock_inverter.awake = False
    await poll(hass, freezer)
    mock_inverter.awake = True
    mock_inverter.pages[INFO] = another_inverter
    mock_inverter.set_status(total_generated=1990000)
    await poll(hass, freezer)
    assert states(hass) == UNAVAILABLE
    assert (issue := issue_registry.async_get_issue(DOMAIN, issue_id))
    assert issue.translation_key == "wrong_inverter"
    assert issue.translation_placeholders == {"name": "SAJ R5", "host": "192.0.2.10"}
    assert issue.severity is ir.IssueSeverity.ERROR
    assert not issue.is_fixable

    # A silence now is not one of the failures that keep the last data.
    mock_inverter.awake = False
    await poll(hass, freezer)
    assert states(hass) == UNAVAILABLE

    mock_inverter.awake = True
    mock_inverter.pages[INFO] = good
    mock_inverter.set_status()
    await poll(hass, freezer)
    assert states(hass) == AWAKE
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_no_page_with_the_serial_number(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """An inverter that cannot say who it is works the same."""
    mock_inverter.pages[INFO] = 404

    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert states(hass) == AWAKE
    assert not issue_registry.issues


# Slow tasks


@pytest.mark.parametrize("page", [404, 401, HTML_PAGE])
async def test_slow_tasks_fail(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    page: str | int,
) -> None:
    """The main data does not depend on the WiFi link or the fault log."""
    await poll(hass, freezer)
    assert state(hass, "wifi_signal") == "-62"

    mock_inverter.pages[WIFI] = page
    mock_inverter.pages[LOG] = page
    await poll(hass, freezer, 21)

    assert states(hass) == AWAKE
    assert state(hass, "wifi_signal") == STATE_UNKNOWN
    assert state(hass, "last_fault") == LAST_FAULT_STATE


async def test_saves_every_ten_minutes_and_when_it_goes_to_sleep(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """What is saved is enough to start at night."""
    key = f"{DOMAIN}.{running.entry_id}"
    assert key not in hass_storage

    await poll(hass, freezer)
    assert hass_storage[key]["data"] == {
        "day": "2026-06-15",
        "counters": {
            "total_generated": 19877.09,
            "today_generated": 0.5,
            "total_running_time": 17266.8,
            "today_running_time": 2.1,
            "co2_emission_reduction": 15603.5,
        },
        "fault_log_read": True,
        "last_fault": {"time": LAST_FAULT, "codes": [11]},
    }

    def total() -> float:
        """Return the total energy that is saved."""
        saved: float = hass_storage[key]["data"]["counters"]["total_generated"]
        return saved

    mock_inverter.set_status(total_generated=1987800)
    await poll(hass, freezer, 19)
    assert total() == 19877.09
    await poll(hass, freezer)
    assert total() == 19878.0

    await poll_at(hass, freezer, SUN_JUST_LOW)
    mock_inverter.set_status(total_generated=1987900)
    await poll(hass, freezer)
    assert total() == 19878.0
    mock_inverter.awake = False
    await poll(hass, freezer, 3)
    assert total() == 19879.0
