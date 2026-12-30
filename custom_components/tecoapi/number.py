"""Number platform for TecoApi (CRC0003R CO2 display & optional target temperature).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import NumberDescriptor
from .entity import TecoApiEntity, validate_finite_float

PARALLEL_UPDATES = 0

_NUMBER_CLASS_MAP: dict[str, NumberDeviceClass] = {
    "carbon_dioxide": NumberDeviceClass.CO2,
    "co2": NumberDeviceClass.CO2,
    "temperature": NumberDeviceClass.TEMPERATURE,
    "humidity": NumberDeviceClass.HUMIDITY,
    "pressure": NumberDeviceClass.PRESSURE,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi number entities from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiNumber(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.numbers
    ]
    async_add_entities(entities)


class TecoApiNumber(TecoApiEntity, NumberEntity):
    """Representation of a writable numeric Teco PLC variable."""

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: NumberDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the number entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._num = descriptor
        self._attr_native_min_value = descriptor.min_value
        self._attr_native_max_value = descriptor.max_value
        self._attr_native_step = descriptor.step
        self._attr_native_unit_of_measurement = descriptor.unit
        self._attr_mode = (
            NumberMode.SLIDER if descriptor.mode == "slider" else NumberMode.BOX
        )
        if descriptor.device_class:
            self._attr_device_class = _NUMBER_CLASS_MAP.get(
                descriptor.device_class.lower()
            )

    @property
    def native_value(self) -> float | None:
        """Return the current numeric value."""
        val = self.coordinator.get_value(self._num.poll_path, self._num.read_path)
        if val is None or isinstance(val, bool):
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        """Write a new clamped numeric value to the PLC (int for UINT/USINT, float for REAL)."""
        validated = validate_finite_float(value, field_name="value")
        clamped = max(self._num.min_value, min(self._num.max_value, validated))
        payload_val: int | float = (
            int(round(clamped)) if self._num.as_int else float(clamped)
        )
        await self.coordinator.async_write_and_refresh(
            {self._num.write_path: payload_val},
            poll_path=self._num.poll_path,
            optimistic={self._num.read_path: payload_val},
        )
