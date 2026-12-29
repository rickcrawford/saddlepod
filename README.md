# SaddlePod

All-in-one cycling motion telemetry, MTB jump/surface/dropper analyzer, and proximity-disarmed bike alarm.

SaddlePod combines three cycling hardware categories that normally live in separate silos:
1. **Road & Indoor Rocker-Plate Biomechanics:** Saddle roll, peak-to-peak sway, fore-aft pedal lurch, and **Stability Efficiency** (`Watts / Motion Penalty`).
2. **MTB Trail, Jump & Dropper Telemetry:** 200 Hz 3D freefall airtime, mid-air whip angle, landing impact G, pure-IMU dropper post position/actuation estimation, and high-pass vertical trail-surface classification (`Smooth`, `Dirt`, `Gravel`, `Washboard`, `Rock/Chunk`).
3. **Parked Cafe & Garage Security:** Two-stage warning chirp + pulsing alarm, automatic BLE proximity disarming, a saddle-bag USB power-bank keepalive mode for V1, and a path to CR2032 + Apple Find My / Google Find Hub tracking in V3.

---

## What's New in V1.1 (Saddle-Bag Edition)

* **3D Saddle-Bag Auto-Tare (`0x03` BLE Command + Boot Tare):** Learns a full 3D orthonormal bike-frame basis (`Forward`, `Right`, `Up`) while the bike stands upright for 1 second, projecting both accelerometer and gyroscope vectors into true bike coordinates even when the PCB sits pitched `20°-45°` inside a saddle bag. Trigger a fresh tare anytime after zipping the bag from `web-debugger/index.html`.
* **USB Power-Bank Keepalive Alarm Mode (`0x04` Toggle):** Standard 5V USB power banks shut off their output after 15-30 seconds if the ESP32 drops into microamp deep sleep. V1 now defaults to an `80 MHz` **Keepalive Parked Alarm** (`~28-35 mA` with periodic current pulses) so standard USB power banks stay awake during cafe stops, while still supporting true `EXT0` microamp deep sleep for LiPo or trickle-mode banks.

---

## Repository Layout

```text
saddlepod/
├── AGENTS.md                         # AI agent rules, binary protocol invariants & build commands
├── docs/
│   ├── V1_ESP32_BUILD_GUIDE.md       # Step-by-step V1 ESP32 wiring, flashing, bench test & bag tare guide
│   ├── HARDWARE_ROADMAP_AND_BOM.md   # V1 saddle-bag guide & pinout -> V2 USB-C -> V3 CR2032 BOM
│   └── PROTOCOL.md                   # 20-byte BLE live packet, control commands & 24-byte flash spec
├── firmware/
│   ├── v1-esp32-prototype/
│   │   └── SaddlePodV1/SaddlePodV1.ino  # 200 Hz ESP32 + 3D Bag Auto-Tare + Powerbank Keepalive + LittleFS
│   └── v2-v3-zephyr/                 # nRF Connect SDK (Zephyr) + Garmin sdk-ant (BLE + ANT+ + Find My)
│       ├── west.yml
│       ├── prj.conf                  # V2 USB-C field prototype config
│       ├── prj_v3_cr2032.conf        # V3 zero-USB CR2032 production config
│       └── README.md
├── garmin-connectiq/                 # Garmin Connect IQ SimpleDataField (20-byte BLE -> FIT charts)
│   ├── manifest.xml
│   ├── monkey.jungle
│   ├── resources/
│   │   ├── strings/strings.xml
│   │   └── fitContributions/fitContributions.xml
│   └── source/
│       ├── SaddlePodApp.mc
│       └── SaddlePodBleDelegate.mc
├── backend-go/                       # Go Strava webhook & deterministic binary stream joiner
│   ├── go.mod
│   └── main.go
└── web-debugger/
    └── index.html                    # Web Bluetooth live gauge, Bag Auto-Tare, Keepalive toggle & flash dumper
```

---

## Staged Hardware Roadmap

| Stage | Target Hardware | Mounting & Power | Primary Goal |
| :--- | :--- | :--- | :--- |
| **V1 (Saddle-Bag Prototype)** | `ESP32-WROOM-32D` + SparkFun `MMA8452Q` (`SEN-12756`) + `ITG-3200` (`SEN-11977`) + `MPL3115A2` (`SEN-11084`) + `CET12A3.5` buzzer | Wedged in saddle bag + 5V USB power bank | Validate 200 Hz IMU + 1 Hz Baro DSP with 3D bag tare, Garmin FIT charts, `LittleFS` blackbox offload, and Go Strava joiner. |
| **V2 (Field Thumb-Pod)** | `Seeed XIAO nRF52840 Sense` (`LSM6DS3TR-C` IMU) + Bosch `BMP581` (or `LPS22DF`) baro + `150-250 mAh` LiPo + `12 mm` piezo *(headless — no screen)* | Quarter-turn rail clip + USB-C | Port 200 Hz IMU + 1 Hz Baro DSP to Zephyr RTOS, add concurrent **ANT+** (`sdk-ant`), test `MCUboot` BLE OTA. |
| **V3 (Production Coin Pod)** | Custom ~`24 mm` PCB (`nRF54L15` + `32.768 kHz ±50 ppm` XTAL + `LSM6DSOX` SPI IMU + `BMP581` `1.3 µA` SPI Baro + SMD `4 kHz` piezo + `220 uF` cap, *no screen*) | Quarter-turn / bottom coin-slot lid + **CR2032** | Gyro-gated `~650+ hr` ride life (`~181 µA` ride / `~5.5 µA` standby), zero USB port, Find My / Find Hub. |

---

## Quick Start

### 1. Wire & Pack V1 for Saddle-Bag Testing

> **Full V1 Build Walkthrough:** Follow [`docs/V1_ESP32_BUILD_GUIDE.md`](docs/V1_ESP32_BUILD_GUIDE.md) for complete step-by-step parts, wiring diagrams, buzzer driver options, Arduino IDE / `arduino-cli` flashing, bench verification, and chirp-code troubleshooting.

1. Wire the sensors using [`docs/V1_ESP32_BUILD_GUIDE.md`](docs/V1_ESP32_BUILD_GUIDE.md) / [`docs/HARDWARE_ROADMAP_AND_BOM.md`](docs/HARDWARE_ROADMAP_AND_BOM.md) (**3.3V logic only**; bridge `VIO` to `3V3` and `CLK` to `GND` on the `ITG-3200`).
2. Flash `firmware/v1-esp32-prototype/SaddlePodV1/SaddlePodV1.ino` (requires **Espressif ESP32** core and **NimBLE-Arduino** `1.4.x`).
3. Slip the board into a small zip-top splash bag, wedge it firmly into the top-front corner of your saddle bag against a rolled inner tube (keeping the board's printed **X-arrow pointing roughly fore-and-aft** and the buzzer facing the zipper seam), cinch all straps tight, hold the bike upright on level ground, and click **Tare Bag Angle** in `web-debugger/index.html`.

### 2. Initialize & Push to GitHub
```bash
unzip saddlepod-repo-v2.zip
cd saddlepod
git init -b main
git add .
git commit -m "Initial commit: SaddlePod V1 saddle-bag auto-tare, powerbank keepalive, Garmin CIQ & Go sync"
gh repo create saddlepod --private --source=. --remote=origin --push
```
