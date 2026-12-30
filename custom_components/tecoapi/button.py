"""Button platform for TecoApi (stateless PLC pulse triggers such as timed irrigation pulses).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import ButtonDescriptor
from .entity import TecoApiEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi button entities from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiButton(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.buttons
    ]
    async_add_entities(entities)


class TecoApiButton(TecoApiEntity, ButtonEntity):
    """Representation of a stateless PLC pulse trigger."""

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: ButtonDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the button entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._btn = descriptor

    async def async_press(self) -> None:
        """Pulse the target PLC command flag."""
        await self.coordinator.async_write_and_refresh(
            {self._btn.write_path: True},
            poll_path=self._btn.poll_path,
        )
