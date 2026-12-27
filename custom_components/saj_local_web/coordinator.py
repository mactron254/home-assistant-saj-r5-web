"""Data update coordinator for the SAJ Local Web integration."""

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import logging
from time import monotonic
from typing import TYPE_CHECKING, TypedDict, override

from astral.sun import elevation

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.sun import get_astral_observer
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
    UpdateFailedUnreachable,
)
from homeassistant.util import dt as dt_util

from .api import SajClient
from .const import DOMAIN, SLEEPING
from .counters import MAX_INCREASE, CounterFilter
from .exceptions import SajAuthError, SajConnectionError, SajError, SajNotFoundError
from .models import SAME_FAULT, SajFault, SajInfo, SajStatus

_LOGGER = logging.getLogger(__name__)

AWAKE_INTERVAL = timedelta(seconds=30)
ASLEEP_INTERVAL = timedelta(minutes=2)
SLOW_INTERVAL = timedelta(minutes=10)

# Failures in a row that keep the last data.
TOLERATED_FAILURES = 2

# With the sun lower than this, in degrees, an inverter that does not answer is asleep.
SLEEP_ELEVATION = 10

# Zero while the inverter sleeps, even the ones of inputs that it does not have.
_POWERS = (
    "grid_connected_power",
    "total_pv_power",
    "pv1_power",
    "pv2_power",
    "pv3_power",
)

type SajConfigEntry = ConfigEntry[SajCoordinator]


@dataclass(frozen=True, slots=True, kw_only=True)
class SajData:
    """What the entities show."""

    running_state: str | None
    values: dict[str, float]
    last_fault: SajFault | None
    # Only the ones found by this update, from old to new.
    new_faults: tuple[SajFault, ...] = ()

    @property
    def sleeping(self) -> bool:
        """Return if the inverter is asleep."""
        return self.running_state == SLEEPING


class _StoredFault(TypedDict):
    """Fault as it is saved."""

    time: str
    codes: list[int]


class _StoredData(TypedDict):
    """What is saved to start while the inverter sleeps."""

    day: str
    counters: dict[str, float]
    fault_log_read: bool
    last_fault: _StoredFault | None


