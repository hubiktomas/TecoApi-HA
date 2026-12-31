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
            # Mosaic IDE expects CRLF line endings in all .ST files
            self.assertNotIn(
                b"\n",
                raw.replace(b"\r\n", b""),
                f"Bare LF line ending found in {path.name}",
            )
            src = raw.decode("ascii")
            self.assertEqual(
                src.count("(*"),
                src.count("*)"),
                f"Unbalanced comments in {path.name}",
            )
            # Mosaic ST does not allow nested (* ... (* ... *) ... *) block comments
            depth = 0
            idx = 0
            while idx < len(src):
                if src[idx : idx + 2] == "(*":
                    depth += 1
                    self.assertLessEqual(
                        depth, 1, f"Nested '(*' comment in {path.name} (unsupported by Mosaic)"
                    )
                    idx += 2
                elif src[idx : idx + 2] == "*)":
                    depth -= 1
                    self.assertGreaterEqual(
                        depth, 0, f"Unmatched '*)' comment in {path.name}"
                    )
                    idx += 2
                else:
                    idx += 1
            self.assertEqual(depth, 0, f"Unclosed '(*' comment in {path.name}")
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

            # IEC 61131-3 / Mosaic ST is case-insensitive: scalar vars must not shadow called functions
            scalar_vars: dict[str, str] = {}
            for sec_m in re.finditer(
                r"\bVAR(?:_INPUT|_OUTPUT|_IN_OUT|_TEMP|\s+RETAIN)?\b(.*?)\bEND_VAR\b",
                text,
                flags=re.S | re.I,
            ):
                for decl_line in sec_m.group(1).splitlines():
                    dm = re.match(
                        r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\{[^}]*\})?\s*:\s*([A-Za-z_][A-Za-z0-9_]*)",
                        decl_line,
                    )
                    if dm and dm.group(2).lower() in (
                        "bool", "byte", "word", "dword", "sint", "usint", "int",
                        "uint", "dint", "udint", "real", "lreal", "time", "string", "handle",
                    ):
                        scalar_vars[dm.group(1).lower()] = dm.group(1)
            for call_m in re.finditer(r"(?<!\.)\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", body):
                callee = call_m.group(1)
                if callee.lower() in ("if", "elsif", "while", "for", "and", "or", "not", "xor"):
                    continue
                self.assertNotIn(
                    callee.lower(),
                    scalar_vars,
                    f"{path.name}: scalar var '{scalar_vars.get(callee.lower())}' shadows call '{callee}(...)'",
                )

        # Verify both universal entity layer and hardware wrapper layer are present
        self.assertTrue((PLC_LIB / "entities" / "fb_HALight.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACHC0201FE.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACIR0203M.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACIT0200S.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACJC0201B.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HACRC0003R.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HAJablotron.ST").exists())
        self.assertTrue((PLC_LIB / "hardware" / "fb_HAJalousieController.ST").exists())

        # Every HA-exposed FB (except hidden transport fb_HAManifest) must expose name + area consistently
        for fb_name, (var_in, _var_out) in fb_sigs.items():
            if fb_name in ("fb_HALocalButton", "fb_HARoomHeating", "fb_HAManifest"):
                continue
            self.assertIn("name", var_in, f"{fb_name} missing VAR_INPUT name")
            self.assertIn("area", var_in, f"{fb_name} missing VAR_INPUT area")

        # Minimalist CIB hardware wrapper invariants: no duplicated child FB pins & preserve custom child names
        self.assertEqual(fb_sigs["fb_HACHC0201FE"], (["name", "setPosition", "modulein", "area"], ["moduleout"]))
        self.assertEqual(fb_sigs["fb_HACJC0201B"], (["name", "area", "modulein"], ["moduleout"]))
        self.assertEqual(
            fb_sigs["fb_HACIR0203M"],
            (["name", "area", "modulein", "ao1"], ["moduleout", "ai1", "ai2", "ai1Valid", "ai2Valid"]),
        )
        self.assertEqual(
            fb_sigs["fb_HACIT0200S"],
            (["name", "area", "modulein"], ["ai1", "ai2", "ai1Valid", "ai2Valid"]),
        )
        self.assertEqual(
            fb_sigs["fb_HAJalousieController"][1],
            ["moduleout"],
        )
        for hw_name in (
            "fb_HACHC0201FE.ST",
            "fb_HACJC0201B.ST",
            "fb_HACIR0203M.ST",
            "fb_HACIT0200S.ST",
            "fb_HAJalousieController.ST",
        ):
            hw_txt = _strip_comments((PLC_LIB / "hardware" / hw_name).read_text(encoding="ascii"))
            self.assertIn(".name = ''", hw_txt, f"{hw_name} must guard default child names with = ''")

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

    def test_st_safety_invariants_jablotron_valve_heating_and_examples(self) -> None:
        """TA-014, TA-022, TA-028: Static AST-level invariant checks on real .ST source files."""
        # 1. fb_HAJablotron.ST: flood inputs updated outside com_ok, _lastErr cleared on recovery,
        #    and PG/section commands gated inside IF _jab107.com_ok THEN
        jab = _strip_comments(
            (PLC_LIB / "hardware" / "fb_HAJablotron.ST").read_text(encoding="ascii")
        )
        # Command writes must be inside IF _jab107.com_ok THEN block before _jab107(...) call
        before_call = jab.split("_jab107(", 1)[0]
        self.assertRegex(
            before_call,
            re.compile(
                r"IF\s+_jab107\.com_ok\s+THEN.*?_jabData\.pgm\.pg\[1\]\.turnOn.*?_jabData\.section\[5\]\.control\.unset.*?END_IF;",
                re.S,
            ),
            msg="Jablotron PG/section commands must be gated by IF _jab107.com_ok THEN",
        )
        after_call = jab.split("_jab107(", 1)[1]
        # Inside IF _jab107.com_ok THEN: _lastErr := '' must clear stale error text
        self.assertRegex(
            after_call,
            re.compile(r"IF\s+_jab107\.com_ok\s+THEN\s*_lastErr\s*:=\s*'';", re.S),
            msg="fb_HAJablotron must clear _lastErr when com_ok recovers",
        )
        # All 5 sectionNFloodAlarm assignments must appear AFTER the ELSE _lastErr := _jab107.err_txt; END_IF;
        after_com_block = after_call.split("_lastErr := _jab107.err_txt;", 1)[1]
        for idx in range(1, 6):
            self.assertIn(
                f"section{idx}FloodAlarm    := section{idx}FloodIn;",
                after_com_block,
                f"section{idx}FloodAlarm must update outside IF _jab107.com_ok THEN",
            )
            self.assertIn(
                f"apiSection{idx}FloodAlarm := section{idx}FloodAlarm;",
                after_com_block,
            )

        # 2. fb_HAValve.ST: _prevPlcSetPos updated inside ELSIF branch (preserves slow ramps)
        valve_st = _strip_comments(
            (PLC_LIB / "entities" / "fb_HAValve.ST").read_text(encoding="ascii")
        )
        self.assertRegex(
            valve_st,
            re.compile(
                r"ELSIF\s+ABS\(setPosition\s*-\s*_prevPlcSetPos\).*?_prevPlcSetPos\s*:=\s*setPosition;",
                re.S,
            ),
        )

        # 3. fb_HARoomHeating.ST: 0.3 C floor overtemp release hysteresis
        room_heat = _strip_comments(
            (PLC_LIB / "entities" / "fb_HARoomHeating.ST").read_text(encoding="ascii")
        )
        self.assertIn("maxFloorTemp - 0.3", room_heat)

        # 4. fb_HAHeatingManager.ST: Schmitt-trigger hysteresis & frost-aware heatDemandOut
        hm_st = _strip_comments(
            (PLC_LIB / "entities" / "fb_HAHeatingManager.ST").read_text(encoding="ascii")
        )
        for token in ("_bypassLatched", "_fillOpenArea", "_releaseOpenArea", "heatDemandOut := (_actCnt > 0);"):
            self.assertIn(token, hm_st)

        # 5. prgMain_heating_example.ST: declares every FB instance it invokes
        heat_ex = (PLC_LIB / "examples" / "prgMain_heating_example.ST").read_text(
            encoding="ascii"
        )
        for inst in (
            "haManifest",
            "heatingManager",
            "crcLiving",
            "crcBath",
            "crcBed",
            "heatLiving",
            "heatBath",
            "heatBed",
            "valveLiving",
            "valveBath",
            "valveBed",
            "btnBlindLivingUp",
            "btnBlindLivingDown",
            "blindLiving",
        ):
            self.assertRegex(
                heat_ex,
                rf"\b{inst}\s*:\s*fb_HA",
                f"prgMain_heating_example.ST missing VAR declaration for {inst}",
            )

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
