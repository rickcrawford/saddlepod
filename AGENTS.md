# AGENTS.md

Repository guidance and architectural invariants for AI coding agents working on **SaddlePod** — an all-in-one cycling motion telemetry pod (road/indoor biomechanics, MTB jump/whip/dropper/surface DSP, and proximity-disarmed parked bike alarm).

---

## 1. Repository Map

```text
saddlepod/
├── FUTURE.md                                     # Multi-sensor fusion (Power/Cad/HRM/GPS) & low-BOM V2.1/V3+ R&D
├── GTM.md                                        # V3 EVT->PVT, FCC/BLE/ANT+/UL 4200A certs, COGS & ORB launch plan
├── docs/
│   ├── PROTOCOL.md                           # Single source of truth: BLE UUIDs, 20B live packet, commands, 24B flash & 4Hz ANT+ pages
│   ├── V1_ESP32_BUILD_GUIDE.md               # Step-by-step V1 7-color wiring, macOS CLI flashing, OLED & BOOT button guide
│   ├── HARDWARE_ROADMAP_AND_BOM.md           # V1 pinout -> V2 Custom CR2032 2-button PCB -> V3 nRF54L15 cost/power BOM
│   ├── TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md # State diagram, metrics math, Garmin/Strava/App integration & video HUD overlays
│   └── images/                               # Cutaway, 7-color V1 wiring, OLED gallery, V2 CR2032 PCB, ride charts & video HUD SVGs
├── firmware/
│   ├── v1-esp32-prototype/
│   │   └── SaddlePodV1/SaddlePodV1.ino  # Classic ESP32 200 Hz IMU + 1 Hz Baro DSP, BOOT button, 0.66" OLED, 3D tare, LittleFS
│   └── v2-v3-zephyr/                 # Nordic nRF Connect SDK (Zephyr v2.9.0) + Garmin sdk-ant (CR2032 Shake-to-Wake BLE + ANT+)
│       ├── west.yml
│       ├── prj.conf                  # V2 Custom CR2032 PCB config (MDBT50Q-1MV2 + 8MHz SPI + 2 buttons + LED + BLE/ANT+)
│       ├── prj_bench_rtt.conf        # Optional Segger RTT bench logging overlay via Tag-Connect TC2030 SWD
│       ├── prj_v3_cr2032.conf        # V3 High-Volume nRF54L15 CR2032 coin-pod overlay (zero buttons/LED/USB)
│       └── boards/v2_custom_cr2032.overlay # Devicetree pin map for V2 custom 2-layer CR2032 PCB
├── garmin-connectiq/                 # Monkey C SimpleDataField (20B BLE -> live field + 12 FIT developer fields)
│   ├── manifest.xml                  # Targets edge840, edge850, edge1050, fenix847mm (minApiLevel 3.1.0)
│   ├── resources/fitContributions/fitContributions.xml
│   └── source/
│       ├── SaddlePodApp.mc           # Live display + Stability Efficiency calculation + FIT recording
│       └── SaddlePodBleDelegate.mc   # BLE scan/pair, CCCD enable, Little-Endian 20B decoder
├── trainer-eval/                     # uv Python macOS BLE (bleak) capture + auto-refreshing Realtime SPA & trainer evaluator
├── web-debugger/
│   └── index.html                    # Zero-build Web Bluetooth console (live gauges, 0x03 tare, 0x04 keepalive, /ride.bin dump)
└── backend-go/
    ├── go.mod                        # Go 1.23 stdlib-only HTTP server
    └── main.go                       # Strava webhook + 24B /ride.bin parser + deterministic timestamp/cross-correlation joiner
```

---

## 2. Cross-Stack Binary Protocol Invariants

`docs/PROTOCOL.md` defines the binary contract shared across firmware, head units, browser tools, and the Go backend. **All multi-byte integers are Little-Endian.**

- **BLE GATT UUIDs:**
  - Service: `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` (Advertised name: `SaddlePod`)
  - Control / Clock RX (`WRITE` / `WRITE_NR`): `6E400002-B5A3-F393-E0A9-E50E24DCCA9E`
  - Telemetry / Dump TX (`NOTIFY`): `6E400003-B5A3-F393-E0A9-E50E24DCCA9E`
