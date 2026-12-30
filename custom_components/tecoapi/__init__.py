"""The TecoApi Home Assistant integration.

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

import logging
import math
import re
from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import TecoApiAuthError, TecoApiClient, TecoApiError, extract_path
from .const import (
    ATTR_ENTRY_ID,
    ATTR_OBJECT,
    ATTR_VALUE,
    CONF_AUTH_TYPE,
    CONF_DISCOVERY_SOURCE,
    CONF_ENABLE_BUTTON_TRIGGERS,
    CONF_ENABLE_BUTTONS,
    CONF_FAST_SCAN_INTERVAL,
    CONF_INVERT_COVER_POSITION,
    CONF_INVERT_WATER_VALVE_POSITION,
    CONF_MANIFEST_PATH,
    CONF_MAX_VARS_PER_BATCH,
    CONF_OBJECT_LEAVES,
    CONF_OBJECT_ROOTS,
    CONF_OBJECT_VAR_COUNTS,
    CONF_RESOURCE,
    CONF_SLOW_SCAN_INTERVAL,
    CONF_TIMEOUT,
    CONF_VERIFY_SSL,
    DEFAULT_ENABLE_BUTTON_TRIGGERS,
    DEFAULT_ENABLE_BUTTONS,
    DEFAULT_FAST_SCAN_INTERVAL,
    DEFAULT_INVERT_COVER_POSITION,
    DEFAULT_INVERT_WATER_VALVE_POSITION,
    DEFAULT_MANIFEST_PATH,
    DEFAULT_MAX_VARS_PER_BATCH,
    DEFAULT_SLOW_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DISCOVERY_SOURCE_GETLIST,
    DISCOVERY_SOURCE_MANIFEST,
    DOMAIN,
    LEGACY_DEFAULT_AUTH_TYPE,
    LEGACY_DEFAULT_VERIFY_SSL,
    PLATFORMS,
    SERVICE_GET_OBJECT,
    SERVICE_PULSE_OBJECT,
    SERVICE_PUT_OBJECT,
    SERVICE_REFRESH,
)
from .coordinator import TecoApiConfigEntry, TecoApiCoordinator, TecoApiRuntimeData
from .discovery import (
    discover_entities,
    group_leaf_paths_with_leaves,
    parse_tecoapi_pub_with_leaves,
)
from .entity import entry_stable_id

_LOGGER = logging.getLogger(__name__)
_VALID_OBJECT_PATH_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\[\],]*$")
_MAX_PUT_STRING_LEN = 255


def _validate_object_path(raw: str) -> str:
    """Validate a TecoApi object path passed to a Home Assistant service call."""
    if not isinstance(raw, str) or any(ch in raw for ch in ("\r", "\n", "\t")):
        raise ServiceValidationError(
            f"Invalid TecoApi object path '{raw}'. Control characters are not permitted."
        )
    cleaned = raw.strip()
    if not cleaned or not _VALID_OBJECT_PATH_RE.match(cleaned):
        raise ServiceValidationError(
            f"Invalid TecoApi object path '{raw}'. Expected dotted PLC path such as 'Main.lightLiving.apiOut'"
        )
    return cleaned


def _validate_put_value(val: Any) -> bool | int | float | str:
    """Validate a scalar value passed to tecoapi.put_object (no null/containers/non-ASCII)."""
    if val is None or not isinstance(val, (bool, int, float, str)):
        raise ServiceValidationError(
            f"Unsupported value type '{type(val).__name__}' for tecoapi.put_object; "
            "expected a boolean, finite number, or ASCII string"
        )
    if isinstance(val, float) and not math.isfinite(val):
        raise ServiceValidationError(
            f"Non-finite numeric value '{val}' is not permitted for tecoapi.put_object"
        )
    if isinstance(val, str):
        if len(val) > _MAX_PUT_STRING_LEN:
            raise ServiceValidationError(
                f"String value length ({len(val)}) exceeds the TecoApi 255-character limit"
            )
        if not val.isascii():
            raise ServiceValidationError(
                "Non-ASCII characters are not supported by Tecomat TecoApi string writes"
            )
    return val

_SERVICE_GET_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_OBJECT): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

_SERVICE_PUT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_OBJECT): cv.string,
        vol.Required(ATTR_VALUE): cv.match_all,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

_SERVICE_PULSE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_OBJECT): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

_SERVICE_REFRESH_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up domain-level TecoApi services once."""
    _async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TecoApiConfigEntry) -> bool:
    """Set up TecoApi from a config entry."""
    opts = entry.options
    resource: str = entry.data[CONF_RESOURCE]
    username: str | None = entry.data.get(CONF_USERNAME) or None
    password: str | None = entry.data.get(CONF_PASSWORD) or None
    verify_ssl: bool = entry.data.get(CONF_VERIFY_SSL, LEGACY_DEFAULT_VERIFY_SSL)
    auth_type: str = entry.data.get(CONF_AUTH_TYPE, LEGACY_DEFAULT_AUTH_TYPE)
    timeout: float = float(entry.data.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))
    max_vars: int = int(opts.get(CONF_MAX_VARS_PER_BATCH, DEFAULT_MAX_VARS_PER_BATCH))
    fast_interval = timedelta(
        seconds=int(opts.get(CONF_FAST_SCAN_INTERVAL, DEFAULT_FAST_SCAN_INTERVAL))
    )
    slow_interval = timedelta(
        seconds=int(opts.get(CONF_SLOW_SCAN_INTERVAL, DEFAULT_SLOW_SCAN_INTERVAL))
    )
    enable_buttons: bool = bool(opts.get(CONF_ENABLE_BUTTONS, DEFAULT_ENABLE_BUTTONS))
    enable_button_triggers: bool = bool(
        opts.get(CONF_ENABLE_BUTTON_TRIGGERS, DEFAULT_ENABLE_BUTTON_TRIGGERS)
    )
    invert_cover: bool = bool(
        opts.get(CONF_INVERT_COVER_POSITION, DEFAULT_INVERT_COVER_POSITION)
    )
    invert_water_valve: bool = bool(
        opts.get(
            CONF_INVERT_WATER_VALVE_POSITION, DEFAULT_INVERT_WATER_VALVE_POSITION
        )
    )

    session = async_get_clientsession(hass, verify_ssl=verify_ssl)
    client = TecoApiClient(
        session,
        resource,
        username=username,
        password=password,
        auth_type=auth_type,
        timeout=timeout,
        max_vars_per_batch=max_vars,
    )

    var_counts: dict[str, int] = dict(entry.data.get(CONF_OBJECT_VAR_COUNTS) or {})
    if var_counts:
        client.seed_var_counts(var_counts)
    stored_leaves = entry.data.get(CONF_OBJECT_LEAVES)
    if isinstance(stored_leaves, dict) and stored_leaves:
        client.seed_root_leaves(stored_leaves)

    # Fetch PLC info & discover all configured objects in one batched pass
    discovery_source = entry.data.get(CONF_DISCOVERY_SOURCE)
    manifest_path = str(entry.data.get(CONF_MANIFEST_PATH) or DEFAULT_MANIFEST_PATH)
    try:
        plc_info = await client.async_get_info()
        object_roots: list[str] = list(entry.data.get(CONF_OBJECT_ROOTS) or [])

        if discovery_source == DISCOVERY_SOURCE_MANIFEST:
            try:
                manifest_pub = await client.async_get_manifest_pub(manifest_path)
            except TecoApiAuthError:
                raise
            except TecoApiError as err:
                _LOGGER.warning(
                    "Could not refresh PLC manifest '%s' (%s); using cached object list",
                    manifest_path,
                    err,
                )
                manifest_pub = None
            if manifest_pub:
                m_roots, m_counts, m_leaves = parse_tecoapi_pub_with_leaves(
                    manifest_pub, max_vars_per_root=max_vars
                )
                prefix = f"{manifest_path}."
                m_roots = [
                    r
                    for r in m_roots
                    if r != manifest_path and not r.startswith(prefix)
                ]
                allowed = set(m_roots)
                m_counts = {k: v for k, v in m_counts.items() if k in allowed}
                m_leaves = {k: v for k, v in m_leaves.items() if k in allowed}
                if m_roots:
                    object_roots = m_roots
                    client.seed_var_counts(m_counts)
                    client.seed_root_leaves(m_leaves)
        elif not object_roots or discovery_source == DISCOVERY_SOURCE_GETLIST:
            listed = await client.async_get_list()
            if listed:
                object_roots, listed_counts, listed_leaves = (
                    group_leaf_paths_with_leaves(listed, max_vars_per_root=max_vars)
                )
                client.seed_var_counts(listed_counts)
                client.seed_root_leaves(listed_leaves)

        initial_objects = (
            await client.async_get_objects(object_roots) if object_roots else {}
        )
    except TecoApiAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except TecoApiError as err:
        raise ConfigEntryNotReady(f"Unable to connect to Teco PLC: {err}") from err

    discovery = discover_entities(
        initial_objects,
        include_buttons=enable_buttons,
        include_button_triggers=enable_button_triggers,
    )
    _LOGGER.info(
        "TecoApi discovered %d entities across %d devices (fast=%d paths, slow=%d paths)",
        discovery.total_entities,
        len(discovery.devices),
        len(discovery.fast_poll_paths),
        len(discovery.slow_poll_paths),
    )

    # Seed initial coordinator snapshots from the discovery fetch (zero redundant startup polls!)
    def _seed_snapshot(paths: list[str]) -> dict[str, Any]:
        snap: dict[str, Any] = {}
        for p in paths:
            if p in initial_objects:
                snap[p] = initial_objects[p]
            else:
                for root_k, root_v in initial_objects.items():
                    if p.startswith(f"{root_k}.") and isinstance(root_v, dict):
                        extracted = extract_path(root_v, p[len(root_k) + 1 :])
                        if extracted is not None:
                            snap[p] = extracted
                            break
        return snap

    fast_initial = _seed_snapshot(discovery.fast_poll_paths)
    slow_initial = _seed_snapshot(discovery.slow_poll_paths)

    fast_coordinator = TecoApiCoordinator(
        hass,
        entry,
        client,
        discovery.fast_poll_paths,
        tier="fast",
        update_interval=fast_interval,
        include_info=False,
        initial_data=fast_initial,
    )
    slow_coordinator = TecoApiCoordinator(
        hass,
        entry,
        client,
        discovery.slow_poll_paths,
        tier="slow",
        update_interval=slow_interval,
        include_info=True,
        initial_data=slow_initial,
        initial_info=plc_info,
        auto_reload_on_prog_change=discovery_source
        in (DISCOVERY_SOURCE_GETLIST, DISCOVERY_SOURCE_MANIFEST),
        on_plc_restart=fast_coordinator.mark_plc_restart,
    )

    # Pre-register PLC hub device so child sub-devices link via modern `via_device_id` (HA 2026.8+)
    plc = plc_info.get("plc", {}) if isinstance(plc_info, dict) else {}
    plc_type = str(plc.get("type") or "Foxtrot").strip()
    family = str(plc.get("family") or "").strip()
    hub_kwargs: dict[str, Any] = {
        "config_entry_id": entry.entry_id,
        "identifiers": {(DOMAIN, entry_stable_id(entry))},
        "name": entry.title or f"Tecomat {plc_type}",
        "manufacturer": "Teco",
        "model": f"{family} {plc_type}".strip(),
        "sw_version": str(plc.get("version") or "").strip() or None,
        "serial_number": str(plc.get("serialNumber") or "").strip() or None,
    }
    mac = str(plc.get("mac") or "").strip() or None
    if mac:
        hub_kwargs["connections"] = {(dr.CONNECTION_NETWORK_MAC, mac)}
    hub_device = dr.async_get(hass).async_get_or_create(**hub_kwargs)

    entry.runtime_data = TecoApiRuntimeData(
        client=client,
        plc_info=plc_info,
        discovery=discovery,
        fast_coordinator=fast_coordinator,
        slow_coordinator=slow_coordinator,
        invert_cover_position=invert_cover,
        invert_water_valve_position=invert_water_valve,
        hub_device_id=hub_device.id,
    )

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        fast_coordinator.async_cancel_pending_refreshes()
        slow_coordinator.async_cancel_pending_refreshes()
        raise
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    _async_register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TecoApiConfigEntry) -> bool:
    """Unload a TecoApi config entry."""
    runtime = entry.runtime_data
    runtime.fast_coordinator.async_cancel_pending_refreshes()
    runtime.slow_coordinator.async_cancel_pending_refreshes()

    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(hass: HomeAssistant, entry: TecoApiConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


def _resolve_entry(
    hass: HomeAssistant, entry_id: str | None
) -> TecoApiConfigEntry:
    """Locate the target loaded TecoApi config entry for a service call."""
    entries: list[TecoApiConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise HomeAssistantError("No loaded TecoApi integration found")
    if entry_id:
        for entry in entries:
            if entry.entry_id == entry_id:
                return entry
        raise ServiceValidationError(f"TecoApi config entry '{entry_id}' not found")
    if len(entries) > 1:
        available = ", ".join(f"{e.title} ({e.entry_id})" for e in entries)
        raise ServiceValidationError(
            f"Multiple TecoApi PLCs are configured; specify 'entry_id'. Loaded entries: {available}"
        )
    return entries[0]


def _async_register_services(hass: HomeAssistant) -> None:
    """Register domain-level TecoApi actions once."""
    if hass.services.has_service(DOMAIN, SERVICE_PUT_OBJECT):
        return

    async def _handle_get_object(call: ServiceCall) -> ServiceResponse:
        entry = _resolve_entry(hass, call.data.get(ATTR_ENTRY_ID))
        obj = _validate_object_path(call.data[ATTR_OBJECT])
        try:
            value = await entry.runtime_data.client.async_get_object(obj)
        except TecoApiError as err:
            raise HomeAssistantError(f"Failed to read '{obj}': {err}") from err
        return {"object": obj, "value": value}

    async def _handle_put_object(call: ServiceCall) -> None:
        entry = _resolve_entry(hass, call.data.get(ATTR_ENTRY_ID))
        obj = _validate_object_path(call.data[ATTR_OBJECT])
        val = _validate_put_value(call.data[ATTR_VALUE])
        try:
            await entry.runtime_data.client.async_put_object(obj, val)
        except TecoApiError as err:
            raise HomeAssistantError(f"Failed to write '{obj}': {err}") from err

    async def _handle_pulse_object(call: ServiceCall) -> None:
        entry = _resolve_entry(hass, call.data.get(ATTR_ENTRY_ID))
        obj = _validate_object_path(call.data[ATTR_OBJECT])
        try:
            await entry.runtime_data.client.async_put_object(obj, True)
        except TecoApiError as err:
            raise HomeAssistantError(f"Failed to pulse '{obj}': {err}") from err

    async def _handle_refresh(call: ServiceCall) -> None:
        entry = _resolve_entry(hass, call.data.get(ATTR_ENTRY_ID))
        await entry.runtime_data.fast_coordinator.async_request_refresh()
        await entry.runtime_data.slow_coordinator.async_request_refresh()

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_OBJECT,
        _handle_get_object,
        schema=_SERVICE_GET_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_PUT_OBJECT,
        _handle_put_object,
        schema=_SERVICE_PUT_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_PULSE_OBJECT,
        _handle_pulse_object,
        schema=_SERVICE_PULSE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH,
        _handle_refresh,
        schema=_SERVICE_REFRESH_SCHEMA,
    )
