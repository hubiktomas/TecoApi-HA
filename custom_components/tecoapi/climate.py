"""Climate platform for TecoApi (C-RC-0003R room thermostats).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import ClimateDescriptor
from .entity import TecoApiEntity, validate_finite_float

PARALLEL_UPDATES = 0

try:
    from homeassistant.components.climate import ClimateServiceArgument

    _ATTR_HVAC_MODE: str = ClimateServiceArgument.HVAC_MODE
except ImportError:
    from homeassistant.components.climate import ATTR_HVAC_MODE as _ATTR_HVAC_MODE

_USE_NATIVE_CLIMATE_TEMP = hasattr(ClimateEntity, "native_temperature_unit")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi climate entities from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiClimate(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.climates
    ]
    async_add_entities(entities)


class TecoApiClimate(TecoApiEntity, ClimateEntity):
    """Representation of a C-RC-0003R room controller as a Home Assistant ClimateEntity."""

    if _USE_NATIVE_CLIMATE_TEMP:
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

        @property
        def native_current_temperature(self) -> float | None:
            """Return measured room temperature."""
            return self._read_current_temperature()

        @property
        def native_target_temperature(self) -> float | None:
            """Return target setpoint temperature."""
            return self._read_target_temperature()
    else:
        _attr_temperature_unit = UnitOfTemperature.CELSIUS

        @property
        def current_temperature(self) -> float | None:
            """Return measured room temperature."""
            return self._read_current_temperature()

        @property
        def target_temperature(self) -> float | None:
            """Return target setpoint temperature."""
            return self._read_target_temperature()

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: ClimateDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the room thermostat climate entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._climate = descriptor
        self._attr_min_temp = descriptor.min_temp
        self._attr_max_temp = descriptor.max_temp
        self._attr_target_temperature_step = descriptor.temp_step

        if descriptor.hvac_mode_path:
            self._attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
            self._attr_supported_features = (
                ClimateEntityFeature.TARGET_TEMPERATURE
                | ClimateEntityFeature.TURN_ON
                | ClimateEntityFeature.TURN_OFF
            )
        else:
            self._attr_hvac_modes = [HVACMode.HEAT]
            self._attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE

    @staticmethod
    def _float_or_none(val: Any) -> float | None:
        if val is None or isinstance(val, bool):
            return None
        try:
            return round(float(val), 2)
        except (TypeError, ValueError):
            return None

    def _read_current_temperature(self) -> float | None:
        return self._float_or_none(
            self.coordinator.get_value(self._climate.poll_path, self._climate.temp_path)
        )

    @property
    def current_humidity(self) -> float | None:
        """Return measured room humidity."""
        if not self._climate.humidity_path:
            return None
        return self._float_or_none(
            self.coordinator.get_value(
                self._climate.poll_path, self._climate.humidity_path
            )
        )

    def _read_target_temperature(self) -> float | None:
        return self._float_or_none(
            self.coordinator.get_value(
                self._climate.poll_path, self._climate.target_read_path
            )
        )

    @property
    def hvac_mode(self) -> HVACMode | None:
        """Return current HVAC mode (HEAT or OFF when PLC exposes apiHvacMode)."""
        if not self._climate.hvac_mode_path:
            return HVACMode.HEAT
        raw = self.coordinator.get_value(
            self._climate.poll_path, self._climate.hvac_mode_path
        )
        if raw is None:
            return None
        if isinstance(raw, bool):
            return HVACMode.HEAT if raw else HVACMode.OFF
        if isinstance(raw, str) and raw.strip().lower() == "off":
            return HVACMode.OFF
        if isinstance(raw, (int, float)) and raw == 0:
            return HVACMode.OFF
        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        """Return current HVAC action when PLC exposes apiHeatingActive."""
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if not self._climate.heating_active_path:
            return None
        active = self.coordinator.get_value(
            self._climate.poll_path, self._climate.heating_active_path
        )
        if active is None:
            return None
        return HVACAction.HEATING if bool(active) else HVACAction.IDLE

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose floor temperature and PLC object path."""
        attrs: dict[str, Any] = {"plc_object": self._climate.object_path}
        if self._climate.floor_temp_path:
            floor = self._float_or_none(
                self.coordinator.get_value(
                    self._climate.poll_path, self._climate.floor_temp_path
                )
            )
            if floor is not None:
                attrs["floor_temperature"] = floor
        return attrs

    def _encode_hvac_mode(self, hvac_mode: HVACMode) -> Any:
        raw = self.coordinator.get_value(
            self._climate.poll_path, self._climate.hvac_mode_path
        )
        if isinstance(raw, str):
            return "heat" if hvac_mode == HVACMode.HEAT else "off"
        return hvac_mode == HVACMode.HEAT

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Write a new target temperature (and optional hvac_mode) to the PLC."""
        writes: dict[str, Any] = {}
        optimistic: dict[str, Any] = {}

        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is not None:
            validated = validate_finite_float(temp, field_name="temperature")
            clamped = float(
                max(self._climate.min_temp, min(self._climate.max_temp, validated))
            )
            writes[self._climate.target_write_path] = clamped
            optimistic[self._climate.target_read_path] = clamped

        req_mode = kwargs.get(_ATTR_HVAC_MODE)
        if req_mode is not None and self._climate.hvac_mode_path:
            encoded = self._encode_hvac_mode(HVACMode(req_mode))
            writes[self._climate.hvac_mode_path] = encoded
            optimistic[self._climate.hvac_mode_path] = encoded

        if not writes:
            return

        await self.coordinator.async_write_and_refresh(
            writes,
            poll_path=self._climate.poll_path,
            optimistic=optimistic,
        )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Toggle heating mode on the PLC when apiHvacMode is available."""
        if not self._climate.hvac_mode_path:
            return
        val = self._encode_hvac_mode(hvac_mode)
        await self.coordinator.async_write_and_refresh(
            {self._climate.hvac_mode_path: val},
            poll_path=self._climate.poll_path,
            optimistic={self._climate.hvac_mode_path: val},
        )

    async def async_turn_on(self) -> None:
        """Turn thermostat heating mode on."""
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        """Turn thermostat heating mode off."""
        await self.async_set_hvac_mode(HVACMode.OFF)
