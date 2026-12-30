<p align="center">
  <img src="https://raw.githubusercontent.com/hubiktomas/TecoApi-HA/master/custom_components/tecoapi/brand/icon.png" alt="TecoApi for Home Assistant" width="112" height="112">
</p>

<h1 align="center">TecoApi for Home Assistant (Tecomat Foxtrot &amp; TC700 PLC)</h1>

<p align="center">
  <a href="https://github.com/hubiktomas/TecoApi-HA/actions/workflows/validate.yml"><img src="https://github.com/hubiktomas/TecoApi-HA/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <a href="https://www.home-assistant.io/"><img src="https://img.shields.io/badge/Home%20Assistant-2024.12%2B-41BDF5.svg" alt="Home Assistant"></a>
  <a href="https://github.com/hubiktomas/TecoApi-HA/blob/master/LICENSE"><img src="https://img.shields.io/badge/License-AGPL_v3-blue.svg" alt="License: AGPL v3"></a>
</p>

Modern, **100% local, zero-dependency Home Assistant HACS Custom Integration** for **Teco Tecomat Foxtrot** (Foxtrot 1 `CP-1xxx`, Foxtrot 2 `CP-2000` / `CP-2xxx`) and **TC700** (`CP-7004` / `CP-7007`) PLCs over the native **TecoApi** HTTP/JSON REST interface (Tecomat spec **`TXV 005 37`**, tested on **CP-2000 / TecoApi v1.0.2**), bundled with a universal **Mosaic Structured Text (`.ST`) class library** ([`plc_library/`](plc_library/README.md)) for **CIB bus** modules (`C-RC-0003R`, `C-IR-0203M`, `C-IT-0200S`, `C-JC-0201B`, `C-HC-0201FE`), blinds/jalousies, underfloor heating & heat-pump flow management, and **Jablotron JA-100** alarm panels.

> *Independent open-source community project — not affiliated with or endorsed by Teco a.s.*

---

## Table of Contents

