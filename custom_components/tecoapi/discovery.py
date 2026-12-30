"""Discovery & schema classification for Tecomat Foxtrot TecoApi objects.

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from .const import (
    API_CLASS_HEATING,
    API_CLASS_ILLUMINANCE,
    API_CLASS_MOTION,
    API_CLASS_WATER,
    API_TYPE_ALARM,
    API_TYPE_COVER,
    API_TYPE_EVENT,
    API_TYPE_HEATING_MANAGER,
    API_TYPE_LIGHT,
    API_TYPE_MANIFEST,
    API_TYPE_SENSOR,
    API_TYPE_SWITCH,
    API_TYPE_VALVE,
    DEFAULT_MAX_VARS_PER_BATCH,
)

PollTier = Literal["fast", "slow"]

# Regex matching a Mosaic TecoApi.pub data line:
#   Main.lightLivingroom.apiOut R B 4362 .0 BOOL
#   Main.arr2[0,0] R F 100 REAL
_PUB_LINE_RE = re.compile(
    r"^(?P<path>[A-Za-z_][A-Za-z0-9_.\[\],]*)\s+[A-Z]\s+[A-Z]\s+\d+"
)
_JABLO_SECTION_RE = re.compile(r"^apiSection(\d+)Armed$")
_JABLO_PG_RE = re.compile(r"^apiPG(\d+)Status$")
_JABLO_PERF_OPEN_RE = re.compile(r"^apiPerf(\d+)Open$")
_JABLO_PERF_META_RE = re.compile(r"^apiPerf(\d+)(Enabled|Name|Class)$")
_CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_TRAILING_INDEX_RE = re.compile(r"(?:\[\d+(?:,\d+)*\])+$")

_FAST_BINARY_CLASSES = frozenset(
    {
        "motion",
        "door",
        "window",
        "opening",
        "garage_door",
        "occupancy",
        "presence",
        "smoke",
        "moisture",
        "vibration",
        "lock",
        "safety",
    }
)

_METADATA_KEYS = frozenset(
    {
        "apiName",
        "apiType",
        "apiClass",
        "apiUnits",
        "apiArea",
        "apiIcon",
        "apiPrecision",
        "apiStateClass",
        "apiMinTemp",
        "apiMaxTemp",
    }
)


def humanize_identifier(identifier: str) -> str:
    """Turn camelCase/snake_case PLC identifier into a readable display label."""
    leaf = identifier.rsplit(".", 1)[-1]
    for prefix in ("apiPerf", "api"):
        if leaf.startswith(prefix) and len(leaf) > len(prefix) and leaf[len(prefix)].isupper():
            leaf = leaf[len(prefix) :]
            break
    if leaf.endswith("Open") and len(leaf) > 4:
        leaf = leaf[:-4]
    spaced = _CAMEL_SPLIT_RE.sub(" ", leaf).replace("_", " ").strip()
    if not spaced:
        return identifier
    return spaced[0].upper() + spaced[1:]


def looks_like_pub_file(text: str) -> bool:
    """Return True if text appears to be a Mosaic TecoApi.pub symbol map."""
    matches = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        if _PUB_LINE_RE.match(stripped):
            matches += 1
            if matches >= 2:
                return True
    return matches == 1


def _strip_trailing_index(segment: str) -> str:
    """Strip trailing array subscript(s) like '[0]' or '[0,1]' from a path segment."""
    return _TRAILING_INDEX_RE.sub("", segment)


def _split_commas_outside_brackets(line: str) -> list[str]:
    """Split a manual object line on commas outside '[...]' array indices."""
    tokens: list[str] = []
    current: list[str] = []
    bracket_depth = 0
    for ch in line:
        if ch == "[":
            bracket_depth += 1
            current.append(ch)
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
            current.append(ch)
        elif ch == "," and bracket_depth == 0:
            tokens.append("".join(current))
            current = []
        else:
            current.append(ch)
    tokens.append("".join(current))
    return tokens


def extract_pub_leaf_paths(text: str) -> list[str]:
    """Extract all leaf variable paths from a Mosaic TecoApi.pub file."""
    leaf_paths: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        match = _PUB_LINE_RE.match(line)
        if match:
            leaf_paths.append(match.group("path"))
    return leaf_paths


def parse_tecoapi_pub_with_leaves(
    text: str, *, max_vars_per_root: int = DEFAULT_MAX_VARS_PER_BATCH
) -> tuple[list[str], dict[str, int], dict[str, list[str]]]:
    """Parse TecoApi.pub into pollable root paths, leaf counts, and per-root leaf lists."""
    return group_leaf_paths_with_leaves(
        extract_pub_leaf_paths(text), max_vars_per_root=max_vars_per_root
    )


def parse_tecoapi_pub(
    text: str, *, max_vars_per_root: int = DEFAULT_MAX_VARS_PER_BATCH
) -> tuple[list[str], dict[str, int]]:
    """Parse a Mosaic TecoApi.pub file into pollable root object paths and leaf counts."""
    roots, counts, _ = parse_tecoapi_pub_with_leaves(
        text, max_vars_per_root=max_vars_per_root
    )
    return roots, counts


def group_leaf_paths_with_leaves(
    leaf_paths: Sequence[str],
    *,
    max_vars_per_root: int = DEFAULT_MAX_VARS_PER_BATCH,
) -> tuple[list[str], dict[str, int], dict[str, list[str]]]:
    """Group leaf variable paths into optimal pollable roots while keeping flat FBs intact."""
    if not leaf_paths:
        return [], {}, {}

    unique_leaves = list(dict.fromkeys(leaf_paths))
    roots: list[str] = []
    counts: dict[str, int] = {}
    root_leaves: dict[str, list[str]] = {}

    def _split_group(paths: list[str], depth: int) -> None:
        buckets: dict[str, list[str]] = defaultdict(list)
        for path in paths:
            parts = path.split(".")
            if len(parts) <= depth:
                # Leaf-level array elements (e.g. Main.arr[0], Main.mat[0,1]) group under Main.arr / Main.mat
                base_parts = list(parts[:-1]) + [_strip_trailing_index(parts[-1])]
                key = ".".join(base_parts)
            else:
                key = ".".join(parts[:depth])
            buckets[key].append(path)

        for key, group in buckets.items():
            # Only split deeper into nested sub-objects (not individual scalar leaves of a flat FB
            # such as 150-var fb_HAJablotron on a 128-var CP-1xxx — api.py fetches those via root_leaves).
            can_split_sub_objects = any(len(p.split(".")) > depth + 1 for p in group)
            if len(group) > max_vars_per_root and can_split_sub_objects:
                _split_group(group, depth + 1)
            else:
                roots.append(key)
                counts[key] = len(group)
                if len(group) > 1:
                    root_leaves[key] = list(group)

    # Group per top-level scope independently so e.g. Main.* splits to depth 2
    # even when standalone global scalars or global arrays also exist alongside Main.
    top_buckets: dict[str, list[str]] = defaultdict(list)
    for path in unique_leaves:
        top_buckets[_strip_trailing_index(path.split(".", 1)[0])].append(path)

    for _prefix, group in top_buckets.items():
        has_sub_objects = any(len(p.split(".")) >= 2 for p in group)
        if has_sub_objects:
            _split_group(group, 2)
        else:
            _split_group(group, 1)

    return roots, counts, root_leaves


def group_leaf_paths(
    leaf_paths: Sequence[str],
    *,
    max_vars_per_root: int = DEFAULT_MAX_VARS_PER_BATCH,
) -> tuple[list[str], dict[str, int]]:
    """Group leaf variable paths into optimal pollable root objects."""
    roots, counts, _ = group_leaf_paths_with_leaves(
        leaf_paths, max_vars_per_root=max_vars_per_root
    )
    return roots, counts


def parse_manual_object_list(text: str) -> tuple[list[str], dict[str, int]]:
    """Parse user-provided object paths OR pasted TecoApi.pub content."""
    if looks_like_pub_file(text):
        return parse_tecoapi_pub(text)

    roots: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        for token in _split_commas_outside_brackets(line):
            item = token.strip()
            if item and item not in roots:
                roots.append(item)
    return roots, {}


@dataclass(slots=True)
class DeviceDescriptor:
    """Describes a logical Home Assistant device (room module, actuator, cover, Jablotron)."""

    key: str
    name: str
    model: str | None = None
    manufacturer: str = "Teco"
    area: str | None = None


@dataclass(slots=True)
class EntityDescriptor:
    """Base descriptor for a discovered Home Assistant entity."""

    key: str
    name: str
    poll_path: str
    poll_tier: PollTier
    device_key: str | None = None
    entity_category: str | None = None
    icon: str | None = None
    availability_path: str | None = None


@dataclass(slots=True)
class LightDescriptor(EntityDescriptor):
    """Descriptor for fb_HALight or a relay typed as 'light'."""

    object_path: str = ""
    state_key: str = "apiOut"
    cmd_on_key: str = "apiLightOn"
    cmd_off_key: str = "apiLightOff"
    pulse_commands: bool = True


@dataclass(slots=True)
class SwitchDescriptor(EntityDescriptor):
    """Descriptor for fb_HARelay, Jablotron PGs, cover block, or heating season switch."""

    object_path: str = ""
    state_key: str = "apiOut"
    cmd_on_key: str = "apiRelayOn"
    cmd_off_key: str = "apiRelayOff"
    pulse_commands: bool = True
    device_class: str | None = None


@dataclass(slots=True)
class CoverDescriptor(EntityDescriptor):
    """Descriptor for fb_HAJalousie."""

    object_path: str = ""
    cover_class: str | None = "blind"
    has_tilt: bool = True
    has_set_position: bool = False


@dataclass(slots=True)
class ValveDescriptor(EntityDescriptor):
    """Descriptor for fb_HAWaterValve or fb_HAValve (heating)."""

    object_path: str = ""
    valve_class: str = API_CLASS_WATER
    has_stop: bool = False


@dataclass(slots=True)
class ClimateDescriptor(EntityDescriptor):
    """Descriptor for a C-RC-0003R room thermostat climate entity."""

    object_path: str = ""
    temp_path: str = ""
    humidity_path: str | None = None
    floor_temp_path: str | None = None
    target_read_path: str = ""
    target_write_path: str = ""
    hvac_mode_path: str | None = None
    heating_active_path: str | None = None
    min_temp: float = 15.0
    max_temp: float = 35.0
    temp_step: float = 0.5


@dataclass(slots=True)
class ButtonDescriptor(EntityDescriptor):
    """Descriptor for a stateless PLC pulse action exposed as a HA ButtonEntity."""

    write_path: str = ""


@dataclass(slots=True)
class SensorDescriptor(EntityDescriptor):
    """Descriptor for numeric or text sensors."""

    value_path: str = ""
    device_class: str | None = None
    unit: str | None = None
    state_class: str | None = None
    precision: int | None = None


@dataclass(slots=True)
class BinarySensorDescriptor(EntityDescriptor):
    """Descriptor for binary sensors (PIR, doors, light threshold, valve running, safety)."""

    value_path: str = ""
    device_class: str | None = None
    any_of_paths: tuple[str, ...] = ()


@dataclass(slots=True)
class EventDescriptor(EntityDescriptor):
    """Descriptor for fb_HAButton event entity."""

    object_path: str = ""
    click_cnt_key: str = "apiClickCnt"
    press_cnt_key: str = "apiPressCnt"


@dataclass(slots=True)
class NumberDescriptor(EntityDescriptor):
    """Descriptor for writable numeric PLC variables (CO2, offsets, timers, thresholds)."""

    read_path: str = ""
    write_path: str = ""
    min_value: float = 0.0
    max_value: float = 100.0
    step: float = 1.0
    unit: str | None = None
    device_class: str | None = None
    mode: str = "box"
    as_int: bool = False  # True for UINT/USINT/INT PLC vars (TXV 005 37 error 400.015)


@dataclass(slots=True)
class AlarmSectionDescriptor(EntityDescriptor):
    """Descriptor for a Jablotron alarm section."""

    object_path: str = ""
    section_num: int = 1
    supports_arm_home: bool = False


@dataclass(slots=True)
class DiscoveryResult:
    """Complete result of classifying all discovered TecoApi objects."""

    devices: dict[str, DeviceDescriptor] = field(default_factory=dict)
    lights: list[LightDescriptor] = field(default_factory=list)
    switches: list[SwitchDescriptor] = field(default_factory=list)
    covers: list[CoverDescriptor] = field(default_factory=list)
    valves: list[ValveDescriptor] = field(default_factory=list)
    climates: list[ClimateDescriptor] = field(default_factory=list)
    buttons: list[ButtonDescriptor] = field(default_factory=list)
    sensors: list[SensorDescriptor] = field(default_factory=list)
    binary_sensors: list[BinarySensorDescriptor] = field(default_factory=list)
    events: list[EventDescriptor] = field(default_factory=list)
    numbers: list[NumberDescriptor] = field(default_factory=list)
    alarms: list[AlarmSectionDescriptor] = field(default_factory=list)
    fast_poll_paths: list[str] = field(default_factory=list)
    slow_poll_paths: list[str] = field(default_factory=list)

    @property
    def total_entities(self) -> int:
        """Total number of entities across all platforms."""
        return (
            len(self.lights)
            + len(self.switches)
            + len(self.covers)
            + len(self.valves)
            + len(self.climates)
            + len(self.buttons)
            + len(self.sensors)
            + len(self.binary_sensors)
            + len(self.events)
            + len(self.numbers)
            + len(self.alarms)
        )


def _str_or_none(val: Any) -> str | None:
    if isinstance(val, str):
        cleaned = val.strip()
        return cleaned if cleaned else None
    return None


def _normalize_plc_unit(unit: str | None, api_class: str | None) -> str | None:
    """Normalize PLC unit strings (e.g. 'C' -> '°C') consistently for sensors & numbers."""
    if not unit:
        return None
    stripped = unit.strip()
    if api_class == "temperature" and stripped in ("C", "°C", "degC", "\xb0C", "\ufffdC"):
        return "°C"
    return stripped


def _float_or(val: Any, default: float) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _int_or_none(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _is_typed_fb(node: Any) -> bool:
    return isinstance(node, Mapping) and isinstance(node.get("apiType"), str)


def _is_jablotron(node: Mapping[str, Any]) -> bool:
    if _str_or_none(node.get("apiType")) == API_TYPE_ALARM:
        return True
    return "apiSection1Armed" in node or "apiPG1Status" in node


def _is_crc0003r(node: Mapping[str, Any]) -> bool:
    return (
        isinstance(node.get("roomTemp"), Mapping)
        and isinstance(node.get("roomHumidity"), Mapping)
        and ("apiSetTemp" in node or "apiRoomCO2" in node)
    )


def _is_chc0201fe(node: Mapping[str, Any]) -> bool:
    return (
        isinstance(node.get("valve"), Mapping)
        and isinstance(node.get("internalTemp"), Mapping)
        and _str_or_none(node["valve"].get("apiType")) == API_TYPE_VALVE
    )


def _contains_typed_children(node: Mapping[str, Any]) -> bool:
    return any(_is_typed_fb(v) for v in node.values())


def discover_entities(
    objects_data: Mapping[str, Any],
    *,
    include_buttons: bool = True,
    include_button_triggers: bool = True,
) -> DiscoveryResult:
    """Classify fetched TecoApi root objects into rich HA devices & entities."""
    result = DiscoveryResult()
    fast_set: list[str] = []
    slow_set: list[str] = []

    def _register_poll(path: str, tier: PollTier) -> None:
        target = fast_set if tier == "fast" else slow_set
        if path not in target:
            target.append(path)

    def _ensure_device(
        path: str,
        name: str,
        *,
        model: str | None = None,
        manufacturer: str = "Teco",
        area: str | None = None,
    ) -> str:
        if path not in result.devices:
            result.devices[path] = DeviceDescriptor(
                key=path,
                name=name,
                model=model,
                manufacturer=manufacturer,
                area=area,
            )
        return path

    def _walk_typed_fb(
        path: str,
        node: Mapping[str, Any],
        poll_root: str,
        device_key: str | None,
        entity_name_override: str | None = None,
    ) -> None:
        api_type = str(node.get("apiType", "")).strip().lower()
        api_class = _str_or_none(node.get("apiClass"))
        api_class_lower = api_class.lower() if api_class else None
        name = entity_name_override or _str_or_none(node.get("apiName")) or humanize_identifier(path)
        area = _str_or_none(node.get("apiArea"))
        icon = _str_or_none(node.get("apiIcon"))

        if api_type == API_TYPE_MANIFEST:
            # Transport block (fb_HAManifest) used for discovery only; do not create entities
            return

        if api_type == API_TYPE_LIGHT:
            _register_poll(poll_root, "fast")
            # Support both fb_HALight (apiLightOn/Off) and fb_HARelay typed as light (apiRelayOn/Off)
            is_relay_backed = "apiRelayOn" in node and "apiLightOn" not in node
            cmd_on = "apiRelayOn" if is_relay_backed else "apiLightOn"
            cmd_off = "apiRelayOff" if is_relay_backed else "apiLightOff"

            has_extras = (
                "apiTimeLimitSec" in node
                or "apiPulseTimeSec" in node
                or "apiTriggerPulse" in node
                or area is not None
            )
            eff_dev = device_key
            eff_name = name
            if eff_dev is None and has_extras:
                eff_dev = _ensure_device(path, name, model="Light", area=area)
                eff_name = "Light"

            result.lights.append(
                LightDescriptor(
                    key=path,
                    name=eff_name,
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=eff_dev,
                    icon=icon,
                    object_path=path,
                    cmd_on_key=cmd_on,
                    cmd_off_key=cmd_off,
                )
            )
            if "apiTimeLimitSec" in node:
                result.numbers.append(
                    NumberDescriptor(
                        key=f"{path}.apiTimeLimitSec",
                        name="Auto-off timer",
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:timer-outline",
                        read_path=f"{path}.apiTimeLimitSec",
                        write_path=f"{path}.apiTimeLimitSec",
                        min_value=0.0,
                        max_value=65535.0,
                        step=10.0,
                        unit="s",
                        mode="box",
                        as_int=True,
                    )
                )
            if "apiPulseTimeSec" in node:
                result.numbers.append(
                    NumberDescriptor(
                        key=f"{path}.apiPulseTimeSec",
                        name="Pulse duration",
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:timer-outline",
                        read_path=f"{path}.apiPulseTimeSec",
                        write_path=f"{path}.apiPulseTimeSec",
                        min_value=0.0,
                        max_value=65535.0,
                        step=5.0,
                        unit="s",
                        mode="box",
                        as_int=True,
                    )
                )
            if "apiTriggerPulse" in node:
                result.buttons.append(
                    ButtonDescriptor(
                        key=f"{path}.apiTriggerPulse",
                        name="Run timed pulse",
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        icon="mdi:play-circle-outline",
                        write_path=f"{path}.apiTriggerPulse",
                    )
                )
            return

        if api_type == API_TYPE_SWITCH:
            _register_poll(poll_root, "fast")
            has_extras = (
                "apiPulseTimeSec" in node
                or "apiTriggerPulse" in node
                or area is not None
            )
            eff_dev = device_key
            eff_name = name
            if eff_dev is None and has_extras:
                eff_dev = _ensure_device(path, name, model="Relay", area=area)
                eff_name = "Switch"

            result.switches.append(
                SwitchDescriptor(
                    key=path,
                    name=eff_name,
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=eff_dev,
                    icon=icon,
                    object_path=path,
                    device_class=api_class_lower,
                )
            )
            if "apiPulseTimeSec" in node:
                result.numbers.append(
                    NumberDescriptor(
                        key=f"{path}.apiPulseTimeSec",
                        name="Pulse duration",
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:timer-outline",
                        read_path=f"{path}.apiPulseTimeSec",
                        write_path=f"{path}.apiPulseTimeSec",
                        min_value=0.0,
                        max_value=65535.0,
                        step=5.0,
                        unit="s",
                        mode="box",
                        as_int=True,
                    )
                )
            if "apiTriggerPulse" in node:
                result.buttons.append(
                    ButtonDescriptor(
                        key=f"{path}.apiTriggerPulse",
                        name="Run timed pulse",
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        icon="mdi:play-circle-outline",
                        write_path=f"{path}.apiTriggerPulse",
                    )
                )
            return

        if api_type == API_TYPE_COVER:
            _register_poll(poll_root, "fast")
            has_block_switch = "apiBlockLatched" in node
            has_extras = has_block_switch or area is not None
            eff_dev = device_key
            eff_name = name
            if eff_dev is None and has_extras:
                eff_dev = _ensure_device(path, name, model="Cover", area=area)
                eff_name = "Cover"

            result.covers.append(
                CoverDescriptor(
                    key=path,
                    name=eff_name,
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=eff_dev,
                    icon=icon,
                    object_path=path,
                    cover_class=api_class_lower or "blind",
                    has_tilt=("apiRotUp" in node and "apiRotDw" in node),
                    has_set_position=("apiSetPosition" in node),
                )
            )
            if has_block_switch:
                result.switches.append(
                    SwitchDescriptor(
                        key=f"{path}.apiBlockLatched",
                        name="Block controls",
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:lock-outline",
                        object_path=path,
                        state_key="apiBlockLatched",
                        pulse_commands=False,
                    )
                )
            return

        if api_type == API_TYPE_VALVE:
            valve_class = api_class_lower or API_CLASS_WATER
            tier: PollTier = "fast" if valve_class == API_CLASS_WATER else "slow"
            _register_poll(poll_root, tier)

            eff_dev = device_key
            eff_name = name
            if eff_dev is None and area is not None:
                eff_dev = _ensure_device(
                    path,
                    name,
                    model="Water valve" if valve_class == API_CLASS_WATER else "Heating valve",
                    area=area,
                )
                eff_name = "Valve"

            result.valves.append(
                ValveDescriptor(
                    key=path,
                    name=eff_name,
                    poll_path=poll_root,
                    poll_tier=tier,
                    device_key=eff_dev,
                    icon=icon,
                    object_path=path,
                    valve_class=valve_class,
                    has_stop=("apiStop" in node),
                )
            )
            if valve_class == API_CLASS_HEATING:
                if "apiRun" in node:
                    result.binary_sensors.append(
                        BinarySensorDescriptor(
                            key=f"{path}.apiRun",
                            name="Actuator running" if eff_dev else f"{name} running",
                            poll_path=poll_root,
                            poll_tier=tier,
                            device_key=eff_dev,
                            entity_category="diagnostic",
                            value_path=f"{path}.apiRun",
                            device_class="running",
                        )
                    )
                if "apiOut" in node:
                    result.sensors.append(
                        SensorDescriptor(
                            key=f"{path}.apiOut",
                            name="Target position" if eff_dev else f"{name} target position",
                            poll_path=poll_root,
                            poll_tier=tier,
                            device_key=eff_dev,
                            entity_category="diagnostic",
                            value_path=f"{path}.apiOut",
                            unit="%",
                            state_class="measurement",
                            precision=0,
                        )
                    )
            return

        if api_type == API_TYPE_EVENT:
            has_click_trigger = include_button_triggers and "apiClick" in node
            has_press_trigger = include_button_triggers and "apiPress" in node
            has_triggers = has_click_trigger or has_press_trigger
            if not include_buttons and not has_triggers:
                return
            _register_poll(poll_root, "fast")

            eff_dev = device_key
            eff_name = name
            if eff_dev is None and (area is not None or (include_buttons and has_triggers)):
                eff_dev = _ensure_device(path, name, model="Button", area=area)
                eff_name = "Event"

            if include_buttons:
                result.events.append(
                    EventDescriptor(
                        key=path,
                        name=eff_name,
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        icon=icon,
                        object_path=path,
                    )
                )
            if has_click_trigger:
                click_label = (
                    f"{name} click"
                    if (device_key is not None or eff_dev is None)
                    else "Click"
                )
                result.buttons.append(
                    ButtonDescriptor(
                        key=f"{path}.apiClick",
                        name=click_label,
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        icon="mdi:gesture-tap-button",
                        write_path=f"{path}.apiClick",
                    )
                )
            if has_press_trigger:
                press_label = (
                    f"{name} long press"
                    if (device_key is not None or eff_dev is None)
                    else "Long press"
                )
                result.buttons.append(
                    ButtonDescriptor(
                        key=f"{path}.apiPress",
                        name=press_label,
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=eff_dev,
                        icon="mdi:gesture-tap-hold",
                        write_path=f"{path}.apiPress",
                    )
                )
            return

        if api_type == API_TYPE_SENSOR:
            has_value = "apiValue" in node
            has_out = "apiOut" in node
            has_config = any(
                k in node for k in ("apiOffset", "apiMinLevel", "apiDelaySec")
            )
            eff_dev = device_key
            eff_name = name
            if eff_dev is None and (has_config or area is not None):
                eff_dev = _ensure_device(path, name, model="Sensor", area=area)
                eff_name = (api_class or "Sensor").replace("_", " ").capitalize()

            if has_value:
                _register_poll(poll_root, "slow")
                unit = _normalize_plc_unit(_str_or_none(node.get("apiUnits")), api_class_lower)
                explicit_state_class = _str_or_none(node.get("apiStateClass"))
                state_class = explicit_state_class or (
                    "total_increasing"
                    if api_class_lower in ("energy", "gas", "water")
                    else "measurement"
                )
                result.sensors.append(
                    SensorDescriptor(
                        key=f"{path}.apiValue" if has_out else path,
                        name=eff_name,
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        icon=icon,
                        value_path=f"{path}.apiValue",
                        device_class=api_class_lower,
                        unit=unit,
                        state_class=state_class,
                        precision=_int_or_none(node.get("apiPrecision")),
                    )
                )

            if has_out:
                # Note: fb_iSensorLight.out is TRUE when `in < minLevel` (dark / below threshold),
                # so do NOT assign device_class="light" (which means light detected).
                is_light_threshold = api_class_lower == API_CLASS_ILLUMINANCE and has_value
                bin_class = None if is_light_threshold else (api_class_lower or API_CLASS_MOTION)
                bin_tier: PollTier = (
                    "fast" if (bin_class in _FAST_BINARY_CLASSES) else "slow"
                )
                _register_poll(poll_root, bin_tier)
                result.binary_sensors.append(
                    BinarySensorDescriptor(
                        key=f"{path}.apiOut" if has_value else path,
                        name=(
                            f"{eff_name} below threshold"
                            if is_light_threshold
                            else (f"{eff_name} threshold" if has_value else eff_name)
                        ),
                        poll_path=poll_root,
                        poll_tier=bin_tier,
                        device_key=eff_dev,
                        icon="mdi:weather-night" if is_light_threshold else (icon if not has_value else None),
                        value_path=f"{path}.apiOut",
                        device_class=bin_class,
                    )
                )

            if "apiOffset" in node:
                offset_label = (
                    f"{entity_name_override} offset"
                    if entity_name_override
                    else "Calibration offset"
                )
                offset_unit = _normalize_plc_unit(
                    _str_or_none(node.get("apiUnits")), api_class_lower
                )
                result.numbers.append(
                    NumberDescriptor(
                        key=f"{path}.apiOffset",
                        name=offset_label,
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:tune",
                        read_path=f"{path}.apiOffset",
                        write_path=f"{path}.apiOffset",
                        min_value=-10.0,
                        max_value=10.0,
                        step=0.1,
                        unit=offset_unit,
                        mode="box",
                    )
                )
            if "apiMinLevel" in node:
                result.numbers.append(
                    NumberDescriptor(
                        key=f"{path}.apiMinLevel",
                        name="Light threshold",
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:brightness-6",
                        read_path=f"{path}.apiMinLevel",
                        write_path=f"{path}.apiMinLevel",
                        min_value=0.0,
                        max_value=65535.0,
                        step=10.0,
                        unit=_str_or_none(node.get("apiUnits")) or "lx",
                        mode="box",
                        as_int=True,
                    )
                )
            if "apiDelaySec" in node:
                delay_tier: PollTier = "fast" if has_out else "slow"
                result.numbers.append(
                    NumberDescriptor(
                        key=f"{path}.apiDelaySec",
                        name="Trigger debounce",
                        poll_path=poll_root,
                        poll_tier=delay_tier,
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:timer-sand",
                        read_path=f"{path}.apiDelaySec",
                        write_path=f"{path}.apiDelaySec",
                        min_value=0.0,
                        max_value=3600.0,
                        step=0.1,
                        unit="s",
                        mode="box",
                    )
                )
            return

        if api_type == API_TYPE_HEATING_MANAGER:
            _register_poll(poll_root, "slow")
            eff_dev = device_key or _ensure_device(
                path, name, model="Equitherm Heating Manager", area=area
            )
            if "apiHeatingSeason" in node:
                result.switches.append(
                    SwitchDescriptor(
                        key=f"{path}.apiHeatingSeason",
                        name="Heating season",
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        icon="mdi:radiator",
                        object_path=path,
                        state_key="apiHeatingSeason",
                        pulse_commands=False,
                    )
                )
            if "apiMinOpenAreaPct" in node:
                result.numbers.append(
                    NumberDescriptor(
                        key=f"{path}.apiMinOpenAreaPct",
                        name="Minimum open floor area",
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        entity_category="config",
                        icon="mdi:valve-open",
                        read_path=f"{path}.apiMinOpenAreaPct",
                        write_path=f"{path}.apiMinOpenAreaPct",
                        min_value=0.0,
                        max_value=80.0,
                        step=5.0,
                        unit="%",
                        mode="slider",
                    )
                )
            if "apiOpenAreaPct" in node:
                result.sensors.append(
                    SensorDescriptor(
                        key=f"{path}.apiOpenAreaPct",
                        name="Open floor area",
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        icon="mdi:floor-plan",
                        value_path=f"{path}.apiOpenAreaPct",
                        unit="%",
                        state_class="measurement",
                        precision=1,
                    )
                )
            if "apiActiveZones" in node:
                result.sensors.append(
                    SensorDescriptor(
                        key=f"{path}.apiActiveZones",
                        name="Active heating zones",
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        icon="mdi:home-thermometer",
                        value_path=f"{path}.apiActiveZones",
                        state_class="measurement",
                        precision=0,
                    )
                )
            if "apiBypassActive" in node:
                result.binary_sensors.append(
                    BinarySensorDescriptor(
                        key=f"{path}.apiBypassActive",
                        name="Heat pump bypass active",
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        icon="mdi:heat-pump-outline",
                        value_path=f"{path}.apiBypassActive",
                        device_class="running",
                    )
                )
            if "apiExerciseActive" in node:
                result.binary_sensors.append(
                    BinarySensorDescriptor(
                        key=f"{path}.apiExerciseActive",
                        name="Summer valve exercise",
                        poll_path=poll_root,
                        poll_tier="slow",
                        device_key=eff_dev,
                        entity_category="diagnostic",
                        value_path=f"{path}.apiExerciseActive",
                        device_class="running",
                    )
                )
            return

        _walk_generic(path, node, poll_root, device_key)

    def _walk_chc0201fe(path: str, node: Mapping[str, Any], poll_root: str) -> None:
        dev_name = _str_or_none(node.get("apiName")) or humanize_identifier(path)
        area = _str_or_none(node.get("apiArea"))
        _ensure_device(path, dev_name, model="C-HC-0201F-E", area=area)
        _walk_typed_fb(
            f"{path}.valve",
            node["valve"],
            poll_root=poll_root,
            device_key=path,
            entity_name_override="Valve",
        )
        _walk_typed_fb(
            f"{path}.internalTemp",
            node["internalTemp"],
            poll_root=poll_root,
            device_key=path,
            entity_name_override="Internal temperature",
        )

    def _walk_crc0003r(path: str, node: Mapping[str, Any], poll_root: str) -> None:
        dev_name = _str_or_none(node.get("apiName")) or humanize_identifier(path)
        area = _str_or_none(node.get("apiArea")) or dev_name
        _ensure_device(path, dev_name, model="C-RC-0003R", area=area)
        _register_poll(poll_root, "slow")

        if isinstance(node.get("roomTemp"), Mapping):
            _walk_typed_fb(
                f"{path}.roomTemp",
                node["roomTemp"],
                poll_root=poll_root,
                device_key=path,
                entity_name_override="Temperature",
            )
        if isinstance(node.get("roomHumidity"), Mapping):
            _walk_typed_fb(
                f"{path}.roomHumidity",
                node["roomHumidity"],
                poll_root=poll_root,
                device_key=path,
                entity_name_override="Humidity",
            )
        if isinstance(node.get("floorTemp"), Mapping):
            _walk_typed_fb(
                f"{path}.floorTemp",
                node["floorTemp"],
                poll_root=poll_root,
                device_key=path,
                entity_name_override="Floor temperature",
            )

        min_temp = _float_or(node.get("apiMinTemp"), 15.0)
        max_temp = _float_or(node.get("apiMaxTemp"), 35.0)

        if "apiSetTemp" in node:
            # Full native Climate entity for every C-RC-0003R room controller!
            result.climates.append(
                ClimateDescriptor(
                    key=f"{path}.climate",
                    name="Thermostat",
                    poll_path=poll_root,
                    poll_tier="slow",
                    device_key=path,
                    object_path=path,
                    temp_path=f"{path}.roomTemp.apiValue",
                    humidity_path=(
                        f"{path}.roomHumidity.apiValue"
                        if isinstance(node.get("roomHumidity"), Mapping)
                        else None
                    ),
                    floor_temp_path=(
                        f"{path}.floorTemp.apiValue"
                        if isinstance(node.get("floorTemp"), Mapping)
                        else None
                    ),
                    target_read_path=f"{path}.apiSetTemp",
                    target_write_path=f"{path}.apiSetTemp",
                    hvac_mode_path=(
                        f"{path}.apiHvacMode" if "apiHvacMode" in node else None
                    ),
                    heating_active_path=(
                        f"{path}.apiHeatingActive"
                        if "apiHeatingActive" in node
                        else None
                    ),
                    min_temp=min_temp,
                    max_temp=max_temp,
                    temp_step=0.5,
                )
            )
            # Also expose Target temperature as a Number entity for direct dashboard/automation control
            result.numbers.append(
                NumberDescriptor(
                    key=f"{path}.apiSetTemp",
                    name="Target temperature",
                    poll_path=poll_root,
                    poll_tier="slow",
                    device_key=path,
                    read_path=f"{path}.apiSetTemp",
                    write_path=f"{path}.apiSetTemp",
                    min_value=min_temp,
                    max_value=max_temp,
                    step=0.5,
                    unit="°C",
                    device_class="temperature",
                    mode="box",
                )
            )

        if "apiRoomCO2" in node:
            result.numbers.append(
                NumberDescriptor(
                    key=f"{path}.apiRoomCO2",
                    name="Room CO2 display",
                    poll_path=poll_root,
                    poll_tier="slow",
                    device_key=path,
                    read_path=f"{path}.apiRoomCO2",
                    write_path=f"{path}.apiRoomCO2",
                    min_value=0.0,
                    max_value=5000.0,
                    step=10.0,
                    unit="ppm",
                    device_class="carbon_dioxide",
                    mode="box",
                )
            )

        if include_buttons or include_button_triggers:
            for btn_key, btn_label in (
                ("buttonTop", "Button top"),
                ("buttonMid", "Button middle"),
                ("buttonBot", "Button bottom"),
            ):
                btn_node = node.get(btn_key)
                if isinstance(btn_node, Mapping) and _is_typed_fb(btn_node):
                    btn_path = f"{path}.{btn_key}"
                    _walk_typed_fb(
                        btn_path,
                        btn_node,
                        poll_root=btn_path,
                        device_key=path,
                        entity_name_override=btn_label,
                    )

    def _walk_jablotron(path: str, node: Mapping[str, Any], poll_root: str) -> None:
        dev_name = _str_or_none(node.get("apiName")) or "Jablotron"
        area = _str_or_none(node.get("apiArea"))
        _ensure_device(
            path,
            dev_name,
            manufacturer="Jablotron",
            model="JA-100 (via Teco PLC)",
            area=area,
        )
        _register_poll(poll_root, "fast")

        section_nums: list[int] = []
        pg_nums: list[int] = []
        perf_nums: list[int] = []
        perf_keys: list[str] = []

        for key, value in node.items():
            m_sec = _JABLO_SECTION_RE.match(key)
            if m_sec:
                section_nums.append(int(m_sec.group(1)))
                continue
            m_pg = _JABLO_PG_RE.match(key)
            if m_pg:
                pg_nums.append(int(m_pg.group(1)))
                continue
            m_perf_open = _JABLO_PERF_OPEN_RE.match(key)
            if m_perf_open and isinstance(value, bool):
                perf_nums.append(int(m_perf_open.group(1)))
                continue
            if _JABLO_PERF_META_RE.match(key):
                continue
            if key.startswith("apiPerf") and isinstance(value, bool):
                perf_keys.append(key)

        fire_paths: list[str] = []
        flood_paths: list[str] = []
        intruder_paths: list[str] = []
        panic_paths: list[str] = []
        problem_paths: list[str] = []
        # Gate all operational Jablotron entities on apiComOk so stale states never appear OK
        # during an RS-485 bus/license outage (diagnostic apiComOk/apiCommErr remain available).
        jablo_avail_path = f"{path}.apiComOk" if "apiComOk" in node else None

        for num in sorted(section_nums):
            if node.get(f"apiSection{num}Enabled") is False:
                continue
            sec_name = _str_or_none(node.get(f"apiSection{num}Name")) or f"Section {num}"
            result.alarms.append(
                AlarmSectionDescriptor(
                    key=f"{path}.section_{num}",
                    name=sec_name,
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=path,
                    availability_path=jablo_avail_path,
                    object_path=path,
                    section_num=num,
                    supports_arm_home=(f"apiSection{num}ArmPart" in node),
                )
            )
            if f"apiSection{num}FireAlarm" in node:
                fire_paths.append(f"{path}.apiSection{num}FireAlarm")
            if f"apiSection{num}FloodAlarm" in node:
                flood_paths.append(f"{path}.apiSection{num}FloodAlarm")
            if f"apiSection{num}IntruderAlarm" in node:
                intruder_paths.append(f"{path}.apiSection{num}IntruderAlarm")
            if f"apiSection{num}PanicAlarm" in node:
                panic_paths.append(f"{path}.apiSection{num}PanicAlarm")
            for prob_suffix in ("Blocked", "Service", "Maintenance"):
                if f"apiSection{num}{prob_suffix}" in node:
                    problem_paths.append(f"{path}.apiSection{num}{prob_suffix}")

        # Consolidated safety & fault binary sensors for instant HA alerting
        for key_suffix, label, dev_class, paths, category in (
            ("fire_alarm", "Fire alarm", "smoke", fire_paths, None),
            ("flood_alarm", "Flood alarm", "moisture", flood_paths, None),
            ("intruder_alarm", "Intruder alarm", "safety", intruder_paths, None),
            ("panic_alarm", "Panic alarm", "safety", panic_paths, None),
            ("system_problem", "System service / fault", "problem", problem_paths, "diagnostic"),
        ):
            if paths:
                result.binary_sensors.append(
                    BinarySensorDescriptor(
                        key=f"{path}.{key_suffix}",
                        name=label,
                        poll_path=poll_root,
                        poll_tier="fast",
                        device_key=path,
                        entity_category=category,
                        availability_path=jablo_avail_path,
                        value_path=paths[0],
                        device_class=dev_class,
                        any_of_paths=tuple(paths),
                    )
                )

        if "apiComOk" in node:
            result.binary_sensors.append(
                BinarySensorDescriptor(
                    key=f"{path}.apiComOk",
                    name="Panel communication",
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=path,
                    entity_category="diagnostic",
                    value_path=f"{path}.apiComOk",
                    device_class="connectivity",
                )
            )
        if "apiCommErr" in node:
            result.binary_sensors.append(
                BinarySensorDescriptor(
                    key=f"{path}.apiCommErr",
                    name="Communication error",
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=path,
                    entity_category="diagnostic",
                    value_path=f"{path}.apiCommErr",
                    device_class="problem",
                )
            )

        for num in sorted(pg_nums):
            if node.get(f"apiPG{num}Enabled") is False:
                continue
            pg_name = _str_or_none(node.get(f"apiPG{num}Name")) or f"PG {num}"
            result.switches.append(
                SwitchDescriptor(
                    key=f"{path}.pg_{num}",
                    name=pg_name,
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=path,
                    availability_path=jablo_avail_path,
                    object_path=path,
                    state_key=f"apiPG{num}Status",
                    cmd_on_key=f"apiPG{num}On",
                    cmd_off_key=f"apiPG{num}Off",
                    pulse_commands=True,
                )
            )

        for num in sorted(perf_nums):
            if node.get(f"apiPerf{num}Enabled") is False:
                continue
            perf_name = _str_or_none(node.get(f"apiPerf{num}Name")) or f"Peripheral {num}"
            explicit_cls = _str_or_none(node.get(f"apiPerf{num}Class"))
            if explicit_cls:
                dev_class = explicit_cls.lower()
            else:
                dev_class = "garage_door" if "garage" in perf_name.lower() else "door"
            result.binary_sensors.append(
                BinarySensorDescriptor(
                    key=f"{path}.perf_{num}",
                    name=perf_name,
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=path,
                    availability_path=jablo_avail_path,
                    value_path=f"{path}.apiPerf{num}Open",
                    device_class=dev_class,
                )
            )

        for perf_key in sorted(perf_keys):
            lower = perf_key.lower()
            dev_class = "garage_door" if "garage" in lower else "door"
            result.binary_sensors.append(
                BinarySensorDescriptor(
                    key=f"{path}.{perf_key}",
                    name=humanize_identifier(perf_key),
                    poll_path=poll_root,
                    poll_tier="fast",
                    device_key=path,
                    availability_path=jablo_avail_path,
                    value_path=f"{path}.{perf_key}",
                    device_class=dev_class,
                )
            )

    def _walk_mapping_node(
        path: str,
        node: Mapping[str, Any],
        poll_root: str,
        device_key: str | None,
    ) -> None:
        if _is_jablotron(node):
            _walk_jablotron(path, node, poll_root)
        elif _is_crc0003r(node):
            _walk_crc0003r(path, node, poll_root)
        elif _is_chc0201fe(node):
            _walk_chc0201fe(path, node, poll_root)
        elif _is_typed_fb(node):
            _walk_typed_fb(path, node, poll_root=poll_root, device_key=device_key)
        elif _contains_typed_children(node):
            dev_name = _str_or_none(node.get("apiName")) or humanize_identifier(path)
            area = _str_or_none(node.get("apiArea"))
            eff_dev = device_key or _ensure_device(path, dev_name, area=area)
            for child_key, child_val in node.items():
                if child_key in _METADATA_KEYS:
                    continue
                child_path = f"{path}.{child_key}"
                if isinstance(child_val, Mapping):
                    _walk_mapping_node(child_path, child_val, poll_root, eff_dev)
                else:
                    _walk_generic(child_path, child_val, poll_root, eff_dev)
        else:
            _walk_generic(path, node, poll_root, device_key)

    def _walk_generic(
        path: str,
        node: Any,
        poll_root: str,
        device_key: str | None,
    ) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key in _METADATA_KEYS:
                    continue
                child_path = f"{path}.{key}"
                if isinstance(value, Mapping):
                    _walk_mapping_node(child_path, value, poll_root, device_key)
                else:
                    _walk_generic(child_path, value, poll_root, device_key)
            return

        if isinstance(node, list):
            for idx, item in enumerate(node):
                _walk_generic(f"{path}[{idx}]", item, poll_root, device_key)
            return

        if node is None:
            return

        if isinstance(node, bool):
            _register_poll(poll_root, "slow")
            result.binary_sensors.append(
                BinarySensorDescriptor(
                    key=path,
                    name=humanize_identifier(path),
                    poll_path=poll_root,
                    poll_tier="slow",
                    device_key=device_key,
                    value_path=path,
                )
            )
        else:
            _register_poll(poll_root, "slow")
            result.sensors.append(
                SensorDescriptor(
                    key=path,
                    name=humanize_identifier(path),
                    poll_path=poll_root,
                    poll_tier="slow",
                    device_key=device_key,
                    value_path=path,
                    state_class="measurement" if isinstance(node, (int, float)) else None,
                )
            )

    for root_path, root_val in objects_data.items():
        if root_val is None:
            continue

        if isinstance(root_val, Mapping):
            _walk_mapping_node(root_path, root_val, poll_root=root_path, device_key=None)
        else:
            _walk_generic(root_path, root_val, root_path, None)

    # Deduplicate: any poll_path already polled fast must NOT also be polled slow,
    # and all entities sharing that poll_path must bind to the fast coordinator.
    fast_lookup = set(fast_set)
    slow_set = [p for p in slow_set if p not in fast_lookup]
    for group in (
        result.lights,
        result.switches,
        result.covers,
        result.valves,
        result.climates,
        result.buttons,
        result.sensors,
        result.binary_sensors,
        result.events,
        result.numbers,
        result.alarms,
    ):
        for desc in group:
            if desc.poll_path in fast_lookup:
                desc.poll_tier = "fast"

    result.fast_poll_paths = fast_set
    result.slow_poll_paths = slow_set
    return result
