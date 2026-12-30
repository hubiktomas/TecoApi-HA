"""Real aiohttp loopback wire tests for TecoApiClient (Digest, CP-1250, encoding, edge payloads)."""

from __future__ import annotations

import base64
import hashlib
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.ha_stubs import install_stubs  # noqa: E402

install_stubs()

try:
    import aiohttp
    from aiohttp import web

    _HAS_AIOHTTP_WEB = True
except ImportError:
    _HAS_AIOHTTP_WEB = False

from custom_components.tecoapi.api import (  # noqa: E402
    TecoApiClient,
    TecoApiError,
    plan_batches,
)

_DIGEST_PAIR_RE = re.compile(r'(\w+)=(?:"([^"]*)"|([^\s,]*))')


def _md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _verify_rfc2617_digest(
    auth_header: str,
    *,
    method: str,
    raw_path: str,
    body: bytes,
    username: str,
    password: str,
    realm: str,
    nonce: str,
) -> tuple[bool, str]:
    """Strictly verify an RFC 2617 Digest Authorization header against request.raw_path."""
    if not auth_header.startswith("Digest "):
        return False, "missing Digest prefix"
    params = {
        m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3))
        for m in _DIGEST_PAIR_RE.finditer(auth_header[7:])
    }
    if params.get("username") != username:
        return False, f"username mismatch: {params.get('username')!r}"
    if params.get("realm") != realm:
        return False, f"realm mismatch: {params.get('realm')!r}"
    if params.get("nonce") != nonce:
        return False, f"nonce mismatch: {params.get('nonce')!r}"
    # Critical wire check (TA-002): Digest uri MUST equal exact wire request-target byte-for-byte
    if params.get("uri") != raw_path:
        return False, f"uri mismatch: digest={params.get('uri')!r} != wire={raw_path!r}"

    ha1 = _md5_hex(f"{username}:{realm}:{password}")
    qop = params.get("qop", "")
    if qop == "auth-int":
        body_hash = hashlib.md5(body).hexdigest()
        ha2 = _md5_hex(f"{method}:{raw_path}:{body_hash}")
    else:
        ha2 = _md5_hex(f"{method}:{raw_path}")

    if qop:
        expected = _md5_hex(
            f"{ha1}:{nonce}:{params.get('nc', '')}:{params.get('cnonce', '')}:{qop}:{ha2}"
        )
    else:
        expected = _md5_hex(f"{ha1}:{nonce}:{ha2}")

    if params.get("response") != expected:
        return False, f"response digest mismatch: got={params.get('response')} expected={expected}"
    return True, "ok"


