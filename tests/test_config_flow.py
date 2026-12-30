"""Tests for TecoApi ConfigFlow, ReauthFlow, ReconfigureFlow, and OptionsFlow."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.ha_stubs import install_stubs  # noqa: E402

install_stubs()

from homeassistant.config_entries import AbortFlow, ConfigEntry  # noqa: E402
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.tecoapi.api import (  # noqa: E402
    TecoApiAuthError,
    TecoApiConnectionError,
    TecoApiError,
    TecoApiManifestError,
    TecoApiPubTooBigError,
)
from custom_components.tecoapi.config_flow import (  # noqa: E402
    TecoApiConfigFlow,
    TecoApiOptionsFlow,
    _async_validate_connection,
    _plc_title_and_unique_id,
    _read_uploaded_pub_text,
)
from custom_components.tecoapi.const import (  # noqa: E402
    AUTH_TYPE_DIGEST,
    CONF_AUTH_TYPE,
    CONF_DISCOVERY_SOURCE,
    CONF_FAST_SCAN_INTERVAL,
    CONF_MANIFEST_PATH,
    CONF_MAX_VARS_PER_BATCH,
    CONF_OBJECT_ROOTS,
    CONF_PUB_FILE,
    CONF_PUB_TEXT,
    CONF_RESOURCE,
    CONF_SLOW_SCAN_INTERVAL,
    CONF_TIMEOUT,
    CONF_VERIFY_SSL,
    DEFAULT_MANIFEST_PATH,
    DISCOVERY_SOURCE_GETLIST,
    DISCOVERY_SOURCE_MANIFEST,
    DISCOVERY_SOURCE_MANUAL,
    DISCOVERY_SOURCE_PUB_FILE,
)

PLC_INFO = {
    "api": {"version": "TecoApi v1.0.2"},
    "plc": {
        "type": "CP2000",
        "serialNumber": "SN 0001",
        "mac": "00-11-22-33-44-55",
        "userProg": {"name": "DEMO_HOME v1.0"},
    },
}

PUB_SAMPLE = (
    "Main.lightLiving.apiName R B 100 STRING[48]\n"
    "Main.lightLiving.apiOut R B 150 .0 BOOL\n"
)


class TestConfigFlow(unittest.IsolatedAsyncioTestCase):
    """Test user, objects, reauth, reconfigure, and options flows."""

    def _make_flow(self) -> TecoApiConfigFlow:
        flow = TecoApiConfigFlow()
        flow.hass = HomeAssistant()
        flow._configured_unique_ids = set()
        return flow

    def test_plc_title_and_mac_normalization(self) -> None:
        title, uid = _plc_title_and_unique_id("http://192.168.1.100/TecoApi/", PLC_INFO)
        self.assertEqual(title, "Tecomat CP2000 (DEMO_HOME)")
        self.assertEqual(uid, "00:11:22:33:44:55")

        title2, uid2 = _plc_title_and_unique_id(
            "http://192.168.1.100/TecoApi/", {"plc": {"type": "CP1000"}}
        )
        self.assertEqual(title2, "Tecomat CP1000")
        self.assertEqual(uid2, "http://192.168.1.100/tecoapi/")

    def test_read_uploaded_pub_text_encodings(self) -> None:
        hass = HomeAssistant()
        with tempfile.TemporaryDirectory() as tmp:
            cp_path = Path(tmp) / "cp1250.pub"
            cp_path.write_bytes("; Český komentář\n".encode("cp1250") + PUB_SAMPLE.encode("ascii"))
            hass.uploaded_files["f_cp"] = str(cp_path)
            text = _read_uploaded_pub_text(hass, "f_cp")
            self.assertIn("Main.lightLiving.apiOut", text)

    async def test_user_step_form_and_errors(self) -> None:
        flow = self._make_flow()
        res = await flow.async_step_user(None)
        self.assertEqual(res["type"], "form")
        self.assertEqual(res["step_id"], "user")

        for exc, expected_err in (
            (ValueError("bad"), "invalid_url"),
            (TecoApiAuthError("401"), "invalid_auth"),
            (TecoApiPubTooBigError("500.011"), "pub_file_too_big"),
            (TecoApiConnectionError("down"), "cannot_connect"),
            (TecoApiError("err"), "cannot_connect"),
            (RuntimeError("boom"), "unknown"),
        ):
            with patch(
                "custom_components.tecoapi.config_flow._async_validate_connection",
                new=AsyncMock(side_effect=exc),
            ):
                res = await flow.async_step_user({CONF_RESOURCE: "192.168.1.100"})
                self.assertEqual(res["errors"]["base"], expected_err)

    async def test_user_step_getlist_creates_entry_and_duplicate_aborts(self) -> None:
        flow = self._make_flow()
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(
                return_value=(
                    "http://192.168.1.100/TecoApi/",
                    PLC_INFO,
                    ["Main.lightLiving.apiOut", "Main.lightLiving.apiName"],
                    None,
                )
            ),
        ):
            res = await flow.async_step_user(
                {
                    CONF_RESOURCE: "192.168.1.100",
                    CONF_USERNAME: "admin",
                    CONF_PASSWORD: "secret",
                    CONF_AUTH_TYPE: AUTH_TYPE_DIGEST,
                }
            )
            self.assertEqual(res["type"], "create_entry")
            self.assertEqual(res["data"][CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_GETLIST)
            self.assertEqual(res["data"][CONF_OBJECT_ROOTS], ["Main.lightLiving"])

            # Duplicate unique_id aborts
            flow._configured_unique_ids.add("00:11:22:33:44:55")
            with self.assertRaises(AbortFlow) as ctx:
                await flow.async_step_user({CONF_RESOURCE: "192.168.1.100"})
            self.assertEqual(ctx.exception.reason, "already_configured")

    async def test_user_empty_getlist_then_objects_pub_file_and_manual(self) -> None:
        flow = self._make_flow()
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(
                return_value=("http://192.168.1.100/TecoApi/", PLC_INFO, [], None)
            ),
        ):
            res = await flow.async_step_user({CONF_RESOURCE: "192.168.1.100"})
            self.assertEqual(res["step_id"], "objects")

        # Empty submission -> no_objects
        res_empty = await flow.async_step_objects({CONF_PUB_TEXT: ""})
        self.assertEqual(res_empty["errors"]["base"], "no_objects")

        # Bad uploaded file -> invalid_pub_file
        res_bad_file = await flow.async_step_objects({CONF_PUB_FILE: "missing_id"})
        self.assertEqual(res_bad_file["errors"]["base"], "invalid_pub_file")

        # Probe returns all None -> objects_not_found
        with patch(
            "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
            new=AsyncMock(return_value={"Main.lightLiving": None}),
        ):
            res_missing = await flow.async_step_objects({CONF_PUB_TEXT: "Main.lightLiving"})
            self.assertEqual(res_missing["errors"]["base"], "objects_not_found")

        # Probe auth & connection errors
        for exc, err_key in (
            (TecoApiAuthError("401"), "invalid_auth"),
            (TecoApiError("down"), "cannot_connect"),
        ):
            with patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                new=AsyncMock(side_effect=exc),
            ):
                res_err = await flow.async_step_objects({CONF_PUB_TEXT: "Main.lightLiving"})
                self.assertEqual(res_err["errors"]["base"], err_key)

        # Uploaded pub file succeeds
        with tempfile.TemporaryDirectory() as tmp:
            pub_file = Path(tmp) / "TecoApi.pub"
            pub_file.write_text(PUB_SAMPLE, encoding="utf-8")
            flow.hass.uploaded_files["pub1"] = str(pub_file)
            with patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                new=AsyncMock(return_value={"Main.lightLiving": {"apiOut": True}}),
            ):
                res_ok = await flow.async_step_objects({CONF_PUB_FILE: "pub1"})
                self.assertEqual(res_ok["type"], "create_entry")
                self.assertEqual(res_ok["data"][CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_PUB_FILE)

        # Pasted manual list succeeds
        with patch(
            "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
            new=AsyncMock(return_value={"Main.lightLiving": {"apiOut": True}}),
        ):
            res_man = await flow.async_step_objects({CONF_PUB_TEXT: "Main.lightLiving"})
            self.assertEqual(res_man["type"], "create_entry")
            self.assertEqual(res_man["data"][CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_MANUAL)

        # Custom fb_HAManifest path typed into Step 2 upgrades to DISCOVERY_SOURCE_MANIFEST
        manifest_pub = (
            PUB_SAMPLE
            + "App.myManifest.apiType R B 300 STRING[16]\n"
            + "App.myManifest.apiTotalPages R B 320 UINT\n"
        )
        with (
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                new=AsyncMock(
                    return_value={"App.myManifest": {"apiType": "manifest", "apiTotalPages": 1}}
                ),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_manifest_pub",
                new=AsyncMock(return_value=manifest_pub),
            ),
        ):
            res_custom = await flow.async_step_objects({CONF_PUB_TEXT: "App.myManifest"})
            self.assertEqual(res_custom["type"], "create_entry")
            self.assertEqual(
                res_custom["data"][CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_MANIFEST
            )
            self.assertEqual(res_custom["data"][CONF_MANIFEST_PATH], "App.myManifest")
            self.assertEqual(res_custom["data"][CONF_OBJECT_ROOTS], ["Main.lightLiving"])

    async def test_validate_connection_falls_back_to_manifest(self) -> None:
        hass = HomeAssistant()
        with (
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=PLC_INFO),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_list",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_manifest_pub",
                new=AsyncMock(return_value=PUB_SAMPLE),
            ),
        ):
            url, info, listed, manifest_pub = await _async_validate_connection(
                hass, "192.168.1.100", "u", "p", False, 5.0
            )
            self.assertEqual(url, "http://192.168.1.100/TecoApi/")
            self.assertEqual(info, PLC_INFO)
            self.assertEqual(listed, [])
            self.assertEqual(manifest_pub, PUB_SAMPLE)

        # H3: TecoApiManifestError populates diag["manifest_error"] for UI hint
        diag: dict[str, str] = {}
        with (
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=PLC_INFO),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_list",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_manifest_pub",
                new=AsyncMock(
                    side_effect=TecoApiManifestError(
                        "PLC manifest block 'Main.haManifest' could not open TecoApi.pub (FileLib error 2)",
                        last_err=2,
                    )
                ),
            ),
        ):
            _, _, _, mpub = await _async_validate_connection(
                hass, "192.168.1.100", "u", "p", False, 5.0, diag=diag
            )
            self.assertIsNone(mpub)
            self.assertIn("FileLib error 2", diag["manifest_error"])

        # Step 2 surfaces the manifest_error hint directly in description_placeholders
        flow = self._make_flow()
        flow._title = "Tecomat CP2000"
        flow._manifest_error = diag["manifest_error"]
        form_err = await flow.async_step_objects(None)
        self.assertIn("FileLib error 2", form_err["description_placeholders"]["discovery_hint"])

        flow._manifest_error = None
        form_empty = await flow.async_step_objects(None)
        self.assertIn("fb_HAManifest.ST", form_empty["description_placeholders"]["discovery_hint"])

    async def test_user_step_auto_discovers_fb_hamanifest(self) -> None:
        flow = self._make_flow()
        manifest_pub = (
            PUB_SAMPLE
            + "Main.haManifest.apiType R B 200 STRING[16]\n"
            + "Main.haManifest.apiChunks[0] R B 220 STRING[240]\n"
        )
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(
                return_value=(
                    "http://192.168.1.100/TecoApi/",
                    PLC_INFO,
                    [],
                    manifest_pub,
                )
            ),
        ):
            res = await flow.async_step_user({CONF_RESOURCE: "192.168.1.100"})
            self.assertEqual(res["type"], "create_entry")
            self.assertEqual(res["data"][CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_MANIFEST)
            self.assertEqual(res["data"][CONF_MANIFEST_PATH], DEFAULT_MANIFEST_PATH)
            self.assertEqual(res["data"][CONF_OBJECT_ROOTS], ["Main.lightLiving"])

    async def test_reauth_flow(self) -> None:
        flow = self._make_flow()
        entry = ConfigEntry(
            entry_id="e1",
            unique_id="00:11:22:33:44:55",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_USERNAME: "old",
                CONF_PASSWORD: "oldpw",
                CONF_VERIFY_SSL: False,
                CONF_TIMEOUT: 5.0,
            },
        )
        flow._reauth_entry = entry

        form = await flow.async_step_reauth(entry.data)
        self.assertEqual(form["step_id"], "reauth_confirm")

        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(side_effect=TecoApiAuthError("401")),
        ):
            res_err = await flow.async_step_reauth_confirm(
                {CONF_USERNAME: "admin", CONF_PASSWORD: "bad"}
            )
            self.assertEqual(res_err["errors"]["base"], "invalid_auth")

        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(
                return_value=("http://192.168.1.100/TecoApi/", PLC_INFO, [], None)
            ),
        ):
            res_ok = await flow.async_step_reauth_confirm(
                {CONF_USERNAME: "admin", CONF_PASSWORD: "newpw"}
            )
            self.assertEqual(res_ok["type"], "abort")
            self.assertEqual(entry.data[CONF_PASSWORD], "newpw")

    async def test_reconfigure_unique_id_mismatch_and_getlist_upgrade(self) -> None:
        flow = self._make_flow()
        entry = ConfigEntry(
            entry_id="e1",
            unique_id="00:11:22:33:44:55",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_USERNAME: "admin",
                CONF_PASSWORD: "keep_this_password",
                CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_PUB_FILE,
                CONF_OBJECT_ROOTS: ["Main.oldLight"],
            },
        )
        flow._reconfigure_entry = entry

        # Initial form
        form = await flow.async_step_reconfigure(None)
        self.assertEqual(form["step_id"], "reconfigure")

        # Different PLC MAC -> abort with wrong_device
        other_plc = {"plc": {"type": "CP2000", "mac": "AA:BB:CC:DD:EE:FF"}}
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(
                return_value=("http://192.168.1.200/TecoApi/", other_plc, [], None)
            ),
        ):
            with self.assertRaises(AbortFlow) as ctx:
                await flow.async_step_reconfigure({CONF_RESOURCE: "192.168.1.200"})
            self.assertEqual(ctx.exception.reason, "wrong_device")

        # Same PLC, blank password keeps existing, GetList now works -> switches to GetList!
        with (
            patch(
                "custom_components.tecoapi.config_flow._async_validate_connection",
                new=AsyncMock(
                    return_value=(
                        "http://192.168.1.101/TecoApi/",
                        PLC_INFO,
                        ["Main.lightLiving.apiOut"],
                        None,
                    )
                ),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                new=AsyncMock(return_value={"Main.lightLiving": {"apiOut": False}}),
            ),
        ):
            res = await flow.async_step_reconfigure(
                {
                    CONF_RESOURCE: "192.168.1.101",
                    CONF_USERNAME: "admin",
                    CONF_PASSWORD: "",
                }
            )
            self.assertEqual(res["type"], "abort")
            self.assertEqual(entry.data[CONF_PASSWORD], "keep_this_password")
            self.assertEqual(entry.data[CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_GETLIST)
            self.assertEqual(entry.data[CONF_OBJECT_ROOTS], ["Main.lightLiving"])

        # Reconfigure upgrades automatically to fb_HAManifest when GetList is empty
        with (
            patch(
                "custom_components.tecoapi.config_flow._async_validate_connection",
                new=AsyncMock(
                    return_value=(
                        "http://192.168.1.101/TecoApi/",
                        PLC_INFO,
                        [],
                        PUB_SAMPLE + "Main.haManifest.apiType R B 200 STRING[16]\n",
                    )
                ),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                new=AsyncMock(return_value={"Main.lightLiving": {"apiOut": True}}),
            ),
        ):
            res_man = await flow.async_step_reconfigure(
                {CONF_RESOURCE: "192.168.1.101", CONF_USERNAME: "admin"}
            )
            self.assertEqual(res_man["type"], "abort")
            self.assertEqual(entry.data[CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_MANIFEST)
            self.assertEqual(entry.data[CONF_MANIFEST_PATH], DEFAULT_MANIFEST_PATH)
            self.assertEqual(entry.data[CONF_OBJECT_ROOTS], ["Main.lightLiving"])

        # Reconfigure with custom manifest path in CONF_PUB_TEXT upgrades to manifest mode
        with (
            patch(
                "custom_components.tecoapi.config_flow._async_validate_connection",
                new=AsyncMock(
                    return_value=("http://192.168.1.101/TecoApi/", PLC_INFO, [], None)
                ),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                new=AsyncMock(
                    return_value={"App.customMan": {"apiType": "manifest", "apiTotalPages": 1}}
                ),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_manifest_pub",
                new=AsyncMock(
                    return_value=PUB_SAMPLE + "App.customMan.apiType R B 300 STRING[16]\n"
                ),
            ),
        ):
            res_cman = await flow.async_step_reconfigure(
                {CONF_RESOURCE: "192.168.1.101", CONF_PUB_TEXT: "App.customMan"}
            )
            self.assertEqual(res_cman["type"], "abort")
            self.assertEqual(entry.data[CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_MANIFEST)
            self.assertEqual(entry.data[CONF_MANIFEST_PATH], "App.customMan")

        # Reconfigure 500.011 -> pub_file_too_big error
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(side_effect=TecoApiPubTooBigError("500.011")),
        ):
            res_big = await flow.async_step_reconfigure({CONF_RESOURCE: "192.168.1.101"})
            self.assertEqual(res_big["errors"]["base"], "pub_file_too_big")

        # Reconfigure with uploaded pub file + error preservation on invalid URL
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(side_effect=ValueError("bad")),
        ):
            res_bad = await flow.async_step_reconfigure({CONF_RESOURCE: "   "})
            self.assertEqual(res_bad["errors"]["base"], "invalid_url")

        with tempfile.TemporaryDirectory() as tmp:
            pub_file = Path(tmp) / "reconf.pub"
            pub_file.write_text(PUB_SAMPLE, encoding="utf-8")
            flow.hass.uploaded_files["reconf_pub"] = str(pub_file)
            with (
                patch(
                    "custom_components.tecoapi.config_flow._async_validate_connection",
                    new=AsyncMock(
                        return_value=("http://192.168.1.101/TecoApi/", PLC_INFO, [], None)
                    ),
                ),
                patch(
                    "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                    new=AsyncMock(return_value={"Main.lightLiving": {"apiOut": True}}),
                ),
            ):
                res_pub = await flow.async_step_reconfigure(
                    {CONF_RESOURCE: "192.168.1.101", CONF_PUB_FILE: "reconf_pub"}
                )
                self.assertEqual(res_pub["type"], "abort")
                self.assertEqual(entry.data[CONF_DISCOVERY_SOURCE], DISCOVERY_SOURCE_PUB_FILE)

    async def test_options_flow_casts_ints(self) -> None:
        entry = ConfigEntry(entry_id="e1", options={})
        opt_flow = TecoApiConfigFlow.async_get_options_flow(entry)
        self.assertIsInstance(opt_flow, TecoApiOptionsFlow)
        opt_flow.config_entry = entry

        form = await opt_flow.async_step_init(None)
        self.assertEqual(form["step_id"], "init")

        res = await opt_flow.async_step_init(
            {
                CONF_FAST_SCAN_INTERVAL: 3.0,
                CONF_SLOW_SCAN_INTERVAL: 20.0,
                CONF_MAX_VARS_PER_BATCH: 300.0,
            }
        )
        self.assertEqual(res["type"], "create_entry")
        self.assertIs(type(res["data"][CONF_FAST_SCAN_INTERVAL]), int)
        self.assertEqual(res["data"][CONF_FAST_SCAN_INTERVAL], 3)
        self.assertIs(type(res["data"][CONF_MAX_VARS_PER_BATCH]), int)

    async def test_object_too_large_error_in_step_objects_and_reconfigure(self) -> None:
        from custom_components.tecoapi.api import TecoApiTooManyVarsError

        flow = self._make_flow()
        flow._conn_data = {
            CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
            CONF_USERNAME: "u",
            CONF_PASSWORD: "p",
            CONF_AUTH_TYPE: "digest",
            CONF_VERIFY_SSL: False,
            CONF_TIMEOUT: 5.0,
        }
        flow._title = "Tecomat CP2000"

        with patch(
            "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
            new=AsyncMock(
                side_effect=TecoApiTooManyVarsError(
                    "TecoApi 413.004: Too many variables (maximum is 512)", max_vars=512
                )
            ),
        ):
            res = await flow.async_step_objects({CONF_PUB_TEXT: "Main"})
        self.assertEqual(res["type"], "form")
        self.assertEqual(res["errors"]["base"], "object_too_large")

        # Same dedicated hint in Reconfigure flow
        entry = ConfigEntry(
            entry_id="rec_big",
            unique_id="00:11:22:33:44:55",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_USERNAME: "u",
                CONF_PASSWORD: "p",
                CONF_AUTH_TYPE: "digest",
                CONF_VERIFY_SSL: False,
                CONF_TIMEOUT: 5.0,
            },
        )
        rflow = self._make_flow()
        rflow._reconfigure_entry = entry
        with (
            patch(
                "custom_components.tecoapi.config_flow._async_validate_connection",
                new=AsyncMock(
                    return_value=(
                        "http://192.168.1.100/TecoApi/",
                        {"plc": {"type": "CP2000", "mac": "00:11:22:33:44:55"}},
                        [],
                        None,
                    )
                ),
            ),
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_objects",
                new=AsyncMock(
                    side_effect=TecoApiTooManyVarsError(
                        "TecoApi 413.004: Too many variables (maximum is 512)",
                        max_vars=512,
                    )
                ),
            ),
        ):
            rres = await rflow.async_step_reconfigure(
                {
                    CONF_RESOURCE: "192.168.1.100",
                    CONF_USERNAME: "u",
                    CONF_PASSWORD: "",
                    CONF_AUTH_TYPE: "digest",
                    CONF_VERIFY_SSL: False,
                    CONF_TIMEOUT: 5.0,
                    CONF_PUB_TEXT: "Main",
                }
            )
        self.assertEqual(rres["type"], "form")
        self.assertEqual(rres["errors"]["base"], "object_too_large")

    async def test_defaults_single_reload_reauth_validate_only_and_url_ip_change(
        self,
    ) -> None:
        """TA-009, TA-010, TA-018, TA-023: safe defaults, single reload, fast reauth, IP change."""
        import asyncio

        # TA-009: New entries default to Digest auth and verify_ssl=True
        flow = self._make_flow()
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(
                return_value=(
                    "https://plc.local/TecoApi/",
                    PLC_INFO,
                    ["Main.lightLiving.apiOut"],
                    None,
                )
            ),
        ):
            res_new = await flow.async_step_user({CONF_RESOURCE: "https://plc.local"})
        self.assertEqual(res_new["type"], "create_entry")
        self.assertEqual(res_new["data"][CONF_AUTH_TYPE], AUTH_TYPE_DIGEST)
        self.assertIs(res_new["data"][CONF_VERIFY_SSL], True)

        # TA-018 & TA-010: Reauth calls validate_only=True (1 GetInfo only) and triggers 1 reload
        rflow = self._make_flow()
        entry = ConfigEntry(
            entry_id="e_reauth",
            unique_id="00:11:22:33:44:55",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_USERNAME: "old",
                CONF_PASSWORD: "oldpw",
            },
        )
        # Attach update_listener just like async_setup_entry does on a loaded entry
        entry.add_update_listener(
            lambda hass, e: hass.config_entries.async_reload(e.entry_id)
        )
        rflow._reauth_entry = entry

        # Unexpected exception during reauth -> errors["base"] == "unknown"
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(side_effect=RuntimeError("boom")),
        ):
            res_unk = await rflow.async_step_reauth_confirm(
                {CONF_USERNAME: "u", CONF_PASSWORD: "p"}
            )
            self.assertEqual(res_unk["errors"]["base"], "unknown")

        with (
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_info",
                new=AsyncMock(return_value=PLC_INFO),
            ) as mock_info,
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_list",
                new=AsyncMock(return_value=[]),
            ) as mock_list,
            patch(
                "custom_components.tecoapi.config_flow.TecoApiClient.async_get_manifest_pub",
                new=AsyncMock(return_value=None),
            ) as mock_man,
        ):
            res_ok = await rflow.async_step_reauth_confirm(
                {CONF_USERNAME: "newu", CONF_PASSWORD: "newp"}
            )
        await asyncio.sleep(0)
        self.assertEqual(res_ok["type"], "abort")
        self.assertEqual(res_ok["reason"], "reauth_successful")
        mock_info.assert_awaited_once()
        mock_list.assert_not_awaited()
        mock_man.assert_not_awaited()
        # Exactly ONE reload via update_listener (no double reload!)
        self.assertEqual(rflow.hass.config_entries.reloaded, ["e_reauth"])
        self.assertEqual(rflow.hass.config_entries.scheduled_reloads, [])

        # Unloaded entry (e.g. failed startup with ConfigEntryAuthFailed) schedules exactly 1 reload
        rflow2 = self._make_flow()
        entry_unloaded = ConfigEntry(
            entry_id="e_reauth_unloaded",
            unique_id="00:11:22:33:44:56",
            data={CONF_RESOURCE: "http://192.168.1.100/TecoApi/"},
        )
        rflow2._reauth_entry = entry_unloaded
        with patch(
            "custom_components.tecoapi.config_flow.TecoApiClient.async_get_info",
            new=AsyncMock(return_value=PLC_INFO),
        ):
            res_ok2 = await rflow2.async_step_reauth_confirm(
                {CONF_USERNAME: "u", CONF_PASSWORD: "p"}
            )
        await asyncio.sleep(0)
        self.assertEqual(res_ok2["reason"], "reauth_successful")
        self.assertEqual(rflow2.hass.config_entries.reloaded, ["e_reauth_unloaded"])

        # TA-023: URL-derived unique_id allows changing PLC IP in Reconfigure without wrong_device
        ip_flow = self._make_flow()
        url_entry = ConfigEntry(
            entry_id="e_url_uid",
            unique_id="http://192.168.1.100/tecoapi/",
            data={
                CONF_RESOURCE: "http://192.168.1.100/TecoApi/",
                CONF_USERNAME: "u",
                CONF_PASSWORD: "p",
                CONF_OBJECT_ROOTS: ["Main.lightLiving"],
            },
        )
        ip_flow._reconfigure_entry = url_entry
        no_mac_info = {"plc": {"type": "CP1000"}}
        with patch(
            "custom_components.tecoapi.config_flow._async_validate_connection",
            new=AsyncMock(
                return_value=("http://192.168.1.200/TecoApi/", no_mac_info, [], None)
            ),
        ):
            res_ip = await ip_flow.async_step_reconfigure(
                {CONF_RESOURCE: "192.168.1.200", CONF_USERNAME: "u", CONF_PASSWORD: ""}
            )
        self.assertEqual(res_ip["type"], "abort")
        self.assertEqual(res_ip["reason"], "reconfigure_successful")
        self.assertEqual(url_entry.data[CONF_RESOURCE], "http://192.168.1.200/TecoApi/")


if __name__ == "__main__":
    unittest.main()