- [Architecture & Key Features](#architecture--key-features)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Setup & Configuration](#setup--configuration)
- [Options](#options)
- [Updating After PLC Changes (Reconfigure & Reauth)](#updating-after-plc-changes-reconfigure--reauth)
- [Supported Platforms & Auto-Discovery](#supported-platforms--auto-discovery)
- [Home Assistant Actions (Services)](#home-assistant-actions-services)
- [Automation & Dashboard Snippets](#automation--dashboard-snippets)
- [Companion Mosaic ST Library](#companion-mosaic-st-library)
- [Edge Cases, Error Codes & Troubleshooting](#edge-cases-error-codes--troubleshooting)
- [Security Best Practices & Limitations](#security-best-practices--limitations)
- [Development & Testing](#development--testing)
- [Related Keywords & Ecosystem](#related-keywords--ecosystem)
- [License](#license)

---

## Architecture & Key Features

```mermaid
flowchart LR
  HA["Home Assistant\n11 Platforms + 4 Actions\nClimate · Light · Switch · Cover\nValve · Alarm · Sensor · Event"] --> Fast["Fast Coordinator (2 s)\nLights, Switches, Covers,\nPIR, Alarm, Buttons"]
  HA --> Slow["Slow Coordinator (15 s)\nClimate, Valves, Sensors,\nHeating Manager, GetInfo"]
  Fast --> Client["TecoApiClient (Pure aiohttp)\n&-batched GetObject · Leaf Fallback\nWrite Priority · Basic / Digest"]
  Slow --> Client
  Client <-->|"HTTP / HTTPS JSON\nTXV 005 37"| PLC["Tecomat Foxtrot / TC700\nTecoApi Web Server\n{PUBLIC_API} Variables"]
```

- **Zero External Python Dependencies (`requirements: []`)**: Uses Home Assistant's built-in `aiohttp` session directly with full **Basic** and **RFC 2617 Digest** (`auth` & `auth-int`, nonce reuse, automatic `401.020` stale-nonce retry, exact wire-URI signing) authentication.
- **Fast, PLC-Friendly Batched Polling**:
  - Packs multiple objects into `&`-delimited `GetObject` requests (`GET /TecoApi/GetObject?obj1&obj2&...`), respecting both the PLC variable cap (`413.004`: `128` on CP-1xxx/TC700, `256` or `512` on CP-2xxx — automatically learned and adapted on overflow) and the 256-character query string limit (`400.007`).
  - Keeps flat oversized typed blocks (such as 150-variable `fb_HAJablotron` on 128-variable CP-1xxx/TC700 PLCs) intact and fetches them via cached leaf batches automatically; quarantines missing/renamed objects (`400.005`) for 5 minutes with automatic recovery.
  - **Write priority + race-safe optimistic UI**: user commands preempt background polls, update the UI immediately, prevent stale in-flight polls from overwriting fresh writes, and run a targeted verification read ~200 ms later.
  - Fully **TXV 005 37 compliant writes & tolerant decoding**: nested JSON `PutObject` (avoids 64-char key limit `400.008`), full-precision fixed-point decimals (avoids scientific notation `400.009`), strict integer typing for `UINT`/`USINT` (`400.015`), `SetObject` with literal brackets and `%2B` encoding for array elements, and UTF-8 / Windows-1250 response decoding.
- **Works With or Without `plc_library/`**: Automatically classifies rich `fb_HA*` blocks *and* plain generic `{PUBLIC_API}` structs, arrays, and scalar variables.
- **100% UI-Configured & Localized**: Full Config Flow, Options Flow, Reconfigure Flow, Reauth Flow, redacted Diagnostics, hardware-stable MAC/serial entity `unique_id`s, **English** & **Czech** translations, and local brand icons (`brand/icon.png` & `brand/icon@2x.png`, rendered natively by Home Assistant 2026.3+).

---

## Prerequisites

| Requirement | Details |
|---|---|
| **Home Assistant Core** | **2024.12.0** or newer (Python 3.12+; local integration brand icon renders natively on HA 2026.3+). |
| **HACS** *(recommended)* | One-click install & updates via Custom Repositories (manual copy into `custom_components/tecoapi` also works). |
| **Teco Mosaic IDE & WebMaker** | **Mosaic v2018.1+** with WebMaker enabled (at least one WebMaker page and a TecoApi user/password in `User administration` / `PSW.TXT`), at least one `{PUBLIC_API}` variable, and **Export files** + **Sending files to PLC** + **Auto send newer files to PLC** enabled in Project Properties. *(Recommended on Foxtrot 2 FW v7.6+ / `SysLib` v5.3+: set `UNFORMATTED_API_JSON := true;` (`%S355.4`) in `prgMain.ST` to cut HTTP JSON size by ~30–40%.)* |
| **Local Network Access** | Home Assistant must reach the PLC over local LAN/VLAN on HTTP (`80`) or HTTPS (`443`). Verify connectivity first with `curl http://<PLC_IP>/TecoApi/GetInfo` (add `-u <user>:<pass> --digest` if protected). |

### Supported Tecomat PLC Hardware & Firmware

| PLC Family | Supported Models | Firmware & Hardware Requirements | `GetObject` Limit | Recommended HA Batch Setting |
|---|---|---|---|---|
| **Tecomat Foxtrot 2** | All `CP-2xxx` central units (e.g. `CP-2000`; developed against `F2x CP2000I v2.6.082` / `TecoApi v1.0.2`) | Native TecoApi | `256` or `512` vars *(depends on firmware; auto-detected)* | `250` *(default; raise up to `512` on newer FW)* |
| **Tecomat Foxtrot 1** | All `CP-1xxx` central units | Firmware **v10.4+** with TecoApi enabled **and SD card installed** | `128` vars | `100` *(auto-adapts or set in Options)* |
| **Tecomat TC700** | `CP-7004`, `CP-7007` | Firmware **v10.4+** with TecoApi enabled **and SD card installed** | `128` vars | `100` *(auto-adapts or set in Options)* |

Protocol reference: Tecomat documentation **TXV 005 37** (*TecoApi — API for Tecomat PLC systems*).

### Optional Mosaic Libraries *(only if using [`plc_library/`](plc_library/README.md))*

| Tecomat Library / Tool | Spec | Needed For |
|---|---|---|
| `FileLib` | TXV 003 41 | [`fb_HAManifest.ST`](plc_library/entities/fb_HAManifest.ST) (unlimited-size, password-protected auto-discovery when `GetList` overflows) |
| `iControlLib` | TXV 003 59 | [`fb_HAJalousie.ST`](plc_library/entities/fb_HAJalousie.ST), [`fb_HAJalousieController.ST`](plc_library/hardware/fb_HAJalousieController.ST), [`fb_HACJC0201B.ST`](plc_library/hardware/fb_HACJC0201B.ST) |
| **Mosaic IOConfigurator** *(built-in)* | — | CIB hardware wrappers (`C-RC-0003R`, `C-IR-0203M`, `C-IT-0200S`, `C-HC-0201FE`, `C-JC-0201B`) — generates `TCIB_*_IN/OUT` structs automatically |
| `JablotronLib` + **`TXF 689 14`** license | TXV 003 86 | [`fb_HAJablotron.ST`](plc_library/hardware/fb_HAJablotron.ST) (without the `TXF 689 14` profile, Foxtrot stops Jablotron communication after 4 hours) |

---

## Installation

### Option 1: Via HACS (Recommended)
1. In Home Assistant, open **HACS → ⋮ (top right) → Custom repositories**.
2. Add `https://github.com/hubiktomas/TecoApi-HA` with category **Integration**.
3. Search for **TecoApi**, click **Download**, and restart Home Assistant.

### Option 2: Manual Installation
1. Download the latest release archive from GitHub Releases.
2. Copy `custom_components/tecoapi` into `<config>/custom_components/tecoapi`.
3. Restart Home Assistant.

---

## Setup & Configuration

1. Go to **Settings → Devices & Services → Add Integration** and search for **TecoApi**.
2. **Step 1 — Connection**:
   - **PLC IP address or TecoApi URL**: enter a bare IP (`192.168.1.100`), hostname (`plc.local`), or full URL (`http://192.168.1.100/TecoApi/`).
   - **Username & Password**: credentials configured for TecoApi in Mosaic WebMaker.
   - **Authentication method**: defaults to **Digest (recommended)** (password never sent in plaintext); switch to **Basic** if your WebMaker configuration requires Basic auth.
   - **Verify SSL certificate**: defaults to **On** (applies to `https://` connections; disable only when connecting over HTTPS with a self-signed certificate).
   - **HTTP timeout**: default `5.0 s`.
3. **Step 2 — Object Discovery** *(automatic when `GetList` or `fb_HAManifest` is present)*:
   - **Automatic via `GetList`**: If the PLC's `GetList` endpoint returns your `{PUBLIC_API}` variables, setup completes immediately in Step 1.
   - **Automatic via `fb_HAManifest` (Unlimited Objects, Password-Protected)**: On large CP-2000 projects where `GetList` returns empty, add [`fb_HAManifest.ST`](plc_library/entities/fb_HAManifest.ST) (`haManifest : fb_HAManifest; haManifest();`) to `prgMain.ST`. Step 1 automatically fetches the full `TecoApi.pub` in paginated 3,840-byte chunks over normal authenticated TecoApi (**no** unauthenticated copy in `//WWW/`) and completes with zero file uploads. If you use a custom instance name (e.g. `Main.myManifest`), enter that path in Step 2.
   - **Manual fallback (`TecoApi.pub` upload or object list)**: If neither `GetList` nor `Main.haManifest` is available, Step 2 lets you upload `SendRoot/TecoApi.pub` directly in the UI (UTF-8 or Windows-1250), paste `TecoApi.pub` contents, or enter root object paths manually (one per line).
   - The integration probes a live sample against the PLC to confirm the paths exist before finishing setup.

---

## Options

Open **Settings → Devices & Services → TecoApi → Configure** anytime to tune runtime behavior (changes reload the integration automatically):

| Option | Default | Range | Description |
|---|---:|---|---|
| **Fast poll interval** | `2 s` | `1–60 s` | Polling interval for interactive & security objects (lights, switches, covers, water valves, PIR motion, alarm, buttons). |
| **Slow poll interval** | `15 s` | `5–300 s` | Polling interval for telemetry & HVAC (temperatures, humidity, pressure, heating valves, Heating Manager, `GetInfo` diagnostics). |
| **Max leaf variables per GetObject batch** | `250` | `50–512` | Upper bound per batched HTTP request (CP-2xxx limit is `256` or `512` depending on firmware; CP-1xxx/TC700 is `128`). Auto-splits and remembers lower PLC caps at runtime. |
| **Create button Event entities** | `On` | `On / Off` | Creates HA `event` entities (`click` / `press`) for `fb_HAButton` objects using wrap-safe `USINT` counters (with PLC-reboot false-event suppression). |
| **Create virtual Click / Long press Button triggers** | `On` | `On / Off` | Creates HA `button` entities that pulse `apiClick` / `apiPress` on `fb_HAButton` objects. Works independently of Event entities. |
| **Invert blind/cover position** | `On` | `On / Off` | Maps Tecomat `fb_iJalousie` (`0%` = up/open, `100%` = down/closed) to Home Assistant (`100%` = open, `0%` = closed). |
| **Invert water valve position** | `On` | `On / Off` | Maps `fb_HAWaterValve` (`0%` = open, `100%` = closed) to Home Assistant (`100%` = open, `0%` = closed). |

---

## Updating After PLC Changes (Reconfigure & Reauth)

- **Automatic entity sync (when using `GetList` or `fb_HAManifest`)**:
  Whenever you compile and download an updated Mosaic project to your PLC, the slow coordinator detects the changed `userProg.stamp` in `GetInfo` and automatically reloads the integration — pulling the fresh `TecoApi.pub` from `fb_HAManifest` (or `GetList`) and registering newly added entities with zero manual steps.
- **Manual update (when using uploaded `TecoApi.pub`)**:
  Go to **Settings → Devices & Services → TecoApi → ⋮ → Reconfigure** and upload the newly compiled `SendRoot/TecoApi.pub` (leave the password blank to keep your existing password). If you later add `Main.haManifest` (or trim your project so `GetList` succeeds), submitting Reconfigure without a file automatically upgrades to automatic discovery. Existing entity history and dashboards are preserved.
- **Changed WebMaker credentials?**
  When the PLC returns HTTP `401` / `403.022`, Home Assistant automatically triggers a **Re-authenticate** repair notification to update your username/password (validated with a single `GetInfo` probe).

---

## Supported Platforms & Auto-Discovery

The integration inspects the JSON structure returned by `GetObject` and maps objects automatically across **11 platforms**. Optional PLC metadata fields (`apiName`, `apiArea`, `apiIcon`, `apiClass`, `apiUnits`, `apiPrecision`, `apiStateClass`, `apiMinTemp`, `apiMaxTemp`) enrich entities out of the box — including automatic room assignment (`suggested_area`).

| HA Platform | Matched PLC Blocks / Patterns | Key Capabilities |
|---|---|---|
| **`climate`** | `fb_HACRC0003R` (room controller with `roomTemp` + `roomHumidity` + `apiSetTemp`) | Current temp & humidity, `floor_temperature` attribute, min/max bounds from PLC, `HEAT`/`OFF` mode (`apiHvacMode`), `heating`/`idle`/`off` action (`apiHeatingActive`), atomic `temperature` + `hvac_mode` updates. |
| **`light`** | `fb_HALight`, or `fb_HARelay` with `apiType := 'light'` | On/Off pulse commands, optimistic updates, optional `Auto-off timer` or `Pulse duration` config `number` + `Run timed pulse` `button`. |
| **`switch`** | `fb_HARelay`, alarm PG outputs, cover `apiBlockLatched`, `apiHeatingSeason` | Pulse or latched switching, `outlet`/`switch` device classes, optional `Pulse duration` + `Run timed pulse` button. |
| **`cover`** | `fb_HAJalousie` (`apiType := 'cover'`) | Open, Close, Stop, slat tilt step (`apiRotUp`/`apiRotDw`), closed-loop position slider (`apiSetPosition`), `Block controls` switch (`apiBlockLatched`), device classes (`blind`, `window`, `awning`, `shutter`, etc.). |
| **`valve`** | `fb_HAWaterValve` (`apiClass := 'water'`) and `fb_HAValve` / `fb_HACHC0201FE` (`apiClass := 'heating'`) | Water shutoff valves (`OPEN`, `CLOSE`, `STOP`, position) and 0–100% proportional heating actuators (+ internal temp sensor & running diagnostic). |
| **`alarm_control_panel`** | [`fb_HAJablotron`](plc_library/hardware/fb_HAJablotron.ST) or any custom alarm block (`apiSection1Armed` / `apiPG1Status` / `apiType := 'alarm'`) | Arm Away, Arm Home (`apiSectionXArmPart`), Disarm, custom section & PG names, consolidated Fire/Flood/Intruder/Panic/Fault sensors, configurable `apiPerf*` door/gate sensors, and full `apiComOk` bus-loss availability gating. |
| **`sensor`** | `fb_HASensor*`, `fb_HAHeatingManager`, generic scalars, and **7 PLC Hub Diagnostics** from `GetInfo` | Temperature (`°C`), humidity (`%`), illuminance (`lx`), pressure (`bar`), distance (`cm`), Energy Dashboard `power`/`energy`/`voltage`/`current`/`frequency`, Heating Manager open area % & active zones, plus PLC mode, uptime, user program, Code/R/Retain memory %, and free internal storage. |
| **`binary_sensor`** | `fb_HASensorPir`, `fb_HASensorLight` (`below threshold`), `fb_HAValve.apiRun`, `fb_HAHeatingManager` (`bypass`/`exercise`), alarm safety/doors, generic bools | Motion, door, garage door, smoke, moisture, safety, problem, running, connectivity, and custom binary flags. |
| **`event`** | `fb_HAButton` (`apiType := 'event'`) | `click` and `press` events with wrap-safe `USINT` counter delta (`count`, `delta`) and PLC reboot / outage suppression. |
| **`button`** | `fb_HARelay.apiTriggerPulse`, `fb_HAButton.apiClick` / `apiPress` | Stateless PLC pulse triggers (`Run timed pulse`, virtual `Click` & `Long press`). |
| **`number`** | `apiSetTemp`, `apiRoomCO2`, `apiMinOpenAreaPct`, `apiTimeLimitSec`, `apiPulseTimeSec`, `apiOffset`, `apiMinLevel`, `apiDelaySec` | Direct dashboard & automation numeric control with strict `int` serialization for `UINT`/`USINT` variables. |

> **Plain `{PUBLIC_API}` fallback**: Any standalone `BOOL` becomes a `binary_sensor`, and any standalone number/string (including nested structs and arrays) becomes a `sensor` — no wrapper function blocks required.

---

## Home Assistant Actions (Services)

Four domain actions are registered at integration startup and available in **Developer Tools → Actions** and automations *(omit `entry_id` when you have only one PLC; when multiple PLCs are configured, select the target `entry_id` via the config entry picker)*:

| Action | Description |
|---|---|
| `tecoapi.get_object` | Read any `{PUBLIC_API}` variable or struct directly from the PLC and return `{"object", "value"}` via `response_variable`. |
| `tecoapi.put_object` | Write a scalar value (boolean, finite number, or ASCII string up to 255 characters) to any `{PUBLIC_API}` variable (uses nested `PutObject` JSON, or `SetObject` automatically for indexed array elements like `Main.arr[2]`; rejects `null`, containers, non-finite floats, and non-ASCII strings). |
| `tecoapi.pulse_object` | Write `true` to a self-resetting PLC command boolean (e.g. `apiLightToggle`, `apiUp`, `apiTriggerPulse`). |
| `tecoapi.refresh` | Immediately refresh both fast and slow polling coordinators. |

---

## Automation & Dashboard Snippets

### 1. Trigger an Automation on Wall Button Short Click or Long Press (`fb_HAButton`)
```yaml
alias: Living room wall switch actions
triggers:
  - trigger: state
    entity_id: event.living_wall_button_event
    attribute: event_type
actions:
  - choose:
      - conditions:
          - condition: state
            entity_id: event.living_wall_button_event
            attribute: event_type
            state: click
        sequence:
          - action: light.toggle
            target:
              entity_id: light.living_ceiling
      - conditions:
          - condition: state
            entity_id: event.living_wall_button_event
            attribute: event_type
            state: press
        sequence:
          - action: cover.close_cover
            target:
              area_id: livingroom
```

### 2. Display an External Home Assistant CO₂ Sensor on a `C-RC-0003R` Wall LCD
```yaml
alias: Sync livingroom CO2 to Tecomat wall display
triggers:
  - trigger: state
    entity_id: sensor.livingroom_co2
actions:
  - action: number.set_value
    target:
      entity_id: number.livingroom_room_co2_display
    data:
      value: "{{ states('sensor.livingroom_co2') | float(400) | round(0) }}"
```

### 3. PLC-Safe Timed Irrigation (Auto-Stops Inside PLC Even if HA Goes Offline)
```yaml
alias: Morning lawn irrigation (15 min PLC safety timer)
triggers:
  - trigger: time
    at: "06:00:00"
actions:
  - action: number.set_value
    target:
      entity_id: number.lawn_irrigation_pulse_duration
    data:
      value: 900
  - action: button.press
    target:
      entity_id: button.lawn_irrigation_run_timed_pulse
```

### 4. Instant Alert on Jablotron Fire / Flood / Communication Loss
```yaml
alias: Critical alarm or panel communication alert
triggers:
  - trigger: state
    entity_id:
      - binary_sensor.home_alarm_fire_alarm
      - binary_sensor.home_alarm_flood_alarm
      - binary_sensor.home_alarm_intruder_alarm
    to: "on"
  - trigger: state
    entity_id: binary_sensor.home_alarm_panel_communication
    to: "off"
    for:
      seconds: 30
actions:
  - action: notify.mobile_app_phone
    data:
      title: "PLC Alarm Alert"
      message: "{{ trigger.to_state.name }} changed to {{ trigger.to_state.state }}!"
```

### 5. Direct PLC Read, Write & Pulse Actions (`get_object` / `put_object` / `pulse_object`)
```yaml
sequence:
  - action: tecoapi.get_object
    data:
      object: Main.heatingManager.apiOpenAreaPct
    response_variable: plc_area
  - action: tecoapi.put_object
    data:
      object: Main.crcLivingroom.apiRoomCO2
      value: 650
  - action: tecoapi.pulse_object
    data:
      object: Main.lightLivingroom.apiLightToggle
  - action: persistent_notification.create
    data:
      message: "Current open heating floor area: {{ plc_area.value }}%"
```

### 6. Ready-to-Paste Lovelace Dashboard Card
```yaml
type: vertical-stack
cards:
  - type: thermostat
    entity: climate.livingroom_thermostat
  - type: horizontal-stack
    cards:
      - type: gauge
        entity: sensor.heating_manager_open_floor_area
        name: Open Heating Area
        min: 0
        max: 100
      - type: gauge
        entity: sensor.tecomat_cp2000_code_memory_used
        name: PLC Code RAM
        min: 0
        max: 100
        severity:
          green: 0
          yellow: 75
          red: 90
  - type: entities
    title: Tecomat PLC & Home Controls
    entities:
      - entity: switch.heating_manager_heating_season
      - entity: binary_sensor.heating_manager_heat_pump_bypass_active
      - entity: light.living_light
      - entity: cover.living_blind
      - entity: alarm_control_panel.home_alarm_house
      - entity: binary_sensor.home_alarm_panel_communication
      - entity: sensor.tecomat_cp2000_plc_mode
      - entity: sensor.tecomat_cp2000_plc_uptime
```

---

## Companion Mosaic ST Library

Ready-to-import, pure-ASCII Mosaic Structured Text (`.ST`) classes organized in a clean **two-layer architecture** ([`plc_library/`](plc_library/README.md)):
- **`plc_library/entities/`** (17 hardware-agnostic HA entity & system blocks: lights, relays, buttons, covers, valves, sensors, room heating, Heating Manager, and `fb_HAManifest`).
- **`plc_library/hardware/`** (7 Tecomat CIB & alarm panel wrappers built on top of `entities/`: `C-HC-0201F-E`, `C-IR-0203M`, `C-IT-0200S`, `C-JC-0201B`, `C-RC-0003R`, `JalousieController`, and `Jablotron JA-107K`).

- **[ST Library User Guide (`plc_library/README.md`)](plc_library/README.md)** — How to import `.ST` files into Mosaic, configure WebMaker, use the Shadow-Copy pattern, and stay safely under the 128 KB `TecoApi.pub` limit.
- **[Complete ST Module & Variable Reference (`plc_library/REFERENCE.md`)](plc_library/REFERENCE.md)** — Detailed documentation of all 24 function blocks (`entities/` + `hardware/`), including every `VAR_INPUT`, `VAR_OUTPUT`, and `{PUBLIC_API}` variable.
- **[Complete House Wiring Example (`plc_library/examples/prgMain_complete_example.ST`)](plc_library/examples/prgMain_complete_example.ST)** — `fb_HAManifest`, lights, timed irrigation, blinds, CIB modules, Energy Dashboard meters, and Jablotron.
- **[Equitherm Floor Heating Example (`plc_library/examples/prgMain_heating_example.ST`)](plc_library/examples/prgMain_heating_example.ST)** — Multi-room `C-RC-0003R` + `fb_HARoomHeating` + `fb_HAHeatingManager` + `C-HC-0201F-E`.

---

## Edge Cases, Error Codes & Troubleshooting

- **Download Diagnostics**: Go to **Settings → Devices & Services → TecoApi → ⋮ → Download diagnostics** to inspect poll latency (`last_poll_ms`), batch counts (`last_batch_count`), split counts (`total_batch_splits`), error counts, and entity totals (PLC URL, credentials, MAC, and serial number are automatically redacted).

| Symptom / PLC Error | Cause | How to Fix |
|---|---|---|
| **`GetList` returns empty** (Step 2 appears) | CP-2000 `GetList` response buffer overflow (~1,000+ `{PUBLIC_API}` vars). | **Best**: add [`fb_HAManifest.ST`](plc_library/entities/fb_HAManifest.ST) (`haManifest : fb_HAManifest; haManifest();`) for password-protected unlimited auto-discovery + automatic HA reload on PLC upload. **Fallback**: upload `SendRoot/TecoApi.pub` in Step 2 or **Reconfigure**. |
| **`500.011 Public file is too big`** | `SendRoot/TecoApi.pub` exceeded Tecomat's hard **128 KB** cap. | Replace local blind/display buttons with [`fb_HALocalButton.ST`](plc_library/entities/fb_HALocalButton.ST) (saves 7 vars / ~430 B per button) and use lean [`fb_HAJalousie.ST`](plc_library/entities/fb_HAJalousie.ST). Recompile in Mosaic and verify `SendRoot/TecoApi.pub` < 128 KB. |
| **`Main.haManifest` found, `apiError = TRUE`** | `FileOpen` could not find `TecoApi.pub` in PLC flash. | Enable **Export files** + **Sending files to PLC** in Mosaic Project Manager, download to PLC, and check `Main.haManifest.lastErr` in Mosaic Watch (or upload `TecoApi.pub` manually). |
| **`413.004 Too many variables`** | Batch exceeded PLC limit (`256` or `512` on CP-2xxx depending on FW; `128` on CP-1xxx/TC700). | Integration auto-splits batches, lowers its runtime cap dynamically, and automatically fetches flat oversized structs (e.g. 150-var `fb_HAJablotron` on CP-1xxx) via cached leaf batches when `TecoApi.pub` / `fb_HAManifest` discovery is used. |
| **HTTP `401` / `403.022` (`401.020` / `401.023`)** | Credentials mismatch or Basic vs Digest mismatch in WebMaker. | Verify the TecoApi user/password in WebMaker and switch between **Digest** and **Basic** via **Reconfigure**. |
| **`400.015` on `tecoapi.put_object`** | Float sent to a `UINT`/`USINT`/`INT` PLC variable (e.g. `10.0` instead of `10`). | Pass an integer (`10`) for integer PLC variables. Built-in HA entities enforce strict integer typing automatically. |
| **Renamed a PLC variable** | Old path returns `400.005` (`Variable '...' is not found`). | Healthy batches keep updating (missing path is quarantined for 5 min). With `fb_HAManifest` / `GetList`, HA auto-reloads on the next `userProg.stamp` change; otherwise upload the fresh `TecoApi.pub` via **Reconfigure**. |
| **Jablotron entities go `Unavailable` after 4 h** | Missing Tecomat `TXF 689 14 AP JABLOTRON LICENCE` profile (or RS-485 fault). | Check `binary_sensor.*_panel_communication`, `binary_sensor.*_communication_error`, and `alarm.errTxt` in Mosaic; install the `TXF 689 14` profile for continuous operation (**TXV 003 86 p. 4**). |
| **Reduce HTTP payload size by ~30–40%** | TecoApi pretty-prints JSON by default. | On Foxtrot 2 FW v7.6+ (`SysLib` v5.3+), add `UNFORMATTED_API_JSON := true;` (`%S355.4`) in `prgMain.ST`. |

---

## Security Best Practices & Limitations

1. **Use Digest Authentication & TLS Verification**: New entries default to **Digest** authentication (so your TecoApi password is never transmitted in plaintext over your LAN) and **Verify SSL certificate = On** for `https://` endpoints.
2. **Never Copy `TecoApi.pub` into `//WWW/`**: Foxtrot WebMaker login does **not** protect static files in `//WWW/`. Use [`fb_HAManifest.ST`](plc_library/entities/fb_HAManifest.ST) instead — it serves `TecoApi.pub` strictly behind TecoApi authentication (with a 256-page / ~983 KB client safety cap, well above Tecomat's hard 128 KB `TecoApi.pub` limit).
3. **Network Isolation (VLAN)**: Native TecoApi on port `80` has no TLS encryption. Keep your PLC on a trusted local LAN/VLAN with **no internet port forwarding** (or front it with an HTTPS reverse proxy).
4. **Alarm Panel & Direct PLC Write Actions**: `fb_HAJablotron` stores the Jablotron `userCode` inside the PLC so Home Assistant can arm/disarm without prompting for a PIN on every click, and `tecoapi.put_object` / `tecoapi.pulse_object` allow authorized Home Assistant users and dashboards to write directly to any `{PUBLIC_API}` variable exposed by the PLC. Restrict Home Assistant user/tablet access accordingly and only annotate variables with `{PUBLIC_API}` that Home Assistant is allowed to control.
5. **Known Limitations**:
   - **128 KB `TecoApi.pub` PLC cap (`500.011`)**: Tecomat firmware enforces a hard 128 KB limit on `TecoApi.pub`; use `fb_HALocalButton` for local switches to stay comfortably under the limit.
   - **String write encoding**: Tecomat TecoApi accepts ASCII strings up to 255 characters on writes; non-ASCII strings, `null`, and nested objects/lists are rejected with a validation error.
   - **Local polling model**: TecoApi is HTTP pull-based (`local_polling`); interactive responsiveness relies on the dual-tier coordinator (2 s fast / 15 s slow) plus immediate post-write verification reads.

---

## Development & Testing

Run linting, static ST checks, unit tests, and real `aiohttp` loopback server wire tests (Python 3.12+, no Home Assistant Core installation required):

```bash
pip install ruff aiohttp
ruff check custom_components tests
python -m unittest discover -s tests -v
```

To also run the real Home Assistant Core integration smoke tests locally (Python 3.14+, executed automatically in GitHub Actions):

```bash
pip install pytest-homeassistant-custom-component
pytest tests/test_ha_integration.py -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

---

## Related Keywords & Ecosystem

**Keywords:** `home-assistant`, `hacs`, `tecomat`, `foxtrot`, `foxtrot-2`, `teco`, `tecoapi`, `cp-2000`, `cp-1000`, `cp-1016`, `tc700`, `mosaic`, `structured-text`, `cib`, `webmaker`, `plc`, `smart-home`, `home-automation`, `jablotron`, `ja-100`, `c-rc-0003r`, `c-ir-0203m`, `c-it-0200s`, `c-jc-0201b`, `c-hc-0201fe`, `underfloor-heating`, `jalousie`, `txv-005-37`.

---

## License

Copyright (C) 2026 Tomas Hubik

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see [LICENSE](LICENSE) for full terms.

Any fork, modification, or derivative work (including network/hosted services based on this code) **must remain open-source under the same AGPL-3.0 license** with full source code made freely available to all users. No one may take this code and close it into proprietary software.
