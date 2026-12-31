# Mosaic Structured Text (ST) Module & Variable Reference

Complete reference for all **24 function blocks** in `plc_library/`, split into **Layer 1 (`entities/` — 17 hardware-agnostic HA entity & system blocks)** and **Layer 2 (`hardware/` — 7 Tecomat CIB & Jablotron hardware wrappers)**.

- **Legend for `{PUBLIC_API}` Access**:
  - **R** — Read-only telemetry/metadata published by the PLC.
  - **Pulse W** — Self-resetting `BOOL` command written `TRUE` by Home Assistant and cleared to `FALSE` at the end of the PLC scan.
  - **R/W (Shadow-Copy)** — Bidirectional setting backed by `VAR RETAIN` and shadow-copy change detection (survives warm restarts & power cycles).

---

## Index

### Layer 1 — Universal HA Entity & System Blocks (`entities/`)
- **Lighting, Relays & Buttons**: [`fb_HALight`](#fb_halight) · [`fb_HARelay`](#fb_harelay) · [`fb_HAButton`](#fb_habutton) · [`fb_HALocalButton`](#fb_halocalbutton)
- **Covers, Valves & Heating**: [`fb_HAJalousie`](#fb_hajalousie) · [`fb_HAWaterValve`](#fb_hawatervalve) · [`fb_HAValve`](#fb_havalve) · [`fb_HARoomHeating`](#fb_haroomheating) · [`fb_HAHeatingManager`](#fb_haheatingmanager)
- **Sensors & Manifest Transport**: [`fb_HASensor`](#fb_hasensor) · [`fb_HASensorTemp`](#fb_hasensortemp) · [`fb_HASensorHumidity`](#fb_hasensorhumidity) · [`fb_HASensorLight`](#fb_hasensorlight) · [`fb_HASensorPir`](#fb_hasensorpir) · [`fb_HASensorDepth`](#fb_hasensordepth) · [`fb_HASensorPressure`](#fb_hasensorpressure) · [`fb_HAManifest`](#fb_hamanifest)

### Layer 2 — Hardware-Specific Teco & Alarm Wrappers (`hardware/`)
- **Tecomat CIB Modules**: [`fb_HACRC0003R`](#fb_hacrc0003r) · [`fb_HACHC0201FE`](#fb_hachc0201fe) · [`fb_HACJC0201B`](#fb_hacjc0201b) · [`fb_HAJalousieController`](#fb_hajalousiecontroller) · [`fb_HACIR0203M`](#fb_hacir0203m) · [`fb_HACIT0200S`](#fb_hacit0200s)
- **Alarm Panel**: [`fb_HAJablotron`](#fb_hajablotron)

---

## Lighting, Relays & Buttons

### `fb_HALight`
**File**: [`entities/fb_HALight.ST`](entities/fb_HALight.ST) · **Requires**: `iControlLib` (`fb_iLight`) · **HA Entities**: `light`, `number` (`Auto-off timer`)

Switched lighting controller wrapping Tecomat `fb_iLight`. Supports physical buttons (1-button toggle or 2-button on/off), central off (`lightReset`), and an auto-off timer editable from Home Assistant.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `lightOn` | `BOOL R_EDGE` | `false` | Rising edge turns the light ON. |
| `lightOff` | `BOOL R_EDGE` | `false` | Rising edge turns the light OFF. |
| `lightToggle` | `BOOL R_EDGE` | `false` | Rising edge toggles the light state. |
| `timeLimit` | `TIME` | `T#0s` | Default auto-off limit (`T#0s` = disabled). Clamped to `0..65535 s`. |
| `webToggle` | `BOOL R_EDGE` | `false` | Rising edge toggle from PLC WebMaker page. |
| `lightReset` | `BOOL R_EDGE` | `false` | Central lights-off rising edge (e.g. leaving home). |
| `name` | `STRING[48]` | `''` | Display name shown in Home Assistant and iFoxtrot. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area`. |
| `icon` | `STRING[32]` | `''` | Optional HA MDI icon (e.g. `'mdi:ceiling-light'`). |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `out` | `BOOL` | Relay/lamp output (`TRUE` = ON). Wire to digital output (`DO`). |

#### `{PUBLIC_API}` Variables (11)
| Variable | Type | Access | Description / HA Mapping |
|---|---|---|---|
| `apiName` | `STRING[48]` | R | Entity/device display name. |
| `apiType` | `STRING[16]` | R | Fixed `'light'`. |
| `apiClass` | `STRING[16]` | R | Fixed `'onoff'`. |
| `apiArea` | `STRING[32]` | R | HA `suggested_area`. |
| `apiIcon` | `STRING[32]` | R | Custom MDI icon. |
| `apiLightOn` | `BOOL` | Pulse W | HA `light.turn_on` trigger. |
| `apiLightOff` | `BOOL` | Pulse W | HA `light.turn_off` trigger. |
| `apiLightToggle` | `BOOL` | Pulse W | Toggle trigger (usable via `tecoapi.pulse_object`). |
| `apiLightReset` | `BOOL` | Pulse W | Central-off trigger. |
| `apiTimeLimitSec` | `UINT` | R/W (Shadow-Copy) | Auto-off timer in seconds (`0` = disabled); HA config `number`. |
| `apiOut` | `BOOL` | R | Live light state (`is_on`). |

---

### `fb_HARelay`
**File**: [`entities/fb_HARelay.ST`](entities/fb_HARelay.ST) · **Requires**: `iControlLib` (`fb_iRelay`), `StdLib` (`TON`) · **HA Entities**: `switch` or `light`, `number` (`Pulse duration`), `button` (`Run timed pulse`)

General-purpose relay wrapper for sockets, pumps, irrigation zones, or outdoor lights. Set `entityType := 'light'` to expose a relay as a native HA `light`. Includes a PLC-managed timed pulse that auto-stops inside the PLC even if Home Assistant goes offline.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `in` | `BOOL` | `false` | Direct level override (`out := internalRelay.out OR in`). |
| `relayOn` | `BOOL R_EDGE` | `false` | Rising edge turns relay ON. |
| `relayOff` | `BOOL R_EDGE` | `false` | Rising edge turns relay OFF and cancels active pulse timer. |
| `relayToggle` | `BOOL R_EDGE` | `false` | Rising edge toggles relay state. |
| `pulseTime` | `TIME` | `T#0s` | Default timed-pulse duration (`T#0s` = disabled; `0..65535 s`). |
| `webToggle` | `BOOL R_EDGE` | `false` | Rising edge toggle from WebMaker page. |
| `relayReset` | `BOOL R_EDGE` | `false` | Central-off rising edge (cancels active pulse timer). |
| `symbol` | `UINT` | `0` | Optional iFoxtrot icon code passed to `fb_iRelay`. |
| `name` | `STRING[48]` | `''` | Display name shown in HA. |
| `entityType` | `STRING[16]` | `'switch'` | `'switch'` or `'light'` (e.g. outdoor lights wired via relays). |
| `class` | `STRING[16]` | `'switch'` | HA device class: `'switch'`, `'outlet'`, or `'onoff'`. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area` (e.g. `'Garden'`). |
| `icon` | `STRING[32]` | `''` | Optional MDI icon (e.g. `'mdi:sprinkler'`). |
| `autoOffOnManual` | `BOOL` | `true` | When `TRUE` and `pulseTime > 0`, regular `relayOn` / HA switch turn-on also auto-stops after `pulseTime` (flood/pump safety). Set `FALSE` to auto-stop only on `apiTriggerPulse`. |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `out` | `BOOL` | Relay output (`TRUE` = energized). Wire to digital output. |
| `out_on` | `BOOL` | 1-scan rising-edge pulse when output transitions `FALSE -> TRUE`. |
| `out_off` | `BOOL` | 1-scan pulse when `internalRelay.out` transitions `TRUE -> FALSE`. |
| `fbPtr` | `UDINT` | Internal `fb_iRelay` pointer. |

#### `{PUBLIC_API}` Variables (12)
| Variable | Type | Access | Description / HA Mapping |
|---|---|---|---|
| `apiName` | `STRING[48]` | R | Display name. |
| `apiType` | `STRING[16]` | R | Copied from `entityType` (`'switch'` or `'light'`). |
| `apiClass` | `STRING[16]` | R | Copied from `class`. |
| `apiArea` | `STRING[32]` | R | HA `suggested_area`. |
| `apiIcon` | `STRING[32]` | R | Custom MDI icon. |
| `apiRelayOn` | `BOOL` | Pulse W | HA `turn_on` trigger. |
| `apiRelayOff` | `BOOL` | Pulse W | HA `turn_off` trigger. |
| `apiRelayToggle` | `BOOL` | Pulse W | Toggle trigger. |
| `apiRelayReset` | `BOOL` | Pulse W | Central-off trigger. |
| `apiTriggerPulse` | `BOOL` | Pulse W | HA `Run timed pulse` `button`; turns ON for `apiPulseTimeSec` and resets timer if re-triggered. |
| `apiPulseTimeSec` | `UINT` | R/W (Shadow-Copy) | Timed pulse duration in seconds (`0..65535`); HA config `number`. |
| `apiOut` | `BOOL` | R | Live relay state. |

---

### `fb_HAButton`
**File**: [`entities/fb_HAButton.ST`](entities/fb_HAButton.ST) · **Requires**: `iControlLib` (`fb_Button1`, `fb_iButton`) · **HA Entities**: `event` (`click`/`press`), optional `button` (`Click`, `Long press`)

Wall switch / push-button detector exposed to Home Assistant. Distinguishes short clicks from long presses, counts both in wrap-safe `USINT` counters for reliable HTTP polling, and allows Home Assistant to trigger virtual clicks/presses that fire identical PLC logic.

> Use `fb_HAButton` **only** for switches you want to monitor or trigger from Home Assistant. For blind/shutter buttons and other local-only switches, use [`fb_HALocalButton`](#fb_halocalbutton) instead.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `in` | `BOOL` | `false` | Physical push-button digital input (`TRUE` = pressed). |
| `pressTime` | `TIME` | `T#750ms` | Hold threshold separating short `click` from long `press`. |
| `name` | `STRING[48]` | `''` | Display name shown in HA. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area` (e.g. `'Hall'`). |
| `icon` | `STRING[32]` | `''` | Optional HA MDI icon (e.g. `'mdi:gesture-tap-button'`). |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `out` | `BOOL` | Raw copy of physical `in`. |
| `click` | `BOOL` | 1-scan `TRUE` pulse on short physical click OR HA virtual `apiClick`. |
| `press` | `BOOL` | `TRUE` while held longer than `pressTime` OR 1-scan pulse on HA virtual `apiPress`. |
| `clickCnt` | `USINT` | Wrapping (`0..255`) short-click counter. |
| `pressCnt` | `USINT` | Wrapping (`0..255`) long-press counter. |

#### `{PUBLIC_API}` Variables (9)
| Variable | Type | Access | Description / HA Mapping |
|---|---|---|---|
| `apiName` | `STRING[48]` | R | Button display name. |
| `apiType` | `STRING[16]` | R | Fixed `'event'`. |
| `apiClass` | `STRING[16]` | R | Fixed `'button'`. |
| `apiArea` | `STRING[32]` | R | Optional HA `suggested_area`. |
| `apiIcon` | `STRING[32]` | R | Optional custom MDI icon. |
| `apiClick` | `BOOL` | Pulse W | Virtual short click triggered from HA `Click` `button`. |
| `apiPress` | `BOOL` | Pulse W | Virtual long press triggered from HA `Long press` `button`. |
| `apiClickCnt` | `USINT` | R | Counter polled by HA `EventEntity` (`click` event). |
| `apiPressCnt` | `USINT` | R | Counter polled by HA `EventEntity` (`press` event). |

---

### `fb_HALocalButton`
**File**: [`entities/fb_HALocalButton.ST`](entities/fb_HALocalButton.ST) · **Requires**: `iControlLib` (`fb_Button1`) · **HA Entities**: None

Drop-in replacement for `fb_HAButton` with **identical `VAR_INPUT` and `VAR_OUTPUT` signatures** and **zero `{PUBLIC_API}` or `{PUBLIC_IFOX}` variables** (does not embed `fb_iButton`, saving `TecoApi.pub` bytes, `iFoxtrot.pub` bytes, and `RETAIN` RAM). Ideal for blind/shutter wall switches and wall-display navigation buttons.

#### `VAR_INPUT` & `VAR_OUTPUT`
Identical to [`fb_HAButton`](#fb_habutton) (`in`, `pressTime`, `name`, `area`, `icon` → `out`, `click`, `press`, `clickCnt`, `pressCnt`). Exposes **0 `{PUBLIC_API}` variables**.

---

## Covers & Water Valves

### `fb_HAJalousie`
**File**: [`entities/fb_HAJalousie.ST`](entities/fb_HAJalousie.ST) · **Requires**: `iControlLib` (`fb_iJalousie`), `StdLib` (`TON`) · **HA Entities**: `cover`, `switch` (`Block controls`)

Lean blind, shutter, window, and awning controller over `fb_iJalousie`. Adds closed-loop positioning (`apiSetPosition`, with safe mid-travel target updates, deferred stop-before-reverse, and idle safety watchdog) plus a retained `Block controls` switch. Uses only 15 `{PUBLIC_API}` variables by omitting redundant internal diagnostics.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `rotUp` | `BOOL R_EDGE` | `false` | Step slats up (short click of UP button). |
| `up` | `BOOL R_EDGE` | `false` | Run fully up (long press of UP button). |
| `rotDw` | `BOOL R_EDGE` | `false` | Step slats down (short click of DOWN button). |
| `dw` | `BOOL R_EDGE` | `false` | Run fully down (long press of DOWN button). |
| `block` | `BOOL` | `false` | External hardware/wind/rain block (`TRUE` blocks movement & cancels positioning). |
| `stop` | `BOOL R_EDGE` | `false` | Stop active movement. |
| `ctrUp` | `BOOL R_EDGE` | `false` | Central UP command (delayed by `ctrTime`). |
| `ctrDw` | `BOOL R_EDGE` | `false` | Central DOWN command (delayed by `ctrTime`). |
| `webUp` | `BOOL R_EDGE` | `false` | WebMaker UP command. |
| `webDw` | `BOOL R_EDGE` | `false` | WebMaker DOWN command. |
| `upDwTime` | `TIME` | `T#70s` | Full top-to-bottom travel duration (used for `posit` estimation). |
| `rotTime` | `TIME` | `T#0.5s` | Default slat tilt step duration. |
| `pauseTime` | `TIME` | `T#1.0s` | Motor direction-reversal dead time. |
| `ctrTime` | `TIME` | `T#1.0s` | Staggered start delay for central commands (reduces inrush current). |
| `name` | `STRING[48]` | `''` | Display name shown in HA. |
| `class` | `STRING[16]` | `'blind'` | HA cover device class: `'blind'`, `'shutter'`, `'window'`, `'awning'`, `'curtain'`, `'shade'`. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area`. |
| `icon` | `STRING[32]` | `''` | Optional MDI icon. |
| `rotTimeUp` | `TIME` | `T#0s` | Optional asymmetric UP slat step duration (`T#0s` = use `rotTime`). |
| `rotTimeDw` | `TIME` | `T#0s` | Optional asymmetric DOWN slat step duration (`T#0s` = use `rotTime`). |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `outUp` | `BOOL` | Motor UP relay output. Wire to UP digital output. |
| `outDw` | `BOOL` | Motor DOWN relay output. Wire to DOWN digital output. |
| `sig` | `BOOL` | `TRUE` while motor is moving. |
| `sigUp` | `BOOL` | `TRUE` after reaching upper end-stop. |
| `sigDw` | `BOOL` | `TRUE` after reaching lower end-stop. |
| `pd` | `USINT` | Internal tilt step state from `fb_iJalousie`. |
| `posit` | `USINT` | Estimated position (`0` = fully up/open .. `100` = fully down/closed). |
| `fbPtr` | `UDINT` | Internal `fb_iJalousie` pointer. |

#### `{PUBLIC_API}` Variables (15)
| Variable | Type | Access | Description / HA Mapping |
|---|---|---|---|
| `apiName` | `STRING[48]` | R | Cover name. |
| `apiType` | `STRING[16]` | R | Fixed `'cover'`. |
| `apiClass` | `STRING[16]` | R | Copied from `class` (sets HA `CoverDeviceClass`). |
| `apiArea` | `STRING[32]` | R | HA `suggested_area`. |
| `apiIcon` | `STRING[32]` | R | Custom MDI icon. |
| `apiRotUp` | `BOOL` | Pulse W | HA `cover.open_cover_tilt`. |
| `apiUp` | `BOOL` | Pulse W | HA `cover.open_cover`. |
| `apiRotDw` | `BOOL` | Pulse W | HA `cover.close_cover_tilt`. |
| `apiDw` | `BOOL` | Pulse W | HA `cover.close_cover`. |
| `apiStop` | `BOOL` | Pulse W | HA `cover.stop_cover`. |
| `apiBlockLatched` | `BOOL` | R/W (Shadow-Copy) | Latched software block; HA `Block controls` config `switch`. |
| `apiSetPosition` | `USINT` | R/W (Shadow-Copy) | Closed-loop target position (`0..100`, `0`=up); unlocks HA position slider. |
| `apiOutUp` | `BOOL` | R | HA `is_opening`. |
| `apiOutDw` | `BOOL` | R | HA `is_closing`. |
| `apiPosit` | `USINT` | R | HA `current_cover_position` (inverted by HA when `invert_cover_position` is On). |

---

### `fb_HAWaterValve`
**File**: [`entities/fb_HAWaterValve.ST`](entities/fb_HAWaterValve.ST) · **Requires**: `iControlLib` (`fb_iJalousie`) · **HA Entities**: `valve`

Motorized 2-way shutoff ball valve controller (fresh water main, rainwater cistern, etc.) with Open, Close, and Stop support.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `open` | `BOOL R_EDGE` | `false` | Rising edge opens valve. |
| `close` | `BOOL R_EDGE` | `false` | Rising edge closes valve. |
| `openCloseTime` | `TIME` | `T#10s` | Full valve actuator travel duration. |
| `name` | `STRING[48]` | `''` | Display name shown in HA. |
| `stop` | `BOOL R_EDGE` | `false` | Rising edge stops valve mid-travel. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area`. |
| `icon` | `STRING[32]` | `''` | Optional MDI icon. |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `outOpen` | `BOOL` | Actuator OPEN relay output. |
| `outClose` | `BOOL` | Actuator CLOSE relay output. |
| `sig` | `BOOL` | `TRUE` while actuator is running. |
| `sigOpen` | `BOOL` | `TRUE` when fully open. |
| `sigClose` | `BOOL` | `TRUE` when fully closed. |
| `posit` | `USINT` | Estimated position (`0` = fully open .. `100` = fully closed). |
| `fbPtr` | `UDINT` | Internal `fb_iJalousie` pointer. |

#### `{PUBLIC_API}` Variables (15)
`apiName`, `apiType` (`'valve'`), `apiClass` (`'water'`), `apiArea`, `apiIcon`, `apiOpen` (Pulse W), `apiClose` (Pulse W), `apiStop` (Pulse W, unlocks `ValveEntityFeature.STOP`), `apiOutOpen` (R), `apiOutClose` (R), `apiSig` (R), `apiSigOpen` (R), `apiSigClose` (R), `apiPosit` (R), `apiOpenCloseTime` (R).

---

## Climate & Heating

### `fb_HACRC0003R`
**File**: [`hardware/fb_HACRC0003R.ST`](hardware/fb_HACRC0003R.ST) · **Requires**: `entities/fb_HASensorTemp`, `entities/fb_HASensorHumidity`, `entities/fb_HALocalButton`, `StdLib` (`TON`), CIB `TCIB_C_RC_0003R_IN`/`OUT` · **HA Entities**: `climate`, `number` (`Target temperature`, `Room CO2 display`, offsets), `sensor` (`Temperature`, `Humidity`, `Floor temperature`)

Full wrapper for the Tecomat **C-RC-0003R** wall room controller & LCD display. Users can adjust the target temperature either on the wall display (long-press middle button → top/bottom buttons, auto-exits after `editTimeout`) or from Home Assistant (`climate` card). Display navigation buttons stay local via `fb_HALocalButton` (saving 21 `{PUBLIC_API}` vars per unit and keeping thermostats in the slow poll tier).

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `name` | `STRING[48]` | `''` | Room/unit display name. **Keep ≤ 30 chars** so `' floor temperature'` suffix fits in `STRING[48]`. |
| `modulein` | `TCIB_C_RC_0003R_IN` | — | CIB module input struct from IOConfigurator (e.g. `r1_p1_IN`). |
| `minTemp` | `REAL` | `15.0` | Minimum allowed setpoint [°C] (enforced in PLC and pushed to HA Climate). |
| `maxTemp` | `REAL` | `35.0` | Maximum allowed setpoint [°C] (enforced in PLC and pushed to HA Climate). |
| `area` | `STRING[32]` | `''` | HA room / `suggested_area` (defaults to `name` when blank). |
| `heatingActive` | `BOOL` | `false` | Wire to `fb_HARoomHeating.heatingActive` so HA Climate displays `heating` vs `idle`. |
| `editTimeout` | `TIME` | `T#15s` | Auto-exit timer for wall-display setpoint edit mode after button inactivity. |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `moduleout` | `TCIB_C_RC_0003R_OUT` | CIB module display output struct (wire `moduleout => r1_p1_OUT`). |
| `setTempOut` | `REAL` | Active target temperature [°C] → wire to `fb_HARoomHeating.setTemp`. |
| `hvacEnabled` | `BOOL` | `TRUE` = HEAT, `FALSE` = OFF → wire to `fb_HARoomHeating.hvacEnabled`. |
| `roomTempOut` | `REAL` | Filtered room air temperature [°C] → wire to `fb_HARoomHeating.roomTemp`. |
| `floorTempOut` | `REAL` | Filtered external floor probe temperature [°C] → wire to `fb_HARoomHeating.floorTemp`. |
| `roomTempValid` | `BOOL` | `modulein.STAT.VLDT` sensor validity → wire to `fb_HARoomHeating.roomTempValid`. |
| `floorTempValid` | `BOOL` | `modulein.STAT.VLD1` floor probe validity → wire to `fb_HARoomHeating.floorTempValid`. |

#### `{PUBLIC_API}` Variables (8 direct + nested `roomTemp`, `roomHumidity`, `floorTemp`)
| Variable | Type | Access | Description / HA Mapping |
|---|---|---|---|
| `apiName` | `STRING[48]` | R | HA device name. |
| `apiArea` | `STRING[32]` | R | HA `suggested_area`. |
| `apiRoomCO2` | `REAL` | R/W | Writable from HA (`Room CO2 display` `number`) to show external CO₂ ppm on the wall LCD. |
| `apiSetTemp` | `REAL` | R/W (Shadow-Copy) | Target temperature [°C] synced with wall display & HA Climate. |
| `apiMinTemp` | `REAL` | R | HA Climate `min_temp`. |
| `apiMaxTemp` | `REAL` | R | HA Climate `max_temp`. |
| `apiHvacMode` | `BOOL` | R/W (Shadow-Copy) | `TRUE` = `HEAT`, `FALSE` = `OFF`. |
| `apiHeatingActive` | `BOOL` | R | Live `heatingActive AND hvacOn` for HA Climate `hvac_action`. |

---

### `fb_HAValve`
**File**: [`entities/fb_HAValve.ST`](entities/fb_HAValve.ST) · **Requires**: `StdLib` (`MAX`, `MIN`, `ABS`) · **HA Entities**: `valve`, `binary_sensor` (`Actuator running`), `sensor` (`Target position`)

Proportional heating valve controller (`0..100%`) using clean last-writer-wins Shadow-Copy logic (no auto/manual toggle). Accepts both PLC heating-controller updates (including slow ramps) and manual Home Assistant overrides.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `setPosition` | `REAL` | `50.0` | Target opening [`0..100%`] from `fb_HAHeatingManager.zoneOutPos[i]`. |
| `currentPositionIn` | `REAL` | `0.0` | Actual valve position feedback [`0..100%`] from actuator (`VSTAT.POSITION`). |
| `runIn` | `BOOL` | `false` | Actuator motor running feedback (`VSTAT.RUN`). |
| `name` | `STRING[48]` | `''` | Display name shown in HA. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area` (for standalone use outside `fb_HACHC0201FE`). |
| `icon` | `STRING[32]` | `''` | Optional HA MDI icon (e.g. `'mdi:valve'`). |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `out` | `REAL` | Commanded valve opening [`0..100%`] → wire to actuator (`VCONT.POSITION`). |
| `currentPosition` | `REAL` | Pass-through of `currentPositionIn`. |
| `run` | `BOOL` | Pass-through of `runIn`. |

#### `{PUBLIC_API}` Variables (9)
`apiName` (R), `apiType` (`'valve'`), `apiClass` (`'heating'`), `apiArea` (R), `apiIcon` (R), `apiSetPosition` (R/W Shadow-Copy `0..100%`), `apiCurrentPosition` (R, HA `current_valve_position`), `apiOut` (R, diagnostic `Target position`), `apiRun` (R, diagnostic `Actuator running`).

---

### `fb_HACHC0201FE`
**File**: [`hardware/fb_HACHC0201FE.ST`](hardware/fb_HACHC0201FE.ST) · **Requires**: `entities/fb_HAValve`, `entities/fb_HASensorTemp`, CIB `TCIB_C_HC_0201F_E_IN`/`OUT` · **HA Entities**: Device grouping `valve` + `Internal temperature` + diagnostics

Minimalist turnkey CIB wrapper for the Tecomat **C-HC-0201F-E** proportional stepper heating actuator. Configure optional child settings or read telemetry directly via ST dot-access (e.g. `myValve.internalTemp.offset`, `myValve.valve.run`, `myValve.valve.currentPosition`).

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `name` | `STRING[48]` | `''` | Actuator device display name (also seeds default child names when blank). |
| `setPosition` | `REAL` | `50.0` | Target valve opening [`0..100%`] from `fb_HAHeatingManager.zoneOutPos[i]`. |
| `modulein` | `TCIB_C_HC_0201F_E_IN` | — | CIB module input struct from IOConfigurator. |
| `area` | `STRING[32]` | `''` | HA room / `suggested_area`. |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `moduleout` | `TCIB_C_HC_0201F_E_OUT` | CIB module output struct (sets `moduleout.VCONT.POSITION`). |

#### `{PUBLIC_API}` Variables (2 direct + nested `valve` & `internalTemp`)
`apiName` (R), `apiArea` (R), plus nested `valve.*` (`fb_HAValve`) and `internalTemp.*` (`fb_HASensorTemp`).

---

### `fb_HARoomHeating`
**File**: [`entities/fb_HARoomHeating.ST`](entities/fb_HARoomHeating.ST) · **Requires**: `StdLib` (`TON`, `MAX`, `MIN`, `ABS`) · **HA Entities**: None (internal PLC controller; exposes `0` `{PUBLIC_API}` vars)

Per-room underfloor heating controller tailored for equitherm heat pumps and proportional `0..100%` valves. Combines air hysteresis + smooth proportional ramp, optional minimum floor comfort temperature (e.g. warm bathroom tiles), EN 1264 maximum floor protection with `0.3 °C` latch hysteresis and `1.0 °C` throttle band, automatic frost protection even when HVAC is OFF, sensor-fault fail-safe, and actuator wear/pump-stability rate limiting.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `roomTemp` | `REAL` | `0.0` | Measured room air temperature [°C] (from `fb_HACRC0003R.roomTempOut`). |
| `floorTemp` | `REAL` | `0.0` | Measured floor probe temperature [°C] (from `fb_HACRC0003R.floorTempOut`). |
| `setTemp` | `REAL` | `22.0` | Target room temperature [°C] (from `fb_HACRC0003R.setTempOut`). |
| `hvacEnabled` | `BOOL` | `true` | Room thermostat ON/OFF (from `fb_HACRC0003R.hvacEnabled`). |
| `heatingSeason` | `BOOL` | `true` | Master winter/summer flag (from `fb_HAHeatingManager.heatingSeason`). |
| `roomTempValid` | `BOOL` | `true` | Room sensor validity flag (`FALSE` triggers `fallbackPosition`). |
| `floorTempValid` | `BOOL` | `false` | External floor probe validity flag (`FALSE` disables floor min/max logic). |
| `hysteresis` | `REAL` | `0.3` | Air temperature deadband [°C] (e.g. `0.3` = ±`0.15 °C` around `setTemp`). |
| `propBand` | `REAL` | `1.5` | Proportional band [°C] over which opening ramps smoothly to `maxOpen`. |
| `minFloorTemp` | `REAL` | `0.0` | Optional minimum floor comfort temperature [°C] (`0.0` = disabled; e.g. `23.0` for bathrooms). |
| `maxFloorTemp` | `REAL` | `29.0` | EN 1264 max floor safety limit [°C] (e.g. `27.0` vinyl/wood, `29.0` tile living, `33.0` bathroom). |
| `minOpen` | `REAL` | `0.0` | Minimum valve opening when room is satisfied [%]. |
| `maxOpen` | `REAL` | `100.0` | Hydraulic balancing upper cap [%]. |
| `minActiveOpen` | `REAL` | `15.0` | Minimum opening when actively calling for heat [%] (avoids hairline crack noise). |
| `fallbackPosition` | `REAL` | `40.0` | Safe valve opening [%] held if `roomTempValid` is `FALSE`. |
| `frostTemp` | `REAL` | `7.0` | Automatic frost protection trip temperature [°C] (releases at `+1.0 °C`). |
| `deadbandStep` | `REAL` | `5.0` | Minimum `%` delta before sending small updates to actuators. |
| `minUpdateInterval` | `TIME` | `T#3m` | Minimum interval between small actuator updates (urgent 0%/frost/overtemp moves are immediate). |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `reqPosition` | `REAL` | Requested valve opening [`0..maxOpen`] → feed into `fb_HAHeatingManager.zoneReqPos[i]`. |
| `heatingActive` | `BOOL` | `TRUE` when calling for heat → wire to `fb_HACRC0003R.heatingActive` & `fb_HAHeatingManager.zoneActive[i]`. |
| `floorOverTemp` | `BOOL` | `TRUE` when floor reached `maxFloorTemp` → wire to `fb_HAHeatingManager.zoneFloorOverTemp[i]`. |
| `tempDeficit` | `REAL` | `setTemp - roomTemp` [°C] → wire to `fb_HAHeatingManager.zoneDeficit[i]`. |

---

### `fb_HAHeatingManager`
**File**: [`entities/fb_HAHeatingManager.ST`](entities/fb_HAHeatingManager.ST) · **Requires**: `StdLib` (`TON`, `MAX`, `MIN`, `ABS`) · **HA Entities**: `switch` (`Heating season`), `number` (`Minimum open floor area`), `sensor` (`Open floor area`, `Active heating zones`), `binary_sensor` (`Heat pump bypass active`, `Summer valve exercise`)

Central 1–16 zone equitherm heat-pump coordinator (leave unused array indices at `zoneArea[i] := 0.0`). Prevents heat-pump short-cycling by maintaining a minimum weighted open floor area during active heating using Schmitt-trigger hysteresis (`+1.5%` fill / `+3.0%` release), 3-stage deficit-weighted priority tiers (`3` → `2` → `1`, strictly excluding Priority `0`), and a built-in output deadband/rate limiter so bypass-boosted actuators stay quiet and respect manual HA overrides.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `name` | `STRING[48]` | `'Heating Manager'` | HA device display name. |
| `area` | `STRING[32]` | `'Heating'` | HA `suggested_area`. |
| `defaultMinOpenPct` | `REAL` | `35.0` | Minimum open floor area [%] when ≥ 1 zone calls for heat (`0..80%`). |
| `defaultIdleOpenPct` | `REAL` | `10.0` | Max Priority 3 comfort flow [%] when 0 zones call for heat (`0.0` = close all valves when idle). |
| `maxBypassOvershoot` | `REAL` | `1.5` | Max room overshoot above setpoint [°C] before stopping bypass into that zone. |
| `exerciseTrigger` | `BOOL` | `false` | Rising-edge trigger (e.g. weekly clock pulse) for summer anti-seize valve exercise. |
| `exerciseDuration` | `TIME` | `T#5m` | Duration all valves open to `100%` during summer exercise. |
| `bypassDeadband` | `REAL` | `5.0` | Minimum `%` output delta during bypass before moving actuators. |
| `minBypassUpdate` | `TIME` | `T#3m` | Minimum interval between small bypass re-balancing moves. |
| `zoneArea` | `ARRAY[1..16] OF REAL` | `0.0` | Heated floor area / hydraulic weight [m²] per zone (`0.0` = unused slot). |
| `zoneReqPos` | `ARRAY[1..16] OF REAL` | `0.0` | Requested opening [`0..100%`] from each room's `fb_HARoomHeating.reqPosition`. |
| `zoneMaxOpen` | `ARRAY[1..16] OF REAL` | `0.0` | Hydraulic balancing upper cap [`0..100%`] per zone. |
| `zoneDeficit` | `ARRAY[1..16] OF REAL` | `0.0` | `setTemp - roomTemp` [°C] per zone (cooler rooms get bypass flow first). |
| `zoneFloorOverTemp` | `ARRAY[1..16] OF BOOL` | `false` | `TRUE` blocks bypass heat dumping into that floor. |
| `zonePriority` | `ARRAY[1..16] OF USINT` | `0` | Bypass priority: `3` = 1st (bath/WC/towel rad), `2` = 2nd (living/kids/study), `1` = 3rd (normal), `0` = **NEVER bypass**. |
| `zoneActive` | `ARRAY[1..16] OF BOOL` | `false` | Per-zone `heatingActive` flags from `fb_HARoomHeating`. |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `zoneOutPos` | `ARRAY[1..16] OF REAL` | Final commanded valve opening [`0..100%`] → wire to `fb_HACHC0201FE.setPosition`. |
| `heatingSeason` | `BOOL` | Active Winter (`TRUE`) / Summer (`FALSE`) master state → wire to all `fb_HARoomHeating.heatingSeason`. |
| `openAreaPct` | `REAL` | Actual weighted open floor area [`0..100%`]. |
| `bypassActive` | `BOOL` | `TRUE` when anti-cycling bypass actually increased valve openings. |
| `activeZonesCount` | `USINT` | Count of zones actively calling for heat. |
| `exerciseActive` | `BOOL` | `TRUE` while summer anti-seize exercise is running. |
| `heatDemandOut` | `BOOL` | `activeZonesCount > 0` — optional dry-contact demand output for your heat pump (stays active during summer frost protection when any zone calls for heat). |

#### `{PUBLIC_API}` Variables (9)
`apiName` (R), `apiType` (`'heating_manager'`), `apiArea` (R), `apiHeatingSeason` (R/W Shadow-Copy `switch`), `apiMinOpenAreaPct` (R/W Shadow-Copy `number` slider `0..80%`), `apiOpenAreaPct` (R `sensor`), `apiBypassActive` (R `binary_sensor`), `apiActiveZones` (R `sensor`), `apiExerciseActive` (R diagnostic `binary_sensor`).

---

## Sensors

### `fb_HASensor`
**File**: [`entities/fb_HASensor.ST`](entities/fb_HASensor.ST) · **Requires**: None · **HA Entities**: `sensor`

Generic analog sensor exposing any `REAL` value with full Home Assistant Energy Dashboard metadata (`class`, `units`, `stateClass`, `precision`). Ideal for power/energy meters (e.g. `C-EM-0401M`), voltages, currents, frequencies, or flow rates.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `in` | `REAL` | `0.0` | Measured analog value. |
| `units` | `STRING[16]` | `''` | Engineering unit (e.g. `'W'`, `'kWh'`, `'V'`, `'A'`, `'Hz'`). |
| `class` | `STRING[48]` | `''` | HA `SensorDeviceClass` (e.g. `'power'`, `'energy'`, `'voltage'`, `'current'`, `'frequency'`). |
| `name` | `STRING[48]` | `''` | Display name shown in HA. |
| `stateClass` | `STRING[24]` | `'measurement'` | HA `SensorStateClass`: `'measurement'`, `'total'`, or `'total_increasing'`. |
| `precision` | `USINT` | `2` | HA `suggested_display_precision`. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area`. |
| `icon` | `STRING[32]` | `''` | Optional MDI icon. |

#### `VAR_OUTPUT`
`out : REAL` (pass-through copy of `in`).

#### `{PUBLIC_API}` Variables (9)
`apiName`, `apiType` (`'sensor'`), `apiClass`, `apiStateClass`, `apiPrecision`, `apiArea`, `apiIcon`, `apiValue`, `apiUnits` (all R).

---

### `fb_HASensorTemp`
**File**: [`entities/fb_HASensorTemp.ST`](entities/fb_HASensorTemp.ST) · **Requires**: `iControlLib` (`fb_iSensorTemp`) · **HA Entities**: `sensor` (`°C`), `number` (`Calibration offset`)

Filtered temperature sensor with Shadow-Copy `RETAIN` calibration offset (`-10.0 .. +10.0 °C`) editable directly from Home Assistant.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `in` | `REAL` | `0.0` | Raw temperature input [°C]. |
| `offset` | `REAL` | `0.0` | Default calibration offset [`-10.0..+10.0 °C`]. |
| `filterTime` | `TIME` | `T#30s` | 1st-order filter time constant (`T#0s` disables filtering). |
| `name` | `STRING[48]` | `''` | Display name. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area`. |
| `icon` | `STRING[32]` | `''` | Optional MDI icon. |

#### `VAR_OUTPUT`
`out : REAL` (filtered & offset-calibrated temperature [°C]).

#### `{PUBLIC_API}` Variables (8)
`apiName`, `apiType` (`'sensor'`), `apiClass` (`'temperature'`), `apiArea`, `apiIcon`, `apiValue` (R), `apiUnits` (`'C'`, normalized to `°C` by HA), `apiOffset` (R/W Shadow-Copy `REAL`).

---

### `fb_HASensorHumidity`
**File**: [`entities/fb_HASensorHumidity.ST`](entities/fb_HASensorHumidity.ST) · **Requires**: `iControlLib` (`fb_iSensorHumidity`) · **HA Entities**: `sensor` (`%`)

Relative humidity sensor wrapper.

| Section | Variables |
|---|---|
| **`VAR_INPUT`** | `in : REAL` · `name : STRING[48]` · `area : STRING[32] := ''` · `icon : STRING[32] := ''` |
| **`VAR_OUTPUT`** | `out : REAL` (relative humidity [%]) |
| **`{PUBLIC_API}` (7)** | `apiName`, `apiType` (`'sensor'`), `apiClass` (`'humidity'`), `apiArea`, `apiIcon`, `apiValue` (R), `apiUnits` (`'%'`) |

---

### `fb_HASensorLight`
**File**: [`entities/fb_HASensorLight.ST`](entities/fb_HASensorLight.ST) · **Requires**: `iControlLib` (`fb_iSensorLight`) · **HA Entities**: `sensor` (`lx`), `binary_sensor` (`below threshold`), `number` (`Light threshold`)

Illuminance sensor with Shadow-Copy `RETAIN` darkness threshold (`minLevel` in lux). Output `out` is `TRUE` when `in < minLevel` (dark / below threshold).

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `in` | `UINT` | `0` | Raw illuminance reading [lx]. |
| `minLevel` | `UINT` | `200` | Default darkness threshold [lx]. |
| `filterTime` | `TIME` | `T#30s` | Filter time constant passed to `fb_iSensorLight`. |
| `name` | `STRING[48]` | `''` | Display name. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area`. |
| `icon` | `STRING[32]` | `''` | Optional MDI icon. |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `out` | `BOOL` | `TRUE` when illuminance is **below** `minLevel` (dark). |
| `value` | `UINT` | Current illuminance reading [lx]. |

#### `{PUBLIC_API}` Variables (9)
`apiName`, `apiType` (`'sensor'`), `apiClass` (`'illuminance'`), `apiArea`, `apiIcon`, `apiValue` (`UINT`, R), `apiOut` (`BOOL`, R), `apiUnits` (`'lx'`), `apiMinLevel` (`UINT`, R/W Shadow-Copy).

---

### `fb_HASensorPir`
**File**: [`entities/fb_HASensorPir.ST`](entities/fb_HASensorPir.ST) · **Requires**: `iControlLib` (`fb_iSensorPIR`) · **HA Entities**: `binary_sensor` (`motion`), `number` (`Trigger debounce`)

PIR motion detector wrapper supporting sub-second trigger debounce (`REAL` seconds, e.g. `0.5 s`) editable from Home Assistant.

> Note: per Tecomat `fb_iSensorPIR` ([TXV 003 59](../README.md)), `in` is active-low (`FALSE` = motion detected, `TRUE` = idle) for standard NC alarm PIR contacts; `out` is active-high (`TRUE` = motion detected).

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `in` | `BOOL` | `false` | PIR sensor contact input (`fb_iSensorPIR` convention: `0` = active / NC contact). |
| `delay` | `TIME` | `T#0s` | Minimum activation pulse width / debounce (supports sub-second e.g. `T#0.5s`, up to `3600 s`). |
| `name` | `STRING[48]` | `''` | Display name. |
| `area` | `STRING[32]` | `''` | Optional HA room / `suggested_area`. |
| `icon` | `STRING[32]` | `''` | Optional MDI icon. |

#### `VAR_OUTPUT`
`out : BOOL` (`TRUE` when motion is detected).

#### `{PUBLIC_API}` Variables (7)
`apiName`, `apiType` (`'sensor'`), `apiClass` (`'motion'`), `apiArea`, `apiIcon`, `apiOut` (R), `apiDelaySec` (`REAL`, R/W Shadow-Copy `0..3600 s`, `0.1 s` step).

---

### `fb_HASensorDepth`
**File**: [`entities/fb_HASensorDepth.ST`](entities/fb_HASensorDepth.ST) · **Requires**: `StdLib` (`TON`) · **HA Entities**: `sensor` (`cm`, `distance`)

Tank / cistern water-level depth sensor with built-in 100 ms-clocked 1st-order EMA low-pass filtering.

| Section | Variables |
|---|---|
| **`VAR_INPUT`** | `in : REAL` · `filterTime : TIME := T#5s` (`T#0s` disables filter) · `name : STRING[48]` · `area : STRING[32] := ''` · `icon : STRING[32] := ''` |
| **`VAR_OUTPUT`** | `out : REAL` (smoothed depth [cm]) |
| **`{PUBLIC_API}` (7)** | `apiName`, `apiType` (`'sensor'`), `apiClass` (`'distance'`), `apiArea`, `apiIcon`, `apiValue` (R), `apiUnits` (`'cm'`) |

---

### `fb_HASensorPressure`
**File**: [`entities/fb_HASensorPressure.ST`](entities/fb_HASensorPressure.ST) · **Requires**: `StdLib` (`TON`) · **HA Entities**: `sensor` (`bar`, `pressure`)

Hydraulic/water pressure sensor with built-in 100 ms-clocked 1st-order EMA low-pass filtering.

| Section | Variables |
|---|---|
| **`VAR_INPUT`** | `in : REAL` · `filterTime : TIME := T#5s` (`T#0s` disables filter) · `name : STRING[48]` · `area : STRING[32] := ''` · `icon : STRING[32] := ''` |
| **`VAR_OUTPUT`** | `out : REAL` (smoothed pressure [bar]) |
| **`{PUBLIC_API}` (7)** | `apiName`, `apiType` (`'sensor'`), `apiClass` (`'pressure'`), `apiArea`, `apiIcon`, `apiValue` (R), `apiUnits` (`'bar'`) |

---

## System & Alarm Metadata

### `fb_HAManifest`
**File**: [`entities/fb_HAManifest.ST`](entities/fb_HAManifest.ST) · **Requires**: `FileLib` (`FileOpen`, `FileSize`, `FileSetPos`, `FileRead`, `FileClose`, `GetLastErr`) · **HA Entities**: None (internal authenticated discovery server)

Password-protected, unlimited-size `TecoApi.pub` manifest server. Overcomes the CP-2000 `GetList` empty-response limit **without** copying `TecoApi.pub` into the unauthenticated `//WWW/` directory. Reads `TecoApi.pub` directly from PLC flash in 3,840-byte pure-ASCII pages (`16 x STRING[240]`, mapping `LF` → `'|'`) on boot and whenever Home Assistant writes a new `apiReqPage` index, closing the file handle immediately after each page read (zero continuous scan overhead). The PLC block indexes up to 65,534 pages, while the HA client enforces a 256-page (~983 KB) safety ceiling — well above Tecomat's hard 128 KB `TecoApi.pub` cap (`500.011`).

> **Recommended instance name**: declare `haManifest : fb_HAManifest;` in `prgMain` and call `haManifest();` unconditionally so Home Assistant auto-discovers it at `Main.haManifest` during Step 1 setup and automatically reloads entities whenever `userProg.stamp` changes after a PLC upload.

#### `VAR_INPUT`
| Variable | Type | Default | Description |
|---|---|---|---|
| `fileName` | `STRING[80]` | `'TecoApi.pub'` | Path to `TecoApi.pub` in PLC flash. When left at default `'TecoApi.pub'`, automatically falls back to `'/TecoApi.pub'`, `'//TecoApi.pub'`, `'TECOAPI.PUB'`, and `'/TECOAPI.PUB'` (supporting both Foxtrot 2 UBIFS and legacy FAT SD cards). |
| `reload` | `BOOL R_EDGE` | `false` | Optional rising edge to re-read file metadata and reload page `0`. |

#### `VAR_OUTPUT`
| Variable | Type | Description |
|---|---|---|
| `ready` | `BOOL` | `TRUE` once `TecoApi.pub` was read and page `0` is loaded. |
| `error` | `BOOL` | `TRUE` if `TecoApi.pub` could not be opened or is empty. |
| `lastErr` | `UDINT` | Last `FileLib` error code from `GetLastErr()` (`0` = OK). |
| `pubFileSize` | `UDINT` | Total `TecoApi.pub` file size in bytes. |
| `totalPages` | `UINT` | Total number of 3,840-byte pages. |
| `loadedPage` | `UINT` | Page index currently loaded in `apiChunks` (`65535` = none). |

#### `{PUBLIC_API}` Variables (25: 9 scalars + 16-element string array)
| Variable | Type | Access | Description / HA Mapping |
|---|---|---|---|
| `apiType` | `STRING[16]` | R | Fixed `'manifest'` (identifies block to HA; skipped by entity discovery). |
| `apiFileSize` | `UDINT` | R | Total `TecoApi.pub` bytes. |
| `apiPageSize` | `UINT` | R | Fixed `3840` bytes per page (`16 x 240`). |
| `apiTotalPages` | `UINT` | R | Total pages available (`0` if file could not be opened). |
| `apiReqPage` | `UINT` | R/W | Page index requested by HA via `PutObject`. |
| `apiLoadedPage` | `UINT` | R | Page index currently populated in `apiChunks` (`65535` = unloaded). |
| `apiError` | `BOOL` | R | `TRUE` if `TecoApi.pub` could not be opened (surfaced as an actionable HA setup hint). |
| `apiLastErr` | `UDINT` | R | Last `FileLib` error code (`0` = OK); shown in HA diagnostic hints when `apiError` is `TRUE`. |
| `apiReload` | `BOOL` | Pulse W | Self-clearing pulse to force re-reading file metadata & page `0` without restarting the PLC. |
| `apiChunks` | `ARRAY[0..15] OF STRING[240]` | R | Pure-ASCII slice of `TecoApi.pub` for `apiLoadedPage` (`'|'` = newline `LF`). |

---

## Additional Hardware-Specific Wrappers (`hardware/`)

> **Minimalist Hardware Wrapper Pattern:** CIB hardware wrappers (`fb_HACHC0201FE`, `fb_HACJC0201B`, `fb_HAJalousieController`, `fb_HACIR0203M`, `fb_HACIT0200S`) only wire `modulein` / `moduleout` and device `name` / `area` without duplicating child FB pins. Configure child options (e.g. `cir.relay1.entityType := 'light';`, `blind.jalousie.upDwTime := T#45s;`) or read child outputs (`cir.button1.click`, `blind.jalousie.posit`) directly via Mosaic ST dot-access. Default child names/areas are populated automatically when blank (`IF child.name = '' THEN ...`), so custom overrides are preserved. When driving an `R_EDGE` child input via dot-access (e.g. `cir.relay1.relayToggle := btn.click;`), assign it unconditionally on every scan so rising/falling edges are always detected.

### `fb_HACJC0201B`
**File**: [`hardware/fb_HACJC0201B.ST`](hardware/fb_HACJC0201B.ST) · **Requires**: `entities/fb_HAJalousie`, `entities/fb_HALocalButton`, CIB `TCIB_C_JC_0201B_IN`/`OUT` · **HA Entities**: Device grouping `cover` + `Block controls` `switch`

Minimalist turnkey wrapper for the Tecomat **C-JC-0201B** blind/jalousie CIB actuator. Reads physical UP (`DI1`) and DOWN (`DI2`) wall buttons through zero-API `fb_HALocalButton` instances (`buttonUp`, `buttonDw`) and drives `moduleout.DOs.DO1u` / `DO1d` via `jalousie` (`fb_HAJalousie`). Configure `upDwTime`, `rotTime`, `class`, `block`, or central commands directly on `myBlind.jalousie.*`.

| Section | Variables |
|---|---|
| **`VAR_INPUT`** | `name : STRING[48]` · `area : STRING[32] := ''` · `modulein : TCIB_C_JC_0201B_IN` |
| **`VAR_OUTPUT`** | `moduleout : TCIB_C_JC_0201B_OUT` |
| **Child Sub-FBs (dot-access)** | `jalousie` (`fb_HAJalousie`), `buttonUp` (`fb_HALocalButton`, `DI1`), `buttonDw` (`fb_HALocalButton`, `DI2`) |
| **`{PUBLIC_API}`** | `apiName`, `apiArea` + nested `jalousie.*` (15 vars from `fb_HAJalousie`; `0` vars from local buttons) |

---

### `fb_HAJalousieController`
**File**: [`hardware/fb_HAJalousieController.ST`](hardware/fb_HAJalousieController.ST) · **Requires**: `entities/fb_HAJalousie`, CIB `TCIB_C_JC_0201B_OUT` · **HA Entities**: Device grouping `cover` + `Block controls` `switch`

Minimalist multi-switch blind controller that ORs up to **3 UP/DOWN wall switch pairs** (`upClick1..3`, `upPress1..3`, `dwClick1..3`, `dwPress1..3`, defaulting to `false` — 100% null-pointer safe, works with both `fb_HALocalButton` and `fb_HAButton`) into a single `jalousie` (`fb_HAJalousie`) and drives `moduleout.DOs.DO1u`/`DO1d`. Configure `upDwTime`, `rotTime`, `class`, `block`, or read `outUp`/`outDw`/`posit` directly on `myBlind.jalousie.*`.

| Section | Variables |
|---|---|
| **`VAR_INPUT`** | `name : STRING[48]` · `area : STRING[32] := ''` · `upClick1..3`, `upPress1..3`, `dwClick1..3`, `dwPress1..3 : BOOL := false` |
| **`VAR_OUTPUT`** | `moduleout : TCIB_C_JC_0201B_OUT` |
| **Child Sub-FB (dot-access)** | `jalousie` (`fb_HAJalousie`) |
| **`{PUBLIC_API}`** | `apiName`, `apiArea` + nested `jalousie.*` (`fb_HAJalousie`) |

---

### `fb_HACIR0203M`
**File**: [`hardware/fb_HACIR0203M.ST`](hardware/fb_HACIR0203M.ST) · **Requires**: `entities/fb_HAButton`, `entities/fb_HARelay`, CIB `TCIB_C_IR_0203M_IN`/`OUT` · **HA Entities**: Single HA device with 2 button `event`s (+ optional triggers) and 2 `switch`/`light` relays (+ pulse controls)

Minimalist wrapper for the Tecomat **C-IR-0203M** universal I/O module (2× DI, 2× relay DO, 2× AI, 1× AO). Maps `DI1`/`DI2` to `button1`/`button2` (`fb_HAButton`) and `relay1`/`relay2` (`fb_HARelay`) to `DO1`/`DO2`, passes through `ai1`/`ai2` + validity flags, and writes `ao1` to `moduleout.AO1`. Configure child names, types (`'light'`), pulse timers, or relay triggers directly on `myCIR.button1.*`, `myCIR.button2.*`, `myCIR.relay1.*`, `myCIR.relay2.*`.

| Section | Variables |
|---|---|
| **`VAR_INPUT`** | `name : STRING[48]` · `area : STRING[32] := ''` · `modulein : TCIB_C_IR_0203M_IN` · `ao1 : REAL := 0.0` |
| **`VAR_OUTPUT`** | `moduleout : TCIB_C_IR_0203M_OUT` · `ai1`, `ai2 : REAL` · `ai1Valid`, `ai2Valid : BOOL` |
| **Child Sub-FBs (dot-access)** | `button1` (`DI1`), `button2` (`DI2`), `relay1` (`DO1`), `relay2` (`DO2`) |
| **`{PUBLIC_API}`** | `apiName`, `apiArea` + nested `button1.*`, `button2.*`, `relay1.*`, `relay2.*` |

---

### `fb_HACIT0200S`
**File**: [`hardware/fb_HACIT0200S.ST`](hardware/fb_HACIT0200S.ST) · **Requires**: `entities/fb_HAButton`, CIB `TCIB_C_IT_0200S_IN` · **HA Entities**: Single HA device with button 1 (`DI1`) & button 2 (`DI2`) `event`s (+ optional virtual triggers)

Minimalist wrapper for the Tecomat **C-IT-0200S** 2-input wall switch & analog input module. Exposes `button1` (`DI1`) and `button2` (`DI2`) under one HA device and passes through `ai1`/`ai2` + validity flags for optional external `fb_HASensorTemp` / `fb_HASensor` wiring. Read clicks/presses or set custom names directly on `myCIT.button1.*` / `myCIT.button2.*`.

| Section | Variables |
|---|---|
| **`VAR_INPUT`** | `name : STRING[48]` · `area : STRING[32] := ''` · `modulein : TCIB_C_IT_0200S_IN` |
| **`VAR_OUTPUT`** | `ai1`, `ai2 : REAL` · `ai1Valid`, `ai2Valid : BOOL` |
| **Child Sub-FBs (dot-access)** | `button1` (`DI1`), `button2` (`DI2`) |
| **`{PUBLIC_API}`** | `apiName`, `apiArea` + nested `button1.*`, `button2.*` |

---

### `fb_HAJablotron`
**File**: [`hardware/fb_HAJablotron.ST`](hardware/fb_HAJablotron.ST) · **Requires**: `JablotronLib` (`fbJablotron107`, `T_JAB107_SYSTEM_DATA`) · **HA Entities**: `alarm_control_panel` (up to 5 sections), `switch` (up to 7 PGs), `binary_sensor` (Fire/Flood/Intruder/Panic/Fault + up to 5 configurable door/gate peripherals)

Complete, universal Jablotron **JA-107K** alarm panel wrapper with built-in Home Assistant metadata. Supports Arm Away (`set`), Arm Home / Partial (`setp`), Disarm (`unset`), custom names & enable flags for 5 sections and 7 PGs, universal flood inputs (`section1..5FloodIn`), 5 configurable perimeter sensors mapped by peripheral index (`perf1..5Idx` in `1..239`, `0` = disabled), and full `prfState[0..239]` output for arbitrary extra peripherals.

#### `VAR_INPUT`
| Variables | Type | Default | Description |
|---|---|---|---|
| `name`, `area` | `STRING[48]` / `STRING[32]` | `'Alarm'` / `''` | HA alarm device display name and `suggested_area`. |
| `channelCode` | `UINT` | — | Serial channel code for Jablotron (e.g. `CH2_uni`). |
| `userCode` | `STRING[8]` | `''` | Jablotron user/master code (e.g. `'1234'` or `'1*1234'`). |
| `section{1..5}Name`, `Enabled` | `STRING[32]`, `BOOL` | `'Section N'`, `true` | HA name and visibility toggle for each section. |
| `section{1..5}Arm`, `ArmPart`, `Disarm` | `BOOL R_EDGE` | `false` | Local PLC triggers for full arm, partial arm, and disarm. |
| `section{1..5}FloodIn` | `BOOL` | `false` | Optional flood detector signal for each section (wire from `prfState[idx]` or PLC inputs). |
| `PG{1..7}Name`, `Enabled` | `STRING[32]`, `BOOL` | `'PG N'`, `true` | HA name and visibility toggle for each PG switch. |
| `PG{1..7}On`, `Off` | `BOOL R_EDGE` | `false` | Local PLC triggers for each PG output. |
| `perf{1..5}Idx` | `USINT` | `0` | Jablotron peripheral index (`1..239`; `0` = disabled in HA). |
| `perf{1..5}Name`, `Class` | `STRING[32]`, `STRING[16]` | `''`, `'door'` | HA sensor display name and binary_sensor class (`'door'`, `'garage_door'`, `'window'`, `'opening'`). |

#### `VAR_OUTPUT`
- Communication & raw peripherals: `comOk`, `commErr : BOOL`, `errTxt : STRING[80]`, `prfState : ARRAY[0..239] OF BOOL`.
- Section states (`section{1..5}Off`, `Blocked`, `Service`, `Ready`, `ArmedPart`, `Armed`, `Maintenance`, `IntWarning`, `ExtWarning`, `FireAlarm`, `IntruderAlarm`, `PanicAlarm`, `FloodAlarm`).
- PG states (`PG{1..7}Status`) and mapped peripherals (`perf{1..5}Open`).

#### `{PUBLIC_API}` Variables (150)
- Metadata & link health: `apiName`, `apiType` (`'alarm'`), `apiArea`, `apiComOk` (R — marks all operational Jablotron alarm panels, safety sensors, peripherals, and PG switches `Unavailable` while driving the `Panel communication` diagnostic sensor if RS-485 drops or the 4-hour `TXF 689 14` license expires), `apiCommErr` (R — `Communication error` diagnostic sensor), `apiSection{1..5}Name`/`Enabled`, `apiPG{1..7}Name`/`Enabled`, `apiPerf{1..5}Name`/`Class`/`Enabled`.
- Pulse commands: `apiSection{1..5}Arm`, `ArmPart` (unlocks `ARM_HOME`), `Disarm`, `apiPG{1..7}On`, `Off`.
- Telemetry: `apiSection{1..5}*` status & safety flags, `apiPG{1..7}Status`, `apiPerf{1..5}Open` (legacy `apiPerfMainDoorOpen`-style booleans are also supported by `discovery.py`).

> **Notes (TXV 003 86)**:
> - Jablotron `JA-121T` refreshes peripheral (`prfState` / `perf1..5Open`) states every **10 seconds**.
> - `JablotronLib` requires the Tecomat **`TXF 689 14 AP JABLOTRON LICENCE`** profile on the PLC (without it, communication stops after 4 hours; `apiComOk` immediately flags this in Home Assistant).
> - Because `fb_HAJablotron` exposes 150 `{PUBLIC_API}` variables (~11 KB in `TecoApi.pub`, polled on the fast tier), enabling `UNFORMATTED_API_JSON := true;` (`%S355.4` on Foxtrot 2 FW v7.6+) cuts its HTTP payload size by ~35%. On 128-variable Foxtrot `CP-1xxx` / `TC700` PLCs, the integration automatically fetches `fb_HAJablotron` via batched leaf paths whenever `TecoApi.pub` / `fb_HAManifest` discovery is used.
