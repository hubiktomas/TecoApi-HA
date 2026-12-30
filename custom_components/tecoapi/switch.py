"""Switch platform for TecoApi (fb_HARelay, Jablotron PGs, generic bools).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import SwitchDescriptor
from .entity import TecoApiEntity

PARALLEL_UPDATES = 0

_SWITCH_CLASS_MAP: dict[str, SwitchDeviceClass] = {
    "outlet": SwitchDeviceClass.OUTLET,
    "switch": SwitchDeviceClass.SWITCH,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi switches from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiSwitch(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.switches
    ]
    async_add_entities(entities)


class TecoApiSwitch(TecoApiEntity, SwitchEntity):
    """Representation of a Teco PLC relay or Jablotron PG switch."""

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: SwitchDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the switch entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._switch = descriptor
        if descriptor.device_class:
            self._attr_device_class = _SWITCH_CLASS_MAP.get(descriptor.device_class)

    @property
    def is_on(self) -> bool | None:
        """Return True if the switch is on."""
        data = self._get_object_dict(self._switch.object_path)
        if data is None or self._switch.state_key not in data:
            return None
        return bool(data[self._switch.state_key])

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra PLC relay attributes."""
        return {"plc_object": self._switch.object_path}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        if self._switch.pulse_commands:
            write_path = f"{self._switch.object_path}.{self._switch.cmd_on_key}"
            write_val = True
        else:
            write_path = f"{self._switch.object_path}.{self._switch.state_key}"
            write_val = True

        await self.coordinator.async_write_and_refresh(
            {write_path: write_val},
            poll_path=self._switch.poll_path,
            optimistic={f"{self._switch.object_path}.{self._switch.state_key}": True},
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        if self._switch.pulse_commands:
            write_path = f"{self._switch.object_path}.{self._switch.cmd_off_key}"
            write_val = True
        else:
            write_path = f"{self._switch.object_path}.{self._switch.state_key}"
            write_val = False

        await self.coordinator.async_write_and_refresh(
            {write_path: write_val},
            poll_path=self._switch.poll_path,
            optimistic={f"{self._switch.object_path}.{self._switch.state_key}": False},
        )
