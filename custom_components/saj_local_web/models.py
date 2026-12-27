"""Data read from the inverter and how to parse its answers.

The inverter closes the connection without announcing the length of the answer, so
a cut answer can only be noticed by counting its fields.
"""

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from math import inf
from operator import itemgetter
import re
from typing import NamedTuple

from .exceptions import SajResponseError
from .faults import FaultCategory, categorize, decode_codes

_STATUS_FIELD_COUNT = 35
_INFO_FIELD_COUNT = 16
_WIFI_FIELD_COUNT = 18

# Value the inverter gives to what it does not have. A lifetime counter that
# passes through this number only misses that reading.
_MISSING = 65535

# Its numbers have 32 bits. A longer one is noise, and may be too much for a float.
_NUMBER = re.compile(r"-?[0-9]{1,10}")

# The inverter often logs the same fault twice, one second apart.
SAME_FAULT = timedelta(seconds=60)

SERIAL_NUMBER = re.compile(r"[A-Z0-9]{10,32}", re.IGNORECASE)
_MAC = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")
_LOG_ENTRY = re.compile(
    r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(-?\d+),(-?\d+),(-?\d+)"
)


class RunningState(StrEnum):
    """State of the inverter, in the order of the numbers it sends."""

    NOT_CONNECTED = "not_connected"
    WAITING = "waiting"
    NORMAL = "normal"
    ERROR = "error"
    UPGRADING = "upgrading"


@dataclass(frozen=True, slots=True, kw_only=True)
class SajStatus:
    """Live values. Missing channels and impossible values are left out."""

    running_state: RunningState | None
    values: dict[str, float]


@dataclass(frozen=True, slots=True, kw_only=True)
class SajInfo:
    """Identity of the inverter."""

    serial_number: str
    model: str | None
    display_firmware: str | None
    master_firmware: str | None
    slave_firmware: str | None
    wifi_firmware: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class SajWifi:
    """WiFi link of the inverter."""

    signal: int | None
    mac: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class SajFault:
    """Fault of the log. The time is the one of the inverter clock, without zone."""

    time: datetime
    codes: tuple[int, ...]

    @property
    def category(self) -> FaultCategory:
        """Return the most important category of the fault."""
        return categorize(self.codes)


class _Field(NamedTuple):
    """Field of the status answer: value = number / 10^decimals."""

    key: str
    decimals: int
    maximum: float
    minimum: float = 0


# Fields 1 to 33 of the status answer, in order.
_STATUS_FIELDS = (
    _Field("total_generated", 2, 10_000_000),
    _Field("total_running_time", 1, 500_000),
    _Field("today_generated", 2, 1_500),
    _Field("today_running_time", 1, 24),
    *(
        field
        for pv in (1, 2, 3)
        for field in (
            _Field(f"pv{pv}_voltage", 1, 1_500),
            _Field(f"pv{pv}_current", 2, 200),
        )
    ),
    *(
        _Field(f"pv{pv}_strcurr{string}", 2, 200)
        for pv in (1, 2, 3)
        for string in (1, 2, 3, 4)
    ),
    _Field("grid_connected_power", 0, 60_000),
    _Field("grid_connected_frequency", 2, 70),
    *(
        field
        for line in (1, 2, 3)
        for field in (
            _Field(f"line{line}_voltage", 1, 500),
            _Field(f"line{line}_current", 2, 200),
        )
    ),
    _Field("bus_voltage", 1, 1_500),
    _Field("device_temperature", 1, 150, minimum=-40),
    _Field("co2_emission_reduction", 1, 10_000_000),
)

# Models by type and subtype.
_MODELS = {
    ("11", "03E8"): "Sununo Plus 1K",
    ("11", "05DC"): "Sununo Plus 1.5K",
    ("11", "07D0"): "Sununo Plus 2K",
    ("11", "09C4"): "Sununo Plus 2.5K",
    ("11", "0BB8"): "Sununo Plus 3K",
    ("11", "0FA0"): "Sununo Plus 4K",
    ("11", "1388"): "Sununo Plus 5K",
    ("12", "0BB8"): "Sununo Plus 3K-M",
    ("12", "0FA0"): "Sununo Plus 4K-M",
    ("12", "1388"): "Sununo Plus 5K-M",
    ("12", "1770"): "Sununo Plus 6K-M",
    ("21", "0FA0"): "Suntrio Plus 4K",
    ("21", "1388"): "Suntrio Plus 5K",
    ("21", "1770"): "Suntrio Plus 6K",
    ("21", "1F40"): "Suntrio Plus 8K",
    ("21", "2710"): "Suntrio Plus 10K",
    ("21", "2EE0"): "Suntrio Plus 12K",
    ("21", "3A98"): "Suntrio Plus 15K",
    ("21", "4268"): "Suntrio Plus 17K",
    ("21", "4E20"): "Suntrio Plus 20K",
    ("21", "61A8"): "Suntrio Plus 25K",
    ("21", "80E8"): "Suntrio Plus 33K",
    ("21", "9C40"): "Suntrio Plus 40K",
    ("21", "C350"): "Suntrio Plus 50K",
    ("30", "0BB8"): "Sunfree 3K",
    ("30", "0FA0"): "Sunfree 4K",
    ("30", "1388"): "Sunfree 5K",
}


