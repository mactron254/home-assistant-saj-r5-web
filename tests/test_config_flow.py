"""Tests for adding the inverter and changing its address or its credentials."""

from collections.abc import Callable
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.saj_local_web.const import DOMAIN
from homeassistant.config_entries import (
    SOURCE_DHCP,
    SOURCE_REAUTH,
    SOURCE_USER,
    ConfigEntryState,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .common import (
    HOST,
    INFO,
    MAC,
    NEW_HOST,
    OTHER_SERIAL_NUMBER,
    SERIAL_NUMBER,
    STATUS,
    MockInverter,
    poll,
    replace_fields,
    setup_entry,
)

TEXTS = json.loads(
    (
        Path(__file__).parents[1]
        / "custom_components"
        / DOMAIN
        / "translations"
        / "en.json"
    ).read_text()
)["config"]

CREDENTIALS = {CONF_USERNAME: "user", CONF_PASSWORD: "secret"}
AUTHORIZATION = "Basic dXNlcjpzZWNyZXQ="


def checked(result: ConfigFlowResult) -> ConfigFlowResult:
    """Return the result, once checked that all that the user sees has a text."""
    if result["type"] is FlowResultType.FORM:
        texts = TEXTS["step"][result["step_id"]]
        assert result["data_schema"] is not None
        fields = {str(field) for field in result["data_schema"].schema}
        assert texts["data"].keys() == fields
        assert texts["data_description"].keys() == fields
        assert result["errors"] is not None
        assert set(result["errors"].values()) <= TEXTS["error"].keys()
    elif result.get("translation_domain") != HOMEASSISTANT_DOMAIN:
        assert result["type"] is FlowResultType.CREATE_ENTRY or (
            result["reason"] in TEXTS["abort"]
        )
    return result


async def start(hass: HomeAssistant) -> ConfigFlowResult:
    """Start to add an inverter."""
    result = checked(
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}
    return result


async def fill(
    hass: HomeAssistant, result: ConfigFlowResult, user_input: dict[str, str]
) -> ConfigFlowResult:
    """Send a form."""
    result = checked(
        await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    return result


def suggested(result: ConfigFlowResult) -> dict[str, Any]:
    """Return what the form is already filled with."""
    assert result["data_schema"] is not None
    return {
        str(field): field.description["suggested_value"]
        for field in result["data_schema"].schema
        if field.description
    }


def turn_off(inverter: MockInverter) -> None:
    """Turn off the inverter."""
    inverter.awake = False


def change_page(page: str, answer: str | int) -> Callable[[MockInverter], None]:
    """Make the inverter give another answer in one of its pages."""

    def change(inverter: MockInverter) -> None:
        inverter.pages[page] = answer

    return change


PROBLEMS = pytest.mark.parametrize(
    ("cause", "error"),
    [
        pytest.param(turn_off, "cannot_connect", id="turned off"),
        pytest.param(change_page(INFO, 404), "invalid_response", id="not found"),
        pytest.param(change_page(INFO, 500), "invalid_response", id="server error"),
        pytest.param(
            change_page(INFO, "<html></html>"), "invalid_response", id="another device"
        ),
        pytest.param(
            change_page(STATUS, "3,1987"), "invalid_response", id="no live values"
        ),
    ],
)


@pytest.fixture
def repair(mock_inverter: MockInverter) -> Callable[[], None]:
    """Return a function that leaves the inverter as it was at first."""
    pages = dict(mock_inverter.pages)

    def do_repair() -> None:
        mock_inverter.awake = True
        mock_inverter.pages |= pages

    return do_repair


@pytest.fixture
async def running(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> MockConfigEntry:
    """Return the config entry of an inverter that is already configured."""
    await setup_entry(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    mock_inverter.requests.clear()
    return mock_config_entry


@pytest.mark.parametrize("host", [HOST, f" http://{HOST}/ ", f"{HOST}:80"])
async def test_user(
    hass: HomeAssistant, mock_inverter: MockInverter, host: str
) -> None:
    """Only the address is needed, written in any way."""
    result = await fill(hass, await start(hass), {CONF_HOST: host})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "SAJ R5"
    assert result["data"] == {CONF_HOST: HOST}
    entry = result["result"]
    assert entry.unique_id == SERIAL_NUMBER
    assert entry.version == 2
    assert entry.state is ConfigEntryState.LOADED


@PROBLEMS
async def test_user_errors(
    hass: HomeAssistant,
    mock_inverter: MockInverter,
    repair: Callable[[], None],
    cause: Callable[[MockInverter], None],
    error: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A known problem has its text, writes nothing in the log and can be solved."""
    cause(mock_inverter)
    result = await fill(hass, await start(hass), {CONF_HOST: HOST})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}
    assert suggested(result) == {CONF_HOST: HOST}
    assert not [
        record for record in caplog.records if record.name.endswith("config_flow")
    ]

    repair()
    result = await fill(hass, result, {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("host", ["", "http://", "not valid", f"{HOST}:port"])
async def test_user_invalid_host(
    hass: HomeAssistant, mock_inverter: MockInverter, host: str
) -> None:
    """An address that is not valid is not even tried."""
    result = await fill(hass, await start(hass), {CONF_HOST: host})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HOST: "invalid_host"}
    assert mock_inverter.requests == []

    result = await fill(hass, result, {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_unexpected_error(
    hass: HomeAssistant,
    mock_inverter: MockInverter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Only an unexpected error is written in the log."""
    result = await start(hass)
    with patch(
        "custom_components.saj_local_web.config_flow.SajClient.get_info",
        side_effect=RuntimeError("Boom"),
    ):
        result = await fill(hass, result, {CONF_HOST: HOST})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}
    assert "RuntimeError: Boom" in caplog.text

    result = await fill(hass, result, {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_credentials(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_inverter: MockInverter,
    repair: Callable[[], None],
) -> None:
    """The credentials are asked for only if the inverter wants them."""
    mock_inverter.pages[INFO] = 401
    result = await fill(hass, await start(hass), {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "credentials"
    assert result["errors"] == {}
    assert result["description_placeholders"] == {"host": HOST}

    # Wrong password.
    result = await fill(hass, result, {CONF_USERNAME: "user", CONF_PASSWORD: "bad"})
    assert result["step_id"] == "credentials"
    assert result["errors"] == {"base": "invalid_auth"}
    # The password never goes back to the browser.
    assert suggested(result) == {CONF_USERNAME: "user"}

    # Username that HTTP does not allow.
    mock_inverter.requests.clear()
    result = await fill(hass, result, {CONF_USERNAME: "us:er", CONF_PASSWORD: "secret"})
    assert result["errors"] == {CONF_USERNAME: "invalid_username"}
    assert mock_inverter.requests == []

    # The inverter turns itself off in the meantime.
    mock_inverter.awake = False
    result = await fill(hass, result, CREDENTIALS)
    assert result["errors"] == {"base": "cannot_connect"}

    repair()
    result = await fill(hass, result, CREDENTIALS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HOST: HOST, **CREDENTIALS}
    assert result["result"].unique_id == SERIAL_NUMBER
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == AUTHORIZATION


async def test_user_already_configured(
    hass: HomeAssistant, running: MockConfigEntry, mock_inverter: MockInverter
) -> None:
    """The same inverter cannot be added twice."""
    result = await fill(hass, await start(hass), {CONF_HOST: HOST})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [running]
    assert running.data == {CONF_HOST: HOST}


async def test_user_already_configured_with_another_address(
    hass: HomeAssistant, running: MockConfigEntry, mock_inverter: MockInverter
) -> None:
    """Adding again an inverter that has changed its address is enough to fix it."""
    result = await fill(hass, await start(hass), {CONF_HOST: NEW_HOST})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [running]
    assert running.data == {CONF_HOST: NEW_HOST}
    assert running.state is ConfigEntryState.LOADED


async def test_two_inverters(
    hass: HomeAssistant,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    info_csv: str,
) -> None:
    """Another inverter is another entry."""
    mock_inverter.pages[INFO] = replace_fields(info_csv, {0: OTHER_SERIAL_NUMBER})

    result = await fill(hass, await start(hass), {CONF_HOST: NEW_HOST})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == OTHER_SERIAL_NUMBER
    assert running.data == {CONF_HOST: HOST}


async def test_reconfigure(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    info_csv: str,
) -> None:
    """The way out when the router has given the address to another inverter."""
    mock_inverter.pages[INFO] = replace_fields(info_csv, {0: OTHER_SERIAL_NUMBER})
    await setup_entry(hass, mock_config_entry)
    assert mock_config_entry.error_reason_translation_key == "wrong_inverter"
    assert len(issue_registry.issues) == 1

    result = checked(await mock_config_entry.start_reconfigure_flow(hass))
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert suggested(result) == {CONF_HOST: HOST}

    mock_inverter.pages[INFO] = info_csv
    result = await fill(hass, result, {CONF_HOST: f"http://{NEW_HOST}/"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data == {CONF_HOST: NEW_HOST}
    assert mock_config_entry.unique_id == SERIAL_NUMBER
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_inverter.host == NEW_HOST
    assert not issue_registry.issues


async def test_reconfigure_another_inverter(
    hass: HomeAssistant,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    info_csv: str,
) -> None:
    """The entry cannot be given to another inverter."""
    result = checked(await running.start_reconfigure_flow(hass))
    mock_inverter.pages[INFO] = replace_fields(info_csv, {0: OTHER_SERIAL_NUMBER})
    result = await fill(hass, result, {CONF_HOST: NEW_HOST})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert running.data == {CONF_HOST: HOST}
    assert running.unique_id == SERIAL_NUMBER


@PROBLEMS
async def test_reconfigure_errors(
    hass: HomeAssistant,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    repair: Callable[[], None],
    cause: Callable[[MockInverter], None],
    error: str,
) -> None:
    """Nothing is saved until the inverter answers."""
    result = checked(await running.start_reconfigure_flow(hass))
    cause(mock_inverter)
    result = await fill(hass, result, {CONF_HOST: NEW_HOST})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"base": error}
    assert suggested(result) == {CONF_HOST: NEW_HOST}
    assert running.data == {CONF_HOST: HOST}

    repair()
    result = await fill(hass, result, {CONF_HOST: NEW_HOST})
    assert result["reason"] == "reconfigure_successful"
    assert running.data == {CONF_HOST: NEW_HOST}


async def test_reconfigure_with_credentials(
    hass: HomeAssistant,
    running: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    mock_inverter: MockInverter,
    repair: Callable[[], None],
) -> None:
    """The saved credentials are kept, and asked for again if they are not good."""
    result = checked(await running.start_reconfigure_flow(hass))
    mock_inverter.pages[INFO] = 401
    result = await fill(hass, result, {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "credentials"

    repair()
    result = await fill(hass, result, CREDENTIALS)
    assert result["reason"] == "reconfigure_successful"
    assert running.data == {CONF_HOST: HOST, **CREDENTIALS}

    result = checked(await running.start_reconfigure_flow(hass))
    result = await fill(hass, result, {CONF_HOST: NEW_HOST})
    assert result["reason"] == "reconfigure_successful"
    assert running.data == {CONF_HOST: NEW_HOST, **CREDENTIALS}
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == AUTHORIZATION


async def test_reauth(
    hass: HomeAssistant,
    running: MockConfigEntry,
    noon: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
    repair: Callable[[], None],
) -> None:
    """A rejection asks the user for the credentials, until they are good."""
    mock_inverter.pages[STATUS] = 401
    await poll(hass, noon)
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH
    assert flow["step_id"] == "credentials"

    result = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert checked(result)["errors"] == {}
    placeholders = result["description_placeholders"]
    assert placeholders is not None
    assert placeholders["host"] == HOST

    # Wrong password.
    result = await fill(hass, result, {CONF_USERNAME: "user", CONF_PASSWORD: "bad"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    # By night there is no way to know if they are good.
    mock_inverter.awake = False
    result = await fill(hass, result, CREDENTIALS)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert running.data == {CONF_HOST: HOST}

    repair()
    result = await fill(hass, result, CREDENTIALS)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert running.data == {CONF_HOST: HOST, **CREDENTIALS}
    assert running.state is ConfigEntryState.LOADED

    # It is asked again, which stops with a rejection.
    mock_inverter.requests.clear()
    await poll(hass, noon)
    assert STATUS in mock_inverter.requests


async def test_reauth_another_inverter(
    hass: HomeAssistant,
    running: MockConfigEntry,
    mock_inverter: MockInverter,
    info_csv: str,
) -> None:
    """The credentials of another inverter are not saved."""
    result = checked(await running.start_reauth_flow(hass))
    mock_inverter.pages[INFO] = replace_fields(info_csv, {0: OTHER_SERIAL_NUMBER})
    result = await fill(hass, result, CREDENTIALS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert running.data == {CONF_HOST: HOST}


async def announce(hass: HomeAssistant, ip: str, mac: str) -> ConfigFlowResult:
    """Tell the integration that the router has given an address to a device."""
    result = checked(
        await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(
                ip=ip, hostname="espressif", macaddress=mac.replace(":", "")
            ),
        )
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["type"] is FlowResultType.ABORT
    return result


@pytest.mark.parametrize(
    ("ip", "mac", "reason", "host", "requests"),
    [
        pytest.param(
            NEW_HOST, MAC, "already_configured", NEW_HOST, [INFO, STATUS], id="new"
        ),
        pytest.param(HOST, MAC, "already_configured", HOST, [], id="same address"),
        pytest.param(
            NEW_HOST, "02:00:00:00:00:99", "no_devices_found", HOST, [], id="unknown"
        ),
    ],
)
async def test_dhcp(
    hass: HomeAssistant,
    running: MockConfigEntry,
    noon: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
    ip: str,
    mac: str,
    reason: str,
    host: str,
    requests: list[str],
) -> None:
    """Home Assistant follows the inverter, known by its MAC, to its new address."""
    # The MAC address is read a bit later than the rest.
    await poll(hass, noon)
    mock_inverter.requests.clear()

    result = await announce(hass, ip, mac)

    assert result["reason"] == reason
    assert running.data == {CONF_HOST: host}
    assert running.state is ConfigEntryState.LOADED
    assert mock_inverter.requests == requests
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_dhcp_after_a_failed_start(
    hass: HomeAssistant,
    running: MockConfigEntry,
    noon: FrozenDateTimeFactory,
    mock_inverter: MockInverter,
) -> None:
    """An inverter that has just come back is read at once."""
    await poll(hass, noon)
    mock_inverter.awake = False
    await hass.config_entries.async_reload(running.entry_id)
    assert running.error_reason_translation_key == "cannot_connect"

    mock_inverter.awake = True
    await announce(hass, HOST, MAC)

    assert running.state is ConfigEntryState.LOADED
