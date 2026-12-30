"""Base entity and DeviceInfo helpers for TecoApi."""

from __future__ import annotations

from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TecoApiConfigEntry, TecoApiCoordinator
from .discovery import DeviceDescriptor, EntityDescriptor

_SUPPORTS_VIA_DEVICE_ID = "via_device_id" in getattr(
    DeviceInfo, "__dataclass_fields__", {}
)


def entry_stable_id(entry: TecoApiConfigEntry) -> str:
    """Return a hardware-stable identifier (MAC/serial unique_id) with entry_id fallback."""
    return entry.unique_id or entry.entry_id


def _parent_device_kwargs(entry: TecoApiConfigEntry) -> dict[str, Any]:
    """Return modern `via_device_id` (HA 2026.8+) or legacy `via_device` link kwargs."""
    runtime = getattr(entry, "runtime_data", None)
    hub_device_id = (
        getattr(runtime, "hub_device_id", None) if runtime is not None else None
    )
    if _SUPPORTS_VIA_DEVICE_ID:
        return {"via_device_id": hub_device_id} if hub_device_id else {}
    return {"via_device": (DOMAIN, entry_stable_id(entry))}


def build_hub_device_info(
    entry: TecoApiConfigEntry, plc_info: dict[str, Any]
) -> DeviceInfo:
    """Build DeviceInfo for the Teco PLC hub from GetInfo data."""
    plc = plc_info.get("plc", {}) if isinstance(plc_info, dict) else {}
    plc_type = str(plc.get("type") or "Foxtrot").strip()
    family = str(plc.get("family") or "").strip()
    model = f"{family} {plc_type}".strip()
    serial = str(plc.get("serialNumber") or "").strip() or None
    sw_version = str(plc.get("version") or "").strip() or None
    mac = str(plc.get("mac") or "").strip() or None
    hub_id = entry_stable_id(entry)

    kwargs: dict[str, Any] = {
        "identifiers": {(DOMAIN, hub_id)},
        "name": entry.title or f"Tecomat {plc_type}",
        "manufacturer": "Teco",
        "model": model,
        "sw_version": sw_version,
        "serial_number": serial,
    }
    if mac:
        kwargs["connections"] = {(CONNECTION_NETWORK_MAC, mac)}
    return DeviceInfo(**kwargs)


def build_child_device_info(
    entry: TecoApiConfigEntry, device: DeviceDescriptor
) -> DeviceInfo:
    """Build DeviceInfo for a logical PLC sub-device (room controller, valve, cover, Jablotron)."""
    hub_id = entry_stable_id(entry)
    kwargs: dict[str, Any] = {
        "identifiers": {(DOMAIN, f"{hub_id}:{device.key}")},
        "name": device.name,
        "manufacturer": device.manufacturer,
        "model": device.model,
        **_parent_device_kwargs(entry),
    }
    if device.area:
        kwargs["suggested_area"] = device.area
    return DeviceInfo(**kwargs)


class TecoApiEntity(CoordinatorEntity[TecoApiCoordinator]):
    """Base class for all TecoApi entities."""

    _attr_has_entity_name = True

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator: TecoApiCoordinator,
        descriptor: EntityDescriptor,
        plc_info: dict[str, Any],
        device_descriptor: DeviceDescriptor | None = None,
    ) -> None:
        """Initialize the TecoApi entity."""
        super().__init__(coordinator)
        self._entry = entry
        self._descriptor = descriptor
        self._attr_unique_id = f"{entry_stable_id(entry)}_{descriptor.key}"
        self._attr_name = descriptor.name
        if descriptor.icon:
            self._attr_icon = descriptor.icon

        if descriptor.entity_category == "diagnostic":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        elif descriptor.entity_category == "config":
            self._attr_entity_category = EntityCategory.CONFIG

        if device_descriptor is not None:
            self._attr_device_info = build_child_device_info(entry, device_descriptor)
        else:
            self._attr_device_info = build_hub_device_info(entry, plc_info)

    @property
    def available(self) -> bool:
        """Return True if coordinator succeeded and this entity's object is present."""
        if not super().available:
            return False
        return (
            self.coordinator.get_value(self._descriptor.poll_path) is not None
        )

    def _get_object_dict(self, object_path: str) -> dict[str, Any] | None:
        """Return the dict for the entity's PLC function block."""
        val = self.coordinator.get_value(self._descriptor.poll_path, object_path)
        return val if isinstance(val, dict) else None
