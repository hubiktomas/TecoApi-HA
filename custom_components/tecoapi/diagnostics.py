"""Diagnostics support for TecoApi.

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_RESOURCE
from .coordinator import TecoApiConfigEntry

TO_REDACT = {CONF_RESOURCE, CONF_USERNAME, CONF_PASSWORD, "mac", "serialNumber"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TecoApiConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a TecoApi config entry."""
    runtime = entry.runtime_data
    discovery = runtime.discovery

    return {
        "config_entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "plc_info": async_redact_data(runtime.slow_coordinator.plc_info, TO_REDACT),
        "client_metrics": asdict(runtime.client.metrics),
        "polling": {
            "fast_poll_paths_count": len(runtime.fast_coordinator.poll_paths),
            "slow_poll_paths_count": len(runtime.slow_coordinator.poll_paths),
            "fast_last_update_success": runtime.fast_coordinator.last_update_success,
            "slow_last_update_success": runtime.slow_coordinator.last_update_success,
        },
        "discovered_counts": {
            "devices": len(discovery.devices),
            "lights": len(discovery.lights),
            "switches": len(discovery.switches),
            "covers": len(discovery.covers),
            "valves": len(discovery.valves),
            "climates": len(discovery.climates),
            "buttons": len(discovery.buttons),
            "sensors": len(discovery.sensors),
            "binary_sensors": len(discovery.binary_sensors),
            "events": len(discovery.events),
            "numbers": len(discovery.numbers),
            "alarms": len(discovery.alarms),
            "total_entities": discovery.total_entities,
        },
    }
