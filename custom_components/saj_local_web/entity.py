"""Base entity for the SAJ Local Web integration."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, override

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import SajCoordinator
from .faults import FAULT_NAMES
from .models import SajFault


def fault_time(fault: SajFault) -> datetime:
    """Return when a fault happened, taking the inverter clock as the local time."""
    return fault.time.replace(tzinfo=dt_util.get_default_time_zone())


def fault_details(fault: SajFault) -> dict[str, Any]:
    """Return the attributes that explain a fault."""
    return {
        "codes": list(fault.codes),
        "descriptions": [FAULT_NAMES[code] for code in fault.codes],
    }


@dataclass(frozen=True, kw_only=True)
class SajEntityDescription(EntityDescription):
    """Describe an entity of the inverter."""

    # Energy, power and state are still known at night. Voltages and so on are not.
    available_asleep: bool = False


class SajEntity(CoordinatorEntity[SajCoordinator]):
    """Entity of the inverter."""

    _attr_has_entity_name = True
    entity_description: SajEntityDescription

    def __init__(
        self, coordinator: SajCoordinator, description: SajEntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.serial_number}_{description.key}"
        # The coordinator keeps the rest of the device up to date.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.serial_number)}
        )

    @property
    @override
    def available(self) -> bool:
        """Return if there is something to show."""
        return super().available and (
            self.entity_description.available_asleep
            or not self.coordinator.data.sleeping
        )
