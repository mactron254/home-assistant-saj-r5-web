"""Events for the SAJ Local Web integration."""

from dataclasses import dataclass
from typing import override

from homeassistant.components.event import EventEntity, EventEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SajConfigEntry
from .entity import SajEntity, SajEntityDescription, fault_details, fault_time
from .faults import FaultCategory

# The coordinator reads for all the entities.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SajEventEntityDescription(SajEntityDescription, EventEntityDescription):
    """Describe an event of the inverter."""


FAULT = SajEventEntityDescription(
    key="fault",
    translation_key="fault",
    event_types=[category.value for category in FaultCategory],
    entity_category=EntityCategory.DIAGNOSTIC,
    available_asleep=True,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SajConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the event of the faults."""
    async_add_entities([SajFaultEvent(entry.runtime_data, FAULT)])


class SajFaultEvent(SajEntity, EventEntity):
    """New fault in the log of the inverter."""

    entity_description: SajEventEntityDescription

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Send an event for each new fault, from old to new."""
        # First be available again: automations ignore an event that comes right after
        # being unavailable.
        super()._handle_coordinator_update()
        # After a failure, the coordinator still has the data of the reading before it,
        # and the new faults of that reading have already been sent.
        if not self.coordinator.last_update_success:
            return
        for fault in self.coordinator.data.new_faults:
            self._trigger_event(
                fault.category.value,
                {"time": fault_time(fault).isoformat(), **fault_details(fault)},
            )
            # Write each one, or automations would only see the last.
            self.async_write_ha_state()
