"""Event platform for TecoApi (fb_HAButton click & press counter detection).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TecoApiConfigEntry
from .discovery import EventDescriptor
from .entity import TecoApiEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TecoApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up TecoApi button event entities from a config entry."""
    runtime = entry.runtime_data
    entities = [
        TecoApiButtonEvent(
            entry=entry,
            coordinator=runtime.coordinator_for(desc.poll_tier),
            descriptor=desc,
            plc_info=runtime.plc_info,
            device_descriptor=runtime.discovery.devices.get(desc.device_key)
            if desc.device_key
            else None,
        )
        for desc in runtime.discovery.events
    ]
    async_add_entities(entities)


_MAX_PLAUSIBLE_COUNTER_DELTA = 20  # Larger jumps indicate a PLC reboot / counter reset to 0


class TecoApiButtonEvent(TecoApiEntity, EventEntity):
    """Representation of a Teco PLC fb_HAButton as a Home Assistant EventEntity.

    Uses wrap-safe USINT counter deltas (apiClickCnt / apiPressCnt) so button
    clicks and long presses are reliably detected across HTTP poll intervals.
    """

    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = ["click", "press"]

    def __init__(
        self,
        entry: TecoApiConfigEntry,
        coordinator,
        descriptor: EventDescriptor,
        plc_info: dict[str, Any],
        device_descriptor=None,
    ) -> None:
        """Initialize the button event entity and seed initial counter baseline."""
        super().__init__(entry, coordinator, descriptor, plc_info, device_descriptor)
        self._btn = descriptor
        self._last_click_cnt: int | None = None
        self._last_press_cnt: int | None = None
        self._seen_restart_epoch: int = getattr(coordinator, "restart_epoch", 0)

        # Seed initial baseline from startup discovery data to avoid false triggers on boot
        initial = self._get_object_dict(descriptor.object_path)
        if initial is not None:
            self._last_click_cnt = self._parse_cnt(initial.get(descriptor.click_cnt_key))
            self._last_press_cnt = self._parse_cnt(initial.get(descriptor.press_cnt_key))

    @staticmethod
    def _parse_cnt(val: Any) -> int | None:
        if val is None or isinstance(val, bool):
            return None
        try:
            return int(val)
        except (TypeError, ValueError):
            return None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Detect click/press counter increments on every fast poll."""
        data = self._get_object_dict(self._btn.object_path)
        if data is not None:
            click_cnt = self._parse_cnt(data.get(self._btn.click_cnt_key))
            press_cnt = self._parse_cnt(data.get(self._btn.press_cnt_key))

            current_epoch = getattr(self.coordinator, "restart_epoch", 0)
            if current_epoch != self._seen_restart_epoch:
                # PLC rebooted or recovered from an outage: silently re-baseline counters
                # so wrap-around from 240..255 back to 0 never emits a spurious event.
                self._seen_restart_epoch = current_epoch
                self._last_click_cnt = click_cnt
                self._last_press_cnt = press_cnt
                self.async_write_ha_state()
                return

            if click_cnt is not None:
                if self._last_click_cnt is not None and click_cnt != self._last_click_cnt:
                    delta = (click_cnt - self._last_click_cnt) % 256
                    if 0 < delta <= _MAX_PLAUSIBLE_COUNTER_DELTA:
                        self._trigger_event(
                            "click", {"count": click_cnt, "delta": delta}
                        )
                self._last_click_cnt = click_cnt

            if press_cnt is not None:
                if self._last_press_cnt is not None and press_cnt != self._last_press_cnt:
                    delta = (press_cnt - self._last_press_cnt) % 256
                    if 0 < delta <= _MAX_PLAUSIBLE_COUNTER_DELTA:
                        self._trigger_event(
                            "press", {"count": press_cnt, "delta": delta}
                        )
                self._last_press_cnt = press_cnt

        self.async_write_ha_state()
