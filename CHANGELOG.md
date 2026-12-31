# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.1.1] - 2026-12-31

### Fixed
- **Mosaic ST compilation fixes (`fb_HAManifest.ST`)**:
  - Removed nested `(* ... *)` block comment in the header docstring that caused a Tecomat Mosaic ST syntax error.
  - Renamed `VAR_OUTPUT` `fileSize` → `pubFileSize` so it no longer shadows `FileLib`'s case-insensitive `FileSize(hFile := _h)` function call (`apiFileSize` over `{PUBLIC_API}` is unchanged).

### Changed
- **Consistent `area` & `icon` metadata across all HA-exposed ST blocks**:
  - Added optional `area` and `icon` inputs (and `apiArea` / `apiIcon`) to `fb_HAButton.ST` and `fb_HAValve.ST`, plus matching compatibility inputs on zero-API `fb_HALocalButton.ST` so swapping `fb_HAButton` ↔ `fb_HALocalButton` stays 100% drop-in.
- **Minimalist CIB hardware ST wrapper standard & normalized button naming**:
  - Normalized hardware button naming to `button1` (`DI1`) / `button2` (`DI2`) on `fb_HACIT0200S.ST` and `fb_HACIR0203M.ST`, and `buttonUp` (`DI1`) / `buttonDw` (`DI2`) on `fb_HACJC0201B.ST`.
  - Simplified `fb_HACIR0203M.ST`, `fb_HACIT0200S.ST`, `fb_HACJC0201B.ST`, and `fb_HAJalousieController.ST` to match `fb_HACHC0201FE.ST`: wire `modulein` / `moduleout` and device `name` / `area` without duplicating child FB pins, guard default child names/areas with `= ''` so custom overrides persist, and configure/read child entities directly via Mosaic ST dot-access.
  - Updated `plc_library/README.md`, `plc_library/REFERENCE.md`, and `plc_library/examples/prgMain_complete_example.ST`.
- **Expanded static Mosaic ST safety checks (`tests/test_st_logic.py`)**:
  - Added permanent unit tests rejecting nested `(*` comments, catching case-insensitive scalar-variable vs. function-call shadows, enforcing `name` + `area` on every HA-exposed block, and verifying minimalist hardware wrapper signatures and default-name guards.

## [2.1.0] - 2026-12-30

### Security & Safety
- Defaulted new config entries to **Digest** authentication and **`verify_ssl = True`** for HTTPS connections (preserving legacy `Basic` / `verify_ssl = False` defaults for pre-v2.1.0 entries missing those keys).
- Rejected `None`, non-scalar containers, non-finite floats (`NaN` / `±inf`), non-ASCII strings, and >255-character strings explicitly with `ServiceValidationError` / `ValueError` on `tecoapi.put_object`, `climate`, `number`, `valve`, and `cover` writes instead of silently dropping characters or sending invalid JSON.
- Required explicit `entry_id` (with native Home Assistant `config_entry` selectors in `services.yaml`) whenever multiple Teco PLCs are configured so actions can never target the wrong hub.
- Hardened `fb_HAJablotron.ST`: kept local `section1..5FloodIn` inputs updating continuously during RS-485 bus outages, cleared stale `_lastErr` on reconnect, and gated PG/section command writes on `_jab107.com_ok` so offline presses cannot queue up until reconnect.
- Redacted `CONF_RESOURCE` (PLC IP/URL) alongside credentials, MAC, and serial number in downloadable Diagnostics.
- Added least-privilege `permissions: contents: read` to `.github/workflows/validate.yml`.

### Fixed
- **HTTP wire & RFC 2617 Digest correctness**:
  - Preserved literal array brackets (`[0]`, `[0,1]`) and percent-encoded `+` (`%2B`) on the wire via `yarl.URL(..., encoded=True)` so `GetObject` / `SetObject` match Tecomat TXV 005 37 and Digest `uri` matches the exact transmitted `request-target` byte-for-byte.
  - Replaced deprecated `aiohttp.BasicAuth` with standard `Authorization: Basic ...` headers (zero `aiohttp 4.0` deprecation warnings).
  - Decoded PLC HTTP responses tolerantly (`utf-8` → `cp1250` → replacement) so Czech / Central-European names and `0xB0` degree bytes never fail polling with `UnicodeDecodeError`.
  - Sanitized JSON `NaN` / `Infinity` tokens to `None` (`parse_constant=lambda _: None`), preserved full fixed-point float precision via `Decimal`, distinguished HTTP `403.022` (auth failure) from non-auth `403` write rejections, rejected empty/non-dict HTTP 200 on `GetObject`, and allowed a PLC variable literally named `error`.
