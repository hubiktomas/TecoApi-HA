"""Tests for integration setup/unload, domain services, diagnostics, and platform setup."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.ha_stubs import install_stubs  # noqa: E402

install_stubs()

from homeassistant.config_entries import ConfigEntry  # noqa: E402
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import (  # noqa: E402
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)

from custom_components.tecoapi import (  # noqa: E402
    _async_reload_entry,
    alarm_control_panel,
    async_setup,
    async_setup_entry,
    async_unload_entry,
    binary_sensor,
    button,
    climate,
    cover,
    event,
    light,
    number,
    sensor,
    switch,
    valve,
)
from custom_components.tecoapi.api import (  # noqa: E402
    TecoApiAuthError,
    TecoApiConnectionError,
)
from custom_components.tecoapi.const import (  # noqa: E402
    ATTR_ENTRY_ID,
    ATTR_OBJECT,
    ATTR_VALUE,
    CONF_DISCOVERY_SOURCE,
    CONF_MANIFEST_PATH,
    CONF_OBJECT_ROOTS,
    CONF_OBJECT_VAR_COUNTS,
    CONF_RESOURCE,
    DEFAULT_MANIFEST_PATH,
    DISCOVERY_SOURCE_GETLIST,
    DISCOVERY_SOURCE_MANIFEST,
    DOMAIN,
    SERVICE_GET_OBJECT,
    SERVICE_PULSE_OBJECT,
    SERVICE_PUT_OBJECT,
    SERVICE_REFRESH,
)
from custom_components.tecoapi.diagnostics import async_get_config_entry_diagnostics  # noqa: E402

SAMPLE_INFO = {
    "api": {"version": "TecoApi v1.0.2"},
    "plc": {
        "family": "F2x",
        "type": "CP2000",
        "serialNumber": "SN 1234",
        "version": "F2x CP2000 v2.x",
        "mode": "RUN ",
        "uptime_s": "1000",
        "mac": "00:11:22:33:44:55",
    },
}

FULL_OBJECTS = {
    "Main.lightLiving": {
        "apiName": "Living light",
        "apiType": "light",
        "apiClass": "onoff",
        "apiOut": True,
        "apiTimeLimitSec": 60,
    },
    "Main.relayGarden": {
        "apiName": "Garden pump",
        "apiType": "switch",
        "apiClass": "switch",
        "apiOut": False,
        "apiPulseTimeSec": 300,
        "apiTriggerPulse": False,
    },
    "Main.blindLiving": {
        "apiName": "Living blind",
        "apiType": "cover",
        "apiClass": "blind",
        "apiUp": False,
        "apiDw": False,
        "apiStop": False,
        "apiRotUp": False,
        "apiRotDw": False,
        "apiSetPosition": 0,
        "apiBlockLatched": False,
        "apiOutUp": False,
        "apiOutDw": False,
        "apiPosit": 0,
    },
    "Main.valveWater": {
        "apiName": "Main water",
        "apiType": "valve",
        "apiClass": "water",
        "apiStop": False,
        "apiPosit": 0,
    },
    "Main.chcLiving": {
        "apiName": "Valve living",
        "valve": {
            "apiName": "Valve living",
            "apiType": "valve",
            "apiClass": "heating",
            "apiCurrentPosition": 50.0,
            "apiOut": 50.0,
            "apiRun": False,
        },
        "internalTemp": {
            "apiName": "Valve temp",
            "apiType": "sensor",
            "apiClass": "temperature",
            "apiValue": 24.0,
            "apiUnits": "C",
        },
    },
    "Main.crcLiving": {
        "apiName": "Livingroom",
        "apiSetTemp": 22.0,
        "apiHvacMode": True,
        "apiHeatingActive": True,
        "apiRoomCO2": 600.0,
        "roomTemp": {
            "apiName": "Temp",
            "apiType": "sensor",
            "apiClass": "temperature",
            "apiValue": 21.5,
            "apiUnits": "C",
        },
        "roomHumidity": {
            "apiName": "Hum",
            "apiType": "sensor",
            "apiClass": "humidity",
            "apiValue": 45.0,
            "apiUnits": "%",
        },
        "buttonTop": {
            "apiName": "Top btn",
            "apiType": "event",
            "apiClass": "button",
            "apiClick": False,
            "apiClickCnt": 1,
            "apiPressCnt": 0,
        },
    },
    "Main.jablotron": {
        "apiName": "Alarm",
        "apiSection1Armed": False,
        "apiSection1Off": True,
        "apiSection1FireAlarm": False,
        "apiPG1Status": False,
    },
}


class TestInitServicesAndDiagnostics(unittest.IsolatedAsyncioTestCase):
    """Test lifecycle, all 11 platform async_setup_entry, services, and diagnostics."""

    async def test_setup_services_unload_platforms_and_diagnostics(self) -> None:
        hass = HomeAssistant()
        self.assertTrue(await async_setup(hass, {}))
        for svc in (
            SERVICE_GET_OBJECT,
            SERVICE_PUT_OBJECT,
            SERVICE_PULSE_OBJECT,
            SERVICE_REFRESH,
        ):
            self.assertTrue(hass.services.has_service(DOMAIN, svc))

        entry = ConfigEntry(
            entry_id="entry_abc",
            unique_id="00:11:22:33:44:55",
            title="Tecomat CP2000",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_USERNAME: "secret_user",
                CONF_PASSWORD: "secret_password",
                CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_GETLIST,
                CONF_OBJECT_ROOTS: list(FULL_OBJECTS.keys()),
                CONF_OBJECT_VAR_COUNTS: {"Main.lightLiving": 5},
            },
            options={},
        )
        hass.config_entries.entries.append(entry)

        with (
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=SAMPLE_INFO),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_list",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_objects",
                new=AsyncMock(return_value=FULL_OBJECTS),
            ),
        ):
            self.assertTrue(await async_setup_entry(hass, entry))

        # Sub-path fast seed worked for Main.crcLiving.buttonTop
        self.assertIn(
            "Main.crcLiving.buttonTop",
            entry.runtime_data.fast_coordinator.data,
        )

        # Verify async_setup_entry and PARALLEL_UPDATES = 0 across all 11 platforms
        platform_counts: dict[str, int] = {}
        for mod in (
            alarm_control_panel,
            binary_sensor,
            button,
            climate,
            cover,
            event,
            light,
            number,
            sensor,
            switch,
            valve,
        ):
            self.assertEqual(
                getattr(mod, "PARALLEL_UPDATES", None),
                0,
                f"{mod.__name__} must declare PARALLEL_UPDATES = 0",
            )
            added: list = []
            await mod.async_setup_entry(hass, entry, added.extend)
            platform_counts[mod.__name__.rsplit(".", 1)[-1]] = len(added)
            self.assertGreater(len(added), 0, f"No entities created by {mod.__name__}")

        # Verify diagnostics redacts sensitive fields (including PLC URL) and includes counts
        diag = await async_get_config_entry_diagnostics(hass, entry)
        self.assertEqual(diag["config_entry"]["data"][CONF_RESOURCE], "**REDACTED**")
        self.assertEqual(diag["config_entry"]["data"][CONF_USERNAME], "**REDACTED**")
        self.assertEqual(diag["config_entry"]["data"][CONF_PASSWORD], "**REDACTED**")
        self.assertEqual(diag["plc_info"]["plc"]["mac"], "**REDACTED**")
        self.assertEqual(diag["plc_info"]["plc"]["serialNumber"], "**REDACTED**")
        self.assertGreater(diag["discovered_counts"]["total_entities"], 10)

        # Test all 4 domain services
        with (
            patch.object(
                entry.runtime_data.client,
                "async_get_object",
                new=AsyncMock(return_value=True),
            ),
            patch.object(
                entry.runtime_data.client,
                "async_put_object",
                new=AsyncMock(return_value=None),
            ) as mock_put,
        ):
            resp = await hass.services.async_call(
                DOMAIN, SERVICE_GET_OBJECT, {ATTR_OBJECT: "Main.lightLiving.apiOut"}
            )
            self.assertEqual(resp, {"object": "Main.lightLiving.apiOut", "value": True})

            await hass.services.async_call(
                DOMAIN,
                SERVICE_PUT_OBJECT,
                {ATTR_OBJECT: "Main.crcLiving.apiRoomCO2", ATTR_VALUE: 700},
            )
            mock_put.assert_awaited_with("Main.crcLiving.apiRoomCO2", 700)

            await hass.services.async_call(
                DOMAIN,
                SERVICE_PULSE_OBJECT,
                {ATTR_OBJECT: "Main.lightLiving.apiLightToggle", ATTR_ENTRY_ID: "entry_abc"},
            )
            mock_put.assert_awaited_with("Main.lightLiving.apiLightToggle", True)

            await hass.services.async_call(DOMAIN, SERVICE_REFRESH, {})
            self.assertEqual(entry.runtime_data.fast_coordinator.refresh_requests, 1)
            self.assertEqual(entry.runtime_data.slow_coordinator.refresh_requests, 1)

        # Invalid entry_id raises HomeAssistantError
        with self.assertRaises(HomeAssistantError):
            await hass.services.async_call(
                DOMAIN, SERVICE_REFRESH, {ATTR_ENTRY_ID: "nonexistent"}
            )

        # M6: Invalid object paths rejected in domain services
        for bad_obj in ("", "   ", "Main.a?inject=1", "Main.a\r\n"):
            with self.assertRaises(ServiceValidationError):
                await hass.services.async_call(
                    DOMAIN, SERVICE_GET_OBJECT, {ATTR_OBJECT: bad_obj}
                )

        # TA-013: Invalid values rejected in tecoapi.put_object with ServiceValidationError
        for bad_val in (None, [1, 2], {"nested": 1}, float("nan"), "Český", "x" * 256):
            with self.assertRaises(ServiceValidationError):
                await hass.services.async_call(
                    DOMAIN,
                    SERVICE_PUT_OBJECT,
                    {ATTR_OBJECT: "Main.lightLiving.apiOut", ATTR_VALUE: bad_val},
                )

        # TA-003: With multiple PLCs loaded, omitting entry_id raises ServiceValidationError
        entry2 = ConfigEntry(
            entry_id="entry_second",
            unique_id="00:11:22:33:44:66",
            title="Tecomat Garage",
            data={CONF_RESOURCE: "http://192.168.1.101/TecoApi/"},
        )
        hass.config_entries.entries.append(entry2)
        with self.assertRaises(ServiceValidationError):
            await hass.services.async_call(DOMAIN, SERVICE_REFRESH, {})
        hass.config_entries.entries.remove(entry2)

        # Reload & Unload: services MUST remain registered after unload (HA Quality Scale)
        await _async_reload_entry(hass, entry)
        self.assertEqual(hass.config_entries.reloaded, ["entry_abc"])
        self.assertTrue(await async_unload_entry(hass, entry))
        self.assertTrue(hass.services.has_service(DOMAIN, SERVICE_PUT_OBJECT))

    async def test_setup_entry_auth_and_connection_errors(self) -> None:
        hass = HomeAssistant()
        entry = ConfigEntry(
            entry_id="err_1",
            data={CONF_RESOURCE: "http://192.168.1.100/TecoApi/"},
        )

        with (
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_info",
                new=AsyncMock(side_effect=TecoApiAuthError("401")),
            ),
            self.assertRaises(ConfigEntryAuthFailed),
        ):
            await async_setup_entry(hass, entry)

        with (
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_info",
                new=AsyncMock(side_effect=TecoApiConnectionError("down")),
            ),
            self.assertRaises(ConfigEntryNotReady),
        ):
            await async_setup_entry(hass, entry)

        # Partial platform setup failure must cancel pending coordinator refresh tasks
        entry_fail = ConfigEntry(
            entry_id="err_forward",
            unique_id="00:11:22:33:44:77",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_OBJECT_ROOTS: list(FULL_OBJECTS.keys()),
            },
        )

        async def _boom_forward(_entry, _platforms):
            _entry.runtime_data.fast_coordinator._schedule_object_refresh(
                "Main.lightLiving", delay=10.0
            )
            _entry.runtime_data.slow_coordinator._schedule_object_refresh(
                "Main.crcLiving", delay=10.0
            )
            raise RuntimeError("platform setup failed")

        with (
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=SAMPLE_INFO),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_objects",
                new=AsyncMock(return_value=FULL_OBJECTS),
            ),
            patch.object(
                hass.config_entries,
                "async_forward_entry_setups",
                new=AsyncMock(side_effect=_boom_forward),
            ),
            self.assertRaisesRegex(RuntimeError, "platform setup failed"),
        ):
            await async_setup_entry(hass, entry_fail)

        self.assertEqual(
            entry_fail.runtime_data.fast_coordinator._pending_refresh_tasks, {}
        )
        self.assertEqual(
            entry_fail.runtime_data.slow_coordinator._pending_refresh_tasks, {}
        )

    async def test_manifest_setup_and_prog_stamp_auto_reload(self) -> None:
        import asyncio

        hass = HomeAssistant()
        entry = ConfigEntry(
            entry_id="manifest_entry",
            unique_id="00:11:22:33:44:55",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_MANIFEST,
                CONF_MANIFEST_PATH: DEFAULT_MANIFEST_PATH,
                CONF_OBJECT_ROOTS: ["Main.oldCached"],
            },
        )
        info_v1 = {
            **SAMPLE_INFO,
            "plc": {**SAMPLE_INFO["plc"], "userProg": {"name": "HOME v1", "stamp": "AAA111"}},
        }
        info_v2 = {
            **SAMPLE_INFO,
            "plc": {**SAMPLE_INFO["plc"], "userProg": {"name": "HOME v2", "stamp": "BBB222"}},
        }
        live_manifest = (
            "Main.lightLiving.apiName R B 10 STRING[48]\n"
            "Main.lightLiving.apiOut R B 60 .0 BOOL\n"
            "Main.haManifest.apiType R B 100 STRING[16]\n"
        )
        mock_get_objects = AsyncMock(
            return_value={"Main.lightLiving": FULL_OBJECTS["Main.lightLiving"]}
        )
        with (
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=info_v1),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_manifest_pub",
                new=AsyncMock(return_value=live_manifest),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_objects",
                new=mock_get_objects,
            ),
        ):
            self.assertTrue(await async_setup_entry(hass, entry))

        # Live manifest replaced cached roots and excluded Main.haManifest
        mock_get_objects.assert_awaited_with(["Main.lightLiving"])
        self.assertEqual(len(entry.runtime_data.discovery.lights), 1)

        # Simulate PLC program upload changing userProg.stamp -> slow coordinator triggers reload once
        slow = entry.runtime_data.slow_coordinator
        with (
            patch.object(
                entry.runtime_data.client,
                "async_get_objects",
                new=AsyncMock(return_value={}),
            ),
            patch.object(
                entry.runtime_data.client,
                "async_get_info",
                new=AsyncMock(return_value=info_v2),
            ),
        ):
            await slow._async_update_data()
            await asyncio.sleep(0)
            self.assertEqual(hass.config_entries.reloaded, ["manifest_entry"])

            # Subsequent poll before reload finishes must not fire duplicate reloads
            await slow._async_update_data()
            await asyncio.sleep(0)
            self.assertEqual(hass.config_entries.reloaded, ["manifest_entry"])

        # M9: Manifest error on startup falls back gracefully to cached CONF_OBJECT_ROOTS
        from custom_components.tecoapi.api import TecoApiManifestError

        entry_fb = ConfigEntry(
            entry_id="manifest_fallback",
            unique_id="00:11:22:33:44:56",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_MANIFEST,
                CONF_MANIFEST_PATH: DEFAULT_MANIFEST_PATH,
                CONF_OBJECT_ROOTS: ["Main.lightLiving"],
            },
        )
        mock_fb_objs = AsyncMock(
            return_value={"Main.lightLiving": FULL_OBJECTS["Main.lightLiving"]}
        )
        with (
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=info_v1),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_manifest_pub",
                new=AsyncMock(side_effect=TecoApiManifestError("file missing", last_err=2)),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_objects",
                new=mock_fb_objs,
            ),
        ):
            self.assertTrue(await async_setup_entry(hass, entry_fb))
        mock_fb_objs.assert_awaited_with(["Main.lightLiving"])

    async def test_ha_2026_compat_device_info_climate_and_coordinator(
        self,
    ) -> None:
        """Verify HA 2026.8+/2026.11+ compatibility: via_device_id, native climate, and _schedule_refresh."""
        from custom_components.tecoapi.climate import TecoApiClimate
        from custom_components.tecoapi.entity import build_child_device_info, build_hub_device_info

        hass = HomeAssistant()
        entry = ConfigEntry(
            entry_id="compat_1",
            unique_id="00:11:22:33:44:99",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_OBJECT_ROOTS: list(FULL_OBJECTS.keys()),
            },
        )
        with (
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=SAMPLE_INFO),
            ),
            patch(
                "custom_components.tecoapi.TecoApiClient.async_get_objects",
                new=AsyncMock(return_value=FULL_OBJECTS),
            ),
        ):
            self.assertTrue(await async_setup_entry(hass, entry))

        # 1. Hub device pre-registered and child devices link via modern via_device_id (no dict subscripting)
        hub_id = entry.runtime_data.hub_device_id
        self.assertIsNotNone(hub_id)
        hub_info = build_hub_device_info(entry, SAMPLE_INFO)
        self.assertTrue(hub_info.connections)
        first_child = next(iter(entry.runtime_data.discovery.devices.values()))
        child_info = build_child_device_info(entry, first_child)
        self.assertEqual(child_info.via_device_id, hub_id)
        self.assertIsNone(child_info.via_device)

        # 2. Coordinator must NOT shadow any DataUpdateCoordinator method except _async_update_data
        from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

        from custom_components.tecoapi.coordinator import TecoApiCoordinator

        overridden = {
            name
            for name, attr in vars(TecoApiCoordinator).items()
            if not name.startswith("__") and callable(attr)
        } & set(dir(DataUpdateCoordinator))
        self.assertEqual(overridden, {"_async_update_data"})
        unsub = entry.runtime_data.fast_coordinator.async_add_listener(lambda: None)
        unsub()

        # 3. Climate uses native_* properties on HA 2026.11+
        self.assertTrue(hasattr(TecoApiClimate, "native_current_temperature"))
        self.assertTrue(hasattr(TecoApiClimate, "native_target_temperature"))
        self.assertEqual(TecoApiClimate._attr_native_temperature_unit, "°C")

    def test_translations_en_and_cs_parity(self) -> None:
        """Verify strings.json == en.json, key parity with cs.json, zero HTML, and valid placeholders."""
        import json
        import pathlib
        import re

        comp_dir = (
            pathlib.Path(__file__).resolve().parent.parent
            / "custom_components"
            / "tecoapi"
        )
        strings_raw = (comp_dir / "strings.json").read_text(encoding="utf-8")
        en_raw = (comp_dir / "translations" / "en.json").read_text(encoding="utf-8")
        cs_raw = (comp_dir / "translations" / "cs.json").read_text(encoding="utf-8")
        for label, raw in (("strings.json", strings_raw), ("en.json", en_raw), ("cs.json", cs_raw)):
            self.assertNotIn("<", raw, f"HTML angle bracket in {label}")
            self.assertNotIn(">", raw, f"HTML angle bracket in {label}")
        strings_data = json.loads(strings_raw)
        en_data = json.loads(en_raw)
        cs_data = json.loads(cs_raw)

        # Runtime translation files (en.json / cs.json) must never contain raw [%key:...] refs
        self.assertNotIn("[%key:", en_raw)
        self.assertNotIn("[%key:", cs_raw)

        # Resolve Hassfest [%key:component::tecoapi::...%] references in strings.json -> must equal en.json
        key_ref_re = re.compile(r"^\[%key:component::tecoapi::(.+)%\]$")

        def _resolve_refs(node: object) -> object:
            if isinstance(node, dict):
                return {k: _resolve_refs(v) for k, v in node.items()}
            if isinstance(node, str):
                m = key_ref_re.match(node)
                if m:
                    cur: object = strings_data
                    for part in m.group(1).split("::"):
                        self.assertIsInstance(cur, dict)
                        cur = cur[part]  # type: ignore[index]
                    return _resolve_refs(cur)
            return node

        self.assertEqual(_resolve_refs(strings_data), en_data)

        # TA-008: Only real config-flow description_placeholders may use {braces}
        allowed_placeholders = {"plc_name", "discovery_hint"}
        placeholder_re = re.compile(r"\{([^{}]+)\}")

        def _leaf_entries(d: dict, prefix: str = "") -> dict[str, str]:
            out: dict[str, str] = {}
            for k, v in d.items():
                p = f"{prefix}.{k}" if prefix else k
                if isinstance(v, dict):
                    out.update(_leaf_entries(v, p))
                else:
                    out[p] = str(v)
            return out

        s_leaves = _leaf_entries(strings_data)
        c_leaves = _leaf_entries(cs_data)
        self.assertEqual(set(s_leaves), set(c_leaves))
        for label, leaves in (("strings.json", s_leaves), ("cs.json", c_leaves)):
            for key, text in leaves.items():
                found = set(placeholder_re.findall(text))
                unexpected = found - allowed_placeholders
                self.assertEqual(
                    unexpected,
                    set(),
                    f"Unexpected placeholder(s) {unexpected} in {label} key '{key}'",
                )

        # TA-003: Verify services.yaml uses config_entry selector for entry_id on all 4 services
        services_raw = (comp_dir / "services.yaml").read_text(encoding="utf-8")
        self.assertEqual(services_raw.count("config_entry:"), 4)
        self.assertEqual(services_raw.count("integration: tecoapi"), 4)
        self.assertNotIn("{PUBLIC_API}", services_raw)

        # Verify every PLC hub diagnostic sensor key has an English & Czech entity translation
        from custom_components.tecoapi.sensor import _PLC_DIAGNOSTICS

        for spec in _PLC_DIAGNOSTICS:
            self.assertIn(spec.key, strings_data["entity"]["sensor"])
            self.assertIn(spec.key, cs_data["entity"]["sensor"])

        # Verify every integration module carries the AGPL-3.0-only SPDX & copyright header
        for py_file in sorted(comp_dir.glob("*.py")):
            content = py_file.read_text(encoding="utf-8")
            self.assertIn(
                "SPDX-License-Identifier: AGPL-3.0-only",
                content,
                f"Missing SPDX header in {py_file.name}",
            )
            self.assertIn(
                "Copyright (C) 2026 Tomas Hubik",
                content,
                f"Missing copyright notice in {py_file.name}",
            )

        # Verify Hassfest manifest key order, zero external requirements, and pyproject version sync
        import tomllib

        manifest = json.loads((comp_dir / "manifest.json").read_text(encoding="utf-8"))
        manifest_keys = list(manifest.keys())
        expected_order = ["domain", "name"] + sorted(
            k for k in manifest_keys if k not in ("domain", "name")
        )
        self.assertEqual(manifest_keys, expected_order)
        self.assertEqual(manifest["requirements"], [])
        pyproject = tomllib.loads(
            (comp_dir.parent.parent / "pyproject.toml").read_text(encoding="utf-8")
        )
        self.assertEqual(pyproject["project"]["version"], manifest["version"])


if __name__ == "__main__":
    unittest.main()
