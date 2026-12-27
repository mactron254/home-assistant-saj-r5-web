"""Tests for the parsing of the answers."""

from datetime import datetime

import pytest

from custom_components.saj_local_web.exceptions import SajResponseError
from custom_components.saj_local_web.faults import FaultCategory
from custom_components.saj_local_web.models import (
    RunningState,
    SajFault,
    SajInfo,
    SajWifi,
    parse_faults,
    parse_info,
    parse_status,
    parse_wifi,
)

from .common import fault_log, replace_fields

HTML_PAGE = "<html><head><title>Login</title></head><body>a, b, c</body></html>"


def test_status(status_csv: str) -> None:
    """Every value has its scale, and the channels that do not exist are left out."""
    status = parse_status(status_csv)

    assert status.running_state is RunningState.NORMAL
    assert status.values == {
        "total_generated": 19877.09,
        "total_running_time": 17266.8,
        "today_generated": 0.5,
        "today_running_time": 2.1,
        "pv1_voltage": 206.3,
        "pv1_current": 3.66,
        "pv1_power": 755.1,
        "pv2_voltage": 209.9,
        "pv2_current": 1.25,
        "pv2_power": 262.4,
        "total_pv_power": 1017.5,
        "grid_connected_power": 993,
        "grid_connected_frequency": 49.99,
        "line1_voltage": 236.5,
        "line1_current": 1.67,
        "line2_voltage": 244.2,
        "line2_current": 1.67,
        "line3_voltage": 239.2,
        "line3_current": 1.69,
        "bus_voltage": 659.2,
        "device_temperature": 30.4,
        "co2_emission_reduction": 15603.5,
    }


def test_status_with_every_channel(status_csv: str) -> None:
    """Each channel is read from its own field."""
    raw = replace_fields(status_csv, {i: str(100 + i) for i in range(5, 23)})

    values = parse_status(raw).values

    assert [values[f"pv{pv}_voltage"] for pv in (1, 2, 3)] == [10.5, 10.7, 10.9]
    assert [values[f"pv{pv}_current"] for pv in (1, 2, 3)] == [1.06, 1.08, 1.1]
    assert [
        values[f"pv{pv}_strcurr{string}"] for pv in (1, 2, 3) for string in range(1, 5)
    ] == [(100 + i) / 100 for i in range(11, 23)]
    assert values["pv3_power"] == 12.0
    assert values["total_pv_power"] == 34.7  # 11.1 + 11.6 + 12.0


@pytest.mark.parametrize(
    ("fields", "total"),
    [
        pytest.param({}, 1017.5, id="two inputs"),
        pytest.param({7: "65535", 8: "65535"}, 755.1, id="only the first one"),
        pytest.param({5: "65535", 6: "65535"}, 262.4, id="only the second one"),
        pytest.param({6: "0", 8: "0"}, 0, id="no current"),
        pytest.param(dict.fromkeys(range(5, 9), "65535"), None, id="no inputs"),
        pytest.param({7: "65535"}, None, id="an input without voltage"),
        pytest.param({8: "65535"}, None, id="an input without current"),
        pytest.param({6: "20001"}, None, id="an input with an impossible current"),
        pytest.param({9: "2000"}, None, id="a third input without current"),
    ],
)
def test_status_total_solar_power(
    status_csv: str, fields: dict[int, str], total: float | None
) -> None:
    """It adds the inputs that there are, and never leaves one of them out."""
    values = parse_status(replace_fields(status_csv, fields)).values

    assert values.get("total_pv_power") == total


@pytest.mark.parametrize(
    ("number", "state"),
    [
        ("0", RunningState.NOT_CONNECTED),
        ("1", RunningState.WAITING),
        ("2", RunningState.NORMAL),
        ("3", RunningState.ERROR),
        ("4", RunningState.UPGRADING),
        ("5", None),
        ("-1", None),
    ],
)
def test_status_running_state(
    status_csv: str, number: str, state: RunningState | None
) -> None:
    """An unknown state does not discard the rest of the values."""
    status = parse_status(replace_fields(status_csv, {34: number}))

    assert status.running_state is state
    assert status.values["grid_connected_power"] == 993


@pytest.mark.parametrize(
    ("index", "text", "key"),
    [
        (1, "-1", "total_generated"),
        (3, "150001", "today_generated"),
        (3, "65535", "today_generated"),
        (4, "241", "today_running_time"),
        (5, "15001", "pv1_voltage"),
        (6, "20001", "pv1_current"),
        (23, "60001", "grid_connected_power"),
        (23, "", "grid_connected_power"),
        (23, "N/A", "grid_connected_power"),
        (23, "9_93", "grid_connected_power"),
        (23, "9" * 400, "grid_connected_power"),  # Too long even for Python
        (24, "7001", "grid_connected_frequency"),
        (25, "5001", "line1_voltage"),
        (32, "1501", "device_temperature"),
        (32, "-401", "device_temperature"),
    ],
)
def test_status_leaves_out_impossible_values(
    status_csv: str, index: int, text: str, key: str
) -> None:
    """Only the value that makes no sense is left out."""
    expected = parse_status(status_csv).values
    del expected[key]
    if key.startswith("pv1"):
        del expected["pv1_power"]
        del expected["total_pv_power"]

    assert parse_status(replace_fields(status_csv, {index: text})).values == expected


