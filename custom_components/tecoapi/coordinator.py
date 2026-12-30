"""Dual-tier DataUpdateCoordinator and runtime state for TecoApi.

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    TecoApiAuthError,
    TecoApiClient,
    TecoApiError,
    extract_path,
)
from .const import (
    DEFAULT_POST_WRITE_REFRESH_DELAY,
    DOMAIN,
)
from .discovery import DiscoveryResult, PollTier

_LOGGER = logging.getLogger(__name__)


def _set_nested_value(root_data: dict[str, Any], poll_path: str, full_path: str, value: Any) -> None:
    """Optimistically update a nested key inside coordinator data."""
    if full_path == poll_path:
        root_data[poll_path] = value
        return

    if not full_path.startswith(f"{poll_path}."):
        return

    sub_path = full_path[len(poll_path) + 1 :]
    container = root_data.get(poll_path)
    if not isinstance(container, dict):
        return

    parts = sub_path.split(".")
    target = container
    for part in parts[:-1]:
        nxt = target.get(part)
        if not isinstance(nxt, dict):
            return
        target = nxt
    target[parts[-1]] = value


def _extract_prog_stamp(plc_info: Mapping[str, Any] | None) -> str:
    """Extract PLC userProg compilation stamp from a GetInfo payload."""
    if not isinstance(plc_info, Mapping):
        return ""
    plc = plc_info.get("plc")
    if not isinstance(plc, Mapping):
        return ""
    prog = plc.get("userProg")
    if not isinstance(prog, Mapping):
        return ""
    return str(prog.get("stamp") or "").strip()


def _extract_plc_uptime(plc_info: Mapping[str, Any] | None) -> int | None:
    """Extract PLC uptime_s integer from a GetInfo payload."""
    if not isinstance(plc_info, Mapping):
        return None
    plc = plc_info.get("plc")
    if not isinstance(plc, Mapping):
        return None
    raw = plc.get("uptime_s")
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


class TecoApiCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator managing batched polling for one TecoApi tier (fast or slow)."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: TecoApiClient,
        poll_paths: list[str],
        *,
        tier: PollTier,
        update_interval: timedelta,
        include_info: bool = False,
        initial_data: dict[str, Any] | None = None,
        initial_info: dict[str, Any] | None = None,
        auto_reload_on_prog_change: bool = False,
        on_plc_restart: Any = None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_{tier}",
            update_interval=update_interval,
        )
        self.client = client
        self.poll_paths = list(dict.fromkeys(poll_paths))
        self.tier = tier
        self.include_info = include_info
        self.plc_info: dict[str, Any] = dict(initial_info or {})
        self._auto_reload_on_prog_change = auto_reload_on_prog_change
        self._initial_prog_stamp = _extract_prog_stamp(initial_info)
        self._last_plc_uptime = _extract_plc_uptime(initial_info)
        self._on_plc_restart = on_plc_restart
        self._reload_triggered = False
        self._pending_refresh_tasks: dict[str, asyncio.Task[None]] = {}
        self._write_epoch: int = 0
        self._written_poll_paths: dict[str, int] = {}
        self.restart_epoch: int = 0
        self._needs_recovery_resync: bool = False

        if initial_data is not None:
            self.data = initial_data

    def mark_plc_restart(self) -> None:
        """Signal entities (e.g. button counters) to resync baselines without firing events."""
        self.restart_epoch += 1

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch all objects in this tier in optimized '&'-batched requests."""
        start_epoch = self._write_epoch
        try:
            data: dict[str, Any] = {}
            if self.poll_paths:
                data = await self.client.async_get_objects(self.poll_paths)
            # TA-015: If a write preempted an in-flight poll, refresh affected paths so stale data cannot win
            if self._write_epoch != start_epoch:
                stale_paths = [
                    p
                    for p, ep in list(self._written_poll_paths.items())
                    if ep > start_epoch and p in data
                ]
                for stale_path in stale_paths:
                    fresh = await self.client.async_get_object(stale_path)
                    if fresh is not None:
                        data[stale_path] = fresh
            if self.include_info:
                self.plc_info = await self.client.async_get_info()
                new_uptime = _extract_plc_uptime(self.plc_info)
                if (
                    new_uptime is not None
                    and self._last_plc_uptime is not None
                    and new_uptime < self._last_plc_uptime
                ):
                    self.mark_plc_restart()
                    if callable(self._on_plc_restart):
                        self._on_plc_restart()
                if new_uptime is not None:
                    self._last_plc_uptime = new_uptime
                if self._auto_reload_on_prog_change and not self._reload_triggered:
                    new_stamp = _extract_prog_stamp(self.plc_info)
                    if (
                        new_stamp
                        and self._initial_prog_stamp
                        and new_stamp != self._initial_prog_stamp
                    ):
                        self._reload_triggered = True
                        _LOGGER.info(
                            "PLC program stamp changed (%s -> %s); reloading TecoApi to rediscover entities",
                            self._initial_prog_stamp,
                            new_stamp,
                        )
                        self.hass.async_create_task(
                            self.hass.config_entries.async_reload(
                                self.config_entry.entry_id
                            )
                        )
                    elif new_stamp and not self._initial_prog_stamp:
                        self._initial_prog_stamp = new_stamp
            if self._needs_recovery_resync:
                self._needs_recovery_resync = False
                self.mark_plc_restart()
            return data
        except TecoApiAuthError as err:
            self._needs_recovery_resync = True
            raise ConfigEntryAuthFailed(str(err)) from err
        except TecoApiError as err:
            self._needs_recovery_resync = True
            raise UpdateFailed(str(err)) from err

    def get_value(self, poll_path: str, full_path: str | None = None) -> Any:
        """Read an object or nested field from the coordinator cache."""
        if not self.data or poll_path not in self.data:
            return None

        root_val = self.data[poll_path]
        if not full_path or full_path == poll_path:
            return root_val

        prefix = f"{poll_path}."
        if full_path.startswith(prefix):
            rel_path = full_path[len(prefix) :]
            if isinstance(root_val, Mapping):
                return extract_path(root_val, rel_path)
            return None

        if full_path.startswith(f"{poll_path}[") and isinstance(root_val, list):
            return extract_path(
                {"_root": root_val}, f"_root{full_path[len(poll_path) :]}"
            )

        # Fallback if a path was polled at another granularity
        return extract_path(self.data, full_path)

    async def async_write_and_refresh(
        self,
        writes: Mapping[str, Any],
        *,
        poll_path: str,
        optimistic: Mapping[str, Any] | None = None,
        refresh_delay: float = DEFAULT_POST_WRITE_REFRESH_DELAY,
    ) -> None:
        """Write to PLC with priority, update HA state optimistically, then verify."""
        try:
            await self.client.async_put_objects(writes)
        except TecoApiAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(f"PLC authentication failed: {err}") from err
        except TecoApiError as err:
            raise HomeAssistantError(f"Failed to send command to Teco PLC: {err}") from err

        self._write_epoch += 1
        self._written_poll_paths[poll_path] = self._write_epoch

        if optimistic and self.data is not None:
            updated = dict(self.data)
            if poll_path in updated and isinstance(updated[poll_path], dict):
                updated[poll_path] = copy.deepcopy(updated[poll_path])
            for full_path, val in optimistic.items():
                _set_nested_value(updated, poll_path, full_path, val)
            self.async_set_updated_data(updated)

        self._schedule_object_refresh(poll_path, delay=refresh_delay)

    def _schedule_object_refresh(self, poll_path: str, *, delay: float) -> None:
        """Schedule a fast single-object verification read after a write command."""
        existing = self._pending_refresh_tasks.get(poll_path)
        if existing and not existing.done():
            existing.cancel()

        async def _do_refresh() -> None:
            try:
                if delay > 0:
                    await asyncio.sleep(delay)
                fresh = await self.client.async_get_object(poll_path)
                if fresh is not None and self.data is not None:
                    updated = dict(self.data)
                    updated[poll_path] = fresh
                    self.async_set_updated_data(updated)
            except TecoApiError as err:
                _LOGGER.debug("Post-write refresh failed for %s: %s", poll_path, err)
            finally:
                if self._pending_refresh_tasks.get(poll_path) is asyncio.current_task():
                    self._pending_refresh_tasks.pop(poll_path, None)

        bg_factory = getattr(self.config_entry, "async_create_background_task", None)
        if callable(bg_factory):
            task = bg_factory(self.hass, _do_refresh(), name=f"tecoapi_refresh_{poll_path}")
        else:
            task = self.hass.async_create_task(_do_refresh())
        self._pending_refresh_tasks[poll_path] = task

    def async_cancel_pending_refreshes(self) -> None:
        """Cancel any scheduled post-write refresh tasks on unload."""
        for task in list(self._pending_refresh_tasks.values()):
            if not task.done():
                task.cancel()
        self._pending_refresh_tasks.clear()


@dataclass
class TecoApiRuntimeData:
    """Runtime container stored on ConfigEntry.runtime_data."""

    client: TecoApiClient
    plc_info: dict[str, Any]
    discovery: DiscoveryResult
    fast_coordinator: TecoApiCoordinator
    slow_coordinator: TecoApiCoordinator
    invert_cover_position: bool
    invert_water_valve_position: bool
    hub_device_id: str | None = None

    def coordinator_for(self, tier: PollTier) -> TecoApiCoordinator:
        """Return the coordinator responsible for the given tier."""
        return self.fast_coordinator if tier == "fast" else self.slow_coordinator


type TecoApiConfigEntry = ConfigEntry[TecoApiRuntimeData]
