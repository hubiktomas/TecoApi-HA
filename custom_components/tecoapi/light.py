"""Light platform for TecoApi (fb_HALight).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import LightDescriptor
from .entity import TecoApiEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi lights from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiLight(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.lights
    ]
    async_add_entities(entities)


class TecoApiLight(TecoApiEntity, LightEntity):
    """Representation of a Teco PLC fb_HALight entity."""

    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: LightDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the TecoApi light."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._light = descriptor

    @property
    def is_on(self) -> bool | None:
        """Return True if the light is on."""
        data = self._get_object_dict(self._light.object_path)
        if data is None or self._light.state_key not in data:
            return None
        return bool(data[self._light.state_key])

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose optional PLC light attributes."""
        data = self._get_object_dict(self._light.object_path)
        if not data:
            return None
        attrs: dict[str, Any] = {"plc_object": self._light.object_path}
        if "apiTimeLimitSec" in data:
            attrs["time_limit_s"] = data["apiTimeLimitSec"]
        if "apiPulseTimeSec" in data:
            attrs["pulse_time_s"] = data["apiPulseTimeSec"]
        return attrs

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on via PLC pulse command."""
        if self._light.pulse_commands:
            write_path = f"{self._light.object_path}.{self._light.cmd_on_key}"
            write_val = True
        else:
            write_path = f"{self._light.object_path}.{self._light.state_key}"
            write_val = True

        await self.coordinator.async_write_and_refresh(
            {write_path: write_val},
            poll_path=self._light.poll_path,
            optimistic={f"{self._light.object_path}.{self._light.state_key}": True},
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off via PLC pulse command."""
        if self._light.pulse_commands:
            write_path = f"{self._light.object_path}.{self._light.cmd_off_key}"
            write_val = True
        else:
            write_path = f"{self._light.object_path}.{self._light.state_key}"
            write_val = False

        await self.coordinator.async_write_and_refresh(
            {write_path: write_val},
            poll_path=self._light.poll_path,
            optimistic={f"{self._light.object_path}.{self._light.state_key}": False},
        )
