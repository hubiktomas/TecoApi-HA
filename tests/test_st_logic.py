"""Static checks and behavioral simulations for the Mosaic ST class library."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

PLC_LIB = Path(__file__).resolve().parents[1] / "plc_library"


def _strip_comments(text: str) -> str:
    return re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)


def _parse_section_vars(text: str, section: str) -> list[str]:
    m = re.search(rf"\b{section}\b(.*?)\bEND_VAR\b", text, flags=re.S | re.I)
    if not m:
        return []
    out: list[str] = []
    for line in m.group(1).splitlines():
        vm = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\{[^}]*\})?\s*:", line)
        if vm:
            out.append(vm.group(1))
    return out


class TestMosaicStLibrary(unittest.TestCase):
    """Static verification of all ST files in plc_library/."""

    def test_all_st_files_ascii_balanced_and_signatures_valid(self) -> None:
        st_files = sorted(PLC_LIB.rglob("*.ST"))
        self.assertGreaterEqual(len(st_files), 26)

        fb_sigs: dict[str, tuple[list[str], list[str]]] = {}
        for path in st_files:
            raw = path.read_bytes()
            self.assertTrue(all(b <= 127 for b in raw), f"Non-ASCII byte in {path.name}")
            src = raw.decode("ascii")
            self.assertEqual(
                src.count("(*"),
                src.count("*)"),
                f"Unbalanced comments in {path.name}",
            )
            text = _strip_comments(src)

            fb_m = re.search(r"\bFUNCTION_BLOCK\s+([A-Za-z_][A-Za-z0-9_]*)", text)
            if not fb_m:
                continue
            fb_name = fb_m.group(1)
            self.assertEqual(fb_name, path.stem, f"FB name mismatch in {path.name}")
            self.assertRegex(text, r"\bEND_FUNCTION_BLOCK\b")

            for kw, endkw in (("IF", "END_IF"), ("FOR", "END_FOR"), ("CASE", "END_CASE")):
                self.assertEqual(
                    len(re.findall(rf"\b{kw}\b", text)),
                    len(re.findall(rf"\b{endkw}\b", text)),
                    f"Unbalanced {kw}/{endkw} in {path.name}",
                )

            var_in = _parse_section_vars(text, "VAR_INPUT")
            var_out = _parse_section_vars(text, "VAR_OUTPUT")
            fb_sigs[fb_name] = (var_in, var_out)

            last_ev = list(re.finditer(r"\bEND_VAR\b", text))
            body = text[last_ev[-1].end() :] if last_ev else ""
            body_no_calls = re.sub(r"\([^()]*\)", "()", body)
            for v in var_in:
                self.assertIsNone(
                    re.search(rf"(?<![A-Za-z0-9_.])\b{re.escape(v)}\s*(?:\[[^\]]+\])?\s*:=", body_no_calls),
                    f"{path.name} mutates VAR_INPUT {v}",
                )
            for v in var_out:
                assigned = bool(
                    re.search(rf"(?<![A-Za-z0-9_.])\b{re.escape(v)}(?:\.[A-Za-z0-9_.]+|\[[^\]]+\])?\s*:=", body)
                    or re.search(rf"=>\s*{re.escape(v)}\b", body)
                )
                self.assertTrue(assigned, f"{path.name} never assigns VAR_OUTPUT {v}")

        # Verify both universal entity layer and hardware wrapper layer are present
        self.assertTrue((PLC_LIB / "entities" / "fb_HALight.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACHC0201FE.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACIR0203M.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACIT0200S.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACJC0201B.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACRC0003R.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HAJablotron.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HAJalousieController.ST").exists())

        # fb_HALocalButton must remain an exact drop-in for fb_HAButton with zero PUBLIC_API / fb_iButton
        self.assertEqual(fb_sigs["fb_HALocalButton"], fb_sigs["fb_HAButton"])
        local_btn = _strip_comments(
            (PLC_LIB / "entities" / "fb_HALocalButton.ST").read_text(encoding="ascii")
        )
        self.assertNotIn("PUBLIC_API", local_btn)
        self.assertNotIn("fb_iButton", local_btn)

        # fb_HAJalousie must not hardcode personal 0.50s / 0.48s rotTime & must cancel on webUp/webDw
        jal = _strip_comments(
            (PLC_LIB / "entities" / "fb_HAJalousie.ST").read_text(encoding="ascii")
        )
        self.assertNotIn("T#0.48s", jal)
        self.assertIn("rotTimeUp", jal)
        self.assertIn("rotTimeDw", jal)
        self.assertIn("webUp OR webDw", jal)

        # C3, H7, H8, M2, H6 static regression checks
        jab = _strip_comments((PLC_LIB / "hardware" / "fb_HAJablotron.ST").read_text(encoding="ascii"))
        self.assertIn("apiComOk", jab)
        self.assertIn("apiCommErr", jab)
        self.assertIn("PG5Off OR apiPG5Off", jab)

        man = _strip_comments((PLC_LIB / "entities" / "fb_HAManifest.ST").read_text(encoding="ascii"))
        self.assertIn("apiError", man)
        self.assertIn("apiLastErr", man)
        self.assertIn("apiReload", man)
        self.assertIn("TECOAPI.PUB", man)

        relay = _strip_comments((PLC_LIB / "entities" / "fb_HARelay.ST").read_text(encoding="ascii"))
        self.assertIn("relayToggle OR apiRelayToggle OR webToggle", relay)

        hm = _strip_comments((PLC_LIB / "entities" / "fb_HAHeatingManager.ST").read_text(encoding="ascii"))
        self.assertIn("heatDemandOut := (_actCnt > 0);", hm)

        # H6: Examples must NOT wire button click to stop alongside rotUp/rotDw (breaks slat tilt)
        for ex in (PLC_LIB / "examples").glob("*.ST"):
            ex_txt = _strip_comments(ex.read_text(encoding="ascii"))
            self.assertNotIn("stop := btn", ex_txt)

    def test_shadow_copy_slow_ramp_not_missed(self) -> None:
        """Simulate fb_HAValve slow ramp (<0.1%/scan over 400 scans) with fixed _prevPlcSetPos."""
        target = 50.0
        prev_plc = 50.0
        prev_api = 50.0
        api_pos = 50.0

        # Ramp setPosition by 0.05/scan from 50.0 -> 70.0 (400 scans)
        for step in range(1, 401):
            set_pos = 50.0 + step * 0.05
            if abs(api_pos - prev_api) > 0.1:
                target = max(min(api_pos, 100.0), 0.0)
            elif abs(set_pos - prev_plc) > 0.1:
                target = max(min(set_pos, 100.0), 0.0)
                prev_plc = set_pos  # Only updated when accepted!
            api_pos = target
            prev_api = target

        self.assertAlmostEqual(target, 70.0, delta=0.11)

    def test_room_heating_floor_overtemp_hysteresis(self) -> None:
        """Simulate fb_HARoomHeating 0.3 C latch hysteresis around maxFloorTemp = 27.0 C."""
        overtemp = False

        def step(floor_temp: float) -> bool:
            nonlocal overtemp
            if floor_temp >= 27.0:
                overtemp = True
            elif floor_temp <= 26.7:
                overtemp = False
            return overtemp

        self.assertFalse(step(26.95))
        self.assertTrue(step(27.00))
        # Hovering at 26.95..26.75 must NOT chatter back off
        self.assertTrue(step(26.95))
        self.assertTrue(step(26.75))
        # Releases cleanly at <= 26.70
        self.assertFalse(step(26.70))

    def test_heating_manager_schmitt_hysteresis_and_deadband(self) -> None:
        """Verify Schmitt-trigger bypass hysteresis (35% latch / 36.5% fill / 38% release)."""
        total_area = 100.0
        target_area = 35.0
        fill_area = 36.5
        release_area = 38.0
        latched = False

        def step(raw_open: float) -> tuple[bool, float]:
            nonlocal latched
            if raw_open < target_area:
                latched = True
            elif raw_open >= release_area:
                latched = False
            if latched and raw_open < fill_area:
                return True, fill_area
            return latched, raw_open

        # Drops below 35% -> latches and fills to 36.5%
        self.assertEqual(step(34.5), (True, 36.5))
        # Raw hovers slightly above 35% (35.5%) -> stays latched at 36.5% (no chatter!)
        self.assertEqual(step(35.5), (True, 36.5))
        # Raw exceeds 38% -> releases cleanly
        self.assertEqual(step(38.5), (False, 38.5))
        self.assertEqual(total_area, 100.0)

    def test_manifest_chunking_and_sanitization_roundtrip(self) -> None:
        """Simulate fb_HAManifest.ST 3,840-byte paging & ASCII sanitization -> parse_tecoapi_pub."""
        import sys

        root_dir = Path(__file__).resolve().parents[1]
        if str(root_dir) not in sys.path:
            sys.path.insert(0, str(root_dir))
        from tests.ha_stubs import install_stubs

        install_stubs()
        from custom_components.tecoapi.discovery import parse_tecoapi_pub

        # Build a realistic >10 KB Windows CRLF TecoApi.pub with comments, 2D arrays, and haManifest
        raw_lines = ["; Český header with \"quotes\" and \\backslash"]
        for i in range(60):
            raw_lines.append(f"Main.light{i:02d}.apiName R B {i * 64} STRING[48]")
            raw_lines.append(f"Main.light{i:02d}.apiOut R B {i * 64 + 50} .0 BOOL")
        raw_lines.append("Main.matrix[0,0] R F 9000 REAL")
        raw_lines.append("Main.haManifest.apiType R B 9100 STRING[16]")
        raw_bytes = ("\r\n".join(raw_lines) + "\r\n").encode("cp1250")
        self.assertGreater(len(raw_bytes), 3840 * 1)

        # Simulate exact fb_HAManifest.ST page & chunk algorithm
        total_pages = (len(raw_bytes) + 3839) // 3840
        collected_chunks: list[str] = []
        for page in range(total_pages):
            page_offset = page * 3840
            for c in range(16):
                chunk_offset = page_offset + c * 240
                if chunk_offset >= len(raw_bytes):
                    break
                slc = raw_bytes[chunk_offset : chunk_offset + 240]
                out = bytearray()
                for ch in slc:
                    if ch == 0x0A:
                        out.append(0x7C)  # LF -> '|'
                    elif ch < 32 or ch >= 127 or ch in (0x22, 0x5C):
                        out.append(0x20)
                    else:
                        out.append(ch)
                collected_chunks.append(out.decode("ascii"))

        reconstructed = "".join(collected_chunks).replace("|", "\n")
        expected_roots, expected_counts = parse_tecoapi_pub(raw_bytes.decode("cp1250"))
        actual_roots, actual_counts = parse_tecoapi_pub(reconstructed)
        self.assertEqual(actual_roots, expected_roots)
        self.assertEqual(actual_counts, expected_counts)
        self.assertEqual(len(actual_roots), 62)


if __name__ == "__main__":
    unittest.main()
