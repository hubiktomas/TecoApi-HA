"""Alarm Control Panel platform for TecoApi (fb_HAJablotron sections).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import AlarmSectionDescriptor
from .entity import TecoApiEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi Jablotron alarm sections from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiJablotronSection(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.alarms
    ]
    async_add_entities(entities)


class TecoApiJablotronSection(TecoApiEntity, AlarmControlPanelEntity):
    """Representation of a Jablotron alarm section exposed via Teco PLC."""

    _attr_code_arm_required = False

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: AlarmSectionDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the Jablotron section entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._alarm = descriptor
        self._prefix = f"apiSection{descriptor.section_num}"
        features = AlarmControlPanelEntityFeature.ARM_AWAY
        if descriptor.supports_arm_home:
            features |= AlarmControlPanelEntityFeature.ARM_HOME
        self._attr_supported_features = features

    def _flag(self, data: dict[str, Any], suffix: str) -> bool:
        return bool(data.get(f"{self._prefix}{suffix}", False))

    @property
    def available(self) -> bool:
        """Mark alarm panel unavailable if PLC reports RS-485/license communication loss."""
        if not super().available:
            return False
        data = self._get_object_dict(self._alarm.object_path)
        return not (data is not None and data.get("apiComOk") is False)

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        """Return the current state of the Jablotron section."""
        data = self._get_object_dict(self._alarm.object_path)
        if data is None or data.get("apiComOk") is False:
            return None

        if any(
            self._flag(data, alarm_flag)
            for alarm_flag in ("FireAlarm", "IntruderAlarm", "PanicAlarm", "FloodAlarm")
        ):
            return AlarmControlPanelState.TRIGGERED

        if self._flag(data, "Armed"):
            return AlarmControlPanelState.ARMED_AWAY

        if self._flag(data, "ArmedPart"):
            return AlarmControlPanelState.ARMED_HOME

        if self._flag(data, "Off") or self._flag(data, "Ready"):
            return AlarmControlPanelState.DISARMED

        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose full Jablotron section diagnostic and alarm flags."""
        data = self._get_object_dict(self._alarm.object_path)
        if data is None:
            return None
        return {
            "plc_object": self._alarm.object_path,
            "section": self._alarm.section_num,
            "off": self._flag(data, "Off"),
            "ready": self._flag(data, "Ready"),
            "blocked": self._flag(data, "Blocked"),
            "service": self._flag(data, "Service"),
            "maintenance": self._flag(data, "Maintenance"),
            "internal_warning": self._flag(data, "IntWarning"),
            "external_warning": self._flag(data, "ExtWarning"),
            "fire_alarm": self._flag(data, "FireAlarm"),
            "intruder_alarm": self._flag(data, "IntruderAlarm"),
            "panic_alarm": self._flag(data, "PanicAlarm"),
            "flood_alarm": self._flag(data, "FloodAlarm"),
        }

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Arm the Jablotron section."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._alarm.object_path}.{self._prefix}Arm": True},
            poll_path=self._alarm.poll_path,
            refresh_delay=0.5,
        )

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Partially arm the Jablotron section (when PLC exposes apiSectionXArmPart)."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._alarm.object_path}.{self._prefix}ArmPart": True},
            poll_path=self._alarm.poll_path,
            refresh_delay=0.5,
        )

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Disarm the Jablotron section."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._alarm.object_path}.{self._prefix}Disarm": True},
            poll_path=self._alarm.poll_path,
            refresh_delay=0.5,
        )