- **20-Byte Default ATT Limit:** The live 1 Hz telemetry notification on `6E400003-...` is **20 bytes** and **must never exceed 20 bytes** so Garmin Connect IQ and Hammerhead `karoo-ext` clients can subscribe without MTU negotiation.
- **Onboard Flash Format (`/ride.bin`):** Sequential **24-byte packed `RideRecord` structs** (`uint32 unixSec` at bytes `0..3` followed by the exact 20-byte live telemetry payload at bytes `4..23`). Bulk dump (`0x01`) streams 240-byte chunks (10 records/chunk @ MTU 247) terminated by 4-byte `"EOF\0"`.
- **Atomic Update Rule:** Any change to byte offsets, scaling factors, bit-packing (`surfAndDrop`), or control opcodes (`4-byte UTC sync`, `0x01` dump, `0x02` clear, `0x03` 3D auto-tare, `0x04` keepalive toggle) **must** be updated simultaneously in all six places:
  1. `docs/PROTOCOL.md`
  2. `firmware/v1-esp32-prototype/SaddlePodV1/SaddlePodV1.ino` (`struct RideRecord` and `((const uint8_t*)&rec) + 4`)
  3. `garmin-connectiq/source/SaddlePodBleDelegate.mc` & `SaddlePodApp.mc` (plus `fitContributions.xml` if fields change)
  4. `web-debugger/index.html` (`onNotify` `DataView` offsets and control writes)
  5. `backend-go/main.go` (`recordSize` and `parseBinaryPodLog`)
  6. `trainer-eval/src/saddlepod_trainer/protocol.py` (`LIVE_PACKET_STRUCT`, `FLASH_RECORD_STRUCT`, and control constants)

---

## 3. Domain Math & Compliance Rules

- **Stability Efficiency Formula Parity:** Both `garmin-connectiq/source/SaddlePodApp.mc` and `backend-go/main.go` compute Stability Efficiency (`W/G`). Keep the penalty coefficients identical in both codebases:
  ```text
  penalty  = 1.0 + (lurchG * 4.0) + (swayDeg * 0.08)
  stab_eff = watts / penalty   (Garmin computes whenever watts > 0; Go summary averages active pedaling samples > 25 W)
  ```
- **Shared 3D Tare Basis (`Forward`, `Right`, `Up`):** `SaddlePodV1.ino` learns an orthonormal bike-frame rotation matrix (`fx/fy/fz`, `rx/ry/rz`, `ux/uy/uz`) from resting gravity and projects **both** accelerometer `(sx, sy, sz)` and gyroscope `(wx, wy, wz)` vectors through that same matrix. Code or hardware documentation must preserve the requirement that accelerometer and gyroscope sensor axes are physically co-aligned (`+X` parallel to `+X`, `+Y` parallel to `+Y`).
- **Strava API Compliance (`backend-go/`):**
  - Default API base is `https://api-v3.strava.com` (overridable via `STRAVA_BASE_URL`).
  - **Never** route Strava API payloads or activity streams through LLMs or external AI APIs (strict Strava API agreement rule).
  - If adding persistent storage to `backend-go/`, enforce a maximum **7-day cache TTL** on Strava stream/activity data.

---

## 4. Hardware & Firmware Constraints

