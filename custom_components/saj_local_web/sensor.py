"""Sensors for the SAJ Local Web integration."""

from collections.abc import Container
from dataclasses import dataclass
from datetime import datetime
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfMass,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import SLEEPING
from .coordinator import SajConfigEntry
from .entity import SajEntity, SajEntityDescription, fault_details, fault_time
from .models import RunningState

# The coordinator reads for all the entities.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SajSensorEntityDescription(SajEntityDescription, SensorEntityDescription):
    """Describe a sensor of the inverter."""


# Numbers that every inverter has. The key is the one of the values of the coordinator.
SENSORS: tuple[SajSensorEntityDescription, ...] = (
    SajSensorEntityDescription(
        key="grid_connected_power",
        translation_key="grid_connected_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        available_asleep=True,
    ),
    # What the panels give, before the losses of the inverter.
    SajSensorEntityDescription(
        key="total_pv_power",
        translation_key="total_pv_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        available_asleep=True,
    ),
    SajSensorEntityDescription(
        key="today_generated",
        translation_key="today_generated",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        # Home Assistant takes its drop to zero at midnight as a new start.
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        available_asleep=True,
    ),
    SajSensorEntityDescription(
        key="total_generated",
        translation_key="total_generated",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        available_asleep=True,
    ),
    SajSensorEntityDescription(
        key="co2_emission_reduction",
        translation_key="co2_emission_reduction",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        available_asleep=True,
    ),
    SajSensorEntityDescription(
        key="today_running_time",
        translation_key="today_running_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_asleep=True,
    ),
    SajSensorEntityDescription(
        key="total_running_time",
        translation_key="total_running_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_asleep=True,
    ),
    SajSensorEntityDescription(
        key="grid_connected_frequency",
        translation_key="grid_connected_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    SajSensorEntityDescription(
        key="device_temperature",
        translation_key="device_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SajSensorEntityDescription(
        key="bus_voltage",
        translation_key="bus_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    SajSensorEntityDescription(
        key="wifi_signal",
        translation_key="wifi_signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)

# Solar inputs, their strings and phases of the grid. Each inverter has some of them.
CHANNEL_SENSORS: tuple[SajSensorEntityDescription, ...] = (
    *(
        SajSensorEntityDescription(
            key=f"pv{pv}_power",
            translation_key="pv_power",
            translation_placeholders={"input": str(pv)},
            device_class=SensorDeviceClass.POWER,
            native_unit_of_measurement=UnitOfPower.WATT,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=0,
            available_asleep=True,
        )
        for pv in (1, 2, 3)
    ),
    *(
        SajSensorEntityDescription(
            key=f"pv{pv}_voltage",
            translation_key="pv_voltage",
            translation_placeholders={"input": str(pv)},
            device_class=SensorDeviceClass.VOLTAGE,
            native_unit_of_measurement=UnitOfElectricPotential.VOLT,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
        )
        for pv in (1, 2, 3)
    ),
    *(
        SajSensorEntityDescription(
            key=f"pv{pv}_current",
            translation_key="pv_current",
            translation_placeholders={"input": str(pv)},
            device_class=SensorDeviceClass.CURRENT,
            native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=2,
        )
        for pv in (1, 2, 3)
    ),
    *(
        SajSensorEntityDescription(
            key=f"pv{pv}_strcurr{string}",
            translation_key="pv_string_current",
            translation_placeholders={"input": str(pv), "string": str(string)},
            device_class=SensorDeviceClass.CURRENT,
            native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=2,
            entity_registry_enabled_default=False,
        )
        for pv in (1, 2, 3)
        for string in (1, 2, 3, 4)
    ),
    *(
        SajSensorEntityDescription(
            key=f"line{line}_voltage",
            translation_key="line_voltage",
            translation_placeholders={"phase": str(line)},
            device_class=SensorDeviceClass.VOLTAGE,
            native_unit_of_measurement=UnitOfElectricPotential.VOLT,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
        )
        for line in (1, 2, 3)
    ),
    *(
        SajSensorEntityDescription(
            key=f"line{line}_current",
            translation_key="line_current",
            translation_placeholders={"phase": str(line)},
            device_class=SensorDeviceClass.CURRENT,
            native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=2,
        )
        for line in (1, 2, 3)
    ),
)

RUNNING_STATE = SajSensorEntityDescription(
    key="running_state",
    translation_key="running_state",
    device_class=SensorDeviceClass.ENUM,
    options=[*(state.value for state in RunningState), SLEEPING],
    available_asleep=True,
)

LAST_FAULT = SajSensorEntityDescription(
    key="last_fault",
    translation_key="last_fault",
    device_class=SensorDeviceClass.TIMESTAMP,
    entity_category=EntityCategory.DIAGNOSTIC,
    available_asleep=True,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SajConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of the inverter."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(SajSensor(coordinator, description) for description in SENSORS),
            SajRunningStateSensor(coordinator, RUNNING_STATE),
            SajLastFaultSensor(coordinator, LAST_FAULT),
        ]
    )

    added: set[str] = set()

    def add_channels(keys: Container[str]) -> None:
        """Add the sensors of some channels, if they are not there yet."""
        new = [
            description
            for description in CHANNEL_SENSORS
            if description.key in keys and description.key not in added
        ]
        if new:
            added.update(description.key for description in new)
            async_add_entities(SajSensor(coordinator, item) for item in new)

    @callback
    def add_channels_read() -> None:
        """Add the sensors of the channels that the inverter has just shown."""
        # Asleep there is no reading, but zeros even for inputs that do not exist.
        if not coordinator.data.sleeping:
            add_channels(coordinator.data.values)

    if coordinator.data.sleeping:
        # It cannot say which channels it has: add the ones that it had.
        prefix = f"{coordinator.serial_number}_"
        add_channels(
            {
                entity.unique_id.removeprefix(prefix)
                for entity in er.async_entries_for_config_entry(
                    er.async_get(hass), entry.entry_id
                )
            }
        )
    add_channels_read()
    entry.async_on_unload(coordinator.async_add_listener(add_channels_read))


class SajSensor(SajEntity, SensorEntity):
    """Number of the inverter."""

    entity_description: SajSensorEntityDescription

    @property
    @override
    def native_value(self) -> StateType | datetime:
        """Return the number, or None if this time the inverter did not give it."""
        return self.coordinator.data.values.get(self.entity_description.key)


class SajRunningStateSensor(SajSensor):
    """What the inverter is doing."""

    @property
    @override
    def native_value(self) -> str | None:
        """Return the state."""
        return self.coordinator.data.running_state


class SajLastFaultSensor(SajSensor):
    """When the last fault of the log happened."""

    @property
    @override
    def native_value(self) -> datetime | None:
        """Return the time of the fault."""
        fault = self.coordinator.data.last_fault
        return None if fault is None else fault_time(fault)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return what the fault was."""
        fault = self.coordinator.data.last_fault
        if fault is None:
            return None
        return {"category": fault.category.value, **fault_details(fault)}
