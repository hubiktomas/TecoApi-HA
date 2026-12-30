"""Sensor platform for TecoApi (fb_HASensor*, CRC0003R, CHC0201FE, generic, PLC diagnostics).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfInformation,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

try:
    from homeassistant.const import UnitOfRatio

    _UNIT_PPM: str = UnitOfRatio.PARTS_PER_MILLION
except ImportError:
    from homeassistant.const import CONCENTRATION_PARTS_PER_MILLION

    _UNIT_PPM = CONCENTRATION_PARTS_PER_MILLION

from .coordinator import TecoApiConfigEntry, TecoApiCoordinator
from .discovery import SensorDescriptor
from .entity import TecoApiEntity, build_hub_device_info, entry_stable_id

PARALLEL_UPDATES = 0

_SENSOR_DEVICE_CLASS_MAP: dict[str, SensorDeviceClass] = {
    "temperature": SensorDeviceClass.TEMPERATURE,
    "humidity": SensorDeviceClass.HUMIDITY,
    "pressure": SensorDeviceClass.PRESSURE,
    "atmospheric_pressure": SensorDeviceClass.ATMOSPHERIC_PRESSURE,
    "distance": SensorDeviceClass.DISTANCE,
    "illuminance": SensorDeviceClass.ILLUMINANCE,
    "power": SensorDeviceClass.POWER,
    "energy": SensorDeviceClass.ENERGY,
    "voltage": SensorDeviceClass.VOLTAGE,
    "current": SensorDeviceClass.CURRENT,
    "frequency": SensorDeviceClass.FREQUENCY,
    "carbon_dioxide": SensorDeviceClass.CO2,
    "co2": SensorDeviceClass.CO2,
    "battery": SensorDeviceClass.BATTERY,
    "volume": SensorDeviceClass.VOLUME,
    "water": SensorDeviceClass.WATER,
    "gas": SensorDeviceClass.GAS,
    "duration": SensorDeviceClass.DURATION,
}

_STATE_CLASS_MAP: dict[str, SensorStateClass] = {
    "measurement": SensorStateClass.MEASUREMENT,
    "total": SensorStateClass.TOTAL,
    "total_increasing": SensorStateClass.TOTAL_INCREASING,
}


def _normalize_unit(
    unit: str | None, device_class: SensorDeviceClass | None
) -> str | None:
    """Normalize PLC unit strings to Home Assistant standard units."""
    if not unit:
        return None
    stripped = unit.strip()
    if device_class == SensorDeviceClass.TEMPERATURE and stripped in (
        "C",
        "°C",
        "degC",
        "\xb0C",
        "\ufffdC",
    ):
        return UnitOfTemperature.CELSIUS
    if stripped.lower() == "ppm":
        return _UNIT_PPM
    return stripped


@dataclass(frozen=True, slots=True)
class _PlcDiagnosticSpec:
    """Specification for a PLC hub diagnostic sensor from GetInfo."""

    key: str
    name: str
    value_fn: Callable[[dict[str, Any]], Any]
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    suggested_display_precision: int | None = None


def _pct(used: Any, total: Any) -> float | None:
    try:
        u = float(used)
        t = float(total)
        if t <= 0:
            return None
        return round((u / t) * 100.0, 1)
    except (TypeError, ValueError):
        return None


def _int_or_none(val: Any) -> int | None:
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


_PLC_DIAGNOSTICS: tuple[_PlcDiagnosticSpec, ...] = (
    _PlcDiagnosticSpec(
        key="plc_mode",
        name="PLC mode",
        value_fn=lambda info: str(info.get("plc", {}).get("mode", "")).strip() or None,
    ),
    _PlcDiagnosticSpec(
        key="plc_uptime",
        name="PLC uptime",
        value_fn=lambda info: _int_or_none(info.get("plc", {}).get("uptime_s")),
        unit=UnitOfTime.SECONDS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    _PlcDiagnosticSpec(
        key="plc_user_program",
        name="User program",
        value_fn=lambda info: (
            str(info.get("plc", {}).get("userProg", {}).get("name", "")).strip() or None
        ),
    ),
    _PlcDiagnosticSpec(
        key="plc_code_usage",
        name="Code memory used",
        value_fn=lambda info: _pct(
            info.get("plc", {}).get("userProg", {}).get("resources", {}).get("usedCode"),
            info.get("plc", {}).get("userProg", {}).get("resources", {}).get("maxCode"),
        ),
        unit=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    _PlcDiagnosticSpec(
        key="plc_r_memory_usage",
        name="R memory used",
        value_fn=lambda info: _pct(
            info.get("plc", {}).get("userProg", {}).get("resources", {}).get("usedR"),
            info.get("plc", {}).get("userProg", {}).get("resources", {}).get("maxR"),
        ),
        unit=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    _PlcDiagnosticSpec(
        key="plc_retain_usage",
        name="Retain memory used",
        value_fn=lambda info: _pct(
            info.get("plc", {}).get("userProg", {}).get("resources", {}).get("usedRetain"),
            info.get("plc", {}).get("userProg", {}).get("resources", {}).get("maxRetain"),
        ),
        unit=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    _PlcDiagnosticSpec(
        key="plc_storage_free",
        name="Internal storage free",
        value_fn=lambda info: _int_or_none(
            info.get("plc", {}).get("storage", {}).get("internal", {}).get("free_KB")
        ),
        unit=UnitOfInformation.KILOBYTES,
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi sensors and PLC diagnostics from a config entry."""
    runtime = entry.runtime_data
    entities: list[SensorEntity] = [
        TecoApiSensor(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.sensors
    ]

    # Add PLC hub diagnostic sensors powered by GetInfo on the slow coordinator
    for spec in _PLC_DIAGNOSTICS:
        entities.append(
            TecoApiPlcDiagnosticSensor(
                entry=entry,
                coordinator=runtime.slow_coordinator,
                spec=spec,
                plc_info=runtime.plc_info,
            )
        )

    async_add_entities(entities)


class TecoApiSensor(TecoApiEntity, SensorEntity):
    """Representation of a Teco PLC sensor."""

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator: TecoApiCoordinator,
        descriptor: SensorDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the sensor entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._sensor = descriptor

        dev_class = (
            _SENSOR_DEVICE_CLASS_MAP.get(descriptor.device_class.lower())
            if descriptor.device_class
            else None
        )
        self._attr_device_class = dev_class
        self._attr_native_unit_of_measurement = _normalize_unit(
            descriptor.unit, dev_class
        )
        if descriptor.state_class:
            self._attr_state_class = _STATE_CLASS_MAP.get(descriptor.state_class)

        if descriptor.precision is not None:
            self._attr_suggested_display_precision = descriptor.precision
        elif dev_class in (SensorDeviceClass.TEMPERATURE, SensorDeviceClass.HUMIDITY):
            self._attr_suggested_display_precision = 1
        elif dev_class == SensorDeviceClass.PRESSURE:
            self._attr_suggested_display_precision = 2

    @property
    def native_value(self) -> Any:
        """Return the current sensor value."""
        return self.coordinator.get_value(
            self._sensor.poll_path, self._sensor.value_path
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose PLC variable path."""
        return {"plc_object": self._sensor.value_path}


class TecoApiPlcDiagnosticSensor(CoordinatorEntity[TecoApiCoordinator], SensorEntity):
    """Diagnostic sensor for the Tecomat PLC hub from GetInfo."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator: TecoApiCoordinator,
        spec: _PlcDiagnosticSpec,
        plc_info: dict[str, Any],
    ) -> None:
        """Initialize the PLC diagnostic sensor."""
        super().__init__(coordinator)
        self._spec = spec
        self._attr_unique_id = f"{entry_stable_id(entry)}_{spec.key}"
        self._attr_translation_key = spec.key
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_device_class = spec.device_class
        self._attr_state_class = spec.state_class
        if spec.suggested_display_precision is not None:
            self._attr_suggested_display_precision = spec.suggested_display_precision
        self._attr_device_info = build_hub_device_info(entry, plc_info)

    @property
    def native_value(self) -> Any:
        """Extract diagnostic value from latest GetInfo snapshot."""
        info = self.coordinator.plc_info
        if not info:
            return None
        return self._spec.value_fn(info)
