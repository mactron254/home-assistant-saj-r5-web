"""Filter that protects the counters from readings that are not real.

Home Assistant takes a counter that drops as one that has started again, and adds all
it counts from then on as new. A single wrong zero, as the inverter may give while it
wakes up, would add the energy of years to one day.
"""

from collections.abc import Mapping
from datetime import date
from typing import NamedTuple

from .models import RunningState, SajStatus

# The most that each counter can go up between two readings.
MAX_INCREASE: dict[str, float] = {
    "total_generated": 100,  # kWh
    "today_generated": 100,  # kWh
    "total_running_time": 24,  # h
    "today_running_time": 24,  # h
    "co2_emission_reduction": 100,  # kg
}

# Counters that start again every day, with the one that counts the same since always.
_TODAY = {
    "today_generated": "total_generated",
    "today_running_time": "total_running_time",
}

# The two of them are rounded, each one at its own moment.
_ROUNDING = 0.2

# Readings in a row that a suspicious value needs to be accepted.
_CONFIRMATIONS = 10


class _Suspect(NamedTuple):
    """Value that does not follow the last one accepted."""

    value: float
    readings: int


class CounterFilter:
    """Keep the last good value of each counter."""

    def __init__(self, day: date, values: Mapping[str, float] | None = None) -> None:
        """Initialize the filter with the values that were good on a day."""
        self.day = day
        self.values = dict(values or {})
        self._suspects: dict[str, _Suspect] = {}

    def start_day(self, day: date) -> None:
        """Set the counters of today to zero if a new day has started.

        A clock that goes back, as before it is set at startup, does not start a day.
        """
        if day <= self.day:
            return
        self.day = day
        for key in _TODAY:
            if key in self.values:
                self.values[key] = 0

    def update(self, status: SajStatus) -> None:
        """Take the counters of a reading, if they can be trusted."""
        if status.running_state is not RunningState.NORMAL:
            self._suspects.clear()
            return

        # What is done today is also in the total. If only the counter of today goes up,
        # it is still the one of yesterday: the inverter has just woken up.
        limits = dict(MAX_INCREASE)
        for key, total in _TODAY.items():
            if total in self.values and total in status.values:
                increase = status.values[total] - self.values[total]
                limits[key] = min(limits[key], increase + _ROUNDING)

        for key, limit in limits.items():
            value = status.values.get(key)
            if value is None:
                self._suspects.pop(key, None)
            elif self._is_good(key, value, limit):
                self._suspects.pop(key, None)
                self.values[key] = value

    def _is_good(self, key: str, value: float, limit: float) -> bool:
        """Return if a value follows the last one, or has been confirmed."""
        if key not in self.values or 0 <= value - self.values[key] <= limit:
            return True
        suspect = self._suspects.get(key)
        readings = 1
        if suspect and 0 <= value - suspect.value <= MAX_INCREASE[key]:
            readings += suspect.readings
        self._suspects[key] = _Suspect(value, readings)
        return readings >= _CONFIRMATIONS
