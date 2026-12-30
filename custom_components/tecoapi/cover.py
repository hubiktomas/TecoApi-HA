"""Cover platform for TecoApi (fb_HAJalousie blinds, windows, canopies).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import CoverDescriptor
from .entity import TecoApiEntity, validate_finite_float

PARALLEL_UPDATES = 0

_COVER_CLASS_MAP: dict[str, CoverDeviceClass] = {
    "awning": CoverDeviceClass.AWNING,
    "blind": CoverDeviceClass.BLIND,
    "canopy": CoverDeviceClass.AWNING,
    "curtain": CoverDeviceClass.CURTAIN,
    "damper": CoverDeviceClass.DAMPER,
    "door": CoverDeviceClass.DOOR,
    "garage": CoverDeviceClass.GARAGE,
    "gate": CoverDeviceClass.GATE,
    "shade": CoverDeviceClass.SHADE,
    "shutter": CoverDeviceClass.SHUTTER,
    "window": CoverDeviceClass.WINDOW,
}


def _infer_cover_device_class(descriptor: CoverDescriptor) -> CoverDeviceClass:
    """Infer the best CoverDeviceClass, prioritizing explicit PLC apiClass over name hints."""
    explicit = (descriptor.cover_class or "").strip().lower()
    if explicit and explicit != "blind" and explicit in _COVER_CLASS_MAP:
        return _COVER_CLASS_MAP[explicit]

    lower_name = descriptor.name.lower()
    if "canopy" in lower_name or "pergola" in lower_name:
        return CoverDeviceClass.AWNING
    if "window" in lower_name and "blind" not in lower_name and "shutter" not in lower_name:
        return CoverDeviceClass.WINDOW
    if explicit in _COVER_CLASS_MAP:
        return _COVER_CLASS_MAP[explicit]
    return CoverDeviceClass.BLIND


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi covers from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiCover(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            invert_position=runtime.invert_cover_position,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.covers
    ]
    async_add_entities(entities)


class TecoApiCover(TecoApiEntity, CoverEntity):
    """Representation of a Teco PLC fb_HAJalousie cover."""

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: CoverDescriptor,
        plc_info: dict[str, Any],
        *,
        invert_position: bool,
        device_descriptor=None,
    ) -> None:
        """Initialize the cover entity."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._cover = descriptor
        self._invert_position = invert_position
        self._attr_device_class = _infer_cover_device_class(descriptor)

        features = (
            CoverEntityFeature.OPEN
            | CoverEntityFeature.CLOSE
            | CoverEntityFeature.STOP
        )
        if descriptor.has_tilt:
            features |= CoverEntityFeature.OPEN_TILT | CoverEntityFeature.CLOSE_TILT
        if descriptor.has_set_position:
            features |= CoverEntityFeature.SET_POSITION
        self._attr_supported_features = features

    @property
    def _open_cmd_key(self) -> str:
        return "apiUp" if self._invert_position else "apiDw"

    @property
    def _close_cmd_key(self) -> str:
        return "apiDw" if self._invert_position else "apiUp"

    @property
    def _open_out_key(self) -> str:
        return "apiOutUp" if self._invert_position else "apiOutDw"

    @property
    def _close_out_key(self) -> str:
        return "apiOutDw" if self._invert_position else "apiOutUp"

    @property
    def _tilt_open_cmd_key(self) -> str:
        return "apiRotUp" if self._invert_position else "apiRotDw"

    @property
    def _tilt_close_cmd_key(self) -> str:
        return "apiRotDw" if self._invert_position else "apiRotUp"

    @property
    def current_cover_position(self) -> int | None:
        """Return current position (0 = closed, 100 = open)."""
        data = self._get_object_dict(self._cover.object_path)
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
        """Return True if the cover is currently moving toward 100% open."""
        data = self._get_object_dict(self._cover.object_path)
        if data is None:
            return None
        return bool(data.get(self._open_out_key, False))

    @property
    def is_closing(self) -> bool | None:
        """Return True if the cover is currently moving toward 0% closed."""
        data = self._get_object_dict(self._cover.object_path)
        if data is None:
            return None
        return bool(data.get(self._close_out_key, False))

    @property
    def is_closed(self) -> bool | None:
        """Return True if the cover is fully closed (position == 0)."""
        pos = self.current_cover_position
        return pos == 0 if pos is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose additional fb_HAJalousie telemetry."""
        data = self._get_object_dict(self._cover.object_path)
        if not data:
            return None
        attrs: dict[str, Any] = {"plc_object": self._cover.object_path}
        for src, dst in (
            ("apiSig", "running"),
            ("apiBlockLatched", "blocked"),
        ):
            if src in data:
                attrs[dst] = data[src]
        return attrs

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the cover (moving toward HA 100%)."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.{self._open_cmd_key}": True},
            poll_path=self._cover.poll_path,
            optimistic={
                f"{self._cover.object_path}.{self._open_out_key}": True,
                f"{self._cover.object_path}.{self._close_out_key}": False,
            },
        )

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the cover (moving toward HA 0%)."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.{self._close_cmd_key}": True},
            poll_path=self._cover.poll_path,
            optimistic={
                f"{self._cover.object_path}.{self._open_out_key}": False,
                f"{self._cover.object_path}.{self._close_out_key}": True,
            },
        )

    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop the cover."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiStop": True},
            poll_path=self._cover.poll_path,
            optimistic={
                f"{self._cover.object_path}.apiOutUp": False,
                f"{self._cover.object_path}.apiOutDw": False,
            },
        )

    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        """Step-tilt slats toward open."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.{self._tilt_open_cmd_key}": True},
            poll_path=self._cover.poll_path,
        )

    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        """Step-tilt slats toward closed."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.{self._tilt_close_cmd_key}": True},
            poll_path=self._cover.poll_path,
        )

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move cover to a target position (when PLC exposes apiSetPosition)."""
        validated = validate_finite_float(kwargs[ATTR_POSITION], field_name="position")
        position = max(0, min(100, int(round(validated))))
        plc_pos = (100 - position) if self._invert_position else position
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiSetPosition": plc_pos},
            poll_path=self._cover.poll_path,
        )
