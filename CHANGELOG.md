# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-29

### Added
- Full HACS custom integration with UI Config Flow, Options Flow, Reconfigure Flow, and Reauth Flow.
- Automatic `GetList` discovery with password-protected, unlimited-size `fb_HAManifest` auto-discovery (`FileLib`-backed paginated `TecoApi.pub` transfer over authenticated TecoApi + automatic reload when `userProg.stamp` changes), plus `SendRoot/TecoApi.pub` upload and manual object path fallback.
- TXV 005 37-compliant async `TecoApiClient`: `&`-batched `GetObject` (honoring 512-variable and 256-character query limits with recursive split-on-overflow), missing-object quarantine with automatic recovery, Basic and RFC 2617 Digest (`auth` & `auth-int`) authentication, write priority gating, nested `PutObject` JSON (avoiding 64-char key limit & scientific notation), and `SetObject` support for single array-element writes.
- Dual-tier `DataUpdateCoordinator` (fast 2 s / slow 15 s) with optimistic UI updates and targeted post-write verification.
- Native support for 11 Home Assistant platforms (`alarm_control_panel`, `binary_sensor`, `button`, `climate`, `cover`, `event`, `light`, `number`, `sensor`, `switch`, `valve`), 7 PLC hub diagnostic sensors from `GetInfo`, downloadable Diagnostics, and 4 domain actions (`get_object`, `put_object`, `pulse_object`, `refresh`).
- Companion universal pure-ASCII Mosaic Structured Text class library organized into two layers: `plc_library/entities/` (17 hardware-agnostic entity & system blocks, including `fb_HAManifest`, `fb_HALocalButton`, lean `fb_HAJalousie`, `fb_HARoomHeating`, and 1–16 zone `fb_HAHeatingManager`) and `plc_library/hardware/` (7 hardware-specific wrappers: `fb_HACHC0201FE`, `fb_HACIR0203M`, `fb_HACIT0200S`, `fb_HACJC0201B`, `fb_HACRC0003R`, `fb_HAJalousieController`, and `fb_HAJablotron`).
- Actionable in-app Home Assistant hints for empty `GetList`, `500.011 Public file is too big` (>128 KB), `fb_HAManifest` file-open diagnostics (`apiError`/`apiLastErr`), Digest/Basic auth mismatches, and CP-1xxx vs CP-2000 batch sizing.
- Full multidimensional array (`[0,1]` / `[0][1]`) read/write support, unquoted `SetObject` string writes, strict HTTP(S) URL & RFC 2617 Digest parameter validation, and Jablotron RS-485/license communication health (`apiComOk`/`apiCommErr`) marking alarm panels unavailable on link loss.
- Standalone unit test & ST verification suite (90%+ coverage, Ruff-clean) plus Home Assistant YAML automation snippets and full Mosaic `prgMain` examples.
