# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