def test_status_accepts_temperatures_below_zero(status_csv: str) -> None:
    """The temperature is the only value that may be negative."""
    values = parse_status(replace_fields(status_csv, {32: "-55"})).values

    assert values["device_temperature"] == -5.5


@pytest.mark.parametrize(
    "fields",
    [
        {1: "49"},  # Total energy lower than the 0.50 kWh of today
        {2: "20"},  # Total hours lower than the 2.1 h of today
        {1: "0", 2: "0"},
    ],
)
def test_status_today_greater_than_total(
    status_csv: str, fields: dict[int, str]
) -> None:
    """What was done today cannot exceed the total: nothing in the answer is safe."""
    with pytest.raises(SajResponseError, match="greater than"):
        parse_status(replace_fields(status_csv, fields))


def test_status_first_day(status_csv: str) -> None:
    """On the first day today and the total are the same."""
    raw = replace_fields(status_csv, {1: "50", 2: "21", 3: "50", 4: "21"})

    assert parse_status(raw).values["today_generated"] == 0.5


@pytest.mark.parametrize("raw", ["", "n", "e", HTML_PAGE, "3," * 34 + HTML_PAGE])
def test_status_that_is_not_one(raw: str) -> None:
    """Whatever is not a status answer is an error."""
    with pytest.raises(SajResponseError):
        parse_status(raw)


def test_status_cut_or_with_other_fields(status_csv: str) -> None:
    """The inverter does not announce the length, so any cut must be noticed."""
    raw = status_csv.strip()

    for length in range(len(raw)):
        with pytest.raises(SajResponseError):
            parse_status(raw[:length])
    with pytest.raises(SajResponseError, match="Expected 35 fields, got 36"):
        parse_status(f"{raw},0")


def test_info(info_csv: str) -> None:
    """The identity has the serial number, the model and the firmware versions."""
    assert parse_info(replace_fields(info_csv, {8: "3064"})) == SajInfo(
        serial_number="R5X0000J0000X00001",
        model="R5",
        display_firmware="1.030",
        master_firmware="3.063",
        slave_firmware="3.064",
        wifi_firmware="0.991",
    )


@pytest.mark.parametrize(
    ("fields", "model"),
    [
        ({2: "21", 3: "1F40"}, "Suntrio Plus 8K"),
        ({2: "11", 3: "0bb8"}, "Sununo Plus 3K"),
        ({0: "S10000J0000X00001"}, None),
    ],
)
def test_info_model(info_csv: str, fields: dict[int, str], model: str | None) -> None:
    """The model comes from the type, or from the serial number of the R5."""
    assert parse_info(replace_fields(info_csv, fields)).model == model


@pytest.mark.parametrize("text", ["", "N/A", "9" * 400])
def test_info_without_firmware(info_csv: str, text: str) -> None:
    """A firmware version that is not a number is unknown."""
    assert parse_info(replace_fields(info_csv, {6: text})).display_firmware is None


@pytest.mark.parametrize(
    "raw", ["", "n", HTML_PAGE, HTML_PAGE + "," * 13, "R5X0000J0000X00001"]
)
def test_info_that_is_not_one(raw: str) -> None:
    """A page that is not the identity never gives a serial number."""
    with pytest.raises(SajResponseError):
        parse_info(raw)


@pytest.mark.parametrize("serial_number", ["", "R5X", "R5X0000J 000X00001", "<html>"])
def test_info_with_a_wrong_serial_number(info_csv: str, serial_number: str) -> None:
    """The serial number identifies the inverter, so it must look like one."""
    with pytest.raises(SajResponseError, match="serial number"):
        parse_info(replace_fields(info_csv, {0: serial_number}))


def test_wifi(wifi_csv: str) -> None:
    """Only the signal and the MAC of the inverter are kept."""
    wifi = parse_wifi(wifi_csv)

    assert wifi == SajWifi(signal=-62, mac="02:00:00:00:00:02")
    assert "Test" not in repr(wifi)


@pytest.mark.parametrize("signal", ["", "N/A", "0", "31", "-121"])
def test_wifi_without_signal(wifi_csv: str, signal: str) -> None:
    """A signal that makes no sense is unknown."""
    assert parse_wifi(replace_fields(wifi_csv, {3: signal})).signal is None


