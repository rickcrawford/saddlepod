# SaddlePod

All-in-one cycling motion telemetry pod: road/indoor saddle biomechanics, MTB jump/whip/dropper/surface DSP, barometric climb/descent fusion, action-cam video HUD overlays, and proximity-disarmed parked bike security.

![SaddlePod V1 Split-Pack Cutaway Layout](docs/images/v1-saddle-pack-cutaway.jpg)

SaddlePod combines three cycling hardware categories that normally live in separate silos:
1. **Road & Indoor Rocker-Plate Biomechanics:** 200 Hz bike-frame saddle roll, peak-to-peak sway, gravity-compensated fore-aft pedal lurch, and **Stability Efficiency** (`Watts / Motion Penalty`).
2. **MTB Trail, Jump & Baro-Assisted Dropper Telemetry:** 200 Hz 3D freefall airtime, mid-air whip angle, landing impact G, descent-locked dropper post position/actuation estimation (`1 Hz` barometric vertical speed + IMU stroke integration), and high-pass vertical trail-surface classification (`Smooth`, `Dirt`, `Gravel`, `Washboard`, `Rock/Chunk`).
3. **SRAM-Style Shake-to-Wake & Parked Cafe Security:** Zero power switch — hardware motion-wake (`< 80 ms`) launches fast BLE + `4 Hz` ANT+ pairing when you grab your bike, while walking away arms a two-stage warning chirp + `85 dB` siren with automatic BLE proximity disarming.

---

## What SaddlePod Answers Across Every Bike You Ride

When paired alongside your existing **Power, Cadence, Heart Rate, and GPS** streams (or running completely standalone via `/ride.bin`), one low-cost under-saddle pod answers discipline-specific setup, fit, and performance questions:

| Discipline | Questions Answered Now & via Multi-Sensor Fusion (See [`FUTURE.md`](FUTURE.md)) |
| :--- | :--- |
| **Mountain Bike** | • **Jumps & Style:** Exact hang time (`±5 ms`), mid-air whip angle (`°`), and `90 ms` landing G-out smoothness.<br>• **Suspension & Tires:** High-pass pelvic chatter RMS (`G`) for A/B tire-PSI & damper tuning, pitch-rate shock rebound-packing/bucking detection, and pump-track **"Free Watts"** (`Power = 0 W`).<br>• **Zero-Sensor Dropper & Safety:** Baro-locked dropper post state (`Up`/`Mid`/`Slammed`), `500-drop` seal-service counter, and `> 8G` + horizontal-rest **Crash SOS**. |
| **Gravel Bike** | • **Fastest Tire Pressure:** Finds the **Impedance Breakpoint PSI** where `15–60 Hz` vertical chatter spikes and `Speed / Watt` drops.<br>• **Body Compliance:** **ISO 2631-1 Spine Vibration Dose (`VDV`)** comparing seatposts, inserts, and `40 mm` vs `50 mm` tires.<br>• **Course Recon:** Automatic GPS breakdown across `Smooth`, `Dirt`, `Gravel`, `Washboard`, and `Rock`. |
| **Road & TT** | • **Biomechanical Economy & Fatigue:** **Stability Efficiency (`W/G`)** + **Core (`StabEff`) vs. Cardiac (`Pw:HR`) Decoupling** to see if your core or engine cracked first.<br>• **Studio Bike Fit on Every Ride:** Cadence-locked **Left/Right Pelvic Dip Asymmetry** (`5 mm` saddle-too-high check) + auto posture tagging (`Hoods` / `Drops` / `Aero Tuck` / `Standing`).<br>• **Virtual Wind Tunnel & Descending:** Field **Aero `CdA` & `Crr`** using true shaded under-saddle air density `ρ(P,T)` + `200 Hz` inertial `dv/dt`, plus centripetal-compensated **Corner Lean Angle (`0°–48°`)**. |
| **Indoor Trainer** | • **Rocker-Plate Sprint Coaching:** **Cadence-to-Roll Phase Angle (`Δφ`)** fixing `0°` beginner sprint bounce vs. `180°` natural outdoor counter-rock.<br>• **Zwift / TrainerRoad Analytics:** Standing interval auto-tagging (at `0` GPS speed), dead-spot pedal lurch (`G`), and pain-cave heat-soak drift (`HR/W` per `+1°C`). |

---

## Documentation Guide

