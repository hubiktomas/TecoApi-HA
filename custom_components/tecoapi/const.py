"""Constants for the TecoApi integration.

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "tecoapi"

PLATFORMS: list[Platform] = [
    Platform.ALARM_CONTROL_PANEL,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.COVER,
    Platform.EVENT,
    Platform.LIGHT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.VALVE,
]

# Config & options keys
CONF_RESOURCE = "resource"
CONF_VERIFY_SSL = "verify_ssl"
CONF_AUTH_TYPE = "auth_type"
CONF_TIMEOUT = "timeout"
CONF_FAST_SCAN_INTERVAL = "fast_scan_interval"
CONF_SLOW_SCAN_INTERVAL = "slow_scan_interval"
CONF_MAX_VARS_PER_BATCH = "max_vars_per_batch"

AUTH_TYPE_BASIC = "basic"
AUTH_TYPE_DIGEST = "digest"
CONF_OBJECT_ROOTS = "object_roots"
CONF_OBJECT_VAR_COUNTS = "object_var_counts"
CONF_OBJECT_LEAVES = "object_leaves"
CONF_ENABLE_BUTTONS = "enable_buttons"
CONF_ENABLE_BUTTON_TRIGGERS = "enable_button_triggers"
CONF_INVERT_COVER_POSITION = "invert_cover_position"
CONF_INVERT_WATER_VALVE_POSITION = "invert_water_valve_position"
CONF_PUB_FILE = "pub_file"
CONF_PUB_TEXT = "pub_text"
CONF_DISCOVERY_SOURCE = "discovery_source"
CONF_MANIFEST_PATH = "manifest_path"

# Discovery source labels
DISCOVERY_SOURCE_GETLIST = "getlist"
DISCOVERY_SOURCE_MANIFEST = "manifest"
DISCOVERY_SOURCE_PUB_FILE = "pub_file"
DISCOVERY_SOURCE_MANUAL = "manual"

DEFAULT_MANIFEST_PATH = "Main.haManifest"

# Defaults tuned for Tecomat Foxtrot CP-2xxx (TXV 005 37 / TecoApi v1.0.2)
DEFAULT_VERIFY_SSL = True
DEFAULT_AUTH_TYPE = AUTH_TYPE_DIGEST
# Fallbacks for pre-v2.1.0 config entries that omitted auth_type / verify_ssl
LEGACY_DEFAULT_VERIFY_SSL = False
LEGACY_DEFAULT_AUTH_TYPE = AUTH_TYPE_BASIC
DEFAULT_TIMEOUT = 5.0
DEFAULT_FAST_SCAN_INTERVAL = 2
DEFAULT_SLOW_SCAN_INTERVAL = 15
DEFAULT_MAX_VARS_PER_BATCH = 250  # Works on both 256-var and 512-var CP-2xxx FW; auto-adapts on 413.004
DEFAULT_MAX_QUERY_LENGTH = 240  # Safely below TXV 005 37 GetObject query limit of 256 chars
DEFAULT_ENABLE_BUTTONS = True
DEFAULT_ENABLE_BUTTON_TRIGGERS = True
DEFAULT_INVERT_COVER_POSITION = True  # fb_iJalousie: 0% = fully up (open), 100% = down (closed)
DEFAULT_INVERT_WATER_VALVE_POSITION = True
DEFAULT_POST_WRITE_REFRESH_DELAY = 0.2

# TecoApi endpoints
ENDPOINT_GET_INFO = "GetInfo"
ENDPOINT_GET_LIST = "GetList"
ENDPOINT_GET_OBJECT = "GetObject"
ENDPOINT_SET_OBJECT = "SetObject"
ENDPOINT_PUT_OBJECT = "PutObject"

# Known TecoApi error codes (TXV 005 37 section 3.7)
TECO_ERR_VAR_NOT_FOUND = "400.005"
TECO_ERR_NO_VAR_FOUND = "400.006"
TECO_ERR_NAME_TOO_LONG = "400.007"
TECO_ERR_UNKNOWN_PARAM = "400.018"
TECO_ERR_UNSUPPORTED_AUTH = "403.022"
TECO_ERR_TOO_MANY_VARS_REQ = "413.002"
TECO_ERR_TOO_MANY_VARS = "413.004"
TECO_ERR_PUB_TOO_BIG = "500.011"

# Service names & fields
SERVICE_GET_OBJECT = "get_object"
SERVICE_PUT_OBJECT = "put_object"
SERVICE_PULSE_OBJECT = "pulse_object"
SERVICE_REFRESH = "refresh"

ATTR_OBJECT = "object"
ATTR_VALUE = "value"
ATTR_ENTRY_ID = "entry_id"

# Self-describing PLC apiType values
API_TYPE_LIGHT = "light"
API_TYPE_SWITCH = "switch"
API_TYPE_COVER = "cover"
API_TYPE_VALVE = "valve"
API_TYPE_SENSOR = "sensor"
API_TYPE_EVENT = "event"
API_TYPE_ALARM = "alarm"
API_TYPE_HEATING_MANAGER = "heating_manager"
API_TYPE_MANIFEST = "manifest"

# Self-describing PLC apiClass values
API_CLASS_WATER = "water"
API_CLASS_HEATING = "heating"
API_CLASS_MOTION = "motion"
API_CLASS_BUTTON = "button"
API_CLASS_ILLUMINANCE = "illuminance"