- **Oversized single structs & array grouping**:
  - Kept flat typed blocks (such as 150-variable `fb_HAJablotron` on 128-variable Foxtrot CP-1xxx / TC700 PLCs) intact under a single root and automatically fetched them via cached leaf batches on `413.004`; quarantined truly unsplit oversized roots at runtime instead of failing the entire coordinator tier every 2 s.
  - Grouped indexed leaf arrays (`Main.arr[0]..[N]`, `Main.mat[0,0]..`) under their parent array root while keeping FB arrays (`Main.lights[0]`, `Main.lights[1]`) separate, and parsed manual comma-separated object lists without splitting multidimensional `[0,1]` indices.
- **Coordinator, entities, config flow & translations**:
  - Prevented stale in-flight poll snapshots from overwriting a fresh write when a write preempts a background poll; detected PLC reboots (`uptime_s` drop) and poll-outage recovery via `restart_epoch` to suppress spurious button wrap-around events on `fb_HAButton`.
  - Gated all operational `fb_HAJablotron` entities (alarm sections, safety/fault sensors, peripherals, PG switches) on `apiComOk` during RS-485 outages while keeping diagnostic `apiComOk`/`apiCommErr` sensors available.
  - Aligned `cover.py` open/close/tilt commands and motion flags with `invert_cover_position`, removed dead `is_closed` overrides on position-reporting valves, and removed obsolete pre-v2.0 legacy branches.
  - Eliminated double reloads on Reauth/Reconfigure, validated Reauth with a single `GetInfo` probe, allowed IP changes on URL-derived `unique_id` entries, bounded client path caches, and removed stray `{PUBLIC_API}` placeholder braces from translation strings.

### Changed
- Added a strict, stateful TXV 005 37 HTTP PLC simulator (`tests/mock_teco_server.py`), zero-mock end-to-end loopback tests (`tests/test_wire_aiohttp.py`), and a real Home Assistant Core CI job (`tests/test_ha_integration.py` via `pytest-homeassistant-custom-component` on Python `3.14`); upgraded `tests/ha_stubs.py` with real `voluptuous` schema validation, added a `DataUpdateCoordinator` namespace-collision guard, replaced self-reimplementing Python ST tests in `tests/test_st_logic.py` with direct `.ST` source invariant checks, and expanded CI to Python `3.12–3.14`.
- Added per-file `SPDX-License-Identifier: AGPL-3.0-only` headers across all integration modules, localized English & Czech `translation_key` entity names for all 7 PLC Hub Diagnostic sensors, declared `PARALLEL_UPDATES = 0` on all 11 entity platforms (Home Assistant Quality Scale), completed missing `VAR` declarations in `plc_library/examples/prgMain_heating_example.ST`, added CRLF `[*.ST]` rules to `.editorconfig`, updated `plc_library/REFERENCE.md`, and unified `README.md` (including a Lovelace dashboard snippet) and `CONTRIBUTING.md` with sister integration `JablotronFutura-HA`.

## [2.0.2] - 2026-12-30

### Fixed
- **Home Assistant 2026.8+ / 2026.11+ compatibility (zero deprecation warnings while preserving HA 2024.12+ support):**
  - `climate.py`: uses `_attr_native_temperature_unit`, `native_current_temperature`, `native_target_temperature`, and `ClimateServiceArgument.HVAC_MODE` on HA 2026.11+ (with automatic fallback on older HA).
  - `entity.py` & `__init__.py`: constructs `DeviceInfo(**kwargs)` cleanly without deprecated dict subscripting (`info["connections"]` / `info["suggested_area"]`) and pre-registers the PLC hub device so child sub-devices link via modern `via_device_id` on HA 2026.8+ (fallback to `via_device` on older HA).
  - `sensor.py`: normalizes `"ppm"` units using `UnitOfRatio.PARTS_PER_MILLION` on HA 2026.8+ (fallback to `CONCENTRATION_PARTS_PER_MILLION`).
- **Actionable `413.004` single-object Config Flow error (`object_too_large`)**: entering an oversized container path such as bare `Main` during Step 2 or Reconfigure now displays a dedicated troubleshooting hint instead of generic `cannot_connect`.

