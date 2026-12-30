"""Real Home Assistant Core integration tests (executed by pytest in CI).

Skipped harmlessly when running standalone `python -m unittest discover -s tests`
without `pytest-homeassistant-custom-component` installed.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

try:
    import pytest
    from homeassistant.config_entries import SOURCE_RECONFIGURE
    from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )

    _HAS_REAL_HA = hasattr(HomeAssistant, "async_block_till_done")
except ImportError:  # pragma: no cover - local unittest environment without HA Core
    _HAS_REAL_HA = False

if _HAS_REAL_HA:
    from custom_components.tecoapi.const import (
        ATTR_OBJECT,
        ATTR_VALUE,
        AUTH_TYPE_DIGEST,
        CONF_AUTH_TYPE,
        CONF_DISCOVERY_SOURCE,
        CONF_MANIFEST_PATH,
        CONF_RESOURCE,
        CONF_TIMEOUT,
        CONF_VERIFY_SSL,
        DEFAULT_MANIFEST_PATH,
        DISCOVERY_SOURCE_MANIFEST,
        DOMAIN,
        PLATFORMS,
        SERVICE_GET_OBJECT,
        SERVICE_PULSE_OBJECT,
        SERVICE_PUT_OBJECT,
    )
    from tests.mock_teco_server import build_cp2000_mock_plc

    @pytest.fixture(autouse=True, scope="session")
    def mock_bluetooth_adapters():
        """Override upstream phcc autouse bluetooth fixture (unneeded here & broken with habluetooth 10.x)."""
        yield

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(enable_custom_integrations):
        """Enable loading custom_components/tecoapi in real HA Core."""
        yield

    async def test_real_ha_setup_polling_writes_services_and_zero_deprecations(
        hass: HomeAssistant,
        socket_enabled,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Full setup (Digest + fb_HAManifest), 11 platforms, writes, services, and zero warnings."""
        plc = build_cp2000_mock_plc(auth_mode="digest", get_list_mode="overflow_empty")
        base_url = await plc.start()

        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Tecomat CP2000 (DEMO_HOUSE)",
            unique_id="00:11:22:33:44:55",
            data={
                CONF_RESOURCE: base_url,
                CONF_USERNAME: "admin",
                CONF_PASSWORD: "secret",
                CONF_AUTH_TYPE: AUTH_TYPE_DIGEST,
                CONF_VERIFY_SSL: True,
                CONF_TIMEOUT: 5.0,
                CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_MANIFEST,
                CONF_MANIFEST_PATH: DEFAULT_MANIFEST_PATH,
            },
        )
        entry.add_to_hass(hass)

        try:
            with caplog.at_level(logging.WARNING):
                assert await hass.config_entries.async_setup(entry.entry_id)
                await hass.async_block_till_done()

            # All 11 platforms must register entities cleanly in real HA EntityRegistry
            ent_reg = er.async_get(hass)
            registered_domains = {
                ent.domain
                for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
            }
            for platform in PLATFORMS:
                assert str(platform) in registered_domains, (
                    f"Platform {platform} missing from EntityRegistry"
                )

            # PLC hub & child sub-devices must link cleanly via via_device_id in DeviceRegistry
            dev_reg = dr.async_get(hass)
            devices = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
            hub_id = entry.runtime_data.hub_device_id
            assert hub_id is not None
            child_devices = [d for d in devices if d.id != hub_id]
            assert len(child_devices) >= 4
            assert all(d.via_device_id == hub_id for d in child_devices)

            # Exercise entity writes via real HA service bus against strict TXV 005 37 simulator
            light_eid = ent_reg.async_get_entity_id(
                "light", DOMAIN, f"{entry.unique_id}_Main.lightLiving"
            )
            assert light_eid is not None
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": light_eid}, blocking=True
            )
            assert plc.state["Main"]["lightLiving"]["apiOut"] is True

            climate_eid = ent_reg.async_get_entity_id(
                "climate", DOMAIN, f"{entry.unique_id}_Main.crcLiving.climate"
            )
            assert climate_eid is not None
            clim_state = hass.states.get(climate_eid)
            assert clim_state is not None
            assert clim_state.attributes["current_temperature"] == 21.5
            await hass.services.async_call(
                "climate",
                "set_temperature",
                {"entity_id": climate_eid, "temperature": 23.5},
                blocking=True,
            )
            assert plc.state["Main"]["crcLiving"]["apiSetTemp"] == 23.5

            # Exercise domain actions via real HA service bus (including return_response=True)
            await hass.services.async_call(
                DOMAIN,
                SERVICE_PUT_OBJECT,
                {ATTR_OBJECT: "Main.mat[0,1]", ATTR_VALUE: 0.0000001},
                blocking=True,
            )
            assert plc.state["Main"]["mat"][0][1] == 1e-07

            await hass.services.async_call(
                DOMAIN,
                SERVICE_PULSE_OBJECT,
                {ATTR_OBJECT: "Main.lightLiving.apiLightToggle"},
                blocking=True,
            )
            assert plc.state["Main"]["lightLiving"]["apiOut"] is False

            get_resp = await hass.services.async_call(
                DOMAIN,
                SERVICE_GET_OBJECT,
                {ATTR_OBJECT: "Main.arr[2]"},
                blocking=True,
                return_response=True,
            )
            assert get_resp == {"object": "Main.arr[2]", "value": 30}

            # Verify array root sensors resolve indexed elements cleanly (not unknown)
            arr1_eid = ent_reg.async_get_entity_id(
                "sensor", DOMAIN, f"{entry.unique_id}_Main.arr[1]"
            )
            assert arr1_eid is not None
            arr1_state = hass.states.get(arr1_eid)
            assert arr1_state is not None
            assert arr1_state.state == "20"

            # Advance HA clock to fire real periodic fast (2s) and slow (15s) coordinator polls
            get_before = plc.get_object_calls
            info_before = plc.get_info_calls
            async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=16))
            await hass.async_block_till_done(wait_background_tasks=True)
            assert plc.get_object_calls > get_before
            assert plc.get_info_calls > info_before

            # Assert zero deprecation / coordinator warnings from tecoapi
            # (exclude HA's mandatory "custom integration ... has not been tested" notice)
            teco_warnings = [
                rec.message
                for rec in caplog.records
                if rec.levelno >= logging.WARNING
                and rec.name != "homeassistant.loader"
                and "has not been tested by Home Assistant" not in rec.message
                and ("tecoapi" in rec.name or "tecoapi" in rec.message)
            ]
            assert teco_warnings == []

            assert await hass.config_entries.async_unload(entry.entry_id)
            await asyncio.sleep(0)
            await hass.async_block_till_done(wait_background_tasks=True)
        finally:
            if entry.state.name == "LOADED":
                await hass.config_entries.async_unload(entry.entry_id)
                await hass.async_block_till_done(wait_background_tasks=True)
            await plc.stop()

    def test_real_ha_coordinator_namespace_collision_guard() -> None:
        """Verify TecoApiCoordinator overrides only _async_update_data on real DataUpdateCoordinator."""
        from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

        from custom_components.tecoapi.coordinator import TecoApiCoordinator

        overridden = {
            name
            for name, attr in vars(TecoApiCoordinator).items()
            if not name.startswith("__") and callable(attr)
        } & set(dir(DataUpdateCoordinator))
        assert overridden == {"_async_update_data"}

    async def test_real_ha_reconfigure_single_reload_and_zero_deprecations(
        hass: HomeAssistant,
        socket_enabled,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Reconfigure updates entry cleanly via async_update_entry + async_abort without warnings."""
        plc = build_cp2000_mock_plc(auth_mode="digest", get_list_mode="overflow_empty")
        base_url = await plc.start()

        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Tecomat CP2000 (DEMO_HOUSE)",
            unique_id="00:11:22:33:44:55",
            data={
                CONF_RESOURCE: base_url,
                CONF_USERNAME: "admin",
                CONF_PASSWORD: "secret",
                CONF_AUTH_TYPE: AUTH_TYPE_DIGEST,
                CONF_VERIFY_SSL: True,
                CONF_TIMEOUT: 5.0,
                CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_MANIFEST,
                CONF_MANIFEST_PATH: DEFAULT_MANIFEST_PATH,
            },
        )
        entry.add_to_hass(hass)

        try:
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            with caplog.at_level(logging.WARNING):
                caplog.clear()
                init = await hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
                )
                assert init["type"] == "form"
                assert init["step_id"] == "reconfigure"

                result = await hass.config_entries.flow.async_configure(
                    init["flow_id"],
                    {
                        CONF_RESOURCE: base_url,
                        CONF_USERNAME: "admin",
                        CONF_PASSWORD: "",
                        CONF_AUTH_TYPE: AUTH_TYPE_DIGEST,
                        CONF_VERIFY_SSL: True,
                        CONF_TIMEOUT: 6.5,
                    },
                )
                await hass.async_block_till_done()

            assert result["type"] == "abort"
            assert result["reason"] == "reconfigure_successful"
            assert entry.data[CONF_TIMEOUT] == 6.5
            assert entry.data[CONF_PASSWORD] == "secret"

            reconf_warnings = [
                rec.message
                for rec in caplog.records
                if rec.levelno >= logging.WARNING
                and rec.name != "homeassistant.loader"
                and "has not been tested by Home Assistant" not in rec.message
                and (
                    "async_update_reload_and_abort" in rec.message
                    or "tecoapi" in rec.name
                    or "tecoapi" in rec.message
                )
            ]
            assert reconf_warnings == []

            assert await hass.config_entries.async_unload(entry.entry_id)
            await asyncio.sleep(0)
            await hass.async_block_till_done(wait_background_tasks=True)
        finally:
            if entry.state.name == "LOADED":
                await hass.config_entries.async_unload(entry.entry_id)
                await hass.async_block_till_done(wait_background_tasks=True)
            await plc.stop()
