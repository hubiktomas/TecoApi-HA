"""Lightweight Home Assistant & aiohttp stubs for running unit tests without HA Core."""

from __future__ import annotations

import asyncio
import importlib.util
import math
import sys
import types
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum, IntFlag, StrEnum
from typing import Any


def install_stubs() -> None:
    """Install minimal homeassistant, aiohttp, and voluptuous stubs if not already installed."""
    if "voluptuous" not in sys.modules and importlib.util.find_spec("voluptuous") is None:
        vol_mod = types.ModuleType("voluptuous")

        class Invalid(Exception):
            pass

        _UNDEFINED = object()

        class _Marker:
            def __init__(self, key: Any, default: Any = _UNDEFINED) -> None:
                self.schema = key
                self.default = default

            def __hash__(self) -> int:
                return hash((type(self), self.schema))

            def __eq__(self, other: object) -> bool:
                return isinstance(other, _Marker) and self.schema == other.schema

        class Required(_Marker):
            pass

        class Optional(_Marker):
            pass

        def _apply_validator(validator: Any, value: Any) -> Any:
            if isinstance(validator, list) and len(validator) == 1:
                if not isinstance(value, list):
                    raise Invalid(f"expected list, got {type(value).__name__}")
                return [_apply_validator(validator[0], item) for item in value]
            if callable(validator):
                return validator(value)
            return value

        class Schema:
            def __init__(self, schema: Any, **kw: Any) -> None:
                self.schema = schema

            def __call__(self, data: Any) -> Any:
                if not isinstance(self.schema, dict):
                    return _apply_validator(self.schema, data)
                if not isinstance(data, dict):
                    raise Invalid("expected dict")
                out: dict[str, Any] = {}
                allowed_keys: set[Any] = set()
                for marker, validator in self.schema.items():
                    if isinstance(marker, _Marker):
                        key = marker.schema
                        is_req = isinstance(marker, Required)
                        default = marker.default
                    else:
                        key = marker
                        is_req = True
                        default = _UNDEFINED
                    allowed_keys.add(key)
                    if key in data:
                        out[key] = _apply_validator(validator, data[key])
                    elif default is not _UNDEFINED:
                        out[key] = default() if callable(default) else default
                    elif is_req:
                        raise Invalid(f"required key not provided @ data['{key}']")
                extra = set(data.keys()) - allowed_keys
                if extra:
                    raise Invalid(f"extra keys not allowed: {sorted(extra)}")
                return out

        def All(*validators: Any, **kw: Any) -> Any:
            def _run(value: Any) -> Any:
                cur = value
                for fn in validators:
                    cur = _apply_validator(fn, cur)
                return cur

            return _run

        def Coerce(typ: Any) -> Any:
            def _coerce(value: Any) -> Any:
                try:
                    return typ(value)
                except (TypeError, ValueError) as err:
                    raise Invalid(f"cannot coerce {value!r} to {typ}") from err

            return _coerce

        def Range(*, min: Any = None, max: Any = None) -> Any:  # noqa: A002
            def _check(value: Any) -> Any:
                if isinstance(value, float) and not math.isfinite(value):
                    raise Invalid(f"value must be finite, got {value!r}")
                if min is not None and value < min:
                    raise Invalid(f"value {value} must be >= {min}")
                if max is not None and value > max:
                    raise Invalid(f"value {value} must be <= {max}")
                return value

            return _check

        def In(vals: Any) -> Any:
            def _check(value: Any) -> Any:
                if value not in vals:
                    raise Invalid(f"value {value!r} not in {vals!r}")
                return value

            return _check

        vol_mod.Invalid = Invalid
        vol_mod.Schema = Schema
        vol_mod.Required = Required
        vol_mod.Optional = Optional
        vol_mod.All = All
        vol_mod.Coerce = Coerce
        vol_mod.Range = Range
        vol_mod.In = In
        sys.modules["voluptuous"] = vol_mod

    if "aiohttp" not in sys.modules and importlib.util.find_spec("aiohttp") is None:
        aiohttp_mod = types.ModuleType("aiohttp")

        class ClientError(Exception):
            pass

        class BasicAuth:
            def __init__(self, login: str, password: str = "") -> None:
                self.login = login
                self.password = password

        class ClientSession:
            pass

        aiohttp_mod.ClientError = ClientError
        aiohttp_mod.BasicAuth = BasicAuth
        aiohttp_mod.ClientSession = ClientSession
        sys.modules["aiohttp"] = aiohttp_mod

    if "homeassistant" in sys.modules:
        return

    def _pkg(name: str) -> types.ModuleType:
        mod = types.ModuleType(name)
        mod.__path__ = []  # type: ignore[attr-defined]
        sys.modules[name] = mod
        return mod

    _pkg("homeassistant")
    _pkg("homeassistant.components")
    _pkg("homeassistant.helpers")

    # homeassistant.const
    const_mod = _pkg("homeassistant.const")

    class Platform(StrEnum):
        ALARM_CONTROL_PANEL = "alarm_control_panel"
        BINARY_SENSOR = "binary_sensor"
        BUTTON = "button"
        CLIMATE = "climate"
        COVER = "cover"
        EVENT = "event"
        LIGHT = "light"
        NUMBER = "number"
        SENSOR = "sensor"
        SWITCH = "switch"
        VALVE = "valve"

    class EntityCategory(StrEnum):
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    class UnitOfTemperature(StrEnum):
        CELSIUS = "°C"

    class UnitOfTime(StrEnum):
        SECONDS = "s"

    class UnitOfInformation(StrEnum):
        KILOBYTES = "kB"

    class UnitOfRatio(StrEnum):
        PARTS_PER_MILLION = "ppm"

    const_mod.Platform = Platform
    const_mod.EntityCategory = EntityCategory
    const_mod.PERCENTAGE = "%"
    const_mod.CONCENTRATION_PARTS_PER_MILLION = "ppm"
    const_mod.UnitOfTemperature = UnitOfTemperature
    const_mod.UnitOfTime = UnitOfTime
    const_mod.UnitOfInformation = UnitOfInformation
    const_mod.UnitOfRatio = UnitOfRatio
    const_mod.CONF_USERNAME = "username"
    const_mod.CONF_PASSWORD = "password"
    const_mod.ATTR_TEMPERATURE = "temperature"

    # homeassistant.core
    core_mod = _pkg("homeassistant.core")

    class _ServiceRegistry:
        def __init__(self) -> None:
            self._handlers: dict[tuple[str, str], dict[str, Any]] = {}

        def has_service(self, domain: str, service: str) -> bool:
            return (domain, service) in self._handlers

        def async_register(
            self,
            domain: str,
            service: str,
            handler: Any,
            schema: Any = None,
            supports_response: Any = None,
        ) -> None:
            self._handlers[(domain, service)] = {
                "handler": handler,
                "schema": schema,
                "supports_response": supports_response,
            }

        def async_remove(self, domain: str, service: str) -> None:
            self._handlers.pop((domain, service), None)

        async def async_call(
            self, domain: str, service: str, data: dict[str, Any] | None = None
        ) -> Any:
            entry = self._handlers[(domain, service)]
            payload = dict(data or {})
            schema = entry.get("schema")
            if schema is not None and callable(schema):
                import voluptuous as vol

                try:
                    payload = schema(payload)
                except vol.Invalid as err:
                    raise ServiceValidationError(str(err)) from err
            call = types.SimpleNamespace(data=payload)
            return await entry["handler"](call)

    class _ConfigEntriesManager:
        def __init__(self, hass: Any = None) -> None:
            self._hass = hass
            self.entries: list[Any] = []
            self.forwarded: list[tuple[str, list[Any]]] = []
            self.unloaded: list[tuple[str, list[Any]]] = []
            self.reloaded: list[str] = []
            self.scheduled_reloads: list[str] = []

        def async_loaded_entries(self, domain: str) -> list[Any]:
            return list(self.entries)

        async def async_forward_entry_setups(
            self, entry: Any, platforms: list[Any]
        ) -> None:
            self.forwarded.append((entry.entry_id, list(platforms)))

        async def async_unload_platforms(
            self, entry: Any, platforms: list[Any]
        ) -> bool:
            self.unloaded.append((entry.entry_id, list(platforms)))
            return True

        async def async_reload(self, entry_id: str) -> None:
            self.reloaded.append(entry_id)

        def async_schedule_reload(self, entry_id: str) -> None:
            self.scheduled_reloads.append(entry_id)
            if self._hass is not None:
                self._hass.async_create_task(self.async_reload(entry_id))

        def async_update_entry(
            self,
            entry: Any,
            *,
            data: dict[str, Any] | None = None,
            options: dict[str, Any] | None = None,
            title: str | None = None,
        ) -> bool:
            if data is not None:
                entry.data = dict(data)
            if options is not None:
                entry.options = dict(options)
            if title is not None:
                entry.title = title
            for listener in list(getattr(entry, "update_listeners", [])):
                if self._hass is not None:
                    self._hass.async_create_task(listener(self._hass, entry))
            return True

    class HomeAssistant:
        def __init__(self) -> None:
            self.tasks: list[Any] = []
            self.services = _ServiceRegistry()
            self.config_entries = _ConfigEntriesManager(self)
            self.uploaded_files: dict[str, str] = {}
            self._client_session: Any = None
            self.requested_verify_ssl: list[bool] = []

        def set_client_session(self, session: Any) -> None:
            """Attach a real aiohttp.ClientSession for zero-mock loopback tests."""
            self._client_session = session

        def async_create_task(self, coro: Any) -> Any:
            task = asyncio.create_task(coro)
            self.tasks.append(task)
            return task

        async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
            return func(*args)

    core_mod.HomeAssistant = HomeAssistant
    core_mod.callback = lambda fn: fn
    core_mod.ServiceCall = object
    core_mod.ServiceResponse = dict
    core_mod.SupportsResponse = Enum("SupportsResponse", ["NONE", "OPTIONAL", "ONLY"])

    # homeassistant.exceptions
    exc_mod = _pkg("homeassistant.exceptions")

    class HomeAssistantError(Exception):
        pass

    class ServiceValidationError(HomeAssistantError):
        pass

    class ConfigEntryAuthFailed(HomeAssistantError):
        pass

    class ConfigEntryNotReady(HomeAssistantError):
        pass

    exc_mod.HomeAssistantError = HomeAssistantError
    exc_mod.ServiceValidationError = ServiceValidationError
    exc_mod.ConfigEntryAuthFailed = ConfigEntryAuthFailed
    exc_mod.ConfigEntryNotReady = ConfigEntryNotReady

    # homeassistant.config_entries
    ce_mod = _pkg("homeassistant.config_entries")

    class AbortFlow(Exception):
        def __init__(self, reason: str) -> None:
            super().__init__(reason)
            self.reason = reason

    class ConfigEntry:
        def __class_getitem__(cls, item: Any) -> type:
            return cls

        def __init__(
            self,
            entry_id: str = "entry_1",
            title: str = "Tecomat CP2000",
            data: dict[str, Any] | None = None,
            options: dict[str, Any] | None = None,
            unique_id: str | None = None,
        ) -> None:
            self.entry_id = entry_id
            self.title = title
            self.data = dict(data or {})
            self.options = dict(options or {})
            self.unique_id = unique_id
            self.runtime_data: Any = None
            self.reauth_started: bool = False
            self._unload_cbs: list[Any] = []
            self.update_listeners: list[Any] = []

        def async_start_reauth(self, hass: Any) -> None:
            self.reauth_started = True

        def add_update_listener(self, cb: Any) -> Any:
            self.update_listeners.append(cb)
            return lambda: self.update_listeners.remove(cb)

        def async_on_unload(self, cb: Any) -> None:
            self._unload_cbs.append(cb)

        def async_create_background_task(
            self, hass: Any, coro: Any, name: str | None = None
        ) -> Any:
            task = asyncio.create_task(coro)
            hass.tasks.append(task)
            return task

    class ConfigFlow:
        def __init_subclass__(cls, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            cls.domain = domain

        hass: Any = None
        _unique_id: str | None = None
        _configured_unique_ids: set[str]
        _reauth_entry: ConfigEntry | None = None
        _reconfigure_entry: ConfigEntry | None = None

        async def async_set_unique_id(self, unique_id: str | None) -> None:
            self._unique_id = unique_id

        def _abort_if_unique_id_configured(self) -> None:
            configured = getattr(self, "_configured_unique_ids", set())
            if self._unique_id and self._unique_id in configured:
                raise AbortFlow("already_configured")

        def _abort_if_unique_id_mismatch(self, *, reason: str = "wrong_account") -> None:
            entry = self._reconfigure_entry or self._reauth_entry
            if entry and entry.unique_id and self._unique_id != entry.unique_id:
                raise AbortFlow(reason)

        def _get_reauth_entry(self) -> ConfigEntry:
            assert self._reauth_entry is not None
            return self._reauth_entry

        def _get_reconfigure_entry(self) -> ConfigEntry:
            assert self._reconfigure_entry is not None
            return self._reconfigure_entry

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
            description_placeholders: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": dict(errors or {}),
                "description_placeholders": description_placeholders,
            }

        def async_create_entry(
            self, *, title: str, data: dict[str, Any]
        ) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

        def async_abort(
            self,
            *,
            reason: str,
            description_placeholders: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "abort",
                "reason": reason,
                "description_placeholders": description_placeholders,
            }

        def async_update_reload_and_abort(
            self, entry: ConfigEntry, *, data_updates: dict[str, Any]
        ) -> dict[str, Any]:
            entry.data.update(data_updates)
            return {
                "type": "abort",
                "reason": "reconfigure_successful",
                "data": dict(entry.data),
            }

    class OptionsFlow:
        config_entry: ConfigEntry

        def async_show_form(
            self, *, step_id: str, data_schema: Any = None, errors: dict[str, str] | None = None
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": dict(errors or {}),
            }

        def async_create_entry(self, *, title: str, data: dict[str, Any]) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

    ce_mod.AbortFlow = AbortFlow
    ce_mod.ConfigEntry = ConfigEntry
    ce_mod.ConfigFlow = ConfigFlow
    ce_mod.ConfigFlowResult = dict
    ce_mod.OptionsFlow = OptionsFlow

    # homeassistant.components.file_upload & diagnostics
    fu_mod = _pkg("homeassistant.components.file_upload")

    @contextmanager
    def process_uploaded_file(hass: Any, file_id: str):
        if file_id not in hass.uploaded_files:
            raise FileNotFoundError(file_id)
        yield hass.uploaded_files[file_id]

    fu_mod.process_uploaded_file = process_uploaded_file

    diag_mod = _pkg("homeassistant.components.diagnostics")

    def async_redact_data(data: Any, to_redact: set[str]) -> Any:
        if isinstance(data, dict):
            return {
                k: "**REDACTED**" if k in to_redact else async_redact_data(v, to_redact)
                for k, v in data.items()
            }
        if isinstance(data, list):
            return [async_redact_data(item, to_redact) for item in data]
        return data

    diag_mod.async_redact_data = async_redact_data

    # homeassistant.helpers.device_registry
    dr_mod = _pkg("homeassistant.helpers.device_registry")
    dr_mod.CONNECTION_NETWORK_MAC = "mac"

    @dataclass
    class DeviceInfo:
        identifiers: Any = None
        connections: Any = None
        name: str | None = None
        manufacturer: str | None = None
        model: str | None = None
        sw_version: str | None = None
        hw_version: str | None = None
        serial_number: str | None = None
        suggested_area: str | None = None
        via_device: Any = None
        via_device_id: str | None = None

    class _DeviceRegistryStub:
        def __init__(self) -> None:
            self.devices: dict[str, Any] = {}
            self._counter = 0

        def async_get_or_create(self, **kwargs: Any) -> Any:
            key = repr(sorted(kwargs.get("identifiers") or []))
            if key not in self.devices:
                self._counter += 1
                self.devices[key] = types.SimpleNamespace(
                    id=f"dev_{self._counter}", **kwargs
                )
            return self.devices[key]

    def _dr_async_get(hass: Any) -> _DeviceRegistryStub:
        reg = getattr(hass, "_device_registry", None)
        if reg is None:
            reg = _DeviceRegistryStub()
            hass._device_registry = reg
        return reg

    dr_mod.DeviceInfo = DeviceInfo
    dr_mod.async_get = _dr_async_get

    def format_mac(mac: str) -> str:
        cleaned = mac.strip().lower().replace("-", "").replace(":", "").replace(".", "")
        if len(cleaned) == 12:
            return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))
        return mac.strip().lower()

    dr_mod.format_mac = format_mac

    # homeassistant.helpers.selector
    sel_mod = _pkg("homeassistant.helpers.selector")

    class _SelectorStub:
        def __init__(self, config: Any = None, **kwargs: Any) -> None:
            self.config = config
            self.kwargs = kwargs

    class TextSelectorType(StrEnum):
        TEXT = "text"
        PASSWORD = "password"
        URL = "url"

    class SelectSelectorMode(StrEnum):
        DROPDOWN = "dropdown"
        LIST = "list"

    class NumberSelectorMode(StrEnum):
        BOX = "box"
        SLIDER = "slider"

    sel_mod.BooleanSelector = _SelectorStub
    sel_mod.FileSelector = _SelectorStub
    sel_mod.FileSelectorConfig = _SelectorStub
    sel_mod.NumberSelector = _SelectorStub
    sel_mod.NumberSelectorConfig = _SelectorStub
    sel_mod.NumberSelectorMode = NumberSelectorMode
    sel_mod.SelectSelector = _SelectorStub
    sel_mod.SelectSelectorConfig = _SelectorStub
    sel_mod.SelectSelectorMode = SelectSelectorMode
    sel_mod.TextSelector = _SelectorStub
    sel_mod.TextSelectorConfig = _SelectorStub
    sel_mod.TextSelectorType = TextSelectorType

    # homeassistant.helpers.entity_platform / config_validation / typing / aiohttp_client
    ep_mod = _pkg("homeassistant.helpers.entity_platform")
    ep_mod.AddEntitiesCallback = Any

    cv_mod = _pkg("homeassistant.helpers.config_validation")

    def _cv_string(value: Any) -> str:
        import voluptuous as vol

        if value is None or isinstance(value, (list, dict)):
            raise vol.Invalid(f"expected string, got {type(value).__name__}")
        return str(value)

    cv_mod.string = _cv_string
    cv_mod.match_all = lambda x: x
    cv_mod.config_entry_only_config_schema = lambda domain: (lambda cfg: cfg)

    typ_mod = _pkg("homeassistant.helpers.typing")
    typ_mod.ConfigType = dict[str, Any]

    ah_mod = _pkg("homeassistant.helpers.aiohttp_client")

    def _async_get_clientsession(hass: Any, verify_ssl: bool = True) -> Any:
        if hasattr(hass, "requested_verify_ssl"):
            hass.requested_verify_ssl.append(bool(verify_ssl))
        return getattr(hass, "_client_session", None)

    ah_mod.async_get_clientsession = _async_get_clientsession

    # homeassistant.helpers.update_coordinator
    uc_mod = _pkg("homeassistant.helpers.update_coordinator")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator:
        def __class_getitem__(cls, item: Any) -> type:
            return cls

        def __init__(
            self,
            hass: Any,
            logger: Any,
            *,
            name: str,
            update_interval: Any = None,
            config_entry: Any = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.config_entry = config_entry
            self.data: Any = None
            self.last_update_success = True
            self._listeners: list[Any] = []
            self.refresh_requests: int = 0

        def async_set_updated_data(self, data: Any) -> None:
            self.data = data
            self.last_update_success = True
            for cb in list(self._listeners):
                cb()

        async def _async_update_data(self) -> Any:
            raise NotImplementedError

        async def async_refresh(self) -> None:
            self.refresh_requests += 1

        async def _async_refresh(self, *args: Any, **kwargs: Any) -> None:
            self.refresh_requests += 1

        async def async_request_refresh(self) -> None:
            self.refresh_requests += 1

        async def async_config_entry_first_refresh(self) -> None:
            self.data = await self._async_update_data()

        async def async_shutdown(self) -> None:
            return None

        def _schedule_refresh(self) -> None:
            """Mirror HA DataUpdateCoordinator._schedule_refresh(self) to guard against shadowing."""

        def async_add_listener(self, cb: Any) -> Any:
            self._listeners.append(cb)
            self._schedule_refresh()
            return lambda: self._listeners.remove(cb)

    class CoordinatorEntity:
        def __class_getitem__(cls, item: Any) -> type:
            return cls

        def __init__(self, coordinator: Any) -> None:
            self.coordinator = coordinator
            self.written_states: int = 0

        @property
        def available(self) -> bool:
            return bool(self.coordinator.last_update_success)

        def async_write_ha_state(self) -> None:
            self.written_states += 1

    uc_mod.DataUpdateCoordinator = DataUpdateCoordinator
    uc_mod.CoordinatorEntity = CoordinatorEntity
    uc_mod.UpdateFailed = UpdateFailed

    # Entity base classes for all 11 platforms
    light_mod = _pkg("homeassistant.components.light")

    class ColorMode(StrEnum):
        ONOFF = "onoff"

    light_mod.ColorMode = ColorMode
    light_mod.LightEntity = type("LightEntity", (), {})

    switch_mod = _pkg("homeassistant.components.switch")

    class SwitchDeviceClass(StrEnum):
        OUTLET = "outlet"
        SWITCH = "switch"

    switch_mod.SwitchDeviceClass = SwitchDeviceClass
    switch_mod.SwitchEntity = type("SwitchEntity", (), {})

    cover_mod = _pkg("homeassistant.components.cover")

    class CoverDeviceClass(StrEnum):
        AWNING = "awning"
        BLIND = "blind"
        CURTAIN = "curtain"
        DAMPER = "damper"
        DOOR = "door"
        GARAGE = "garage"
        GATE = "gate"
        SHADE = "shade"
        SHUTTER = "shutter"
        WINDOW = "window"

    class CoverEntityFeature(IntFlag):
        OPEN = 1
        CLOSE = 2
        SET_POSITION = 4
        STOP = 8
        OPEN_TILT = 16
        CLOSE_TILT = 32
        STOP_TILT = 64
        SET_TILT_POSITION = 128

    cover_mod.ATTR_POSITION = "position"
    cover_mod.ATTR_TILT_POSITION = "tilt_position"
    cover_mod.CoverDeviceClass = CoverDeviceClass
    cover_mod.CoverEntityFeature = CoverEntityFeature
    cover_mod.CoverEntity = type("CoverEntity", (), {})

    valve_mod = _pkg("homeassistant.components.valve")

    class ValveDeviceClass(StrEnum):
        WATER = "water"
        GAS = "gas"

    class ValveEntityFeature(IntFlag):
        OPEN = 1
        CLOSE = 2
        SET_POSITION = 4
        STOP = 8

    class ValveEntity:
        _attr_reports_position: bool = False

        @property
        def is_closed(self) -> bool | None:
            if self._attr_reports_position:
                pos = getattr(self, "current_valve_position", None)
                return pos == 0 if pos is not None else None
            return None

    valve_mod.ValveDeviceClass = ValveDeviceClass
    valve_mod.ValveEntityFeature = ValveEntityFeature
    valve_mod.ValveEntity = ValveEntity

    sensor_mod = _pkg("homeassistant.components.sensor")

    class SensorDeviceClass(StrEnum):
        TEMPERATURE = "temperature"
        HUMIDITY = "humidity"
        PRESSURE = "pressure"
        ATMOSPHERIC_PRESSURE = "atmospheric_pressure"
        DISTANCE = "distance"
        ILLUMINANCE = "illuminance"
        POWER = "power"
        ENERGY = "energy"
        VOLTAGE = "voltage"
        CURRENT = "current"
        FREQUENCY = "frequency"
        CO2 = "carbon_dioxide"
        BATTERY = "battery"
        VOLUME = "volume"
        WATER = "water"
        GAS = "gas"
        DURATION = "duration"
        DATA_SIZE = "data_size"

    class SensorStateClass(StrEnum):
        MEASUREMENT = "measurement"
        TOTAL = "total"
        TOTAL_INCREASING = "total_increasing"

    sensor_mod.SensorDeviceClass = SensorDeviceClass
    sensor_mod.SensorStateClass = SensorStateClass
    sensor_mod.SensorEntity = type("SensorEntity", (), {})

    bs_mod = _pkg("homeassistant.components.binary_sensor")

    class BinarySensorDeviceClass(StrEnum):
        MOTION = "motion"
        DOOR = "door"
        GARAGE_DOOR = "garage_door"
        WINDOW = "window"
        OPENING = "opening"
        LIGHT = "light"
        OCCUPANCY = "occupancy"
        PRESENCE = "presence"
        RUNNING = "running"
        MOISTURE = "moisture"
        SMOKE = "smoke"
        SAFETY = "safety"
        PROBLEM = "problem"
        POWER = "power"
        LOCK = "lock"
        HEAT = "heat"
        COLD = "cold"
        CONNECTIVITY = "connectivity"
        TAMPER = "tamper"

    bs_mod.BinarySensorDeviceClass = BinarySensorDeviceClass
    bs_mod.BinarySensorEntity = type("BinarySensorEntity", (), {})

    ev_mod = _pkg("homeassistant.components.event")

    class EventDeviceClass(StrEnum):
        BUTTON = "button"

    class EventEntity:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.fired_events: list[tuple[str, dict[str, Any] | None]] = []

        def _trigger_event(
            self, event_type: str, event_attributes: dict[str, Any] | None = None
        ) -> None:
            if not hasattr(self, "fired_events"):
                self.fired_events = []
            self.fired_events.append((event_type, event_attributes))

    ev_mod.EventDeviceClass = EventDeviceClass
    ev_mod.EventEntity = EventEntity

    num_mod = _pkg("homeassistant.components.number")

    class NumberDeviceClass(StrEnum):
        CO2 = "carbon_dioxide"
        TEMPERATURE = "temperature"
        HUMIDITY = "humidity"
        PRESSURE = "pressure"

    class NumberMode(StrEnum):
        AUTO = "auto"
        BOX = "box"
        SLIDER = "slider"

    num_mod.NumberDeviceClass = NumberDeviceClass
    num_mod.NumberMode = NumberMode
    num_mod.NumberEntity = type("NumberEntity", (), {})

    alarm_mod = _pkg("homeassistant.components.alarm_control_panel")

    class AlarmControlPanelEntityFeature(IntFlag):
        ARM_HOME = 1
        ARM_AWAY = 2

    class AlarmControlPanelState(StrEnum):
        DISARMED = "disarmed"
        ARMED_HOME = "armed_home"
        ARMED_AWAY = "armed_away"
        TRIGGERED = "triggered"

    alarm_mod.AlarmControlPanelEntityFeature = AlarmControlPanelEntityFeature
    alarm_mod.AlarmControlPanelState = AlarmControlPanelState
    alarm_mod.AlarmControlPanelEntity = type("AlarmControlPanelEntity", (), {})

    btn_mod = _pkg("homeassistant.components.button")
    btn_mod.ButtonEntity = type("ButtonEntity", (), {})

    clim_mod = _pkg("homeassistant.components.climate")

    class HVACMode(StrEnum):
        OFF = "off"
        HEAT = "heat"

    class HVACAction(StrEnum):
        OFF = "off"
        HEATING = "heating"
        IDLE = "idle"

    class ClimateEntityFeature(IntFlag):
        TARGET_TEMPERATURE = 1
        TURN_OFF = 128
        TURN_ON = 256

    class ClimateServiceArgument(StrEnum):
        HVAC_MODE = "hvac_mode"

    class ClimateEntity:
        _attr_native_temperature_unit: str | None = None

        @property
        def native_temperature_unit(self) -> str | None:
            return self._attr_native_temperature_unit

        @property
        def native_current_temperature(self) -> float | None:
            return None

        @property
        def native_target_temperature(self) -> float | None:
            return None

        @property
        def current_temperature(self) -> float | None:
            return self.native_current_temperature

        @property
        def target_temperature(self) -> float | None:
            return self.native_target_temperature

    clim_mod.ATTR_HVAC_MODE = "hvac_mode"
    clim_mod.ClimateServiceArgument = ClimateServiceArgument
    clim_mod.HVACMode = HVACMode
    clim_mod.HVACAction = HVACAction
    clim_mod.ClimateEntityFeature = ClimateEntityFeature
    clim_mod.ClimateEntity = ClimateEntity
