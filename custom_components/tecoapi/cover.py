"""Cover platform for TecoApi (fb_HAJalousie blinds, windows, canopies)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    ATTR_TILT_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import CoverDescriptor
from .entity import TecoApiEntity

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
        if descriptor.has_set_tilt_position:
            features |= CoverEntityFeature.SET_TILT_POSITION
        self._attr_supported_features = features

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
        """Return True if the cover is currently moving up (opening)."""
        data = self._get_object_dict(self._cover.object_path)
        if data is None:
            return None
        return bool(data.get("apiOutUp", False))

    @property
    def is_closing(self) -> bool | None:
        """Return True if the cover is currently moving down (closing)."""
        data = self._get_object_dict(self._cover.object_path)
        if data is None:
            return None
        return bool(data.get("apiOutDw", False))

    @property
    def is_closed(self) -> bool | None:
        """Return True if the cover is fully closed."""
        data = self._get_object_dict(self._cover.object_path)
        if data is None:
            return None
        closed_flag = "apiSigDw" if self._invert_position else "apiSigUp"
        open_flag = "apiSigUp" if self._invert_position else "apiSigDw"
        if data.get(closed_flag) is True:
            return True
        if data.get(open_flag) is True:
            return False
        pos = self.current_cover_position
        if pos is not None:
            return pos == 0
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose additional fb_HAJalousie telemetry."""
        data = self._get_object_dict(self._cover.object_path)
        if not data:
            return None
        attrs: dict[str, Any] = {"plc_object": self._cover.object_path}
        for src, dst in (
            ("apiSig", "running"),
            ("apiSigUp", "limit_up"),
            ("apiSigDw", "limit_down"),
            ("apiBlockLatched", "blocked"),
            ("apiBlock", "blocked"),
            ("apiUpDwTime", "travel_time"),
            ("apiPd", "tilt_pulse"),
        ):
            if src in data and dst not in attrs:
                attrs[dst] = data[src]
        return attrs

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open (raise) the cover."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiUp": True},
            poll_path=self._cover.poll_path,
            optimistic={
                f"{self._cover.object_path}.apiOutUp": True,
                f"{self._cover.object_path}.apiOutDw": False,
            },
        )

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close (lower) the cover."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiDw": True},
            poll_path=self._cover.poll_path,
            optimistic={
                f"{self._cover.object_path}.apiOutUp": False,
                f"{self._cover.object_path}.apiOutDw": True,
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
        """Step-tilt slats open (rotate up)."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiRotUp": True},
            poll_path=self._cover.poll_path,
        )

    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        """Step-tilt slats closed (rotate down)."""
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiRotDw": True},
            poll_path=self._cover.poll_path,
        )

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move cover to a target position (when PLC exposes apiSetPosition)."""
        position = int(kwargs[ATTR_POSITION])
        plc_pos = (100 - position) if self._invert_position else position
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiSetPosition": plc_pos},
            poll_path=self._cover.poll_path,
        )

    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        """Set cover tilt position (when PLC exposes apiSetTiltPosition)."""
        tilt = int(kwargs[ATTR_TILT_POSITION])
        await self.coordinator.async_write_and_refresh(
            {f"{self._cover.object_path}.apiSetTiltPosition": tilt},
            poll_path=self._cover.poll_path,
        )
