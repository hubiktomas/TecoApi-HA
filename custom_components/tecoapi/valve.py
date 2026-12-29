"""Valve platform for TecoApi (fb_HAWaterValve and fb_HAValve / C-HC-0201F-E)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.valve import (
    ValveDeviceClass,
    ValveEntity,
    ValveEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import API_CLASS_HEATING
from .coordinator import TecoApiConfigEntry
from .discovery import ValveDescriptor
from .entity import TecoApiEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi valves from a config entry."""
    runtime = entry.runtime_data
    entities: list[ValveEntity] = []
    for desc in runtime.discovery.valves:
        coordinator = runtime.coordinator_for(desc.poll_tier)
        device_desc = (
            runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None
        )
        if desc.valve_class == API_CLASS_HEATING:
            entities.append(
                TecoApiHeatingValve(
                    entry=entry,
                    coordinator=coordinator,
                    descriptor=desc,
                    plc_info=runtime.plc_info,
                    device_descriptor=device_desc,
                )
            )
        else:
            entities.append(
                TecoApiWaterValve(
                    entry=entry,
                    coordinator=coordinator,
                    descriptor=desc,
                    plc_info=runtime.plc_info,
                    invert_position=runtime.invert_water_valve_position,
                    device_descriptor=device_desc,
                )
            )
    async_add_entities(entities)


class TecoApiWaterValve(TecoApiEntity, ValveEntity):
    """Representation of a Teco PLC fb_HAWaterValve (open/close motorized valve)."""

    _attr_device_class = ValveDeviceClass.WATER
    _attr_reports_position = True

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: ValveDescriptor,
        plc_info: dict[str, Any],
        *,
        invert_position: bool,
        device_descriptor=None,
    ) -> None:
        """Initialize the water valve entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._valve = descriptor
        self._invert_position = invert_position
        features = ValveEntityFeature.OPEN | ValveEntityFeature.CLOSE
        if descriptor.has_stop:
            features |= ValveEntityFeature.STOP
        self._attr_supported_features = features

    @property
    def current_valve_position(self) -> int | None:
        """Return valve position (0 = closed, 100 = open)."""
        data = self._get_object_dict(self._valve.object_path)
        if data is None or "apiPosit" not in data:
            return None
        try:
            raw = int(round(float(data["apiPosit"])))
        except (TypeError, ValueError):
            return None
        pos = (100 - raw) if self._invert_position else raw
        return max(0, min(100, pos))

    @property
    def is_opening(self) -> bool | None:
        """Return True if the water valve is currently opening."""
        data = self._get_object_dict(self._valve.object_path)
        if data is None:
            return None
        return bool(data.get("apiOutOpen", False))

    @property
    def is_closing(self) -> bool | None:
        """Return True if the water valve is currently closing."""
        data = self._get_object_dict(self._valve.object_path)
        if data is None:
            return None
        return bool(data.get("apiOutClose", False))

    @property
    def is_closed(self) -> bool | None:
        """Return True if the water valve is closed."""
        data = self._get_object_dict(self._valve.object_path)
        if data is None:
            return None
        if data.get("apiSigClose") is True:
            return True
        if data.get("apiSigOpen") is True:
            return False
        pos = self.current_valve_position
        return pos == 0 if pos is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra telemetry for the water valve."""
        data = self._get_object_dict(self._valve.object_path)
        if not data:
            return None
        attrs: dict[str, Any] = {"plc_object": self._valve.object_path}
        if "apiSig" in data:
            attrs["running"] = data["apiSig"]
        if "apiOpenCloseTime" in data:
            attrs["open_close_time"] = data["apiOpenCloseTime"]
        return attrs

    async def async_open_valve(self, **kwargs: Any) -> None:
        """Open the water valve."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._valve.object_path}.apiOpen": True},
            poll_path=self._valve.poll_path,
            optimistic={
                f"{self._valve.object_path}.apiOutOpen": True,
                f"{self._valve.object_path}.apiOutClose": False,
            },
        )

    async def async_close_valve(self, **kwargs: Any) -> None:
        """Close the water valve."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._valve.object_path}.apiClose": True},
            poll_path=self._valve.poll_path,
            optimistic={
                f"{self._valve.object_path}.apiOutOpen": False,
                f"{self._valve.object_path}.apiOutClose": True,
            },
        )

    async def async_stop_valve(self, **kwargs: Any) -> None:
        """Stop the water valve mid-travel (when PLC exposes apiStop)."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._valve.object_path}.apiStop": True},
            poll_path=self._valve.poll_path,
            optimistic={
                f"{self._valve.object_path}.apiOutOpen": False,
                f"{self._valve.object_path}.apiOutClose": False,
            },
        )


class TecoApiHeatingValve(TecoApiEntity, ValveEntity):
    """Representation of a Teco PLC fb_HAValve heating actuator (C-HC-0201F-E)."""

    _attr_device_class = ValveDeviceClass.WATER
    _attr_reports_position = True
    _attr_supported_features = (
        ValveEntityFeature.OPEN
        | ValveEntityFeature.CLOSE
        | ValveEntityFeature.SET_POSITION
    )

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: ValveDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the proportional heating valve entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._valve = descriptor

    @property
    def current_valve_position(self) -> int | None:
        """Return current actuator position (0..100%)."""
        data = self._get_object_dict(self._valve.object_path)
        if data is None or "apiCurrentPosition" not in data:
            return None
        try:
            pos = int(round(float(data["apiCurrentPosition"])))
        except (TypeError, ValueError):
            return None
        return max(0, min(100, pos))

    @property
    def is_closed(self) -> bool | None:
        """Return True if the heating valve is fully closed (0%)."""
        pos = self.current_valve_position
        return pos == 0 if pos is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose target setpoint and running flag."""
        data = self._get_object_dict(self._valve.object_path)
        if not data:
            return None
        attrs: dict[str, Any] = {"plc_object": self._valve.object_path}
        if "apiOut" in data:
            attrs["target_position"] = data["apiOut"]
        if "apiRun" in data:
            attrs["running"] = data["apiRun"]
        return attrs

    async def async_set_valve_position(self, position: float) -> None:
        """Set target valve opening percentage (0..100)."""
        clamped = float(max(0.0, min(100.0, position)))
        await self.coordinator.async_write_and_refresh(
            {f"{self._valve.object_path}.apiSetPosition": clamped},
            poll_path=self._valve.poll_path,
            optimistic={f"{self._valve.object_path}.apiOut": clamped},
        )

    async def async_open_valve(self, **kwargs: Any) -> None:
        """Fully open the heating valve (100%)."""
        await self.async_set_valve_position(100.0)

    async def async_close_valve(self, **kwargs: Any) -> None:
        """Fully close the heating valve (0%)."""
        await self.async_set_valve_position(0.0)
