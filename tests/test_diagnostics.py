"""Tests for the diagnostics, which people attach to public reports."""

from http import HTTPStatus
import json
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator
from syrupy.assertion import SnapshotAssertion

from custom_components.saj_local_web.const import DOMAIN
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from .common import (
    HOST,
    INFO,
    MAC,
    OTHER_SERIAL_NUMBER,
    SERIAL_NUMBER,
    STATUS,
    SUN_JUST_LOW,
    MockInverter,
    poll,
    replace_fields,
    setup_entry,
)

USERNAME = "the-owner"
PASSWORD = "the-secret"


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return an entry whose user has put private data even in the title."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"SAJ {SERIAL_NUMBER} {HOST} {MAC}",
        unique_id=SERIAL_NUMBER,
        version=2,
        data={CONF_HOST: HOST, CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
    )


@pytest.fixture
def dusk(freezer: FrozenDateTimeFactory) -> FrozenDateTimeFactory:
    """Stop the clock when the inverter has just turned itself off."""
    freezer.move_to(SUN_JUST_LOW)
    return freezer


async def download(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, entry: MockConfigEntry
) -> dict[str, Any]:
    """Return the diagnostics, after looking for private data in the whole file."""
    assert await async_setup_component(hass, "diagnostics", {})
    client = await hass_client()
    response = await client.get(f"/api/diagnostics/config_entry/{entry.entry_id}")
    assert response.status == HTTPStatus.OK
    text = await response.text()

    file = f"{response.headers} {text}".lower()
    for private in (
        HOST,
        USERNAME,
        PASSWORD,
        SERIAL_NUMBER,
        OTHER_SERIAL_NUMBER,
        MAC,
        "Test%20Network",
    ):
        assert private.lower() not in file

    data: dict[str, Any] = json.loads(text)["data"]
    return data


# The clock goes before the client, whose access token has the time.


async def test_awake(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    hass_client: ClientSessionGenerator,
    snapshot: SnapshotAssertion,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """It has all that the inverter said, without saying which one it is."""
    await setup_entry(hass, mock_config_entry)
    await poll(hass, noon)

    assert await download(hass, hass_client, mock_config_entry) == snapshot


async def test_asleep_since_the_start(
    hass: HomeAssistant,
    dusk: FrozenDateTimeFactory,
    hass_client: ClientSessionGenerator,
    snapshot: SnapshotAssertion,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """At night, before the first answer, there is less to tell, but it works."""
    mock_inverter.awake = False
    await setup_entry(hass, mock_config_entry)

    assert await download(hass, hass_client, mock_config_entry) == snapshot


@pytest.mark.parametrize(
    ("page", "answer", "expected"),
    [
        pytest.param(
            STATUS,
            f"{SERIAL_NUMBER},{HOST}",
            {
                "type": "UpdateFailed",
                "reason": "invalid_response",
                "detail": "Expected 35 fields, got 2",
            },
            id="answer that is not valid",
        ),
        pytest.param(
            STATUS,
            401,
            {
                "type": "ConfigEntryAuthFailed",
                "reason": "auth_failed",
                "detail": "The inverter rejects the credentials",
            },
            id="credentials",
        ),
        pytest.param(
            INFO,
            None,
            {"type": "UpdateFailed", "reason": "wrong_inverter", "detail": None},
            id="another inverter",
        ),
    ],
)
async def test_last_error(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    info_csv: str,
    page: str,
    answer: str | int | None,
    expected: dict[str, str | None],
) -> None:
    """It explains what fails, also with the notice of another inverter open."""
    await setup_entry(hass, mock_config_entry)
    # After a silence it is identified again.
    mock_inverter.awake = False
    await poll(hass, noon)
    mock_inverter.awake = True
    mock_inverter.pages[page] = (
        replace_fields(info_csv, {0: OTHER_SERIAL_NUMBER}) if answer is None else answer
    )
    await poll(hass, noon, 3)

    data = await download(hass, hass_client, mock_config_entry)

    assert data["last_update_success"] is False
    assert data["last_error"] == expected


async def test_other_errors(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
) -> None:
    """An error that nobody expected may say anything, so only its type is shown."""
    await setup_entry(hass, mock_config_entry)
    mock_config_entry.runtime_data.async_set_update_error(ValueError(f"Bad {HOST}"))

    data = await download(hass, hass_client, mock_config_entry)

    assert data["last_error"] == {"type": "ValueError", "reason": None, "detail": None}