### Added
- Full **Czech UI translation** (`translations/cs.json`) with automated key-parity test coverage against `strings.json` / `translations/en.json`.
- Regression test guards in `tests/ha_stubs.py` and `tests/` for `DeviceInfo` dataclass immutability, `via_device_id` hub linking, `ClimateEntity` native temperature properties, and `DataUpdateCoordinator._schedule_refresh()` method-name protection.

## [2.0.1] - 2026-12-29

### Fixed
- **Adaptive `GetObject` batch limits**: parse PLC-reported variable limits (`maximum is N` / `allowed: N`) from HTTP `413` / `413.002` / `413.004` JSON payloads and dynamically lower the runtime batch cap so Foxtrot CP-1xxx (`128`), older CP-2xxx (`256`), and newer CP-2000 (`512`) firmwares adapt cleanly without repeated batch splits; set safer default batch size to `250`.
- **Tighter `400.xxx` error classification**: restrict `TecoApiObjectNotFoundError` to missing/unknown object errors (`400.005`, `400.006`, `400.018`, `404.*`) so write type/syntax errors (`400.009`, `400.015`) always raise plain `TecoApiError`.
- **Documentation & repo hygiene**: fixed Mosaic library table in `README.md` (replaced nonexistent `CibLib` with built-in IOConfigurator, fixed `FileLib` spec to `TXV 003 41`), added TXV 005 37 prerequisites (SD card for CP-1xxx/TC700 and Mosaic v2018.1+), simplified PLC hardware families, replaced hardcoded example IP in `cannot_connect` error text with `http://YOUR-PLC-IP/TecoApi/GetInfo`, added HA 2026.3+ local icon note and Teco a.s. non-affiliation disclaimer, and restored `.gitattributes` (`*.ST` CRLF / binary PNGs).

## [2.0.0] - 2026-12-29

### Added
- Full HACS custom integration with UI Config Flow, Options Flow, Reconfigure Flow, and Reauth Flow.
- Automatic `GetList` discovery with password-protected, unlimited-size `fb_HAManifest` auto-discovery (`FileLib`-backed paginated `TecoApi.pub` transfer over authenticated TecoApi + automatic reload when `userProg.stamp` changes), plus `SendRoot/TecoApi.pub` upload and manual object path fallback.
- TXV 005 37-compliant async `TecoApiClient`: `&`-batched `GetObject` (honoring PLC variable limits — 128 / 256 / 512 depending on model/firmware — and 256-character query limits with recursive split & runtime cap adaptation on `413.002`/`413.004`), missing-object quarantine with automatic recovery (`400.005`), Basic and RFC 2617 Digest (`auth` & `auth-int`) authentication, write priority gating, nested `PutObject` JSON (avoiding 64-char key limit & scientific notation), and `SetObject` support for single array-element writes.
- Dual-tier `DataUpdateCoordinator` (fast 2 s / slow 15 s) with optimistic UI updates and targeted post-write verification.
- Native support for 11 Home Assistant platforms (`alarm_control_panel`, `binary_sensor`, `button`, `climate`, `cover`, `event`, `light`, `number`, `sensor`, `switch`, `valve`), 7 PLC hub diagnostic sensors from `GetInfo`, downloadable Diagnostics, and 4 domain actions (`get_object`, `put_object`, `pulse_object`, `refresh`).
- Companion universal pure-ASCII Mosaic Structured Text class library organized into two layers: `plc_library/entities/` (17 hardware-agnostic entity & system blocks, including `fb_HAManifest`, `fb_HALocalButton`, lean `fb_HAJalousie`, `fb_HARoomHeating`, and 1–16 zone `fb_HAHeatingManager`) and `plc_library/hardware/` (7 hardware-specific wrappers: `fb_HACHC0201FE`, `fb_HACIR0203M`, `fb_HACIT0200S`, `fb_HACJC0201B`, `fb_HACRC0003R`, `fb_HAJalousieController`, and `fb_HAJablotron`).
- Actionable in-app Home Assistant hints for empty `GetList`, `500.011 Public file is too big` (>128 KB), `fb_HAManifest` file-open diagnostics (`apiError`/`apiLastErr`), Digest/Basic auth mismatches, and CP-1xxx vs CP-2000 batch sizing.
- Full multidimensional array (`[0,1]` / `[0][1]`) read/write support, unquoted `SetObject` string writes, strict HTTP(S) URL & RFC 2617 Digest parameter validation, and Jablotron RS-485/license communication health (`apiComOk`/`apiCommErr`) marking alarm panels unavailable on link loss.
- Standalone unit test & ST verification suite (Ruff-clean) plus Home Assistant YAML automation snippets and full Mosaic `prgMain` examples.