| Guide | What It Covers |
| :--- | :--- |
| **[`docs/V1_ESP32_BUILD_GUIDE.md`](docs/V1_ESP32_BUILD_GUIDE.md)** | Step-by-step V1 7-color split-pack wiring, macOS CLI (`arduino-cli`) programming, external `0.66"` OLED & `BOOT` button guide |
| **[`docs/V1_HEADLESS_ESP32_WIRING_GUIDE.md`](docs/V1_HEADLESS_ESP32_WIRING_GUIDE.md)** | Simplified 5-color V1 `ESP32-WROOM-32` headless/silent wiring guide (**no OLED, no buzzer, uncut `MPL3115A2`**) |
| **[`docs/HARDWARE_ROADMAP_AND_BOM.md`](docs/HARDWARE_ROADMAP_AND_BOM.md)** | ANT+ clock (`32.768 kHz ±20 ppm`) & hardware requirements, Shake-to-Wake UX, **V2 Custom 2-Layer CR2032 2-Button PCB (`~$7.15`)** & **V3 `nRF54L15` (`~$4.85`)** BOM + power budget |
| **[`docs/TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md`](docs/TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md)** | Full firmware **state diagram**, physics of all 12 metrics, example charts, **Garmin / Strava / Karoo / Wahoo** integration, **Standalone App** design & **GoPro / DJI / Insta360 Video HUD Overlays** |
| **[`docs/PROTOCOL.md`](docs/PROTOCOL.md)** | Binary contract: 20-byte 1 Hz BLE live packet, control opcodes (`0x01..0x04`), 24-byte `/ride.bin` flash struct & `4 Hz` 8-byte ANT+ pages |
| **[`trainer-eval/README.md`](trainer-eval/README.md)** | **macOS BLE Indoor Trainer App (`uv` + `bleak`):** connects to V1 SaddlePod (+ optional BLE Power/FTMS/HRM), serves an **auto-refreshing Realtime SPA**, records 1 Hz CSVs, and runs A/B bike-fit evaluations |
| **[`FUTURE.md`](FUTURE.md)** | Multi-sensor fusion roadmap (`$0` BOM Power/Cadence/HRM/GPS algorithms), sub-`$1` coin-cell sensor explorations (`Qvar` seated presence, `0.4 µA` `SHT40` RH, 3-axis mag) & Pro radar/ToF concepts |
| **[`GTM.md`](GTM.md)** | V3 commercialization playbook: EVT→DVT→PVT gates, FCC/BLE/ANT+ & **UL 4200A (Reese's Law)** CR2032 certifications, `4.5s` factory pogo jig, unit economics (`$99/$119` zero-subscription pricing) & 5-phase ORB launch |

---

## System Architecture & Dataflow

```mermaid
flowchart LR
  subgraph Sensors["200 Hz 6-Axis IMU + 1 Hz Baro"]
    IMU["Accel + Gyro (3D Tared + Freefall Gate)"]
    BAR["Barometric Altimeter (1 Hz V-Speed)"]
  end

  subgraph Pod["SaddlePod MCU (V1 ESP32 / V2-V3 Nordic CR2032)"]
    WAKE["Hardware Shake-to-Wake + Auto-Tare"]
    DSP["200 Hz Biomechanics + MTB + Dropper DSP"]
    FS["Onboard Blackbox (/ride.bin 24 B/s)"]
    ALM["2-Stage Proximity Cafe Alarm"]
  end

  GAR["Garmin / Karoo / Wahoo (BLE + 4 Hz ANT+ .FIT)"]
  APP["Standalone Companion App & Web Console"]
  GO["Go Strava Joiner (backend-go)"]
  VID["GoPro / DJI / Insta360 60fps Video HUD"]

  IMU & BAR --> WAKE --> DSP
  DSP --> FS & ALM
  DSP -- "1 Hz 20B BLE + 4 Hz 8B ANT+" --> GAR & APP
  FS -- "0x01 Bulk Dump" --> APP
  APP -- "POST /api/pod-logs" --> GO
  FS -- "uv CSV Exporter" --> VID
```

---

## Example Ride Telemetry, Companion App & Video Overlays

*(See **[`docs/TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md`](docs/TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md)** for full metric formulas, suspension A/B tuning charts, and the `uv` `/ride.bin` → video overlay CSV converter.)*

![SaddlePod Example Ride Telemetry Charts](docs/images/ride-telemetry-example-charts.svg)

![Standalone Companion App Views and Action-Cam Video Telemetry HUD Overlay](docs/images/app-and-video-overlay-mockups.svg)

---

## Staged Hardware Roadmap (V1 Split-Pack → V2 Custom CR2032 PCB → V3 Coin Pod)

| Stage | Target Hardware | Power & UI | Primary Goal & Est. Cost |
| :--- | :--- | :--- | :--- |
| **V1 (Split-Pack Prototype)** | `ESP32-WROOM-32D` + wired `MMA8452Q` (`0x1D`) & `ITG-3200` (`0x69`) sled + `MPL3115A2` (`0x60`) + external Wemos `0.66"` OLED (`0x3C`) + `CET12A3.5` | 5V USB power bank + `BOOT` button + external `0.66"` debug OLED | Validate 200 Hz IMU + 1 Hz Baro DSP, hands-free 3D tare, Garmin `.FIT` charts, `/ride.bin` offload, and Go Strava joiner with off-the-shelf breakouts. |
| **V2 (Custom CR2032 2-Button PCB)** | 2-layer single-sided SMT PCB (`~28 × 32 mm`): pre-certified **`MDBT50Q-1MV2`** (`nRF52840`) + **`32.768 kHz ±20 ppm` XTAL** + `8 MHz` SPI **`LSM6DSO`** (`LGA-14L` ready for `LSM6DSO32` `±32g` / `LSM6DSV16X` `Qvar`) & **`LPS22DF`** (`0.01°C` shaded air density) + `4 kHz` resonant piezo + `2× 100 µF` ESR shield | **`CR2032` (`~820+` ride hrs)**, Shake-to-Wake, **2 IP67 buttons + momentary status LED** *(headless, zero I2C/USB)* | Validate **concurrent BLE + `4 Hz` ANT+ (`sdk-ant`)**, hardware Shake-to-Wake (`< 80 ms`), fast pairing, shaded air-density temp, and cold-CR2032 siren buffering (**`~$7.15` BOM @ Qty 250**). |
| **V3 (High-Volume Coin Pod)** | `~24.5 mm` circular 2-layer PCB: **`nRF54L15`** + `32.768 kHz ±20 ppm` XTAL + `8 MHz` SPI `LSM6DSO`/`LSM6DSO32`/`LSM6DSV16X` + `LPS22DF`/`BMP581` *(+ opt `0.4 µA` `SHT40` RH)* + resonant SMD piezo + shared ePTFE vent | **`CR2032` (`~950+` ride hrs)**, Shake-to-Wake only *(zero buttons, zero LED, zero USB; `UL 4200A` captive door)* | Ultra-compact quarter-turn IP67 saddle-rail coin pod + Find My / Find Hub (**`~$6.10` module `< 2.5k` qty / `~$4.85` bare SoC `>= 2.5k` qty**; see [`GTM.md`](GTM.md)). |

![V2 Custom 2-Layer CR2032 PCB Architecture and Power Budget](docs/images/v2-custom-pcb-architecture.svg)

---

## Repository Layout

```text
saddlepod/
├── AGENTS.md                                     # Architectural rules, 20B/24B/ANT+ invariants & build workflows
├── FUTURE.md                                     # Multi-sensor fusion (Power/Cad/HRM/GPS) & low-BOM sensor R&D
├── GTM.md                                        # V3 EVT->PVT, FCC/BLE/ANT+/UL 4200A certs, COGS & ORB launch plan
├── docs/
│   ├── V1_ESP32_BUILD_GUIDE.md                   # Step-by-step V1 7-color wiring, macOS CLI flashing & trailhead tare
│   ├── V1_HEADLESS_ESP32_WIRING_GUIDE.md         # Simplified 5-color V1 ESP32-WROOM-32 wiring (no OLED, no buzzer, uncut MPL3115A2)
│   ├── HARDWARE_ROADMAP_AND_BOM.md               # ANT+ clocks, Shake-to-Wake, V2 Custom CR2032 PCB & V3 cost/power BOM
│   ├── TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md    # State diagram, metrics math, Garmin/Strava/App & GoPro/DJI HUD overlays
│   ├── PROTOCOL.md                               # BLE UUIDs, 20B packet, commands, 24B /ride.bin & 4Hz ANT+ pages
│   └── images/                                   # Cutaway, 7-color wiring, OLED screens, V2 PCB, charts & video HUD SVGs
├── firmware/
│   ├── v1-esp32-prototype/SaddlePodV1/           # ESP32 200 Hz IMU + 1 Hz Baro, BOOT button, 0.66" OLED, LittleFS, NimBLE
│   └── v2-v3-zephyr/                             # nRF Connect SDK v2.9.0 + Garmin sdk-ant (V2 2-button CR2032 & V3 nRF54L15)
├── garmin-connectiq/                             # Monkey C SimpleDataField (20B BLE -> live field + 12 FIT developer fields)
├── trainer-eval/                                 # macOS BLE (bleak) capture + auto-refreshing Realtime SPA & indoor trainer evaluator
├── web-debugger/                                 # Zero-build Web Bluetooth console (live gauges, tare, keepalive, /ride.bin dump)
└── backend-go/                                   # Go 1.23 stdlib Strava webhook + deterministic 24B /ride.bin stream joiner
```

---

## Quick Start

### 1. Wire & Flash V1 (`ESP32-WROOM-32D` + External `0.66"` OLED + Wired Sensors) on macOS CLI

*(Full color-coded harness diagram & bench tests in **[`docs/V1_ESP32_BUILD_GUIDE.md`](docs/V1_ESP32_BUILD_GUIDE.md)**.)*

![SaddlePod V1 7-Color Split-Pack Wiring Diagram](docs/images/v1-color-wiring-diagram.svg)

```bash
# One-time macOS setup (NimBLE-Arduino pinned to 1.4.3; zero external sensor/OLED libraries needed)
brew install arduino-cli
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install esp32:esp32@2.0.17
arduino-cli lib install "NimBLE-Arduino@1.4.3"

# Detect /dev/cu.* port, compile with LittleFS partition, flash & monitor
ls /dev/cu.*
PORT=/dev/cu.usbserial-0001   # <-- replace with your ESP32's /dev/cu.* port

arduino-cli compile \
  --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
  firmware/v1-esp32-prototype/SaddlePodV1

arduino-cli upload \
  -p "$PORT" \
  --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
  firmware/v1-esp32-prototype/SaddlePodV1

arduino-cli monitor -p "$PORT" -c baudrate=115200
```

### 2. Build V2 / V3 CR2032 Zephyr + ANT+ Firmware (`west`)

```bash
# V2 Custom CR2032 2-button PCB (MDBT50Q-1MV2 + 8 MHz SPI + BLE + 4 Hz ANT+):
west build -b nrf52840dk/nrf52840 -- -DDTC_OVERLAY_FILE=boards/v2_custom_cr2032.overlay

# V3 High-Volume CR2032 Coin Pod (nRF54L15):
west build -b nrf54l15dk/nrf54l15/cpuapp -- -DOVERLAY_CONFIG=prj_v3_cr2032.conf
```

### 3. Test on an Indoor Trainer from macOS BLE + Realtime Telemetry SPA (`trainer-eval/`)

*(Full step-by-step indoor trainer workflow, SPA controls, and A/B bike-fit testing guide in **[`trainer-eval/README.md`](trainer-eval/README.md)**.)*

Connect your Mac directly to **SaddlePod V1** over native macOS CoreBluetooth (`bleak` via `uv`) and open the **auto-refreshing Realtime Single-Page App** (`http://localhost:8765`) in **Safari, Chrome, Firefox, or an iPhone/iPad on your handlebars** — with live **2D Pelvic Stability Target**, rolling 1 Hz charts, 1-click **3D Auto-Tare (`0x03`)**, live **Setup Lap** tagging, manual **ERG Watts** entry, and automatic CSV + standalone HTML report saving:

```bash
cd trainer-eval
uv sync

# 1. Preview the Realtime SPA immediately without hardware (simulated 20B BLE stream):
uv run saddlepod-trainer capture --simulate --open

# 2. Scan macOS Bluetooth for V1 SaddlePod & nearby BLE trainers/power/HR sensors
#    (close Chrome web-debugger & disconnect Garmin first so V1 NimBLE is advertising):
uv run saddlepod-trainer scan

# 3. Connect to V1 SaddlePod + launch the Realtime SPA (http://localhost:8765):
uv run saddlepod-trainer capture --open

# Optional: also pair a BLE Cycling Power (0x1818) / FTMS trainer (0x1826) + BLE HRM (0x180D):
uv run saddlepod-trainer capture --with-power --with-hr --open

# Optional: serve the Realtime SPA over Wi-Fi to a phone/iPad on your handlebars:
uv run saddlepod-trainer capture --host 0.0.0.0 --port 8765

# 4. Dump V1 onboard /ride.bin over BLE (0x01) or A/B compare saved trainer CSVs:
uv run saddlepod-trainer dump --open
uv run saddlepod-trainer eval sessions/run_a.csv sessions/run_b.csv --html sessions/ab_report.html
```

### 4. Run Web Bluetooth Console (`uv`), Go Strava Joiner & Garmin CIQ Build

```bash
# Web Bluetooth live gauges + /ride.bin extractor (open http://localhost:8000 in Chrome/Edge)
uv run python -m http.server 8000 -d web-debugger

# Go 1.23 stdlib Strava webhook & binary cross-correlation joiner
cd backend-go && go vet ./... && go test ./... && go build -o saddlepod-server .

# Garmin Connect IQ SimpleDataField (.prg)
monkeyc -d edge840 -f garmin-connectiq/monkey.jungle -o garmin-connectiq/bin/SaddlePod.prg -y developer_key.der
```