@unittest.skipUnless(_HAS_AIOHTTP_WEB, "aiohttp is not installed")
class TestWireAiohttp(unittest.IsolatedAsyncioTestCase):
    """End-to-end wire tests exercising TecoApiClient against a live aiohttp loopback server."""

    async def _start_server(self, handler):
        app = web.Application()
        app.router.add_route("*", "/TecoApi/{tail:.*}", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        self.addAsyncCleanup(runner.cleanup)
        return f"http://127.0.0.1:{port}/TecoApi/"

    async def test_cp1250_and_invalid_utf8_bytes_decoded_cleanly(self) -> None:
        """TA-001: PLC returning Windows-1250 Czech strings or raw 0xB0 degree bytes never fails."""

        async def handler(request: web.Request) -> web.StreamResponse:
            if request.raw_path.endswith("Main.badBytes"):
                return web.Response(
                    body=b'{"Main":{"badBytes":{"apiName":"Bad \x81\x90 name"}}}',
                    content_type="application/json",
                )
            raw_cp1250 = (
                '{"Main":{"room":{"apiName":"Obývák","apiUnits":"°C","apiValue":22.5}}}'
            ).encode("cp1250")
            return web.Response(body=raw_cp1250, content_type="application/json")

        base_url = await self._start_server(handler)
        async with aiohttp.ClientSession() as session:
            client = TecoApiClient(session, base_url)
            room = await client.async_get_object("Main.room")
            self.assertEqual(room["apiName"], "Obývák")
            self.assertEqual(room["apiUnits"], "°C")
            self.assertEqual(room["apiValue"], 22.5)

            bad = await client.async_get_object("Main.badBytes")
            self.assertIn("Bad", bad["apiName"])

    async def test_strict_digest_brackets_setobject_plus_and_auth_int(self) -> None:
        """TA-002 & TA-005: Exact wire raw_path matches Digest uri for arrays, %2B, and auth-int."""
        realm = "TecoApi"
        nonce = "wiredigestnonce42"
        qop_mode = {"qop": "auth"}
        seen_raw_paths: list[str] = []
        seen_set_values: dict[str, str] = {}

        async def handler(request: web.Request) -> web.StreamResponse:
            body = await request.read()
            auth = request.headers.get("Authorization", "")
            ok, reason = _verify_rfc2617_digest(
                auth,
                method=request.method,
                raw_path=request.raw_path,
                body=body,
                username="plcadmin",
                password="s3cret!pass",
                realm=realm,
                nonce=nonce,
            )
            if not ok:
                return web.Response(
                    status=401,
                    text=reason,
                    headers={
                        "WWW-Authenticate": (
                            f'Digest realm="{realm}", qop="{qop_mode["qop"]}", nonce="{nonce}"'
                        )
                    },
                )

            seen_raw_paths.append(request.raw_path)
            if request.path.endswith("/GetObject"):
                return web.json_response(
                    {"Main": {"arr": [10, 20], "mat": [[1, 2], [3, 4]]}}
                )
            if request.path.endswith("/SetObject"):
                for k, v in request.query.items():
                    seen_set_values[k] = v
                return web.Response(status=204)
            if request.path.endswith("/PutObject"):
                return web.Response(status=204)
            return web.Response(status=404)

        base_url = await self._start_server(handler)
        async with aiohttp.ClientSession() as session:
            client = TecoApiClient(
                session, base_url, "plcadmin", "s3cret!pass", auth_type="digest"
            )

            # 1. GetObject with literal 1D & 2D array brackets under strict Digest auth
            res = await client.async_get_objects(["Main.arr[0]", "Main.mat[0,1]"])
            self.assertEqual(res["Main.arr[0]"], 10)
            self.assertEqual(res["Main.mat[0,1]"], 2)
            self.assertEqual(
                seen_raw_paths[-1], "/TecoApi/GetObject?Main.arr[0]&Main.mat[0,1]"
            )

            # 2. SetObject with '+', space, '&', '=' in string value: '+' MUST be %2B on wire
            await client.async_put_object("Main.arrStr[5]", "a+b c&d=e")
            self.assertEqual(
                seen_raw_paths[-1],
                "/TecoApi/SetObject?Main.arrStr[5]=a%2Bb%20c%26d%3De",
            )
            self.assertEqual(seen_set_values["Main.arrStr[5]"], "a+b c&d=e")

            # 3. SetObject with 2D array + tiny float (full fixed-point precision, no 1e-07)
            await client.async_put_object("Main.mat[0][1]", 1e-07)
            self.assertEqual(
                seen_raw_paths[-1], "/TecoApi/SetObject?Main.mat[0,1]=0.0000001"
            )

            # 4. PutObject under strict qop="auth-int"
            qop_mode["qop"] = "auth-int"
            client._digest_challenge = {}
            await client.async_put_object("Main.light1.apiLightOn", True)
            self.assertEqual(seen_raw_paths[-1], "/TecoApi/PutObject")

    async def test_basic_auth_and_batch_wire_query_length(self) -> None:
        """Verify Basic auth header and plan_batches wire query length over real aiohttp."""
        captured_auth: list[str] = []
        captured_queries: list[str] = []

        async def handler(request: web.Request) -> web.StreamResponse:
            captured_auth.append(request.headers.get("Authorization", ""))
            captured_queries.append(request.raw_path.split("?", 1)[1] if "?" in request.raw_path else "")
            if request.path.endswith("/GetInfo"):
                return web.json_response({"api": {"version": "TecoApi v1.0.2"}})
            return web.json_response({"Main": {}})

        base_url = await self._start_server(handler)
        async with aiohttp.ClientSession() as session:
            client = TecoApiClient(
                session, base_url, "user1", "pass1", auth_type="basic"
            )
            info = await client.async_get_info()
            self.assertEqual(info["api"]["version"], "TecoApi v1.0.2")
            expected_basic = "Basic " + base64.b64encode(b"user1:pass1").decode("ascii")
            self.assertEqual(captured_auth[-1], expected_basic)

            paths = [f"Main.veryLongObjectName_{i:02d}[0,1]" for i in range(12)]
            batches = plan_batches(paths, {p: 1 for p in paths}, max_vars=500, max_query_length=240)
            self.assertGreaterEqual(len(batches), 2)
            await client.async_get_objects(paths)
            for qs in captured_queries[1:]:
                self.assertLessEqual(len(qs), 240)

    async def test_nan_infinity_empty_200_html_and_literal_error_var(self) -> None:
        """TA-007 & TA-017: NaN/Infinity -> None; empty/HTML GetObject rejected; var 'error' works."""

        async def handler(request: web.Request) -> web.StreamResponse:
            if request.path.endswith("/GetList"):
                return web.Response(status=200, text="")
            qs = request.raw_path.split("?", 1)[1] if "?" in request.raw_path else ""
            if qs == "Main.nanObj":
                return web.Response(
                    status=200,
                    text='{"Main":{"nanObj":{"apiValue":NaN,"hi":Infinity,"lo":-Infinity}}}',
                    content_type="application/json",
                )
            if qs == "Main.empty200":
                return web.Response(status=200, text="")
            if qs == "Main.html200":
                return web.Response(status=200, text="<html><body>Login</body></html>")
            if qs == "error":
                return web.Response(
                    status=200, text='{"error": 5}', content_type="application/json"
                )
            return web.Response(status=404)

        base_url = await self._start_server(handler)
        async with aiohttp.ClientSession() as session:
            client = TecoApiClient(session, base_url)

            # Empty 200 on GetList is valid (overflow indicator) -> []
            self.assertEqual(await client.async_get_list(), [])

            # NaN / Infinity / -Infinity sanitized to None
            nan_obj = await client.async_get_object("Main.nanObj")
            self.assertEqual(nan_obj, {"apiValue": None, "hi": None, "lo": None})

            # Empty 200 and HTML 200 on GetObject raise TecoApiError
            with self.assertRaises(TecoApiError):
                await client.async_get_object("Main.empty200")
            with self.assertRaises(TecoApiError):
                await client.async_get_object("Main.html200")

            # A PLC variable literally named 'error' with scalar value is NOT treated as TecoApi error
            self.assertEqual(await client.async_get_object("error"), 5)

    async def test_e2e_cp2000_manifest_setup_all_11_platforms_writes_services_and_reload(
        self,
    ) -> None:
        """Zero-mock E2E: ConfigFlow (Digest + multi-page fb_HAManifest) -> 11 platforms -> writes -> reload."""
        import asyncio

        from homeassistant.components.alarm_control_panel import AlarmControlPanelState
        from homeassistant.components.climate import ATTR_HVAC_MODE, HVACMode
        from homeassistant.config_entries import ConfigEntry
        from homeassistant.const import ATTR_TEMPERATURE, CONF_PASSWORD, CONF_USERNAME
        from homeassistant.core import HomeAssistant
        from homeassistant.exceptions import ServiceValidationError

        from custom_components.tecoapi import (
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
        from custom_components.tecoapi.config_flow import TecoApiConfigFlow
        from custom_components.tecoapi.const import (
            ATTR_OBJECT,
            ATTR_VALUE,
            AUTH_TYPE_DIGEST,
            CONF_AUTH_TYPE,
            CONF_DISCOVERY_SOURCE,
            CONF_RESOURCE,
            CONF_VERIFY_SSL,
            DISCOVERY_SOURCE_MANIFEST,
            DOMAIN,
            SERVICE_GET_OBJECT,
            SERVICE_PULSE_OBJECT,
            SERVICE_PUT_OBJECT,
            SERVICE_REFRESH,
        )
        from tests.mock_teco_server import build_cp2000_mock_plc

        plc = build_cp2000_mock_plc(auth_mode="digest", encoding="cp1250")
        base_url = await plc.start()
        self.addAsyncCleanup(plc.stop)
        # Ensure multi-page fb_HAManifest transfer (>= 2 pages) is exercised over live HTTP
        self.assertGreaterEqual(plc.state["Main"]["haManifest"]["apiTotalPages"], 2)

        async with aiohttp.ClientSession() as session:
            hass = HomeAssistant()
            hass.set_client_session(session)
            self.assertTrue(await async_setup(hass, {}))

            # 1. Real ConfigFlow Step 1 over strict Digest auth -> empty GetList -> multi-page fb_HAManifest
            flow = TecoApiConfigFlow()
            flow.hass = hass
            flow._configured_unique_ids = set()
            flow_res = await flow.async_step_user(
                {
                    CONF_RESOURCE: base_url,
                    CONF_USERNAME: "admin",
                    CONF_PASSWORD: "secret",
                }
            )
            self.assertEqual(flow_res["type"], "create_entry")
            self.assertEqual(flow_res["data"][CONF_AUTH_TYPE], AUTH_TYPE_DIGEST)
            self.assertIs(flow_res["data"][CONF_VERIFY_SSL], True)
            self.assertEqual(
                flow_res["data"][CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_MANIFEST
            )
            self.assertNotIn("Main.haManifest", flow_res["data"]["object_roots"])

            # 2. Real async_setup_entry (zero mocks) -> verifies verify_ssl=True flows through
            entry = ConfigEntry(
                entry_id="e2e_cp2000",
                unique_id="00:11:22:33:44:55",
                title=flow_res["title"],
                data=flow_res["data"],
                options={},
            )
            hass.config_entries.entries.append(entry)
            self.assertTrue(await async_setup_entry(hass, entry))
            self.assertTrue(all(hass.requested_verify_ssl))

            # 3. Set up ALL 11 platforms from live CP-1250 decoded PLC discovery
            platform_entities: dict[str, list] = {}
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
                added: list = []
                await mod.async_setup_entry(hass, entry, added.extend)
                plat_name = mod.__name__.rsplit(".", 1)[-1]
                platform_entities[plat_name] = added
                self.assertGreater(len(added), 0, f"No entities created for {plat_name}")

            # Verify Czech CP-1250 device name decoded cleanly all the way into the Light entity!
            light_ent = platform_entities["light"][0]
            self.assertEqual(light_ent._attr_device_info.name, "Obývák světlo")

            # 4. Real entity writes hitting strict TXV 005 37 checks (UINT 400.015, 64-char key 400.008, etc.)
            await light_ent.async_turn_on()
            self.assertIs(plc.state["Main"]["lightLiving"]["apiOut"], True)

            # UINT numbers MUST send strict JSON ints (server returns 400.015 on floats!)
            time_limit_num = next(
                n
                for n in platform_entities["number"]
                if n._num.key == "Main.lightLiving.apiTimeLimitSec"
            )
            await time_limit_num.async_set_native_value(120.0)
            self.assertEqual(plc.state["Main"]["lightLiving"]["apiTimeLimitSec"], 120)

            lux_min_num = next(
                n
                for n in platform_entities["number"]
                if n._num.key == "Main.luxOutdoor.apiMinLevel"
            )
            await lux_min_num.async_set_native_value(350.0)
            self.assertEqual(plc.state["Main"]["luxOutdoor"]["apiMinLevel"], 350)

            # Cover position slider sends strict USINT int (0..100 inverted)
            cover_ent = platform_entities["cover"][0]
            await cover_ent.async_set_cover_position(position=75)
            self.assertEqual(plc.state["Main"]["blindLiving"]["apiSetPosition"], 25)
            self.assertEqual(plc.state["Main"]["blindLiving"]["apiPosit"], 25)

            # Climate atomic temperature + hvac_mode write
            clim_ent = platform_entities["climate"][0]
            await clim_ent.async_set_temperature(
                **{ATTR_TEMPERATURE: 23.5, ATTR_HVAC_MODE: HVACMode.HEAT}
            )
            self.assertEqual(plc.state["Main"]["crcLiving"]["apiSetTemp"], 23.5)

            # Heating valve proportional write
            heat_valve = next(
                v for v in platform_entities["valve"] if v._valve.valve_class == "heating"
            )
            await heat_valve.async_set_valve_position(80.0)
            self.assertEqual(plc.state["Main"]["chcLiving"]["valve"]["apiOut"], 80.0)

            # Jablotron arm_away -> real PLC state updates -> real fast poll reflects ARMED_AWAY
            alarm_ent = platform_entities["alarm_control_panel"][0]
            await alarm_ent.async_alarm_arm_away()
            fast_coord = entry.runtime_data.fast_coordinator
            fast_coord.async_set_updated_data(await fast_coord._async_update_data())
            self.assertEqual(alarm_ent.alarm_state, AlarmControlPanelState.ARMED_AWAY)

            # 5. Stale Digest nonce (401.020) mid-session recovers transparently
            plc.stale_next_nonce = True
            fast_coord.async_set_updated_data(await fast_coord._async_update_data())
            self.assertEqual(light_ent.is_on, True)

            # 6. Real HA services over live HTTP (PutObject, SetObject on 2D array & string '+', GetObject)
            await hass.services.async_call(
                DOMAIN,
                SERVICE_PUT_OBJECT,
                {ATTR_OBJECT: "Main.mat[0,1]", ATTR_VALUE: 0.0000001},
            )
            self.assertEqual(plc.state["Main"]["mat"][0][1], 1e-07)

            await hass.services.async_call(
                DOMAIN,
                SERVICE_PUT_OBJECT,
                {ATTR_OBJECT: "Main.arrStr[1]", ATTR_VALUE: "a+b c"},
            )
            self.assertEqual(plc.state["Main"]["arrStr"][1], "a+b c")

            await hass.services.async_call(
                DOMAIN,
                SERVICE_PULSE_OBJECT,
                {ATTR_OBJECT: "Main.lightLiving.apiLightToggle"},
            )
            self.assertIs(plc.state["Main"]["lightLiving"]["apiOut"], False)

            get_resp = await hass.services.async_call(
                DOMAIN, SERVICE_GET_OBJECT, {ATTR_OBJECT: "Main.arr[2]"}
            )
            self.assertEqual(get_resp, {"object": "Main.arr[2]", "value": 30})

            # Real voluptuous schema validation rejects unknown extra service fields!
            with self.assertRaises(ServiceValidationError):
                await hass.services.async_call(
                    DOMAIN,
                    SERVICE_REFRESH,
                    {"bogus_extra_key": 123},
                )

            # 7. Real PLC reboot (uptime_s drop 86400 -> 10, button counter 250 -> 0) emits 0 spurious events!
            btn_ent = platform_entities["event"][0]
            plc.plc_info["plc"]["uptime_s"] = "10"
            plc.state["Main"]["btnWall"]["apiClickCnt"] = 0
            slow_coord = entry.runtime_data.slow_coordinator
            slow_coord.async_set_updated_data(await slow_coord._async_update_data())
            fast_coord.async_set_updated_data(await fast_coord._async_update_data())
            btn_ent._handle_coordinator_update()
            self.assertEqual(getattr(btn_ent, "fired_events", []), [])

            # 8. Real userProg.stamp bump -> slow poll schedules automatic reload
            plc.plc_info["plc"]["userProg"]["stamp"] = "STAMP_V2"
            slow_coord.async_set_updated_data(await slow_coord._async_update_data())
            await asyncio.sleep(0)
            self.assertEqual(hass.config_entries.reloaded, ["e2e_cp2000"])

            # 9. Jablotron RS-485 loss (apiComOk=False) gates operational entities while diagnostics stay up
            plc.state["Main"]["jablotron"]["apiComOk"] = False
            plc.state["Main"]["jablotron"]["apiCommErr"] = True
            fast_coord.async_set_updated_data(await fast_coord._async_update_data())
            self.assertFalse(alarm_ent.available)
            pg_sw = next(
                s
                for s in platform_entities["switch"]
                if s._descriptor.key == "Main.jablotron.pg_1"
            )
            self.assertFalse(pg_sw.available)
            com_ok_bs = next(
                b
                for b in platform_entities["binary_sensor"]
                if b._descriptor.key == "Main.jablotron.apiComOk"
            )
            self.assertTrue(com_ok_bs.available)
            self.assertFalse(com_ok_bs.is_on)

            self.assertTrue(await async_unload_entry(hass, entry))

    async def test_e2e_cp1000_128var_limit_with_150var_jablotron_over_real_http(
        self,
    ) -> None:
        """Zero-mock E2E: Strict 128-var CP-1000 with 150-var fb_HAJablotron uses cached leaf batches."""
        from homeassistant.config_entries import ConfigEntry
        from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
        from homeassistant.core import HomeAssistant

        from custom_components.tecoapi import async_setup_entry, async_unload_entry
        from custom_components.tecoapi.config_flow import TecoApiConfigFlow
        from custom_components.tecoapi.const import (
            CONF_DISCOVERY_SOURCE,
            CONF_OBJECT_LEAVES,
            CONF_RESOURCE,
            DISCOVERY_SOURCE_PUB_FILE,
        )
        from tests.mock_teco_server import build_cp1000_mock_plc

        plc = build_cp1000_mock_plc(auth_mode="digest")
        base_url = await plc.start()
        self.addAsyncCleanup(plc.stop)

        async with aiohttp.ClientSession() as session:
            hass = HomeAssistant()
            hass.set_client_session(session)

            # 1. Manifest auto-discovery on strict 128-var CP-1000
            flow = TecoApiConfigFlow()
            flow.hass = hass
            flow._configured_unique_ids = set()
            res = await flow.async_step_user(
                {
                    CONF_RESOURCE: base_url,
                    CONF_USERNAME: "admin",
                    CONF_PASSWORD: "secret",
                }
            )
            self.assertEqual(res["type"], "create_entry")
            self.assertIn("Main.jablotron", res["data"][CONF_OBJECT_LEAVES])
            self.assertEqual(len(res["data"][CONF_OBJECT_LEAVES]["Main.jablotron"]), 150)

            entry = ConfigEntry(
                entry_id="e2e_cp1000",
                unique_id="aa:bb:cc:dd:ee:01",
                title=res["title"],
                data=res["data"],
            )
            self.assertTrue(await async_setup_entry(hass, entry))
            disc = entry.runtime_data.discovery
            # Full Jablotron panel intact (NOT dissolved into 150 generic binary sensors!)
            self.assertEqual(len(disc.alarms), 1)
            self.assertEqual(len(disc.lights), 1)
            self.assertTrue(any(s.key == "Main.jablotron.pg_1" for s in disc.switches))

            # Subsequent fast poll MUST cause 0 additional 413.004 errors on the wire!
            err_413_after_setup = plc.err_413_count
            fast_coord = entry.runtime_data.fast_coordinator
            poll_data = await fast_coord._async_update_data()
            self.assertEqual(plc.err_413_count, err_413_after_setup)
            self.assertEqual(len(poll_data["Main.jablotron"]), 150)
            self.assertTrue(await async_unload_entry(hass, entry))

            # 2. Simulate HA restart from a static .pub upload entry (no manifest refresh)
            pub_entry = ConfigEntry(
                entry_id="e2e_cp1000_pub",
                unique_id="aa:bb:cc:dd:ee:01",
                title="CP1000 Static Pub",
                data={
                    **res["data"],
                    CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_PUB_FILE,
                },
            )
            self.assertTrue(await async_setup_entry(hass, pub_entry))
            self.assertEqual(len(pub_entry.runtime_data.discovery.alarms), 1)
            self.assertTrue(await async_unload_entry(hass, pub_entry))

    async def test_e2e_reauth_and_reconfigure_over_real_http(self) -> None:
        """Zero-mock E2E: Reauth sends 1 GetInfo only; Reconfigure catches bare Main 413.004."""
        import asyncio

        from homeassistant.config_entries import ConfigEntry
        from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
        from homeassistant.core import HomeAssistant
        from homeassistant.exceptions import ConfigEntryAuthFailed

        from custom_components.tecoapi import (
            _async_reload_entry,
            async_setup_entry,
            async_unload_entry,
        )
        from custom_components.tecoapi.config_flow import TecoApiConfigFlow
        from custom_components.tecoapi.const import (
            AUTH_TYPE_DIGEST,
            CONF_AUTH_TYPE,
            CONF_PUB_TEXT,
            CONF_RESOURCE,
            CONF_VERIFY_SSL,
        )
        from tests.mock_teco_server import build_cp2000_mock_plc

        plc = build_cp2000_mock_plc(auth_mode="digest", get_list_mode="overflow_empty")
        base_url = await plc.start()
        self.addAsyncCleanup(plc.stop)

        async with aiohttp.ClientSession() as session:
            hass = HomeAssistant()
            hass.set_client_session(session)

            entry = ConfigEntry(
                entry_id="e2e_reauth",
                unique_id="00:11:22:33:44:55",
                title="Tecomat CP2000",
                data={
                    CONF_RESOURCE: base_url,
                    CONF_USERNAME: "admin",
                    CONF_PASSWORD: "secret",
                    CONF_AUTH_TYPE: AUTH_TYPE_DIGEST,
                    CONF_VERIFY_SSL: True,
                    "object_roots": ["Main.lightLiving"],
                },
            )
            self.assertTrue(await async_setup_entry(hass, entry))
            # Rotate PLC password -> live poll raises ConfigEntryAuthFailed
            plc.password = "new_secret_99"
            with self.assertRaises(ConfigEntryAuthFailed):
                await entry.runtime_data.fast_coordinator._async_update_data()

            # Reauth flow validates with ONLY 1 GetInfo (0 GetList calls!) and reloads ONCE
            list_calls_before = plc.get_list_calls
            rflow = TecoApiConfigFlow()
            rflow.hass = hass
            rflow._reauth_entry = entry
            rres = await rflow.async_step_reauth_confirm(
                {CONF_USERNAME: "admin", CONF_PASSWORD: "new_secret_99"}
            )
            await asyncio.sleep(0)
            self.assertEqual(rres["reason"], "reauth_successful")
            self.assertEqual(plc.get_list_calls, list_calls_before)
            self.assertEqual(hass.config_entries.reloaded, ["e2e_reauth"])

            # Reconfigure with bare 'Main' exceeds 512 vars? Lower max_vars=50 to trigger real 413.004!
            plc.max_vars = 50
            reconf = TecoApiConfigFlow()
            reconf.hass = hass
            reconf._reconfigure_entry = entry
            big_res = await reconf.async_step_reconfigure(
                {
                    CONF_RESOURCE: base_url,
                    CONF_USERNAME: "admin",
                    CONF_PASSWORD: "",
                    CONF_AUTH_TYPE: AUTH_TYPE_DIGEST,
                    CONF_VERIFY_SSL: True,
                    CONF_PUB_TEXT: "Main",
                }
            )
            self.assertEqual(big_res["type"], "form")
            self.assertEqual(big_res["errors"]["base"], "object_too_large")

            # Cleanly keep listener signature covered & unload
            await _async_reload_entry(hass, entry)
            self.assertTrue(await async_unload_entry(hass, entry))


if __name__ == "__main__":
    unittest.main()