def get_store(hass: HomeAssistant, entry_id: str) -> Store[_StoredData]:
    """Return the store of a config entry."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}")


class SajCoordinator(DataUpdateCoordinator[SajData]):
    """Read the inverter, which turns itself off every night."""

    config_entry: SajConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SajConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=AWAKE_INTERVAL,
            always_update=False,
        )
        if TYPE_CHECKING:
            assert entry.unique_id is not None
        self.serial_number = entry.unique_id
        self.info: SajInfo | None = None
        self._host: str = entry.data[CONF_HOST]
        self._client = SajClient(
            async_get_clientsession(hass),
            self._host,
            entry.data.get(CONF_USERNAME),
            entry.data.get(CONF_PASSWORD),
        )
        self._store = get_store(hass, entry.entry_id)
        self._counters = CounterFilter(dt_util.now().date())
        self._identified = False
        self._failures = 0
        self._slow_tasks_due = 0.0
        self._mac: str | None = None
        self._wifi_signal: int | None = None
        self._fault_log_read = False
        self._last_fault: SajFault | None = None

    @override
    async def _async_setup(self) -> None:
        """Load what was saved, in case the inverter is asleep."""
        self._async_register_device()
        if (stored := await self._store.async_load()) is None:
            return
        self._counters = CounterFilter(
            date.fromisoformat(stored["day"]), stored["counters"]
        )
        self._fault_log_read = stored["fault_log_read"]
        if fault := stored["last_fault"]:
            self._last_fault = SajFault(
                time=datetime.fromisoformat(fault["time"]), codes=tuple(fault["codes"])
            )

    @override
    async def _async_update_data(self) -> SajData:
        """Read the inverter, or decide what its silence means."""
        self._counters.start_day(dt_util.now().date())
        self.update_interval = AWAKE_INTERVAL
        try:
            if not self._identified:
                await self._async_identify()
            status = await self._client.get_status()
        except SajAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
                translation_placeholders={"host": self._host},
            ) from err
        except SajError as err:
            return await self._async_handle_failure(err)

        self._failures = 0
        previous = self.data_or_none
        if previous is not None and previous.sleeping:
            _LOGGER.info("%s is awake", self.name)
        self._counters.update(status)

        new_faults: tuple[SajFault, ...] = ()
        # New faults need someone to receive them: in the first update there are no
        # entities yet, and until Home Assistant has started there are no automations.
        if (
            previous is not None
            and self.hass.state is CoreState.running
            and monotonic() >= self._slow_tasks_due
        ):
            new_faults = await self._async_run_slow_tasks()
        return self._awake_data(status, new_faults)

    def _awake_data(
        self, status: SajStatus, new_faults: tuple[SajFault, ...]
    ) -> SajData:
        """Return the data of a reading, with the counters that can be trusted."""
        values = {
            key: value
            for key, value in status.values.items()
            if key not in MAX_INCREASE
        }
        if self._wifi_signal is not None:
            values["wifi_signal"] = self._wifi_signal
        return SajData(
            running_state=status.running_state,
            values=values | self._counters.values,
            last_fault=self._last_fault,
            new_faults=new_faults,
        )

    async def _async_handle_failure(self, err: SajError) -> SajData:
        """Return the data to show after a failure, or raise if there is none."""
        silent = isinstance(err, SajConnectionError)
        if silent:
            # Whoever answers next may be another inverter with the same address.
            self._identified = False
        self._failures += 1
        previous = self.data_or_none
        asleep = previous is not None and previous.sleeping

        if (
            previous is not None
            and not asleep
            and self.last_update_success
            and self._failures <= TOLERATED_FAILURES
        ):
            _LOGGER.debug("%s: failure %d: %s", self.name, self._failures, err)
            return replace(previous, new_faults=())

        # A wrong answer while it sleeps is the inverter turning on, not awake yet.
        if (silent or asleep) and self._is_sun_low():
            return await self._async_sleep(announce=not asleep)

        if silent:
            raise UpdateFailedUnreachable(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"host": self._host},
            ) from err
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="invalid_response",
            translation_placeholders={"host": self._host},
        ) from err

    async def _async_sleep(self, *, announce: bool) -> SajData:
        """Return the data of an inverter that is asleep."""
        self.update_interval = ASLEEP_INTERVAL
        if announce:
            _LOGGER.info("%s is asleep until there is sun again", self.name)
            await self._async_save()
        return SajData(
            running_state=SLEEPING,
            values=dict.fromkeys(_POWERS, 0) | self._counters.values,
            last_fault=self._last_fault,
        )

    def _is_sun_low(self) -> bool:
        """Return if the sun is too low for the inverter to be on."""
        degrees: float = elevation(get_astral_observer(self.hass), dt_util.utcnow())
        return degrees < SLEEP_ELEVATION

    async def _async_identify(self) -> None:
        """Check that the inverter that answers is the one of the config entry."""
        issue_id = f"wrong_inverter_{self.config_entry.entry_id}"
        try:
            info = await self._client.get_info()
        except SajNotFoundError:
            _LOGGER.debug("%s has no page with its serial number", self.name)
        else:
            if info.serial_number != self.serial_number:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    config_entry_id=self.config_entry.entry_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.ERROR,
                    translation_key="wrong_inverter",
                    translation_placeholders={"name": self.name, "host": self._host},
                )
                raise UpdateFailed(
                    translation_domain=DOMAIN,
                    translation_key="wrong_inverter",
                    translation_placeholders={"host": self._host},
                )
            if info != self.info:
                self.info = info
                self._async_register_device()
        ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        self._identified = True

    async def _async_run_slow_tasks(self) -> tuple[SajFault, ...]:
        """Read what changes little and save. Return the new faults.

        The main data is already good, so nothing here can make the update fail.
        """
        self._slow_tasks_due = monotonic() + SLOW_INTERVAL.total_seconds()
        self._wifi_signal = None
        try:
            wifi = await self._client.get_wifi()
        except SajError as err:
            _LOGGER.debug("%s: the WiFi link cannot be read: %s", self.name, err)
        else:
            self._wifi_signal = wifi.signal
            if wifi.mac is not None and wifi.mac != self._mac:
                self._mac = wifi.mac
                self._async_register_device()

        new_faults: tuple[SajFault, ...] = ()
        try:
            faults = await self._client.get_faults()
        except SajError as err:
            _LOGGER.debug("%s: the fault log cannot be read: %s", self.name, err)
        else:
            new_faults = self._take_faults(faults)
        await self._async_save()
        return new_faults

    def _take_faults(self, faults: list[SajFault]) -> tuple[SajFault, ...]:
        """Keep the last fault of the log and return the new ones, from old to new."""
        last = self._last_fault
        first_time = not self._fault_log_read
        self._fault_log_read = True
        if faults:
            self._last_fault = faults[0]
        if first_time:
            return ()
        # The page may start in the middle of the last fault, which then looks a bit
        # newer. Two different faults are always further apart.
        return tuple(
            fault
            for fault in reversed(faults)
            if last is None or fault.time - last.time > SAME_FAULT
        )

    async def _async_save(self) -> None:
        """Save what is needed to start while the inverter sleeps."""
        fault = self._last_fault
        await self._store.async_save(
            {
                "day": self._counters.day.isoformat(),
                "counters": self._counters.values,
                "fault_log_read": self._fault_log_read,
                "last_fault": None
                if fault is None
                else {"time": fault.time.isoformat(), "codes": list(fault.codes)},
            }
        )

    @callback
    def _async_register_device(self) -> None:
        """Save what is known of the inverter in the device registry."""
        device = dr.DeviceInfo(
            configuration_url=f"http://{self._host}",
            identifiers={(DOMAIN, self.serial_number)},
            manufacturer="SAJ",
            name=self.config_entry.title,
            serial_number=self.serial_number,
        )
        if self.info is not None:
            device.model = self.info.model
            device.sw_version = self.info.master_firmware
        if self._mac is not None:
            device.connections = {(dr.CONNECTION_NETWORK_MAC, self._mac)}
        dr.async_get(self.hass).async_get_or_create_from_info(
            config_entry_id=self.config_entry.entry_id, device_info=device
        )