def parse_status(raw: str) -> SajStatus:
    """Parse the answer of status/status.php."""
    parts = _split(raw, _STATUS_FIELD_COUNT)
    if (state := _to_int(parts[-1])) is None:
        raise SajResponseError("The running state is not a number")

    values: dict[str, float] = {}
    for field, text in zip(_STATUS_FIELDS, parts[1:-1], strict=True):
        number = _to_int(text)
        if number is None or number == _MISSING:
            continue
        value = number / 10**field.decimals
        if field.minimum <= value <= field.maximum:
            values[field.key] = value

    for name in ("generated", "running_time"):
        if values.get(f"today_{name}", 0) > values.get(f"total_{name}", inf):
            raise SajResponseError(f"today_{name} is greater than total_{name}")

    _add_solar_power(values)
    states = list(RunningState)
    return SajStatus(
        running_state=states[state] if 0 <= state < len(states) else None,
        values=values,
    )


def parse_info(raw: str) -> SajInfo:
    """Parse the answer of info.php."""
    parts = _split(raw, _INFO_FIELD_COUNT)
    serial_number = parts[0]
    if not SERIAL_NUMBER.fullmatch(serial_number):
        raise SajResponseError("The serial number is not valid")

    model = _MODELS.get((parts[2], parts[3].upper()))
    if model is None and serial_number.startswith("R5"):
        model = "R5"
    return SajInfo(
        serial_number=serial_number,
        model=model,
        display_firmware=_to_version(parts[6]),
        master_firmware=_to_version(parts[7]),
        slave_firmware=_to_version(parts[8]),
        wifi_firmware=_to_version(parts[10]),
    )


def parse_wifi(raw: str) -> SajWifi:
    """Parse the answer of wifi.php, ignoring the network name and addresses."""
    parts = _split(raw, _WIFI_FIELD_COUNT)
    signal = _to_int(parts[3])
    mac = parts[13].lower()
    return SajWifi(
        signal=signal if signal is not None and -120 <= signal < 0 else None,
        mac=mac if _MAC.fullmatch(mac) else None,
    )


def parse_faults(raw: str) -> list[SajFault]:
    """Parse the answer of log.php. The newest fault goes first."""
    text = raw.strip()
    if text == "n":
        return []
    index, *entries = text.split(";")
    if not index.isdecimal() or not entries:
        raise SajResponseError("The fault log is not valid")

    logged: list[tuple[datetime, set[int]]] = []
    for entry in entries:
        if (match := _LOG_ENTRY.fullmatch(entry)) is None:
            raise SajResponseError("The fault log has an entry that is not valid")
        time, *words = match.groups()
        # Entries with an impossible date cannot be placed in time: skip them.
        with suppress(ValueError):
            logged.append((datetime.fromisoformat(time), decode_codes(map(int, words))))

    groups: list[list[tuple[datetime, set[int]]]] = []
    for item in sorted(logged, key=itemgetter(0)):
        if groups and item[0] - groups[-1][-1][0] <= SAME_FAULT:
            groups[-1].append(item)
        else:
            groups.append([item])
    return [
        SajFault(
            time=group[0][0],
            codes=tuple(sorted({code for _, codes in group for code in codes})),
        )
        for group in reversed(groups)
    ]


def _add_solar_power(values: dict[str, float]) -> None:
    """Add the power of each solar input, and of all of them."""
    inputs = 0
    powers: list[float] = []
    for pv in (1, 2, 3):
        voltage = values.get(f"pv{pv}_voltage")
        current = values.get(f"pv{pv}_current")
        if voltage is None and current is None:
            continue
        inputs += 1
        if voltage is not None and current is not None:
            power = values[f"pv{pv}_power"] = round(voltage * current, 1)
            powers.append(power)
    # Without one of the inputs, the sum would look like a drop in the production.
    if powers and len(powers) == inputs:
        values["total_pv_power"] = round(sum(powers), 1)


def _split(raw: str, count: int) -> list[str]:
    """Split an answer that must have an exact number of fields."""
    parts = [part.strip() for part in raw.split(",")]
    if len(parts) != count:
        # Do not show the answer: it may hold private data.
        raise SajResponseError(f"Expected {count} fields, got {len(parts)}")
    return parts


def _to_int(text: str) -> int | None:
    """Return the number, or None if it is not one."""
    return int(text) if _NUMBER.fullmatch(text) else None


def _to_version(text: str) -> str | None:
    """Return a firmware version: 1030 is 1.030."""
    number = _to_int(text)
    return None if number is None else f"{number / 1000:.3f}"
