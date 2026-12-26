"""Tests for the filter of the counters."""

from datetime import date, timedelta

import pytest

from custom_components.saj_local_web.counters import MAX_INCREASE, CounterFilter
from custom_components.saj_local_web.models import RunningState, SajStatus

TODAY = date(2026, 6, 15)
GOOD = {
    "total_generated": 5000.0,
    "today_generated": 12.0,
    "total_running_time": 4000.0,
    "today_running_time": 6.0,
    "co2_emission_reduction": 3000.0,
}


def read(
    counters: CounterFilter,
    values: dict[str, float],
    state: RunningState | None = RunningState.NORMAL,
    times: int = 1,
) -> None:
    """Give the filter the same reading some times."""
    for _ in range(times):
        counters.update(SajStatus(running_state=state, values=values))


def test_first_reading() -> None:
    """With nothing to compare, the first reading is good. Only counters are kept."""
    counters = CounterFilter(TODAY)

    read(counters, GOOD | {"grid_connected_power": 900})

    assert counters.values == GOOD


@pytest.mark.parametrize("key", GOOD)
def test_each_counter_has_its_own_limit(key: str) -> None:
    """A counter can go up to its limit at once. More, or less, must be confirmed."""
    limit = MAX_INCREASE[key]
    for change, accepted in ((0, True), (limit, True), (limit + 1, False), (-1, False)):
        counters = CounterFilter(TODAY, GOOD)
        value = GOOD[key] + change

        read(counters, {key: value})

        assert counters.values == (GOOD | {key: value} if accepted else GOOD)


@pytest.mark.parametrize("name", ["generated", "running_time"])
def test_today_goes_up_with_the_total(name: str) -> None:
    """What was done today is also in the total, so it cannot go up on its own."""
    today, total = f"today_{name}", f"total_{name}"
    for change_total, change_today, accepted in (
        (3, 3, True),
        (0, 0.1, True),  # Each one is rounded apart
        (0, 3, False),
        (3, 6, False),
        (-1, 3, False),
    ):
        counters = CounterFilter(TODAY, GOOD)
        value = GOOD[today] + change_today

        read(counters, {total: GOOD[total] + change_total, today: value})

        assert counters.values[today] == (value if accepted else GOOD[today])


def test_confirmation_needs_ten_readings() -> None:
    """A change that is real is accepted when it is seen ten times in a row."""
    counters = CounterFilter(TODAY, GOOD)

    read(counters, {"total_generated": 0}, times=9)
    assert counters.values == GOOD

    read(counters, {"total_generated": 0})
    assert counters.values == GOOD | {"total_generated": 0}


def test_confirmation_follows_a_counter_that_moves() -> None:
    """The ten readings may go up, as the ones of a counter that works."""
    counters = CounterFilter(TODAY, GOOD)

    for reading in range(10):
        read(counters, {"total_generated": reading / 10})

    assert counters.values["total_generated"] == 0.9


@pytest.mark.parametrize(
    ("values", "state"),
    [
        ({"total_generated": 9000.0}, RunningState.NORMAL),  # Another value
        ({"total_generated": 5000.0}, RunningState.NORMAL),  # The good one
        ({}, RunningState.NORMAL),  # No value
        ({"total_generated": 1.0}, RunningState.WAITING),  # Not to be trusted
        ({"total_generated": 1.0}, None),
    ],
)
def test_confirmation_starts_again(
    values: dict[str, float], state: RunningState | None
) -> None:
    """The ten readings must be in a row."""
    counters = CounterFilter(TODAY, GOOD)

    read(counters, {"total_generated": 1.0}, times=9)
    read(counters, values, state)
    read(counters, {"total_generated": 1.0}, times=9)
    assert counters.values == GOOD

    read(counters, {"total_generated": 1.0})
    assert counters.values["total_generated"] == 1.0


@pytest.mark.parametrize(
    "state", [None, *(state for state in RunningState if state != "normal")]
)
def test_only_the_normal_state_counts(state: RunningState | None) -> None:
    """In any other state the counters stay as they were."""
    counters = CounterFilter(TODAY, GOOD)

    read(counters, {key: value + 1 for key, value in GOOD.items()}, state, times=20)

    assert counters.values == GOOD


def test_new_day() -> None:
    """A new day sets to zero only what is counted by day."""
    counters = CounterFilter(TODAY, GOOD)

    counters.start_day(TODAY)
    assert counters.values == GOOD

    counters.start_day(TODAY + timedelta(days=1))
    assert counters.values == GOOD | {"today_generated": 0, "today_running_time": 0}

    # The day starts only once.
    read(counters, {"today_generated": 0.5})
    counters.start_day(TODAY + timedelta(days=1))
    assert counters.values["today_generated"] == 0.5


def test_new_day_that_starts_with_the_energy_of_yesterday() -> None:
    """The inverter may take a while to set to zero what it counts by day."""
    counters = CounterFilter(TODAY, GOOD)
    counters.start_day(TODAY + timedelta(days=1))
    zeros = {"today_generated": 0, "today_running_time": 0}

    read(counters, GOOD, times=9)
    assert counters.values == GOOD | zeros

    morning = {
        "total_generated": 5000.25,
        "today_generated": 0.25,
        "total_running_time": 4000.5,
        "today_running_time": 0.5,
    }
    read(counters, morning)
    assert counters.values == GOOD | morning


def test_new_day_with_nothing_known() -> None:
    """A counter that has never been read is still unknown the next day."""
    counters = CounterFilter(TODAY)

    counters.start_day(TODAY + timedelta(days=1))

    assert counters.values == {}


def test_clock_that_goes_back() -> None:
    """A clock that is wrong at startup and then right does not start a day twice."""
    counters = CounterFilter(TODAY, GOOD)

    counters.start_day(TODAY - timedelta(days=9))
    counters.start_day(TODAY)

    assert counters.values == GOOD