@pytest.mark.parametrize(
    ("text", "mac"),
    [
        ("0A:00:00:00:00:0B", "0a:00:00:00:00:0b"),
        ("", None),
        ("0a0000000b", None),
        ("0a:00:00:00:00", None),
    ],
)
def test_wifi_mac(wifi_csv: str, text: str, mac: str | None) -> None:
    """The MAC is given in lower case, and only if it is one."""
    assert parse_wifi(replace_fields(wifi_csv, {13: text})).mac == mac


def test_errors_do_not_show_the_answer(wifi_csv: str) -> None:
    """The answers hold private data that must not reach the log."""
    with pytest.raises(SajResponseError) as error:
        parse_wifi(f"{wifi_csv.strip()},0")

    assert "Test" not in str(error.value)


def test_faults(log_csv: str) -> None:
    """Entries logged twice are one fault, and the newest fault goes first."""
    outage = (24, 25, 26, 73, 74, 75)
    faults = parse_faults(log_csv)

    assert faults == [
        SajFault(time=datetime(2026, 11, 28, 16, 22, 25), codes=(11,)),
        SajFault(time=datetime(2026, 11, 28, 16, 7, 17), codes=(11,)),
        SajFault(time=datetime(2026, 11, 28, 14, 35, 53), codes=outage),
        SajFault(time=datetime(2026, 11, 3, 10, 2, 59), codes=outage),
        SajFault(time=datetime(2026, 10, 7, 11, 39, 7), codes=(10, 12, 14, 62, 64, 66)),
        SajFault(time=datetime(2026, 10, 3, 13, 51, 46), codes=(73, 74, 75)),
        SajFault(time=datetime(2026, 10, 3, 13, 50, 7), codes=(10, 12, 14, *outage)),
    ]
    assert [fault.category for fault in faults] == [
        FaultCategory.GRID_VOLTAGE,
        FaultCategory.GRID_VOLTAGE,
        FaultCategory.GRID_OUTAGE,
        FaultCategory.GRID_OUTAGE,
        FaultCategory.GRID_VOLTAGE,
        FaultCategory.GRID_OUTAGE,
        FaultCategory.GRID_OUTAGE,
    ]


@pytest.mark.parametrize(
    ("second", "count"), [("10:00:01", 1), ("10:01:00", 1), ("10:01:01", 2)]
)
def test_faults_joins_up_to_one_minute(second: str, count: int) -> None:
    """Only entries one minute apart or less are the same fault."""
    raw = f"0;2026-10-03 {second},0,1,0;2026-10-03 10:00:00,0,2,0"

    assert len(parse_faults(raw)) == count


def test_faults_keeps_its_time_when_a_duplicate_appears_later() -> None:
    """Reading between the two entries does not turn one fault into two."""
    first = "2026-10-03 10:00:00,0,1,0"

    before = parse_faults(f"0;{first}")
    after = parse_faults(f"0;2026-10-03 10:00:01,0,2,0;{first}")

    assert before[0].time == after[0].time
    assert after[0].codes == (1, 2)


def test_faults_skips_impossible_dates() -> None:
    """An entry saved with the clock not set does not hide the rest."""
    raw = "0;2026-10-03 10:00:00,0,1,0;2000-00-00 00:00:00,0,2,0"

    assert [fault.codes for fault in parse_faults(raw)] == [(1,)]


@pytest.mark.parametrize("raw", ["n", "n\n"])
def test_faults_empty(raw: str) -> None:
    """The inverter answers n when there are no faults."""
    assert parse_faults(raw) == []


@pytest.mark.parametrize(
    "raw",
    ["", "e", "0", "0;", HTML_PAGE, "x;2026-10-03 10:00:00,0,1,0", "0;2026-10-03 1"],
)
def test_faults_that_are_not_valid(raw: str) -> None:
    """An error, a page or a cut answer is not an empty log."""
    with pytest.raises(SajResponseError):
        parse_faults(raw)


def test_answer_with_another_page(
    status_csv: str, info_csv: str, wifi_csv: str, log_csv: str
) -> None:
    """The inverter sometimes answers with a page that was not the one asked for."""
    parsers = {
        parse_status: status_csv,
        parse_info: info_csv,
        parse_wifi: wifi_csv,
        parse_faults: log_csv,
    }
    # With five faults, the log has as many commas as the page of the serial number.
    five_faults = fault_log(*(f"2026-11-0{day} 10:00:00" for day in range(1, 6)))
    assert five_faults.count(",") == info_csv.count(",")

    for parse, own in parsers.items():
        parse(own)
        others = [page for page in parsers.values() if page != own]
        if parse is not parse_faults:
            others.append(five_faults)
        for page in others:
            with pytest.raises(SajResponseError):
                parse(page)
