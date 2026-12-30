"""Tests for TecoApi.pub parsing and entity discovery across all 10 PLC FB types."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.ha_stubs import install_stubs  # noqa: E402

install_stubs()

from custom_components.tecoapi.api import plan_batches  # noqa: E402
from custom_components.tecoapi.discovery import (  # noqa: E402
    CoverDescriptor,
    discover_entities,
    group_leaf_paths,
    parse_manual_object_list,
    parse_tecoapi_pub,
    parse_tecoapi_pub_with_leaves,
)


class TestPubParsingAndDiscovery(unittest.TestCase):
    """Validate parsing and classification for all Teco PLC blocks."""

    def test_parse_large_tecoapi_pub_and_batch_planning(self) -> None:
        """Validate parsing a large Mosaic TecoApi.pub file and batch packing."""
        lines = []
        offset = 100
        for idx in range(120):
            for field in (
                "apiName R B {o} STRING[48]",
                "apiType R B {o} STRING[16]",
                "apiClass R B {o} STRING[16]",
                "apiOut R B {o} .0 BOOL",
                "apiLightOn R B {o} .1 BOOL",
                "apiLightOff R B {o} .2 BOOL",
            ):
                lines.append(f"Main.lightZone{idx:03d}.{field.format(o=offset)}")
                offset += 16
        text = "\n".join(lines)
        roots, counts = parse_tecoapi_pub(text)

        self.assertEqual(len(roots), 120)
        self.assertEqual(sum(counts.values()), 720)
        self.assertTrue(all(c <= 250 for c in counts.values()))

        # Verify batch packing obeys BOTH default 250-var cap AND TXV 005 37's 256-char query limit
        batches = plan_batches(roots, counts, max_vars=250, max_query_length=240)
        self.assertGreaterEqual(len(batches), 3)
        for batch in batches:
            self.assertLessEqual(sum(counts[p] for p in batch), 250)
            self.assertLessEqual(len("&".join(batch)), 240)

    def test_lean_cover_and_buttonless_crc0003r_discovery(self) -> None:
        """Verify trimmed fb_HAJalousie and fb_HACRC0003R (with fb_HALocalButton) classify cleanly."""
        sample_objects = {
            "Main.blindLiving": {
                "apiName": "Living blind",
                "apiType": "cover",
                "apiClass": "blind",
                "apiArea": "Livingroom",
                "apiIcon": "",
                "apiRotUp": False,
                "apiUp": False,
                "apiRotDw": False,
                "apiDw": False,
                "apiStop": False,
                "apiBlockLatched": False,
                "apiSetPosition": 40,
                "apiOutUp": False,
                "apiOutDw": False,
                "apiPosit": 40,
            },
            "Main.crcLiving": {
                "apiName": "Livingroom",
                "apiArea": "Livingroom",
                "apiRoomCO2": 650.0,
                "apiSetTemp": 22.0,
                "apiMinTemp": 15.0,
                "apiMaxTemp": 30.0,
                "apiHvacMode": True,
                "apiHeatingActive": True,
                "roomTemp": {
                    "apiName": "Livingroom temperature",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 21.8,
                    "apiUnits": "C",
                    "apiOffset": 0.0,
                },
                "roomHumidity": {
                    "apiName": "Livingroom humidity",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 48.0,
                    "apiUnits": "%",
                },
                "floorTemp": {
                    "apiName": "Livingroom floor temperature",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 24.5,
                    "apiUnits": "C",
                    "apiOffset": 0.0,
                },
            },
        }

        res = discover_entities(sample_objects, include_buttons=True)
        self.assertEqual(len(res.covers), 1)
        self.assertTrue(res.covers[0].has_tilt)
        self.assertTrue(res.covers[0].has_set_position)
        self.assertEqual(len(res.climates), 1)
        # No display buttons exposed -> stays cleanly in slow poll tier with 0 button events
        self.assertEqual(len(res.events), 0)
        self.assertIn("Main.crcLiving", res.slow_poll_paths)
        self.assertNotIn("Main.crcLiving", res.fast_poll_paths)

    def test_multi_scope_grouping_nested_crc_poll_dedup_and_multidim_pub(self) -> None:
        """Verify H4 (globals + Main), H5 (poll-tier dedup), M10 (button triggers), M11 (2D arrays)."""
        # TA-011: 1D & 2D leaf arrays group under parent array root; FB arrays keep per-element roots
        pub_text = (
            "plcGlobalMode R B 10 BOOL\n"
            "Main.light1.apiOut R B 20 .0 BOOL\n"
            "Main.arr[0] R F 24 REAL\n"
            "Main.arr[1] R F 28 REAL\n"
            "Main.arr2[0,0] R F 30 REAL\n"
            "Main.arr2[0,1] R F 34 REAL\n"
            "Main.lights[0].apiOut R B 40 .0 BOOL\n"
            "Main.lights[1].apiOut R B 41 .0 BOOL\n"
        )
        roots, counts, leaves = parse_tecoapi_pub_with_leaves(pub_text)
        self.assertIn("plcGlobalMode", roots)
        self.assertIn("Main.light1", roots)
        self.assertIn("Main.arr", roots)
        self.assertEqual(counts["Main.arr"], 2)
        self.assertIn("Main.arr2", roots)
        self.assertEqual(counts["Main.arr2"], 2)
        self.assertEqual(leaves["Main.arr2"], ["Main.arr2[0,0]", "Main.arr2[0,1]"])
        self.assertIn("Main.lights[0]", roots)
        self.assertIn("Main.lights[1]", roots)
        self.assertEqual(group_leaf_paths([]), ([], {}))

        # TA-006: Flat 150-var fb_HAJablotron stays ONE intact root even when max_vars_per_root=100
        jablo_pub = "\n".join(
            f"Main.jablotron.apiField{i} R B {100 + i} .0 BOOL" for i in range(150)
        )
        j_roots, j_counts, j_leaves = parse_tecoapi_pub_with_leaves(
            jablo_pub, max_vars_per_root=100
        )
        self.assertEqual(j_roots, ["Main.jablotron"])
        self.assertEqual(j_counts["Main.jablotron"], 150)
        self.assertEqual(len(j_leaves["Main.jablotron"]), 150)

        # Nested CRC0003R inside parent scope + mixed fast/slow compound object
        objects = {
            "Main": {
                "crcRoom": {
                    "apiName": "Room",
                    "apiSetTemp": 22.0,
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
            },
            "Main.mixedSensor": {
                "apiName": "Mixed",
                "apiType": "sensor",
                "apiClass": "motion",
                "apiValue": 12.0,
                "apiOut": True,
            },
            "Main.btnTriggerOnly": {
                "apiName": "Trigger btn",
                "apiType": "event",
                "apiClass": "button",
                "apiClick": False,
                "apiPress": False,
                "apiClickCnt": 0,
                "apiPressCnt": 0,
            },
        }
        # Decoupled: enable_buttons=False, enable_button_triggers=True
        res = discover_entities(
            objects, include_buttons=False, include_button_triggers=True
        )
        self.assertEqual(len(res.climates), 1)
        self.assertEqual(len(res.events), 0)
        self.assertEqual(len(res.buttons), 2)
        # H5: Main.mixedSensor MUST only appear in fast_poll_paths, NOT duplicated in slow
        self.assertIn("Main.mixedSensor", res.fast_poll_paths)
        self.assertNotIn("Main.mixedSensor", res.slow_poll_paths)
        mixed_sensor = next(s for s in res.sensors if s.poll_path == "Main.mixedSensor")
        self.assertEqual(mixed_sensor.poll_tier, "fast")

    def test_manual_list_and_pub_autodetect(self) -> None:
        roots, counts = parse_manual_object_list(
            "# comment\nMain.lightHall\nMain.pirHall, Main.arr2[0,1], Main.pirRoom\n"
        )
        self.assertEqual(
            roots, ["Main.lightHall", "Main.pirHall", "Main.arr2[0,1]", "Main.pirRoom"]
        )
        self.assertEqual(counts, {})

        pub_snippet = (
            "Main.lightHall.apiName R B 100 STRING[48]\n"
            "Main.lightHall.apiOut R B 150 .0 BOOL\n"
        )
        roots2, counts2 = parse_manual_object_list(pub_snippet)
        self.assertEqual(roots2, ["Main.lightHall"])
        self.assertEqual(counts2, {"Main.lightHall": 2})

    def test_discover_all_ten_plc_fb_types_and_generic(self) -> None:
        sample_objects = {
            "Main.lightHall": {
                "apiName": "Hall light",
                "apiType": "light",
                "apiClass": "onoff",
                "apiLightOn": False,
                "apiLightOff": False,
                "apiOut": True,
            },
            "Main.relayOutdoor": {
                "apiName": "Outdoor relay",
                "apiType": "switch",
                "apiClass": "switch",
                "apiRelayOn": False,
                "apiRelayOff": False,
                "apiOut": False,
            },
            "Main.blindRoom1": {
                "apiName": "Room 1 blind",
                "apiType": "cover",
                "apiClass": "blind",
                "apiUp": False,
                "apiDw": False,
                "apiStop": False,
                "apiRotUp": False,
                "apiRotDw": False,
                "apiOutUp": False,
                "apiOutDw": False,
                "apiPosit": 0,
            },
            "Main.valveWaterMain": {
                "apiName": "Main Water",
                "apiType": "valve",
                "apiClass": "water",
                "apiOpen": False,
                "apiClose": False,
                "apiOutOpen": False,
                "apiOutClose": False,
                "apiSig": False,
                "apiSigOpen": True,
                "apiSigClose": False,
                "apiPosit": 0,
            },
            "Main.chcZone1": {
                "apiName": "Valve zone 1",
                "valve": {
                    "apiName": "Valve zone 1",
                    "apiType": "valve",
                    "apiClass": "heating",
                    "apiSetPosition": 65.0,
                    "apiCurrentPosition": 65.0,
                    "apiOut": 70.0,
                    "apiRun": True,
                },
                "internalTemp": {
                    "apiName": "Valve zone 1 internal temp",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 24.3,
                    "apiUnits": "°C",
                },
            },
            "Main.crcRoom1": {
                "apiName": "Room 1",
                "roomTemp": {
                    "apiName": "Room 1 temperature",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 22.4,
                    "apiUnits": "°C",
                },
                "roomHumidity": {
                    "apiName": "Room 1 humidity",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 48.5,
                    "apiUnits": "%",
                },
                "floorTemp": {
                    "apiName": "Room 1 floor temperature",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 25.1,
                    "apiUnits": "°C",
                },
                "buttonTop": {
                    "apiName": "Room 1 button top",
                    "apiType": "event",
                    "apiClass": "button",
                    "apiClickCnt": 3,
                    "apiPressCnt": 1,
                },
                "apiRoomCO2": 620.0,
                "apiSetTemp": 22.0,
            },
            "Main.pirHall": {
                "apiName": "PIR hall",
                "apiType": "sensor",
                "apiClass": "motion",
                "apiOut": False,
            },
            "Main.lightSensorOutdoor": {
                "apiName": "Outdoor lux",
                "apiType": "sensor",
                "apiClass": "illuminance",
                "apiValue": 420,
                "apiOut": True,
                "apiUnits": "lx",
            },
            "Main.buttonTest": {
                "apiName": "Test button",
                "apiType": "event",
                "apiClass": "button",
                "apiClick": False,
                "apiPress": False,
                "apiClickCnt": 0,
                "apiPressCnt": 0,
            },
            "Main.jablotron": {
                "apiPG1On": False,
                "apiPG1Off": False,
                "apiPG1Status": True,
                "apiSection1Arm": False,
                "apiSection1Disarm": False,
                "apiSection1Off": True,
                "apiSection1Armed": False,
                "apiSection1ArmedPart": False,
                "apiSection1Ready": True,
                "apiPerfMainDoorOpen": False,
                "apiPerfMainGarageDoorOpen": True,
            },
            "Main.plainScalar": 42.5,
        }

        res = discover_entities(sample_objects, include_buttons=True)

        self.assertEqual(len(res.lights), 1)
        self.assertEqual(len(res.switches), 2)  # outdoor relay + jablotron PG1
        self.assertEqual(len(res.covers), 1)
        self.assertEqual(len(res.valves), 2)  # water main + CHC heating
        self.assertEqual(len(res.climates), 1)  # CRC0003R thermostat
        self.assertEqual(len(res.alarms), 1)  # jablotron section 1
        self.assertEqual(len(res.events), 2)  # CRC buttonTop + buttonTest
        # buttonTest exposes apiClick + apiPress virtual HA Button triggers
        self.assertEqual(len(res.buttons), 2)
        self.assertTrue(any(b.write_path == "Main.buttonTest.apiClick" for b in res.buttons))
        self.assertTrue(any(b.write_path == "Main.buttonTest.apiPress" for b in res.buttons))
        # CRC CO2 + CRC apiSetTemp (bidirectional Shadow-Copy number entity!)
        self.assertEqual(len(res.numbers), 2)
        set_temp_num = next(n for n in res.numbers if n.key.endswith(".apiSetTemp"))
        self.assertEqual(set_temp_num.read_path, "Main.crcRoom1.apiSetTemp")
        self.assertEqual(set_temp_num.write_path, "Main.crcRoom1.apiSetTemp")
        # Sensors: CHC target pos + CHC internal temp + CRC roomTemp/hum/floorTemp + lux + plainScalar
        self.assertEqual(len(res.sensors), 7)
        # Binary sensors: CHC running + PIR + lux threshold + 2 jablotron doors
        self.assertEqual(len(res.binary_sensors), 5)

        # Sub-devices created: chcZone1, crcRoom1, jablotron, buttonTest
        self.assertEqual(
            set(res.devices.keys()),
            {
                "Main.chcZone1",
                "Main.crcRoom1",
                "Main.jablotron",
                "Main.buttonTest",
            },
        )

        # Verify tier split: CRC room controller on slow, its buttonTop on fast!
        self.assertIn("Main.crcRoom1", res.slow_poll_paths)
        self.assertIn("Main.crcRoom1.buttonTop", res.fast_poll_paths)
        self.assertIn("Main.lightHall", res.fast_poll_paths)
        self.assertIn("Main.chcZone1", res.slow_poll_paths)

        # Verify disabling both buttons & virtual triggers drops event entities and stops fast polling
        res_no_btn = discover_entities(
            sample_objects, include_buttons=False, include_button_triggers=False
        )
        self.assertEqual(len(res_no_btn.events), 0)
        self.assertNotIn("Main.buttonTest", res_no_btn.fast_poll_paths)

    def test_rich_plc_metadata_and_optional_features(self) -> None:
        rich_objects = {
            "Main.lightOutdoor": {
                "apiName": "Outdoor light",
                "apiType": "light",
                "apiClass": "onoff",
                "apiArea": "Garden",
                "apiIcon": "mdi:outdoor-lamp",
                "apiRelayOn": False,
                "apiRelayOff": False,
                "apiPulseTimeSec": 300,
                "apiTriggerPulse": False,
                "apiOut": False,
            },
            "Main.awningPatio": {
                "apiName": "Patio awning",
                "apiType": "cover",
                "apiClass": "awning",
                "apiArea": "Patio",
                "apiBlockLatched": False,
                "apiSetPosition": 0,
                "apiRotUp": False,
                "apiRotDw": False,
                "apiPosit": 0,
            },
            "Main.chcZone1": {
                "apiName": "Valve zone 1",
                "apiArea": "Office",
                "valve": {
                    "apiName": "Valve zone 1",
                    "apiType": "valve",
                    "apiClass": "heating",
                    "apiSetPosition": 50.0,
                    "apiCurrentPosition": 50.0,
                    "apiOut": 50.0,
                    "apiRun": False,
                },
                "internalTemp": {
                    "apiName": "Valve zone 1 internal temp",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 24.0,
                    "apiUnits": "C",
                    "apiOffset": 0.5,
                },
            },
            "Main.crcRoom1": {
                "apiName": "Office",
                "apiArea": "Office",
                "apiMinTemp": 16.0,
                "apiMaxTemp": 28.0,
                "apiSetTemp": 21.5,
                "apiHvacMode": True,
                "apiHeatingActive": True,
                "apiRoomCO2": 600.0,
                "roomTemp": {
                    "apiName": "Office temp",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 21.0,
                    "apiUnits": "C",
                },
                "roomHumidity": {
                    "apiName": "Office humidity",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 45.0,
                    "apiUnits": "%",
                },
            },
            "Main.jablotron": {
                "apiName": "Home Alarm",
                "apiType": "alarm",
                "apiArea": "Security",
                "apiSection1Name": "House",
                "apiSection1Enabled": True,
                "apiSection1Armed": False,
                "apiSection1ArmPart": False,
                "apiSection1FireAlarm": False,
                "apiSection1FloodAlarm": False,
                "apiSection2Name": "Unused",
                "apiSection2Enabled": False,
                "apiSection2Armed": False,
                "apiPG1Name": "Gate Opener",
                "apiPG1Enabled": True,
                "apiPG1Status": False,
                "apiPG2Enabled": False,
                "apiPG2Status": False,
            },
            "Main.heatingManager": {
                "apiName": "Heating Manager",
                "apiType": "heating_manager",
                "apiArea": "Heating",
                "apiHeatingSeason": True,
                "apiMinOpenAreaPct": 30.0,
                "apiOpenAreaPct": 42.5,
                "apiBypassActive": False,
                "apiActiveZones": 4,
                "apiExerciseActive": False,
            },
            "Main.haManifest": {
                "apiType": "manifest",
                "apiFileSize": 4096,
                "apiPageSize": 3840,
                "apiTotalPages": 2,
                "apiReqPage": 0,
                "apiLoadedPage": 0,
                "apiChunks": ["Main.light1.apiOut R B 10 .0 BOOL|"],
            },
        }

        res = discover_entities(rich_objects)

        # Manifest transport block MUST be silently skipped (0 entities, never polled)
        self.assertNotIn("Main.haManifest", res.fast_poll_paths)
        self.assertNotIn("Main.haManifest", res.slow_poll_paths)
        self.assertNotIn("Main.haManifest", res.devices)

        # Relay typed as 'light' uses apiRelayOn/apiRelayOff + gets pulse number & button
        self.assertEqual(len(res.lights), 1)
        self.assertEqual(res.lights[0].cmd_on_key, "apiRelayOn")
        self.assertEqual(res.lights[0].icon, "mdi:outdoor-lamp")
        self.assertEqual(res.devices["Main.lightOutdoor"].area, "Garden")
        self.assertEqual(len(res.buttons), 1)

        # Cover gets SET_POSITION, Block controls switch, and Patio area
        self.assertTrue(res.covers[0].has_set_position)
        self.assertEqual(res.devices["Main.awningPatio"].area, "Patio")
        self.assertTrue(
            any(s.key == "Main.awningPatio.apiBlockLatched" for s in res.switches)
        )

        # Heating valve gets Office area + temp offset number
        self.assertEqual(res.devices["Main.chcZone1"].area, "Office")
        offset_num = next(
            n for n in res.numbers if n.key == "Main.chcZone1.internalTemp.apiOffset"
        )
        self.assertEqual(offset_num.name, "Internal temperature offset")
        self.assertEqual(offset_num.unit, "°C")

        # Climate entity pulls min/max temp + hvac mode + heating active directly from PLC
        self.assertEqual(len(res.climates), 1)
        self.assertEqual(res.climates[0].min_temp, 16.0)
        self.assertEqual(res.climates[0].max_temp, 28.0)
        self.assertEqual(res.climates[0].hvac_mode_path, "Main.crcRoom1.apiHvacMode")
        self.assertEqual(
            res.climates[0].heating_active_path, "Main.crcRoom1.apiHeatingActive"
        )

        # Jablotron pulls custom names, skips disabled section 2 & PG 2, adds fire/flood safety sensors
        self.assertEqual(len(res.alarms), 1)
        self.assertEqual(res.alarms[0].name, "House")
        self.assertTrue(res.alarms[0].supports_arm_home)
        self.assertTrue(any(s.name == "Gate Opener" for s in res.switches))
        self.assertFalse(any(s.key.endswith(".pg_2") for s in res.switches))
        self.assertTrue(
            any(b.key == "Main.jablotron.fire_alarm" for b in res.binary_sensors)
        )
        self.assertTrue(
            any(b.key == "Main.jablotron.flood_alarm" for b in res.binary_sensors)
        )

        # Heating Manager device with switch, min-open slider, sensors, and bypass binary sensor
        self.assertEqual(res.devices["Main.heatingManager"].area, "Heating")
        self.assertTrue(
            any(s.key == "Main.heatingManager.apiHeatingSeason" for s in res.switches)
        )
        self.assertTrue(
            any(n.key == "Main.heatingManager.apiMinOpenAreaPct" for n in res.numbers)
        )
        self.assertTrue(
            any(s.key == "Main.heatingManager.apiOpenAreaPct" for s in res.sensors)
        )
        self.assertTrue(
            any(b.key == "Main.heatingManager.apiBypassActive" for b in res.binary_sensors)
        )

    def test_hardware_wrappers_and_numbered_jablotron_peripherals(self) -> None:
        """Verify fb_HACIR0203M, fb_HACIT0200S, fb_HACJC0201B, fb_HAJablotron numbered perfs."""
        hw_objects = {
            "Main.cirHall": {
                "apiName": "Hall I/O",
                "apiArea": "Hall",
                "button1": {
                    "apiName": "Hall button 1",
                    "apiType": "event",
                    "apiClass": "button",
                    "apiClickCnt": 0,
                    "apiPressCnt": 0,
                },
                "relay1": {
                    "apiName": "Hall relay 1",
                    "apiType": "switch",
                    "apiClass": "switch",
                    "apiOut": False,
                },
            },
            "Main.citStudy": {
                "apiName": "Study switch",
                "apiArea": "Study",
                "buttonLeft": {
                    "apiName": "Study left",
                    "apiType": "event",
                    "apiClass": "button",
                    "apiClickCnt": 1,
                    "apiPressCnt": 0,
                },
                "buttonRight": {
                    "apiName": "Study right",
                    "apiType": "event",
                    "apiClass": "button",
                    "apiClickCnt": 2,
                    "apiPressCnt": 0,
                },
            },
            "Main.cjcLiving": {
                "apiName": "Living blind",
                "apiArea": "Livingroom",
                "jalousie": {
                    "apiName": "Living blind",
                    "apiType": "cover",
                    "apiClass": "blind",
                    "apiArea": "Livingroom",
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
            },
            "Main.jab": {
                "apiName": "Alarm",
                "apiType": "alarm",
                "apiArea": "Security",
                "apiSection1Name": "House",
                "apiSection1Enabled": True,
                "apiSection1Armed": False,
                "apiSection1ArmPart": False,
                "apiPerf1Name": "Front door",
                "apiPerf1Class": "door",
                "apiPerf1Enabled": True,
                "apiPerf1Open": False,
                "apiPerf2Name": "Garage door",
                "apiPerf2Class": "garage_door",
                "apiPerf2Enabled": True,
                "apiPerf2Open": True,
                "apiPerf3Name": "Unused",
                "apiPerf3Class": "door",
                "apiPerf3Enabled": False,
                "apiPerf3Open": False,
            },
        }

        res = discover_entities(hw_objects)
        # Each hardware wrapper becomes one grouped HA device with its area
        self.assertEqual(res.devices["Main.cirHall"].area, "Hall")
        self.assertEqual(res.devices["Main.citStudy"].area, "Study")
        self.assertEqual(res.devices["Main.cjcLiving"].area, "Livingroom")
        self.assertEqual(len(res.covers), 1)
        self.assertEqual(res.covers[0].device_key, "Main.cjcLiving")
        self.assertEqual(len(res.events), 3)

        # Jablotron numbered peripherals: perf_1 (door) + perf_2 (garage_door), perf_3 skipped,
        # and apiPerf*Enabled booleans MUST NOT create stray sensors!
        jab_bs = [b for b in res.binary_sensors if b.device_key == "Main.jab"]
        self.assertEqual([b.key for b in jab_bs], ["Main.jab.perf_1", "Main.jab.perf_2"])
        self.assertEqual(jab_bs[0].name, "Front door")
        self.assertEqual(jab_bs[0].device_class, "door")
        self.assertEqual(jab_bs[1].name, "Garage door")
        self.assertEqual(jab_bs[1].device_class, "garage_door")

        # C3, TA-012 & M3: Jablotron availability_path gating + 65535 lx threshold max
        self.assertFalse(hasattr(CoverDescriptor, "has_set_tilt_position"))
        extra = discover_entities(
            {
                "Main.jabDiag": {
                    "apiType": "alarm",
                    "apiComOk": True,
                    "apiCommErr": False,
                    "apiSection1Armed": False,
                    "apiSection1FireAlarm": False,
                    "apiPG1Status": False,
                    "apiPerf1Enabled": True,
                    "apiPerf1Open": False,
                },
                "Main.luxSensor": {
                    "apiType": "sensor",
                    "apiClass": "illuminance",
                    "apiValue": 500,
                    "apiOut": False,
                    "apiMinLevel": 200,
                    "apiUnits": "lx",
                },
            }
        )
        com_bs = next(b for b in extra.binary_sensors if b.key == "Main.jabDiag.apiComOk")
        self.assertEqual(com_bs.device_class, "connectivity")
        self.assertIsNone(com_bs.availability_path)
        err_bs = next(b for b in extra.binary_sensors if b.key == "Main.jabDiag.apiCommErr")
        self.assertEqual(err_bs.device_class, "problem")
        self.assertIsNone(err_bs.availability_path)
        # Operational Jablotron entities MUST gate availability on apiComOk
        self.assertEqual(extra.alarms[0].availability_path, "Main.jabDiag.apiComOk")
        self.assertEqual(extra.switches[0].availability_path, "Main.jabDiag.apiComOk")
        fire_bs = next(b for b in extra.binary_sensors if b.key == "Main.jabDiag.fire_alarm")
        perf_bs = next(b for b in extra.binary_sensors if b.key == "Main.jabDiag.perf_1")
        self.assertEqual(fire_bs.availability_path, "Main.jabDiag.apiComOk")
        self.assertEqual(perf_bs.availability_path, "Main.jabDiag.apiComOk")
        lux_num = next(n for n in extra.numbers if n.key == "Main.luxSensor.apiMinLevel")
        self.assertEqual(lux_num.max_value, 65535.0)


if __name__ == "__main__":
    unittest.main()
