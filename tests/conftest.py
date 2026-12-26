"""Shared fixtures: anonymous answers of a real inverter, and its config entry."""

from pathlib import Path
import re

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.saj_local_web.const import DOMAIN
from homeassistant.const import CONF_HOST

from .common import HOST, NEW_HOST, NOON, SERIAL_NUMBER, MockInverter

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Keep out of the project what Home Assistant writes, as its blueprints."""
    return hass_tmp_config_dir


@pytest.fixture
def status_csv() -> str:
    """Return an answer of status/status.php."""
    return (FIXTURES / "status.csv").read_text()


@pytest.fixture
def info_csv() -> str:
    """Return an answer of info.php."""
    return (FIXTURES / "info.csv").read_text()


@pytest.fixture
def wifi_csv() -> str:
    """Return an answer of wifi.php."""
    return (FIXTURES / "wifi.csv").read_text()


@pytest.fixture
def log_csv() -> str:
    """Return an answer of log.php."""
    return (FIXTURES / "log.csv").read_text()


@pytest.fixture
def noon(freezer: FrozenDateTimeFactory) -> FrozenDateTimeFactory:
    """Stop the clock at noon."""
    freezer.move_to(NOON)
    return freezer


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return the config entry of the inverter."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="SAJ R5",
        unique_id=SERIAL_NUMBER,
        version=2,
        data={CONF_HOST: HOST},
    )


@pytest.fixture
def mock_inverter(
    aioclient_mock: AiohttpClientMocker,
    status_csv: str,
    info_csv: str,
    wifi_csv: str,
    log_csv: str,
) -> MockInverter:
    """Return the inverter that Home Assistant finds in the network."""
    inverter = MockInverter(status_csv, info_csv, wifi_csv, log_csv)
    aioclient_mock.get(
        re.compile(f"^http://({re.escape(HOST)}|{re.escape(NEW_HOST)})/"),
        side_effect=inverter.answer,
    )
    return inverter
