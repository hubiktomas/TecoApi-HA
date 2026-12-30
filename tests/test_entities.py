"""Unit tests for all TecoApi Home Assistant entity platforms."""

from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.ha_stubs import install_stubs  # noqa: E402

install_stubs()

from homeassistant.components.alarm_control_panel import AlarmControlPanelState  # noqa: E402
from homeassistant.components.climate import ATTR_HVAC_MODE, HVACAction, HVACMode  # noqa: E402
from homeassistant.config_entries import ConfigEntry  # noqa: E402
from homeassistant.const import ATTR_TEMPERATURE  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import (  # noqa: E402
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.update_coordinator import UpdateFailed  # noqa: E402

from custom_components.tecoapi.alarm_control_panel import TecoApiJablotronSection  # noqa: E402
from custom_components.tecoapi.api import (  # noqa: E402
    TecoApiAuthError,
    TecoApiConnectionError,
)
from custom_components.tecoapi.binary_sensor import TecoApiBinarySensor  # noqa: E402
from custom_components.tecoapi.button import TecoApiButton  # noqa: E402
from custom_components.tecoapi.climate import TecoApiClimate  # noqa: E402
from custom_components.tecoapi.coordinator import TecoApiCoordinator  # noqa: E402
from custom_components.tecoapi.cover import TecoApiCover  # noqa: E402
from custom_components.tecoapi.discovery import discover_entities  # noqa: E402
from custom_components.tecoapi.event import TecoApiButtonEvent  # noqa: E402
from custom_components.tecoapi.light import TecoApiLight  # noqa: E402
from custom_components.tecoapi.number import TecoApiNumber  # noqa: E402
from custom_components.tecoapi.sensor import (  # noqa: E402
    _PLC_DIAGNOSTICS,
    TecoApiPlcDiagnosticSensor,
    TecoApiSensor,
)
from custom_components.tecoapi.switch import TecoApiSwitch  # noqa: E402
from custom_components.tecoapi.valve import (  # noqa: E402
    TecoApiHeatingValve,
    TecoApiWaterValve,
)

SAMPLE_GET_INFO = {
    "api": {"version": "TecoApi v1.0.2"},
    "plc": {
        "family": "F2x",
        "type": "CP2000",
        "serialNumber": "SN 0001",
        "version": "F2x CP2000 v2.x",
        "mode": "RUN ",
        "uptime_s": "86400",
        "mac": "00:11:22:33:44:55",
        "userProg": {
            "name": "DEMO_HOME v1.0.0.0",
            "resources": {
                "usedCode": 50000,
                "maxCode": 1000000,
                "usedR": 40000,
                "maxR": 320000,
                "usedRetain": 4096,
                "maxRetain": 49152,
            },
        },
        "storage": {"internal": {"free_KB": 100000}},
    },
}


class _StubClient:
    def __init__(self) -> None:
        self.writes: list[dict] = []

    async def async_put_objects(self, values: dict) -> None:
        self.writes.append(dict(values))

    async def async_get_object(self, path: str):
        return None


class TestTecoApiEntities(unittest.IsolatedAsyncioTestCase):
    """Verify state reading, commands, and edge cases across all platforms."""

    def _make_coord(self, initial_data: dict, tier: str = "fast"):
        hass = HomeAssistant()
        entry = ConfigEntry(entry_id="plc_1", title="Tecomat CP2000")
        client = _StubClient()
        coord = TecoApiCoordinator(
            hass,
            entry,
            client,  # type: ignore[arg-type]
            list(initial_data.keys()),
            tier=tier,  # type: ignore[arg-type]
            update_interval=timedelta(seconds=2),
            include_info=(tier == "slow"),
            initial_data=initial_data,
            initial_info=SAMPLE_GET_INFO,
        )
        return entry, client, coord

    async def test_light_and_switch_pulse_and_optimistic(self) -> None:
        data = {
            "Main.lightHall": {
                "apiName": "Hall light",
                "apiType": "light",
                "apiClass": "onoff",
                "apiOut": False,
            },
            "Main.relayPump1": {
                "apiName": "Water pump",
                "apiType": "switch",
                "apiClass": "switch",
                "apiOut": True,
            },
        }
        entry, client, coord = self._make_coord(data)
        disc = discover_entities(data)

        light = TecoApiLight(entry, coord, disc.lights[0], SAMPLE_GET_INFO)
        self.assertFalse(light.is_on)
        await light.async_turn_on()
        self.assertEqual(client.writes[-1], {"Main.lightHall.apiLightOn": True})
        self.assertTrue(light.is_on)  # Optimistic update applied immediately!

        sw = TecoApiSwitch(entry, coord, disc.switches[0], SAMPLE_GET_INFO)
        self.assertTrue(sw.is_on)
        await sw.async_turn_off()
        self.assertEqual(client.writes[-1], {"Main.relayPump1.apiRelayOff": True})
        self.assertFalse(sw.is_on)

        coord.async_cancel_pending_refreshes()

    async def test_cover_position_inversion_and_commands(self) -> None:
        data = {
            "Main.blindRoom1": {
                "apiName": "Room 1 blind",
                "apiType": "cover",
                "apiClass": "blind",
                "apiRotUp": False,
                "apiRotDw": False,
                "apiOutUp": False,
                "apiOutDw": True,
                "apiPosit": 25,  # 25% down on fb_iJalousie -> 75% open in HA
            }
        }
        entry, client, coord = self._make_coord(data)
        disc = discover_entities(data)

        cover = TecoApiCover(
            entry, coord, disc.covers[0], SAMPLE_GET_INFO, invert_position=True
        )
        self.assertEqual(cover.current_cover_position, 75)
        self.assertTrue(cover.is_closing)
        self.assertFalse(cover.is_opening)
        self.assertFalse(cover.is_closed)

        await cover.async_stop_cover()
        self.assertEqual(client.writes[-1], {"Main.blindRoom1.apiStop": True})
        self.assertFalse(cover.is_closing)

        await cover.async_open_cover_tilt()
        self.assertEqual(client.writes[-1], {"Main.blindRoom1.apiRotUp": True})

        # H5: Explicit non-default apiClass takes precedence over name keywords;
        # "window blind" stays BLIND, "Pergola shutter" stays SHUTTER
        from homeassistant.components.cover import CoverDeviceClass

        disc_cls = discover_entities(
            {
                "Main.winBlind": {
                    "apiName": "Kitchen window blind",
                    "apiType": "cover",
                    "apiClass": "blind",
                    "apiPosit": 0,
                },
                "Main.pergShutter": {
                    "apiName": "Pergola shutter",
                    "apiType": "cover",
                    "apiClass": "shutter",
                    "apiPosit": 0,
                },
            }
        )
        c_wb = TecoApiCover(entry, coord, disc_cls.covers[0], SAMPLE_GET_INFO, invert_position=True)
        c_ps = TecoApiCover(entry, coord, disc_cls.covers[1], SAMPLE_GET_INFO, invert_position=True)
        self.assertEqual(c_wb._attr_device_class, CoverDeviceClass.BLIND)
        self.assertEqual(c_ps._attr_device_class, CoverDeviceClass.SHUTTER)

        coord.async_cancel_pending_refreshes()

    async def test_water_and_heating_valves(self) -> None:
        data = {
            "Main.valveWaterMain": {
                "apiName": "Main Water",
                "apiType": "valve",
                "apiClass": "water",
                "apiOutOpen": False,
                "apiOutClose": False,
                "apiSigOpen": False,
                "apiSigClose": True,
                "apiPosit": 100,
            },
            "Main.chcZone1": {
                "apiName": "Valve zone 1",
                "valve": {
                    "apiName": "Valve zone 1",
                    "apiType": "valve",
                    "apiClass": "heating",
                    "apiSetPosition": 40.0,
                    "apiCurrentPosition": 40.0,
                    "apiOut": 40.0,
                    "apiRun": False,
                },
                "internalTemp": {
                    "apiName": "Valve zone 1 internal temp",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 23.5,
                    "apiUnits": "°C",
                },
            },
        }
        entry, client, coord = self._make_coord(data)
        disc = discover_entities(data)

        water_desc = next(v for v in disc.valves if v.valve_class == "water")
        heat_desc = next(v for v in disc.valves if v.valve_class == "heating")

        water = TecoApiWaterValve(
            entry, coord, water_desc, SAMPLE_GET_INFO, invert_position=True
        )
        self.assertTrue(water.is_closed)
        self.assertEqual(water.current_valve_position, 0)
        await water.async_open_valve()
        self.assertEqual(client.writes[-1], {"Main.valveWaterMain.apiOpen": True})

        heat = TecoApiHeatingValve(
            entry,
            coord,
            heat_desc,
            SAMPLE_GET_INFO,
            device_descriptor=disc.devices[heat_desc.device_key],
        )
        self.assertEqual(heat.current_valve_position, 40)
        await heat.async_set_valve_position(85)
        self.assertEqual(
            client.writes[-1], {"Main.chcZone1.valve.apiSetPosition": 85.0}
        )

        coord.async_cancel_pending_refreshes()

    async def test_button_event_wraparound_and_no_boot_spam(self) -> None:
        data = {
            "Main.buttonTest": {
                "apiName": "Wall button",
                "apiType": "event",
                "apiClass": "button",
                "apiClickCnt": 255,
                "apiPressCnt": 5,
            }
        }
        entry, _client, coord = self._make_coord(data)
        disc = discover_entities(data)

        btn = TecoApiButtonEvent(entry, coord, disc.events[0], SAMPLE_GET_INFO)
        # No spurious events fired on boot or unchanged poll
        btn._handle_coordinator_update()
        self.assertEqual(getattr(btn, "fired_events", []), [])

        # Wraparound 255 -> 0 triggers click with delta=1
        coord.data["Main.buttonTest"]["apiClickCnt"] = 0
        btn._handle_coordinator_update()
        self.assertEqual(btn.fired_events[-1], ("click", {"count": 0, "delta": 1}))

        # Press increment triggers press
        coord.data["Main.buttonTest"]["apiPressCnt"] = 6
        btn._handle_coordinator_update()
        self.assertEqual(btn.fired_events[-1], ("press", {"count": 6, "delta": 1}))

        # C1: PLC reboot resets counters from e.g. 42 -> 0 (delta=214 > 20): MUST NOT fire false events!
        coord.data["Main.buttonTest"]["apiClickCnt"] = 42
        btn._last_click_cnt = 42
        events_before = len(btn.fired_events)
        coord.data["Main.buttonTest"]["apiClickCnt"] = 0
        btn._handle_coordinator_update()
        self.assertEqual(len(btn.fired_events), events_before)
        self.assertEqual(btn._last_click_cnt, 0)

    async def test_jablotron_alarm_and_doors(self) -> None:
        data = {
            "Main.jablotron": {
                "apiSection1Off": False,
                "apiSection1Armed": True,
                "apiSection1ArmedPart": False,
                "apiSection1IntruderAlarm": False,
                "apiSection1FireAlarm": False,
                "apiSection1PanicAlarm": False,
                "apiSection1FloodAlarm": False,
                "apiPerfMainGarageDoorOpen": True,
            }
        }
        entry, client, coord = self._make_coord(data)
        disc = discover_entities(data)

        alarm = TecoApiJablotronSection(
            entry,
            coord,
            disc.alarms[0],
            SAMPLE_GET_INFO,
            device_descriptor=disc.devices["Main.jablotron"],
        )
        self.assertEqual(alarm.alarm_state, AlarmControlPanelState.ARMED_AWAY)

        coord.data["Main.jablotron"]["apiSection1IntruderAlarm"] = True
        self.assertEqual(alarm.alarm_state, AlarmControlPanelState.TRIGGERED)

        await alarm.async_alarm_disarm()
        self.assertEqual(
            client.writes[-1], {"Main.jablotron.apiSection1Disarm": True}
        )
        # L1: plc_object attribute present
        self.assertEqual(alarm.extra_state_attributes["plc_object"], "Main.jablotron")

        # C3: RS-485 / license loss (apiComOk=False) marks alarm panel unavailable & state None
        coord.data["Main.jablotron"]["apiComOk"] = False
        self.assertFalse(alarm.available)
        self.assertIsNone(alarm.alarm_state)
        coord.data["Main.jablotron"]["apiComOk"] = True
        self.assertTrue(alarm.available)

        door_desc = next(
            b for b in disc.binary_sensors if b.key.endswith("apiPerfMainGarageDoorOpen")
        )
        door = TecoApiBinarySensor(
            entry,
            coord,
            door_desc,
            SAMPLE_GET_INFO,
            device_descriptor=disc.devices["Main.jablotron"],
        )
        self.assertTrue(door.is_on)
        self.assertEqual(door._attr_device_class, "garage_door")

        coord.async_cancel_pending_refreshes()

    async def test_sensors_number_and_plc_diagnostics(self) -> None:
        data = {
            "Main.crcRoom1": {
                "apiName": "Room 1",
                "roomTemp": {
                    "apiName": "Room 1 temperature",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 21.75,
                    "apiUnits": "°C",
                },
                "roomHumidity": {
                    "apiName": "Room 1 humidity",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 45.0,
                    "apiUnits": "%",
                },
                "apiRoomCO2": 550.0,
                "apiSetTemp": 22.5,
            }
        }
        entry, client, coord = self._make_coord(data, tier="slow")
        disc = discover_entities(data)

        temp_desc = next(s for s in disc.sensors if s.device_class == "temperature")
        sensor = TecoApiSensor(
            entry,
            coord,
            temp_desc,
            SAMPLE_GET_INFO,
            device_descriptor=disc.devices["Main.crcRoom1"],
        )
        self.assertEqual(sensor.native_value, 21.75)
        self.assertEqual(sensor._attr_native_unit_of_measurement, "°C")

        co2_num = next(
            TecoApiNumber(
                entry,
                coord,
                n,
                SAMPLE_GET_INFO,
                device_descriptor=disc.devices["Main.crcRoom1"],
            )
            for n in disc.numbers
            if n.key.endswith(".apiRoomCO2")
        )
        self.assertEqual(co2_num.native_value, 550.0)
        await co2_num.async_set_native_value(780.0)
        self.assertEqual(
            client.writes[-1], {"Main.crcRoom1.apiRoomCO2": 780.0}
        )
        self.assertEqual(co2_num.native_value, 780.0)

        set_temp_num = next(
            TecoApiNumber(
                entry,
                coord,
                n,
                SAMPLE_GET_INFO,
                device_descriptor=disc.devices["Main.crcRoom1"],
            )
            for n in disc.numbers
            if n.key.endswith(".apiSetTemp")
        )
        self.assertEqual(set_temp_num.native_value, 22.5)
        await set_temp_num.async_set_native_value(21.0)
        self.assertEqual(
            client.writes[-1], {"Main.crcRoom1.apiSetTemp": 21.0}
        )
        self.assertEqual(set_temp_num.native_value, 21.0)

        diag_values = {
            spec.key: TecoApiPlcDiagnosticSensor(
                entry, coord, spec, SAMPLE_GET_INFO
            ).native_value
            for spec in _PLC_DIAGNOSTICS
        }
        self.assertEqual(diag_values["plc_mode"], "RUN")
        self.assertEqual(diag_values["plc_uptime"], 86400)
        self.assertEqual(diag_values["plc_user_program"], "DEMO_HOME v1.0.0.0")
        self.assertEqual(diag_values["plc_storage_free"], 100000)

        coord.async_cancel_pending_refreshes()

    async def test_climate_button_and_aggregated_alarm_sensor(self) -> None:
        data = {
            "Main.crcRoom1": {
                "apiName": "Room 1",
                "apiArea": "Office",
                "apiMinTemp": 16.0,
                "apiMaxTemp": 28.0,
                "apiSetTemp": 21.5,
                "apiHvacMode": True,
                "apiHeatingActive": True,
                "roomTemp": {
                    "apiName": "Room 1 temp",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 20.5,
                    "apiUnits": "C",
                },
                "roomHumidity": {
                    "apiName": "Room 1 hum",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 48.0,
                    "apiUnits": "%",
                },
                "floorTemp": {
                    "apiName": "Room 1 floor",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 24.0,
                    "apiUnits": "C",
                },
            },
            "Main.irrigationZone1": {
                "apiName": "Irrigation zone 1",
                "apiType": "switch",
                "apiClass": "switch",
                "apiPulseTimeSec": 600,
                "apiTriggerPulse": False,
                "apiOut": False,
            },
            "Main.jablotron": {
                "apiSection1Armed": False,
                "apiSection1FireAlarm": False,
                "apiSection2Armed": False,
                "apiSection2FireAlarm": True,
            },
        }
        entry, client, coord = self._make_coord(data, tier="slow")
        disc = discover_entities(data)

        clim = TecoApiClimate(
            entry,
            coord,
            disc.climates[0],
            SAMPLE_GET_INFO,
            device_descriptor=disc.devices["Main.crcRoom1"],
        )
        self.assertEqual(clim.current_temperature, 20.5)
        self.assertEqual(clim.current_humidity, 48.0)
        self.assertEqual(clim.target_temperature, 21.5)
        self.assertEqual(clim.hvac_mode, HVACMode.HEAT)
        self.assertEqual(clim.hvac_action, HVACAction.HEATING)
        self.assertEqual(clim.extra_state_attributes["floor_temperature"], 24.0)

        await clim.async_set_temperature(temperature=23.0)
        self.assertEqual(
            client.writes[-1], {"Main.crcRoom1.apiSetTemp": 23.0}
        )
        self.assertEqual(clim.target_temperature, 23.0)

        await clim.async_set_hvac_mode(HVACMode.OFF)
        self.assertEqual(
            client.writes[-1], {"Main.crcRoom1.apiHvacMode": False}
        )
        self.assertEqual(clim.hvac_mode, HVACMode.OFF)
        self.assertEqual(clim.hvac_action, HVACAction.OFF)

        btn = TecoApiButton(entry, coord, disc.buttons[0], SAMPLE_GET_INFO)
        await btn.async_press()
        self.assertEqual(
            client.writes[-1], {"Main.irrigationZone1.apiTriggerPulse": True}
        )

        # Verify UINT config number writes strict Python int & clamps negative values (M5)
        pulse_desc = next(
            n for n in disc.numbers if n.key.endswith(".apiPulseTimeSec")
        )
        pulse_num = TecoApiNumber(entry, coord, pulse_desc, SAMPLE_GET_INFO)
        await pulse_num.async_set_native_value(300.0)
        written_pulse = client.writes[-1]["Main.irrigationZone1.apiPulseTimeSec"]
        self.assertIs(type(written_pulse), int)
        self.assertEqual(written_pulse, 300)
        await pulse_num.async_set_native_value(-50.0)
        self.assertEqual(client.writes[-1]["Main.irrigationZone1.apiPulseTimeSec"], 0)

        fire_desc = next(
            b for b in disc.binary_sensors if b.key == "Main.jablotron.fire_alarm"
        )
        fire_sensor = TecoApiBinarySensor(
            entry,
            coord,
            fire_desc,
            SAMPLE_GET_INFO,
            device_descriptor=disc.devices["Main.jablotron"],
        )
        self.assertTrue(fire_sensor.is_on)

        coord.async_cancel_pending_refreshes()

    async def test_write_errors_raise_home_assistant_error_and_reauth(self) -> None:
        class _FailingClient:
            def __init__(self, exc: Exception) -> None:
                self._exc = exc

            async def async_put_objects(self, values: dict) -> None:
                raise self._exc

            async def async_get_objects(self, paths: list[str]) -> dict:
                raise self._exc

        hass = HomeAssistant()
        entry = ConfigEntry(
            entry_id="plc_err", unique_id="00:11:22:33:44:55", title="Tecomat"
        )

        coord_conn = TecoApiCoordinator(
            hass,
            entry,
            _FailingClient(TecoApiConnectionError("timeout")),  # type: ignore[arg-type]
            ["Main.a"],
            tier="fast",
            update_interval=timedelta(seconds=2),
            initial_data={"Main.a": {"apiOut": False}},
        )
        with self.assertRaises(HomeAssistantError):
            await coord_conn.async_write_and_refresh(
                {"Main.a.apiLightOn": True}, poll_path="Main.a"
            )
        self.assertFalse(entry.reauth_started)
        with self.assertRaises(UpdateFailed):
            await coord_conn._async_update_data()

        coord_auth = TecoApiCoordinator(
            hass,
            entry,
            _FailingClient(TecoApiAuthError("401")),  # type: ignore[arg-type]
            ["Main.a"],
            tier="fast",
            update_interval=timedelta(seconds=2),
            initial_data={"Main.a": {"apiOut": False}},
        )
        with self.assertRaises(HomeAssistantError):
            await coord_auth.async_write_and_refresh(
                {"Main.a.apiLightOn": True}, poll_path="Main.a"
            )
        self.assertTrue(entry.reauth_started)
        with self.assertRaises(ConfigEntryAuthFailed):
            await coord_auth._async_update_data()

    async def test_audit_edge_cases_across_platforms_and_coordinator(self) -> None:
        """Cover H3 (task pop race), H6 (unknown alarm), M1 (climate hvac_mode), M2 (unique_id), M12/M13/L3."""
        data = {
            "Main.jablotron": {
                "apiSection1Armed": False,
                "apiSection1ArmedPart": False,
                "apiSection1Off": False,
                "apiSection1Ready": False,
                "apiSection1ArmPart": False,
            },
            "Main.crc": {
                "apiName": "Room",
                "apiSetTemp": 22.0,
                "apiHvacMode": None,
                "roomTemp": {
                    "apiName": "T",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 21.12345,
                    "apiUnits": "C",
                },
                "roomHumidity": {
                    "apiName": "H",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 45.0,
                    "apiUnits": "%",
                },
                "apiRoomCO2": True,
            },
            "Main.blind": {
                "apiName": "Window blind",
                "apiType": "cover",
                "apiClass": "window",
                "apiUp": False,
                "apiDw": False,
                "apiStop": False,
                "apiRotUp": False,
                "apiRotDw": False,
                "apiSetPosition": 50,
                "apiOutUp": False,
                "apiOutDw": False,
                "apiPosit": 0,
            },
            "Main.light1": {
                "apiName": "Light 1",
                "apiType": "light",
                "apiClass": "onoff",
                "apiOut": True,
                "apiTimeLimitSec": 30,
            },
            "Main.swLatched": {
                "apiName": "Heating Manager",
                "apiType": "heating_manager",
                "apiHeatingSeason": True,
            },
            "Main.water": {
                "apiName": "Water",
                "apiType": "valve",
                "apiClass": "water",
                "apiStop": False,
                "apiPosit": 50,
                "apiSig": True,
                "apiOpenCloseTime": "00:00:10",
            },
            "Main.chc": {
                "apiName": "Valve",
                "valve": {
                    "apiName": "Valve",
                    "apiType": "valve",
                    "apiClass": "heating",
                    "apiCurrentPosition": 0.0,
                    "apiOut": 0.0,
                    "apiRun": False,
                },
                "internalTemp": {
                    "apiName": "T",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 25.0,
                    "apiUnits": "C",
                },
            },
        }
        hass = HomeAssistant()
        entry = ConfigEntry(
            entry_id="entry_tmp", unique_id="aa:bb:cc:dd:ee:ff", title="Tecomat"
        )
        client = _StubClient()
        coord = TecoApiCoordinator(
            hass,
            entry,
            client,  # type: ignore[arg-type]
            list(data.keys()),
            tier="fast",
            update_interval=timedelta(seconds=2),
            initial_data=data,
        )
        disc = discover_entities(data)

        # M2: hardware-stable unique_id uses MAC unique_id, not entry_id
        light = TecoApiLight(entry, coord, disc.lights[0], SAMPLE_GET_INFO)
        self.assertTrue(light._attr_unique_id.startswith("aa:bb:cc:dd:ee:ff_"))
        self.assertIn("time_limit_s", light.extra_state_attributes)
        await light.async_turn_off()
        self.assertFalse(light.is_on)

        # H6: unknown alarm state returns None (not DISARMED)
        alarm = TecoApiJablotronSection(
            entry, coord, disc.alarms[0], SAMPLE_GET_INFO, disc.devices["Main.jablotron"]
        )
        self.assertIsNone(alarm.alarm_state)
        self.assertIsNotNone(alarm.extra_state_attributes)
        await alarm.async_alarm_arm_away()
        await alarm.async_alarm_arm_home()
        coord.data["Main.jablotron"]["apiSection1ArmedPart"] = True
        self.assertEqual(alarm.alarm_state, AlarmControlPanelState.ARMED_HOME)

        # M1: climate None hvac_mode + set_temperature with ATTR_HVAC_MODE + turn_on/off
        clim = TecoApiClimate(
            entry, coord, disc.climates[0], SAMPLE_GET_INFO, disc.devices["Main.crc"]
        )
        self.assertIsNone(clim.hvac_mode)
        await clim.async_set_temperature(
            **{ATTR_TEMPERATURE: 23.5, ATTR_HVAC_MODE: HVACMode.HEAT}
        )
        self.assertEqual(
            client.writes[-1],
            {"Main.crc.apiSetTemp": 23.5, "Main.crc.apiHvacMode": True},
        )
        await clim.async_turn_off()
        self.assertEqual(clim.hvac_mode, HVACMode.OFF)
        await clim.async_turn_on()
        self.assertEqual(clim.hvac_mode, HVACMode.HEAT)

        # M12: sensor preserves full float precision (no round(, 3) truncation)
        temp_desc = next(s for s in disc.sensors if s.value_path == "Main.crc.roomTemp.apiValue")
        sensor = TecoApiSensor(entry, coord, temp_desc, SAMPLE_GET_INFO)
        self.assertEqual(sensor.native_value, 21.12345)

        # L3: number rejects bool values
        co2_desc = next(n for n in disc.numbers if n.key.endswith(".apiRoomCO2"))
        co2 = TecoApiNumber(entry, coord, co2_desc, SAMPLE_GET_INFO)
        self.assertIsNone(co2.native_value)

        # TA-020: cover invert_position=False swaps Up/Dw so open moves toward 100% and close toward 0%
        cover = TecoApiCover(
            entry, coord, disc.covers[0], SAMPLE_GET_INFO, invert_position=False
        )
        self.assertTrue(cover.is_closed)
        self.assertIsNotNone(cover.extra_state_attributes)
        await cover.async_open_cover()
        self.assertEqual(client.writes[-1], {"Main.blind.apiDw": True})
        self.assertTrue(cover.is_opening)
        self.assertFalse(cover.is_closing)
        await cover.async_close_cover()
        self.assertEqual(client.writes[-1], {"Main.blind.apiUp": True})
        self.assertTrue(cover.is_closing)
        self.assertFalse(cover.is_opening)
        await cover.async_open_cover_tilt()
        self.assertEqual(client.writes[-1], {"Main.blind.apiRotDw": True})
        await cover.async_close_cover_tilt()
        self.assertEqual(client.writes[-1], {"Main.blind.apiRotUp": True})
        await cover.async_set_cover_position(position=60)
        self.assertEqual(client.writes[-1], {"Main.blind.apiSetPosition": 60})

        # Latched switch write + water/heating valve commands
        sw = TecoApiSwitch(entry, coord, disc.switches[0], SAMPLE_GET_INFO)
        await sw.async_turn_off()
        self.assertEqual(client.writes[-1], {"Main.swLatched.apiHeatingSeason": False})
        await sw.async_turn_on()
        self.assertEqual(client.writes[-1], {"Main.swLatched.apiHeatingSeason": True})

        water_desc = next(v for v in disc.valves if v.valve_class == "water")
        water = TecoApiWaterValve(
            entry, coord, water_desc, SAMPLE_GET_INFO, invert_position=True
        )
        self.assertIsNotNone(water.extra_state_attributes)
        await water.async_close_valve()
        await water.async_stop_valve()
        self.assertEqual(client.writes[-1], {"Main.water.apiStop": True})

        heat_desc = next(v for v in disc.valves if v.valve_class == "heating")
        heat = TecoApiHeatingValve(entry, coord, heat_desc, SAMPLE_GET_INFO)
        self.assertTrue(heat.is_closed)
        self.assertIsNotNone(heat.extra_state_attributes)
        await heat.async_open_valve()
        await heat.async_close_valve()
        self.assertEqual(client.writes[-1], {"Main.chc.valve.apiSetPosition": 0.0})

        # H3 & TA-024: rapid double-write cancels t1 cleanly (cancelled() is True) without popping t2
        coord._schedule_object_refresh("Main.light1", delay=0.05)
        t1 = coord._pending_refresh_tasks["Main.light1"]
        coord._schedule_object_refresh("Main.light1", delay=0.05)
        t2 = coord._pending_refresh_tasks["Main.light1"]
        self.assertIsNot(t1, t2)
        await asyncio.sleep(0.01)  # Let cancelled t1 finish cleanly
        self.assertTrue(t1.cancelled())
        self.assertIs(coord._pending_refresh_tasks.get("Main.light1"), t2)
        await asyncio.sleep(0.08)  # Let t2 complete cleanly
        self.assertNotIn("Main.light1", coord._pending_refresh_tasks)

        coord.async_cancel_pending_refreshes()

    async def test_non_finite_writes_rejected_with_service_validation_error(self) -> None:
        """TA-004: NaN / +/-inf raise ServiceValidationError on number, climate, valve, and cover."""
        data = {
            "Main.crc": {
                "apiName": "Room",
                "apiSetTemp": 22.0,
                "apiRoomCO2": 500.0,
                "roomTemp": {
                    "apiName": "T",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 21.0,
                    "apiUnits": "C",
                },
                "roomHumidity": {
                    "apiName": "H",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 50.0,
                    "apiUnits": "%",
                },
            },
            "Main.chc": {
                "apiName": "Valve",
                "valve": {
                    "apiName": "Valve",
                    "apiType": "valve",
                    "apiClass": "heating",
                    "apiCurrentPosition": 40.0,
                    "apiOut": 40.0,
                    "apiRun": False,
                },
                "internalTemp": {
                    "apiName": "T",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 24.0,
                    "apiUnits": "C",
                },
            },
            "Main.blind": {
                "apiName": "Blind",
                "apiType": "cover",
                "apiClass": "blind",
                "apiSetPosition": 50,
                "apiPosit": 50,
            },
        }
        entry, client, coord = self._make_coord(data)
        disc = discover_entities(data)

        co2 = TecoApiNumber(
            entry,
            coord,
            next(n for n in disc.numbers if n.key.endswith(".apiRoomCO2")),
            SAMPLE_GET_INFO,
        )
        clim = TecoApiClimate(entry, coord, disc.climates[0], SAMPLE_GET_INFO)
        valve = TecoApiHeatingValve(entry, coord, disc.valves[0], SAMPLE_GET_INFO)
        cover = TecoApiCover(
            entry, coord, disc.covers[0], SAMPLE_GET_INFO, invert_position=True
        )

        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ServiceValidationError):
                await co2.async_set_native_value(bad)
            with self.assertRaises(ServiceValidationError):
                await clim.async_set_temperature(temperature=bad)
            with self.assertRaises(ServiceValidationError):
                await valve.async_set_valve_position(bad)
            with self.assertRaises(ServiceValidationError):
                await cover.async_set_cover_position(position=bad)
        self.assertEqual(client.writes, [])

    async def test_jablotron_com_ok_gates_all_operational_entities_but_not_diagnostics(
        self,
    ) -> None:
        """TA-012: RS-485 outage marks sections, safety, doors & PGs unavailable; diagnostics stay up."""
        data = {
            "Main.jab": {
                "apiType": "alarm",
                "apiComOk": True,
                "apiCommErr": False,
                "apiSection1Armed": False,
                "apiSection1Ready": True,
                "apiSection1FireAlarm": False,
                "apiPG1Status": False,
                "apiPerf1Enabled": True,
                "apiPerf1Open": False,
            }
        }
        entry, _client, coord = self._make_coord(data)
        disc = discover_entities(data)
        dev = disc.devices["Main.jab"]

        alarm = TecoApiJablotronSection(entry, coord, disc.alarms[0], SAMPLE_GET_INFO, dev)
        pg_sw = TecoApiSwitch(entry, coord, disc.switches[0], SAMPLE_GET_INFO, dev)
        fire_bs = TecoApiBinarySensor(
            entry,
            coord,
            next(b for b in disc.binary_sensors if b.key == "Main.jab.fire_alarm"),
            SAMPLE_GET_INFO,
            dev,
        )
        perf_bs = TecoApiBinarySensor(
            entry,
            coord,
            next(b for b in disc.binary_sensors if b.key == "Main.jab.perf_1"),
            SAMPLE_GET_INFO,
            dev,
        )
        com_ok_bs = TecoApiBinarySensor(
            entry,
            coord,
            next(b for b in disc.binary_sensors if b.key == "Main.jab.apiComOk"),
            SAMPLE_GET_INFO,
            dev,
        )
        comm_err_bs = TecoApiBinarySensor(
            entry,
            coord,
            next(b for b in disc.binary_sensors if b.key == "Main.jab.apiCommErr"),
            SAMPLE_GET_INFO,
            dev,
        )

        # Online -> everything available
        for ent in (alarm, pg_sw, fire_bs, perf_bs, com_ok_bs, comm_err_bs):
            self.assertTrue(ent.available)

        # Bus drop -> all operational entities unavailable; diagnostics stay available
        coord.data["Main.jab"]["apiComOk"] = False
        coord.data["Main.jab"]["apiCommErr"] = True
        for ent in (alarm, pg_sw, fire_bs, perf_bs):
            self.assertFalse(ent.available)
        self.assertTrue(com_ok_bs.available)
        self.assertFalse(com_ok_bs.is_on)
        self.assertTrue(comm_err_bs.available)
        self.assertTrue(comm_err_bs.is_on)

    async def test_write_preempting_inflight_poll_not_overwritten_by_stale_snapshot(
        self,
    ) -> None:
        """TA-015: A write during an in-flight poll refreshes affected paths before poll returns."""
        poll_started = asyncio.Event()
        release_poll = asyncio.Event()
        plc_state = {"apiOut": False}

        class _RacingClient:
            async def async_get_objects(self, paths: list[str]) -> dict:
                if not poll_started.is_set():
                    stale = {"Main.light": dict(plc_state)}
                    poll_started.set()
                    await release_poll.wait()
                    return stale
                return {"Main.light": dict(plc_state)}

            async def async_put_objects(self, values: dict) -> None:
                plc_state["apiOut"] = True

            async def async_get_object(self, path: str):
                return dict(plc_state)

        hass = HomeAssistant()
        entry = ConfigEntry(entry_id="race_1", title="Tecomat")
        coord = TecoApiCoordinator(
            hass,
            entry,
            _RacingClient(),  # type: ignore[arg-type]
            ["Main.light"],
            tier="fast",
            update_interval=timedelta(seconds=2),
            initial_data={"Main.light": {"apiOut": False}},
        )

        poll_task = asyncio.create_task(coord._async_update_data())
        await poll_started.wait()
        await coord.async_write_and_refresh(
            {"Main.light.apiLightOn": True},
            poll_path="Main.light",
            optimistic={"Main.light.apiOut": True},
        )
        release_poll.set()
        final_data = await poll_task
        # Stale False snapshot from before the write MUST NOT win over fresh True state
        self.assertTrue(final_data["Main.light"]["apiOut"])
        coord.async_cancel_pending_refreshes()

    async def test_button_reboot_wrap_250_to_0_fires_zero_spurious_events(self) -> None:
        """TA-019: PLC reboot (uptime drop or poll failure) with counter 250 -> 0 fires 0 events."""
        data = {
            "Main.btn": {
                "apiName": "Wall button",
                "apiType": "event",
                "apiClass": "button",
                "apiClickCnt": 250,
                "apiPressCnt": 252,
            }
        }
        hass = HomeAssistant()
        entry = ConfigEntry(entry_id="reb_1", title="Tecomat")

        class _RebootClient:
            def __init__(self) -> None:
                self.fail = False
                self.uptime = 86400

            async def async_get_objects(self, paths: list[str]) -> dict:
                if self.fail:
                    raise TecoApiConnectionError("rebooting")
                return {p: dict(data[p]) for p in paths if p in data}

            async def async_get_info(self) -> dict:
                return {
                    "api": {"version": "TecoApi v1.0.2"},
                    "plc": {"uptime_s": str(self.uptime)},
                }

        rclient = _RebootClient()
        fast = TecoApiCoordinator(
            hass,
            entry,
            rclient,  # type: ignore[arg-type]
            ["Main.btn"],
            tier="fast",
            update_interval=timedelta(seconds=2),
            initial_data={"Main.btn": dict(data["Main.btn"])},
        )
        slow = TecoApiCoordinator(
            hass,
            entry,
            rclient,  # type: ignore[arg-type]
            [],
            tier="slow",
            update_interval=timedelta(seconds=15),
            include_info=True,
            initial_data={},
            initial_info=SAMPLE_GET_INFO,
            on_plc_restart=fast.mark_plc_restart,
        )
        disc = discover_entities(data)
        btn = TecoApiButtonEvent(entry, fast, disc.events[0], SAMPLE_GET_INFO)

        # Case 1: Poll fails while PLC reboots, then returns with counters reset to 0 (250->0 delta=6!)
        rclient.fail = True
        with self.assertRaises(UpdateFailed):
            await fast._async_update_data()
        rclient.fail = False
        data["Main.btn"]["apiClickCnt"] = 0
        data["Main.btn"]["apiPressCnt"] = 0
        fast.data = await fast._async_update_data()
        btn._handle_coordinator_update()
        self.assertEqual(getattr(btn, "fired_events", []), [])
        self.assertEqual(btn._last_click_cnt, 0)

        # Case 2: Fast reboot missed by fast poll, detected via slow coordinator uptime_s drop!
        btn._last_click_cnt = 250
        rclient.uptime = 12  # Dropped from 86400 -> 12
        await slow._async_update_data()
        fast.data["Main.btn"]["apiClickCnt"] = 0
        btn._handle_coordinator_update()
        self.assertEqual(getattr(btn, "fired_events", []), [])
        self.assertEqual(btn._last_click_cnt, 0)

        # Normal click after re-baseline fires normally
        fast.data["Main.btn"]["apiClickCnt"] = 1
        btn._handle_coordinator_update()
        self.assertEqual(btn.fired_events[-1], ("click", {"count": 1, "delta": 1}))

    def test_array_root_sensors_resolve_indexed_values(self) -> None:
        """Coordinator get_value must resolve 1D/2D indexed paths on array poll roots."""
        data = {
            "Main.arr": [10, 20, 30],
            "Main.mat": [[1.0, 2.5], [3.0, 4.0]],
            "Main.arrStr": ["a", "b", "c"],
        }
        entry, _client, coord = self._make_coord(data, tier="slow")
        disc = discover_entities(data)
        sensors = {
            s.value_path: TecoApiSensor(entry, coord, s, SAMPLE_GET_INFO)
            for s in disc.sensors
        }
        self.assertEqual(sensors["Main.arr[0]"].native_value, 10)
        self.assertEqual(sensors["Main.arr[1]"].native_value, 20)
        self.assertEqual(sensors["Main.arr[2]"].native_value, 30)
        self.assertEqual(sensors["Main.mat[0][1]"].native_value, 2.5)
        self.assertEqual(sensors["Main.mat[1][0]"].native_value, 3.0)
        self.assertEqual(sensors["Main.arrStr[2]"].native_value, "c")
        self.assertEqual(coord.get_value("Main.mat", "Main.mat[0,1]"), 2.5)


if __name__ == "__main__":
    unittest.main()
