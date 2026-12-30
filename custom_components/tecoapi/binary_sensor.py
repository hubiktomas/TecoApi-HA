"""Binary sensor platform for TecoApi (PIR, doors, light threshold, valve running, generic bools).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import BinarySensorDescriptor
from .entity import TecoApiEntity

PARALLEL_UPDATES = 0

_BINARY_DEVICE_CLASS_MAP: dict[str, BinarySensorDeviceClass] = {
    "motion": BinarySensorDeviceClass.MOTION,
    "door": BinarySensorDeviceClass.DOOR,
    "garage_door": BinarySensorDeviceClass.GARAGE_DOOR,
    "window": BinarySensorDeviceClass.WINDOW,
    "opening": BinarySensorDeviceClass.OPENING,
    "light": BinarySensorDeviceClass.LIGHT,
    "occupancy": BinarySensorDeviceClass.OCCUPANCY,
    "presence": BinarySensorDeviceClass.PRESENCE,
    "running": BinarySensorDeviceClass.RUNNING,
    "moisture": BinarySensorDeviceClass.MOISTURE,
    "smoke": BinarySensorDeviceClass.SMOKE,
    "safety": BinarySensorDeviceClass.SAFETY,
    "problem": BinarySensorDeviceClass.PROBLEM,
    "power": BinarySensorDeviceClass.POWER,
    "lock": BinarySensorDeviceClass.LOCK,
    "heat": BinarySensorDeviceClass.HEAT,
    "cold": BinarySensorDeviceClass.COLD,
    "connectivity": BinarySensorDeviceClass.CONNECTIVITY,
    "tamper": BinarySensorDeviceClass.TAMPER,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi binary sensors from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiBinarySensor(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.binary_sensors
    ]
    async_add_entities(entities)


class TecoApiBinarySensor(TecoApiEntity, BinarySensorEntity):
    """Representation of a Teco PLC binary sensor."""

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: BinarySensorDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the binary sensor entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._bin = descriptor
        if descriptor.device_class:
            self._attr_device_class = _BINARY_DEVICE_CLASS_MAP.get(
                descriptor.device_class.lower()
            )

    @property
    def is_on(self) -> bool | None:
        """Return True if the binary sensor (or any aggregated alarm path) is active."""
        if self._bin.any_of_paths:
            seen_any = False
            for path in self._bin.any_of_paths:
                val = self.coordinator.get_value(self._bin.poll_path, path)
                if val is not None:
                    seen_any = True
                    if bool(val):
                        return True
            return False if seen_any else None

        val = self.coordinator.get_value(self._bin.poll_path, self._bin.value_path)
        if val is None:
            return None
        return bool(val)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose PLC variable path."""
        return {"plc_object": self._bin.value_path}
