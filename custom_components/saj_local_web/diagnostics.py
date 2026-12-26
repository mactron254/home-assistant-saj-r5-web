"""Diagnostics for the SAJ Local Web integration."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .coordinator import SajConfigEntry
from .exceptions import SajError

TO_REDACT = {"serial_number"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SajConfigEntry
) -> dict[str, Any]:
    """Return what helps to find a problem, to be shared in public.

    The title, the address, the credentials, the unique IDs and the device are left out,
    because any of them may tell which inverter it is.
    """
    coordinator = entry.runtime_data
    interval = coordinator.update_interval
    return {
        "entry_version": entry.version,
        "uses_credentials": CONF_USERNAME in entry.data,
        "inverter": async_redact_data(asdict(coordinator.info), TO_REDACT)
        if coordinator.info
        else None,
        "last_update_success": coordinator.last_update_success,
        "last_error": _describe_error(coordinator.last_exception),
        "update_interval_seconds": interval.total_seconds() if interval else None,
        "data": asdict(coordinator.data),
    }


def _describe_error(error: BaseException | None) -> dict[str, str | None] | None:
    """Describe an error without its message, which has the address."""
    if error is None:
        return None
    cause = error.__cause__
    return {
        "type": type(error).__name__,
        "reason": error.translation_key
        if isinstance(error, HomeAssistantError)
        else None,
        # The messages of the client never have private data.
        "detail": str(cause) if isinstance(cause, SajError) else None,
    }