### V1 ESP32 Prototype (`firmware/v1-esp32-prototype/`)
- **Target MCU:** Classic **ESP32 (`ESP-WROOM-32` / `ESP32-WROOM-32D`)** boards (e.g., ESP32 DevKitC / DevKit V1 or Wemos/MH-ET LIVE D1 Mini ESP32). Do not assume `ESP32-C3` or `ESP32-S3` compatibility without remapping I2C (`GPIO 21`/`22`), buzzer (`GPIO 25`), and `esp_sleep_enable_ext0_wakeup` (`GPIO 33`).
- **Strict 3.3V Sensor Logic & I2C Pull-Ups:** SparkFun `MMA8452Q` (`SEN-12756`, I2C `0x1D`), `ITG-3200` (`SEN-11977`, I2C `0x69`), and `MPL3115A2` (`SEN-11084`, I2C `0x60`) all have a `3.6V` maximum rating. Never instruct users to connect `5V`/`VIN` to sensor pins. On `ITG-3200`, **both `VDD` and `VIO`** must connect to `3V3` and `CLK` must connect to `GND`. Note `MPL3115A2` (`SEN-11084`) has strong `1 kΩ` onboard I2C pull-ups (cut its pull-up trace jumper if bus sink current ever interferes with `4.7 kΩ` pull-ups on the other breakouts) and requires a non-airtight splash sleeve (pinhole vent) so bag pressure does not skew altimetry.
- **Library Pinning (`NimBLE-Arduino 1.4.x`):** `SaddlePodV1.ino` targets **`NimBLE-Arduino` `1.4.x`** (specifically `1.4.3`). `NimBLE-Arduino 2.x` breaks `NimBLEServerCallbacks` and `NimBLECharacteristicCallbacks` virtual method signatures (`NimBLEConnInfo&`); do not mix `1.4.x` and `2.x` APIs.
- **Non-Blocking 200 Hz Loop:** During active riding (`240 MHz` CPU), `loop()` executes sensor reads and complementary/high-pass/dropper/jump filters every `5000 us` (`200 Hz`). Never add blocking `delay()`, heavy serial logging inside the 200 Hz branch, or unbuffered flash flushes (keep `LittleFS` writes at 1 Hz with periodic 10-second flushes).
- **Partition Table:** Requires an Arduino partition scheme with a SPIFFS/LittleFS data partition (e.g., `Default 4MB with spiffs`) so `LittleFS.begin(true)` can store `/ride.bin` (`~86.4 KB/hr`).
- **Single-Client BLE Advertising Behavior:** NimBLE stops advertising while a central is connected. Remind users in docs/UI flows to disconnect `web-debugger` after taring so Garmin head units can discover `SaddlePod`.

### V2 & V3 Zephyr Coin-Cell Firmware (`firmware/v2-v3-zephyr/`)
- **Strictly Headless & Strictly 4-Wire `8 MHz` SPI (`CR2032` on Both V2 and V3):** V2 and V3 have **no OLED/LCD display** (`CONFIG_DISPLAY=n`) and **no I2C pull-up leakage** (`CONFIG_I2C=n`). Only V1 optionally supports the `0.66"` I2C debug OLED.
- Targets **nRF Connect SDK `v2.9.0`** + Garmin **`sdk-ant`** (`nRF52840` `MDBT50Q-1MV2` on V2; `nRF54L15` on V3) using Nordic `MPSL` for concurrent BLE (`1 Hz`, `45s` `100 ms` Fast-Pair on wake) + ANT+ (`4 Hz` 8-byte pages, `docs/PROTOCOL.md` Section 4).
- **Clock Invariant (`ANT+`):** Requires an external **`32.768 kHz ±20 ppm` (`<= 50 ppm`)** crystal (`CONFIG_CLOCK_CONTROL_NRF_K32SRC_XTAL=y`, `CONFIG_CLOCK_CONTROL_NRF_K32SRC_50PPM=y`) on `XL1`/`XL2` for Garmin `sdk-ant` TDMA sync and internal `0.3 µA` RTC (`MDBT50Q-1MV2` integrates the `32 MHz` crystal only, NOT the `32.768 kHz` crystal). Never add a separate external I2C RTC chip.
- **SRAM-Style Hardware Shake-to-Wake & Sensor Pair:**
  - **V2 (Custom 2-Layer CR2032 PCB with 2 Sealed Buttons + Momentary Bi-Color LED):** Raytac `MDBT50Q-1MV2` (`nRF52840`) + ST **`LSM6DSO`** (`LGA-14L`, `8 MHz` SPI `CS0`, `INT1` Shake-to-Wake from `System OFF` + Freefall gyro gating) + ST **`LPS22DF`** (`1.7 µA`, cost-optimized) or Bosch **`BMP581`** (`1.3 µA`, `CS1`) + `4 kHz` resonant-inductor piezo + `2 × 100 µF` X5R CR2032 ESR buffer + zero-cost `Tag-Connect TC2030-CTX-NL` SWD/RTT pogo pads.
  - **V3 (CR2032 ~`24.5 mm` Production Coin Pod):** Drops the 2 buttons & LED, migrating to **`nRF54L15`** (`~215 µA` active ride / `~8.2 µA` Shake-to-Wake standby) inside a quarter-turn IP67 housing with shared ePTFE piezo/baro membrane and 8-second battery-insert `MCUboot` BLE SMP DFU rescue window.
