"""Helpers shared by the tests."""

from datetime import datetime
from zoneinfo import ZoneInfo

from aiohttp import ClientConnectionError
from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse
from yarl import URL

from custom_components.saj_local_web.const import DOMAIN
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

HOST = "192.0.2.10"
# Another address where the same inverter answers.
NEW_HOST = "192.0.2.20"
SERIAL_NUMBER = "R5X0000J0000X00001"
OTHER_SERIAL_NUMBER = "R5X0000J0000X00002"
MAC = "02:00:00:00:00:02"

STATUS = "/status/status.php"
INFO = "/info.php"
WIFI = "/wifi.php"
LOG = "/log.php?p=1"

# Home Assistant is in San Diego during its tests.
_TIME_ZONE = ZoneInfo("US/Pacific")

NOON = datetime(2026, 6, 15, 12, 0, tzinfo=_TIME_ZONE)
SUN_JUST_HIGH = datetime(2026, 6, 15, 19, 0, tzinfo=_TIME_ZONE)  # 10.4 degrees
SUN_JUST_LOW = datetime(2026, 6, 15, 19, 5, tzinfo=_TIME_ZONE)  # 9.4 degrees
NIGHT = datetime(2026, 6, 15, 23, 0, tzinfo=_TIME_ZONE)
NEXT_DAWN = datetime(2026, 6, 16, 6, 30, tzinfo=_TIME_ZONE)  # 8.7 degrees
NEXT_MORNING = datetime(2026, 6, 16, 9, 0, tzinfo=_TIME_ZONE)

# Number that the inverter gives to what it does not have.
MISSING = 65535

_STATUS_FIELDS = {
    "total_generated": 1,
    "total_running_time": 2,
    "today_generated": 3,
    "today_running_time": 4,
    "pv1_voltage": 5,
    "pv1_current": 6,
    "pv2_voltage": 7,
    "pv2_current": 8,
    "pv3_voltage": 9,
    "pv3_current": 10,
    **{
        f"pv{pv}_strcurr{string}": 6 + 4 * pv + string
        for pv in (1, 2, 3)
        for string in (1, 2, 3, 4)
    },
    "grid_connected_power": 23,
    "grid_connected_frequency": 24,
    "line1_voltage": 25,
    "line1_current": 26,
    "line2_voltage": 27,
    "line2_current": 28,
    "line3_voltage": 29,
    "line3_current": 30,
    "bus_voltage": 31,
    "device_temperature": 32,
    "co2_emission_reduction": 33,
    "running_state": 34,
}


def replace_fields(raw: str, fields: dict[int, str]) -> str:
    """Return an answer with some of its fields changed."""
    parts = raw.strip().split(",")
    for index, value in fields.items():
        parts[index] = value
    return ",".join(parts)


def fault_log(*times: str) -> str:
    """Return the page of a log with grid cuts, the newest first."""
    return "0;" + ";".join(f"{time},0,58720256,0" for time in times)


def get_state(
    hass: HomeAssistant, key: str, platform: Platform = Platform.SENSOR
) -> State | None:
    """Return the state of an entity.

    It is found by its unique ID: the entity_id is another one for the users of the
    first version.
    """
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{SERIAL_NUMBER}_{key}"
    )
    return None if entity_id is None else hass.states.get(entity_id)


class MockInverter:
    """Inverter that answers to the HTTP session of Home Assistant."""

    def __init__(self, status: str, info: str, wifi: str, log: str) -> None:
        """Initialize an inverter that is awake."""
        self.awake = True
        # Text of each page, or the HTTP error it gives.
        self.pages: dict[str, str | int] = {
            STATUS: status,
            INFO: info,
            WIFI: wifi,
            LOG: log,
        }
        self.requests: list[str] = []
        # Address of the last request.
        self.host: str | None = None
        self._status = status

    def set_status(self, **fields: int) -> None:
        """Change some numbers of the status answer, and leave the rest as always."""
        self.pages[STATUS] = replace_fields(
            self._status,
            {_STATUS_FIELDS[key]: str(value) for key, value in fields.items()},
        )

    async def answer(
        self, method: str, url: URL, data: object
    ) -> AiohttpClientMockResponse:
        """Answer a request."""
        self.requests.append(url.path_qs)
        self.host = url.host
        if not self.awake:
            raise ClientConnectionError("No route to host")
        page = self.pages[url.path_qs]
        if isinstance(page, int):
            return AiohttpClientMockResponse(method, url, status=page)
        return AiohttpClientMockResponse(method, url, text=page)


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the config entry."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def poll(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    times: int = 1,
    *,
    seconds: int = 30,
) -> None:
    """Let the time pass until the coordinator has updated some times."""
    for _ in range(times):
        freezer.tick(seconds)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)


async def poll_at(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, moment: datetime
) -> None:
    """Go to a moment, where the coordinator updates once."""
    freezer.move_to(moment)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