- Coin-cell builds (`prj.conf` and `prj_v3_cr2032.conf`) must keep `SERIAL`, `CONSOLE`, `USB_DEVICE_STACK`, `I2C`, `DISPLAY`, and `LOG` disabled (`=n`) by default; use `-DOVERLAY_CONFIG=prj_bench_rtt.conf` only for tethered SWD RTT bench sessions.

---

## 5. Build, Run & Verification Workflows

### Python Tooling Rule (`uv` Strictly)
Whenever running Python commands, scripts, or local dev servers in this repository, **always use `uv`** (`uv run python ...`, `uv run ...`, `uv add`) — never invoke bare `python`, `python3`, `pip`, or `venv`.

### Go Backend (`backend-go/`)
Zero external Go module dependencies (standard library `net/http` + `log/slog`).
```bash
cd backend-go
go vet ./...
go test ./...
go build -o saddlepod-server .
STRAVA_VERIFY_TOKEN=devtoken ./saddlepod-server
```

### V1 ESP32 Firmware (`firmware/v1-esp32-prototype/SaddlePodV1/`)
Using `arduino-cli` (or Arduino IDE 2.x with Board `WEMOS D1 MINI ESP32` / `ESP32 Dev Module`, Partition `Default 4MB with spiffs`, Serial `115200` baud):
```bash
arduino-cli core install esp32:esp32
arduino-cli lib install "NimBLE-Arduino@1.4.3"
arduino-cli compile --fqbn esp32:esp32:d1_mini32 firmware/v1-esp32-prototype/SaddlePodV1
```

### Web Bluetooth Console (`web-debugger/`)
Single static file (`web-debugger/index.html`, no bundler). Serve over `http://localhost` using **`uv`** (Web Bluetooth requires a secure context; supported in Chrome/Edge on desktop/Android and Bluefy on iOS):
```bash
uv run python -m http.server 8000 -d web-debugger
# Open http://localhost:8000
```

### macOS BLE Indoor Trainer Capture & Realtime SPA (`trainer-eval/`)
`uv`-managed Python package (`bleak` CoreBluetooth + embedded `asyncio` HTTP/SSE Realtime SPA):
```bash
cd trainer-eval
uv sync
uv run pytest
uv run saddlepod-trainer capture --simulate --open   # No-hardware live SPA demo (http://localhost:8765)
uv run saddlepod-trainer scan                        # Discover V1 SaddlePod & BLE trainer sensors
uv run saddlepod-trainer capture --open              # Live V1 BLE capture + Realtime SPA + CSV/HTML export
```

### Garmin Connect IQ (`garmin-connectiq/`)
Requires Garmin Connect IQ SDK (`monkeyc`) and a developer RSA key (`developer_key.der`, gitignored):
```bash
monkeyc -d edge840 -f garmin-connectiq/monkey.jungle -o garmin-connectiq/bin/SaddlePod.prg -y developer_key.der
```

### V2 / V3 Zephyr (`firmware/v2-v3-zephyr/`)
Requires Nordic nRF Connect SDK (`west`):
```bash
# V2 Custom CR2032 2-button PCB (production coin-cell power):
west build -b nrf52840dk/nrf52840 -- -DDTC_OVERLAY_FILE=boards/v2_custom_cr2032.overlay
# V2 Custom CR2032 PCB with tethered Segger RTT bench logging:
west build -b nrf52840dk/nrf52840 -- -DDTC_OVERLAY_FILE=boards/v2_custom_cr2032.overlay -DOVERLAY_CONFIG=prj_bench_rtt.conf
# V3 CR2032 high-volume nRF54L15 coin pod:
west build -b nrf54l15dk/nrf54l15/cpuapp -- -DOVERLAY_CONFIG=prj_v3_cr2032.conf
```
