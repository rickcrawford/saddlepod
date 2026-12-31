# SaddlePod V1 Headless & Silent Wiring Guide (`ESP32-WROOM-32`, No Screen, No Buzzer, Uncut `MPL3115A2`)

Streamlined 5-wire build guide for running **SaddlePod V1** completely **headless and silent** — omitting the external `0.66"` OLED screen and the `CET12A3.5` buzzer, using a standard **`ESP32-WROOM-32`** dev board, and leaving your **`MPL3115A2`** barometer **100% unmodified (zero cutting of any pins, leads, or PCB traces)**.

> **Looking for the full V1 build with the external `0.66"` OLED & cafe-alarm buzzer?** See **[`V1_ESP32_BUILD_GUIDE.md`](V1_ESP32_BUILD_GUIDE.md)**.

---

## Why This Simplified Build Works Out of the Box

1. **Zero Firmware Edits Required to Boot & Stream:** `SaddlePodV1.ino` probes I2C `0x3C`/`0x3D` once at startup; when no OLED is attached, it automatically disables all display traffic (`0 µs` loop overhead) and leaves `GPIO 25` (buzzer) and `GPIO 4` (OLED reset) idle.
2. **Nothing Needs to Be Cut on `MPL3115A2`:**
   - **Never cut any header pins or component leads.** Many `MPL3115A2` breakouts (Adafruit `#1893`, `CJMCU-3115`, generic modules, and certain revisions) do **not** have a cuttable `I2C PU` solder jumper at all and already use `4.7 kΩ–10 kΩ` pull-ups (`~1.9 kΩ` combined across all 3 sensors — ideal for `400 kHz` I2C).
   - Even if your `MPL3115A2` board uses `1 kΩ` pull-ups (such as an unmodified SparkFun `SEN-11084`), **removing the OLED eliminates the 4th parallel pull-up resistor and removes the second external I2C cable branch**, leaving a single clean bus trunk (`~700 Ω` / `~4.1 mA` sink at `3.3V`) that the `ESP32-WROOM-32` and sensors drive reliably as-is.
3. **Down to Just 5 Wire Colors & 1 Cable:** No external screen harness, no transistor/resistor buzzer driver, and no waterproof screen window outside the saddle pack.

---

## Step 1: Parts List & 5-Color Wire Standard

### Required Hardware

| Qty | Component | Part / Spec | Critical Notes |
| :--- | :--- | :--- | :--- |
| **1** | **ESP32 Board** | **`ESP32-WROOM-32` DevKit** *(30-pin or 38-pin)* | Classic `ESP32-WROOM-32` (`3.3V` logic). Common silkscreen prefixes (`D21` / `IO21` / `G21` / `21`) all map to the same GPIO numbers below. |
| **1** | **Accelerometer** | **`MMA8452Q`** (`SEN-12756`, I2C **`0x1D`**) | **`3.3V` only (`3.6V` max)**. Mount rigidly co-aligned with `ITG-3200`. |
| **1** | **Gyroscope** | **`ITG-3200`** (`SEN-11977`, I2C **`0x69`**) | **`3.3V` only (`3.6V` max)**. Requires **both `VDD` and `VIO` on `3.3V`**, and **`CLK` on `GND`**. |
| **1** | **Baro Altimeter** | **`MPL3115A2`** (I2C **`0x60`**, unmodified) | **`3.3V` rail strictly**. Keep the tiny pinhole on the silver metal pressure cap uncovered. |
| **5 colors** | **Hookup Wire** | `24–28 AWG` stranded silicone wire (**Red, Black, Blue, Yellow, Green**) | Flexible stranded wire prevents vibration breaks inside a saddle bag. |
| **1 set** | **Power & Mounting** | Breadboard (bench test), small perfboard(s), zip-top pouch, **5V USB power bank**, **USB data cable** | Verify your USB cable carries **data + power** so macOS detects `/dev/cu.*`. |

### 5-Color Wire Standard

| Wire Color | Signal | `ESP32-WROOM-32` Pin Label | Connected Sensor Pins |
| :--- | :--- | :--- | :--- |
| **RED** | **`3.3V` Power** | **`3V3`** *(or `3.3V`)* | `MPL3115A2` **`3.3V`/`VCC`/`Vin`** + `MMA8452Q` **`3.3V`** + `ITG-3200` **`VDD` AND `VIO`** |
| **BLACK** | **`GND` Ground** | **`GND`** | `MPL3115A2` **`GND`** + `MMA8452Q` **`GND`** + `ITG-3200` **`GND` AND `CLK`** |
| **BLUE** | **`SDA` (I2C Data)** | **`D21`** / **`IO21`** / **`G21`** / **`21`** | `MPL3115A2` **`SDA`** + `MMA8452Q` **`SDA`** + `ITG-3200` **`SDA`** |
| **YELLOW** | **`SCL` (I2C Clock)** | **`D22`** / **`IO22`** / **`G22`** / **`22`** | `MPL3115A2` **`SCL`** + `MMA8452Q` **`SCL`** + `ITG-3200` **`SCL`** |
| **GREEN** | **`Accel Wake IRQ`** | **`D33`** / **`IO33`** / **`G33`** / **`33`** | `MMA8452Q` **`I1`** *(used only if `EXT0` deep sleep is toggled via `0x04`; optional in default USB Power-Bank Keepalive mode)* |

**Pins Left Completely Empty on `ESP32-WROOM-32`:**
- **`VIN` / `5V` / `EXT_5V`:** **DO NOT CONNECT** — `5V` will permanently damage the `3.6V`-max sensors.
- **`D25` / `IO25` (`GPIO 25`):** Leave empty *(buzzer omitted)*.
- **`D4` / `IO4` (`GPIO 4`):** Leave empty *(OLED `RST` omitted)*.

---

## Step 2: Complete Wiring Schematic & Pin-by-Pin Hookup

![SaddlePod V1 Headless 5-Color ESP32-WROOM-32 Wiring Schematic](images/v1-headless-wiring-diagram.svg)

### Recommended Physical Layout (Best Signal Integrity for Uncut `MPL3115A2`)

- **Option A — Split Inside Pack (Recommended):** Keep `MPL3115A2` on short (`< 5 cm`) wires right next to the `ESP32-WROOM-32` inside your vented zip-pouch, and run **one single `15–30 cm` twisted cable** (`BLUE+BLACK` twisted together; `YELLOW+RED` twisted together; plus `GREEN`) to the rigid `MMA8452Q` + `ITG-3200` sled strapped tightly under the saddle rails or seatpost head.
- **Option B — Compact Single-Board Pod:** If your saddle bag fits rigidly against the saddle rails with zero flop, mount `MMA8452Q`, `ITG-3200`, and `MPL3115A2` on a single small perfboard right beside the `ESP32-WROOM-32` using short (`< 8 cm`) daisy-chained rails.

```text
====================== INSIDE VENTED SADDLE PACK ======================
  [ 5V USB Power Bank ] ===(USB)===> [ ESP32-WROOM-32 ]
                                       | 3V3        (RED)    ---> [RED    3.3V Rail]
                                       | GND        (BLACK)  ---> [BLACK  GND  Rail]
                                       | D21 / IO21 (BLUE)   ---> [BLUE   SDA  Rail]
                                       | D22 / IO22 (YELLOW) ---> [YELLOW SCL  Rail]
                                       | D33 / IO33 (GREEN)  -------------------------\
                                       | D25, D4, VIN/5V     ---> (LEAVE ALL EMPTY!)  |
                                                                 |                    |
   1. MPL3115A2 Barometer (0x60 — UNMODIFIED / UNCUT):           |                    |
      RED    -> 3.3V / VCC / VDD / Vin  (strictly 3.3V rail!)    |                    |
      BLACK  -> GND                     (INT1, INT2 empty)       |                    |
      BLUE   -> SDA                     (keep silver pinhole     |                    |
      YELLOW -> SCL                      uncovered!)             |                    |
                                                                 v                    v
   Single 5-Wire Cable (twist BLUE+BLACK and YELLOW+RED if > 10 cm):
   +----------------------------------------------------------------------------------+
   | RIGID CO-ALIGNED IMU SLED (+X arrows parallel & +Y arrows parallel on both!)    |
   |                                                                                  |
   | 2. MMA8452Q Accelerometer (0x1D):                                                |
   |    RED -> 3.3V    BLACK -> GND    BLUE -> SDA    YELLOW -> SCL    GREEN -> I1    |
   |    (Leave I2 empty; leave SA0 untouched)                                         |
   |                                                                                  |
   | 3. ITG-3200 Gyroscope (0x69 — daisy-chained from MMA8452Q rails):                |
   |    RED   -> VDD  +  short RED bridge   -> VIO   (BOTH required or gyro = 0x00!)  |
   |    BLACK -> GND  +  short BLACK bridge -> CLK   (BOTH required or gyro faults!)  |
   |    BLUE  -> SDA     YELLOW -> SCL               (Leave INT empty, AD0 untouched) |
   +----------------------------------------------------------------------------------+
```

### Pin-by-Pin Checklist (Wire in Order)

1. **`ESP32-WROOM-32` -> 4-Rail Bus (Breadboard Rails or Perfboard Strips):**
   - **RED:** `ESP32 3V3` -> `3.3V` rail
   - **BLACK:** `ESP32 GND` -> `GND` rail
   - **BLUE:** `ESP32 D21` (`IO21` / `GPIO 21`) -> `SDA` rail
   - **YELLOW:** `ESP32 D22` (`IO22` / `GPIO 22`) -> `SCL` rail

2. **`MPL3115A2` Barometric Altimeter (`0x60` — Leave Board Uncut):**
   - **RED** -> **`3.3V`** *(Note: SparkFun boards label this `3.3V` or `VCC`; Adafruit `#1893` labels it `Vin`; generic `CJMCU-3115` boards label it `VCC` or `VDD`. Always feed **`3.3V`** to this power pin. If your breakout also exposes a separate `VDDIO` pin, bridge `VDDIO` to **RED `3.3V`**; on Adafruit boards with a `3Vo` output pin, leave `3Vo` empty.)*
   - **BLACK** -> **`GND`**
   - **BLUE** -> **`SDA`**
   - **YELLOW** -> **`SCL`**
   - Leave `INT1` and `INT2` empty, and keep the tiny hole in the silver metal cap clear of tape or glue.

3. **`MMA8452Q` Accelerometer (`0x1D` — Rigidly Mounted on Sled):**
   - **RED** -> **`3.3V`**
   - **BLACK** -> **`GND`**
   - **BLUE** -> **`SDA`**
   - **YELLOW** -> **`SCL`**
   - **GREEN** -> **`I1`** *(direct from `ESP32 D33` / `IO33`; leave `I2` empty)*

4. **`ITG-3200` Gyroscope (`0x69` — Rigidly Co-Aligned Next to `MMA8452Q`):**
   - **Verify Co-Alignment:** Printed **`+X`** arrows on `MMA8452Q` and `ITG-3200` MUST point in the exact same direction, and **`+Y`** arrows MUST be parallel (both sensors share one 3D Auto-Tare rotation matrix).
   - **RED** -> **`VDD`** **+ short RED jumper wire across to `VIO`** *(mandatory!)*
   - **BLACK** -> **`GND`** **+ short BLACK jumper wire across to `CLK`** *(mandatory unless you bridge the 2-pad `CLK` solder jumper on the back; leave `INT` empty)*
   - **BLUE** -> **`SDA`**
   - **YELLOW** -> **`SCL`**

### 30-Second Multimeter Sanity Check (Before Plugging Into USB)
1. **No `3.3V`-to-`GND` short:** Resistance between **RED** and **BLACK** reads `> 1 kΩ` (never `0 Ω`).
2. **Nothing on `5V` / `VIN`:** Confirm `ESP32 VIN` / `5V` has **zero** wires attached.
3. **`ITG-3200` dual bridges:** Confirm `0 Ω` continuity from **RED** to **both** `VDD` and `VIO`, and `0 Ω` continuity from **BLACK** to **both** `GND` and `CLK`.

---

## Step 3: Firmware Tip & macOS CLI Flashing (`arduino-cli`)

### Optional 1-Line Tweak for Buzzerless Standalone Rides (`ALARM_IDLE_MS`)

Because this build has **no buzzer**, you don't need the 30-second bench cafe-alarm timeout (`ALARM_IDLE_MS`).
- When riding **with BLE connected** (Garmin head unit, `trainer-eval`, or `web-debugger`), `SaddlePodV1.ino` never enters parked watch mode while connected anyway.
- However, if you ever ride **standalone without a BLE head unit** (recording only to onboard `/ride.bin` flash for post-ride Strava merging), stopping still for `> ALARM_IDLE_MS` while BLE is disconnected puts the pod into `80 MHz` parked-alarm watch until BLE connects or `BOOT` is tapped.
- To prevent long trail/traffic stops from arming a silent alarm on standalone rides, open [`firmware/v1-esp32-prototype/SaddlePodV1/SaddlePodV1.ino`](../firmware/v1-esp32-prototype/SaddlePodV1/SaddlePodV1.ino#L16) and change line 16 before compiling:

```cpp
// E.g. 30 minutes (1800000UL) or 3 minutes (180000UL) instead of 30s bench default:
#define ALARM_IDLE_MS 1800000UL
```

### Compile, Flash & Monitor on macOS (`ESP32-WROOM-32`)

```bash
# 1. One-time macOS arduino-cli + pinned NimBLE-Arduino 1.4.3 setup:
brew install arduino-cli
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install esp32:esp32@2.0.17
arduino-cli lib install "NimBLE-Arduino@1.4.3"

# 2. Plug in ESP32-WROOM-32 (lay IMU sled flat & still) and find its /dev/cu.* port:
ls /dev/cu.*
PORT=/dev/cu.usbserial-0001   # <-- replace with your exact /dev/cu.usbserial* or /dev/cu.wchusbserial* port

# 3. Compile & upload for ESP32-WROOM-32 (240 MHz + Default 4MB LittleFS partition):
cd /Users/rick/projects/saddlepod

arduino-cli compile \
  --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
  firmware/v1-esp32-prototype/SaddlePodV1

arduino-cli upload \
  -p "$PORT" \
  --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
  firmware/v1-esp32-prototype/SaddlePodV1

# 4. Open live 115200-baud serial output (press Ctrl+C to exit before re-uploading):
arduino-cli monitor -p "$PORT" -c baudrate=115200
```
*(If upload pauses at `Connecting........_____`, hold **`BOOT`** on the `ESP32-WROOM-32`, tap **`EN`**, and release **`BOOT`** once `Writing at 0x00010000...` starts. If a CH340/CH9102 USB chip errors at `921600`, switch `UploadSpeed=921600` to `UploadSpeed=115200`.)*

---

## Step 4: Bench Verification & 3 Ways to 3D Auto-Tare Without a Screen

### 1. Verify All 3 Sensors Over USB Serial
Tap **`EN`** on the `ESP32-WROOM-32` with the sled resting still. You should immediately see all three `WHO_AM_I` registers pass (with **no** `[OLED]` line — completely normal for a headless build):

```text
I2C Check -> MMA8452Q: 0x2A (expect 0x2A) | ITG-3200: 0x69 (expect 0x68/0x69) | MPL3115A2: 0xC4 (expect 0xC4)
[TARE] Hold bike upright & still for 0.5s (zeroing gyro + 3D saddle-bag angle)...
[TARE] Up:(0.00,0.00,1.00) Fwd:(1.00,0.00,0.00) GyroOff:(-0.4,0.2,-0.1)
Sway: 0.2d | Lurch:0.01G | Surf:SMOOTH    | Drop:UP  (0) | VSpd:+0.00m/s | Air:   0ms Whip: 0.0d Jumps:0
```

- Tilt the sled left/right -> `Sway` increases smoothly.
- Lift `MPL3115A2` smoothly `~1.5 m` upward -> `VSpd` jumps to `+0.40..+0.90m/s`.

### 2. How to Run 3D Saddle-Bag Auto-Tare in the Field (No Screen / No Buzzer)

Once installed on the bike (inside a vented zip-top pouch with **2 tiny breather pinholes** on the underside so `MPL3115A2` senses real elevation changes, and the rigid `MMA8452Q` + `ITG-3200` sled strapped tightly with `+X` pointing roughly forward), choose any of these three tare methods:

| Method | How to Do It | Best For |
| :--- | :--- | :--- |
| **1. Power-On / `EN` Auto-Tare** *(Zero Phone Needed)* | Hold the bike **upright and completely still on level ground**, plug in the 5V USB power bank (or tap **`EN`**), and keep the bike still for **`2 seconds`**. `setup()` automatically tares the 3D mount angle (`0.5s` sample) on every cold boot. | Trailhead / road ride start with zero apps |
| **2. 1-Click BLE Tare (`0x03`) via Web Console or Trainer SPA** *(Visual Check)* | • **Browser (`web-debugger/`):** Run `uv run python -m http.server 8000 -d web-debugger`, open `http://localhost:8000` in Chrome/Edge (or Bluefy on iOS), connect, click **3D Auto-Tare**, confirm live Sway/Lurch zero out, then **disconnect/close the tab** so Garmin can pair.<br>• **macOS Trainer SPA (`trainer-eval/`):** Run `uv run saddlepod-trainer capture --open` (`http://localhost:8765`) and click **3D Auto-Tare**. | Indoor trainer sessions & first-time saddle-bag check |
| **3. Blind Onboard `BOOT` Button Hold** | Hold **`BOOT` (`GPIO 0`)** for **`2 seconds`**, release it, and hold the bike **upright and still for `4 full seconds`** (`3s` countdown + `0.5s` sample). | Re-taring mid-ride without unplugging USB |

---

## Step 5: Headless Troubleshooting Reference

| Symptom in Serial Monitor / BLE | Likely Cause | Fix |
| :--- | :--- | :--- |
| `MMA8452Q: 0x00 \| ITG-3200: 0x00 \| MPL3115A2: 0x00` | `SDA` (`D21`) and `SCL` (`D22`) swapped, or `3V3`/`GND` missing | Verify **BLUE -> `D21` (`SDA`)** and **YELLOW -> `D22` (`SCL`)**, and check `3.3V` between **RED** and **BLACK**. |
| `ITG-3200: 0x00` (while `0x2A` and `0xC4` pass) | Missing `VIO` (`3.3V`) or floating `CLK` (`GND`) on `ITG-3200` | Add the short **RED** bridge from `VDD` -> `VIO` and short **BLACK** bridge from `GND` -> `CLK`. |
| `MPL3115A2: 0x00` (while `0x2A` and `0x69` pass) | Power fed to `3Vo` output pin instead of `Vin`/`VCC`/`3.3V` | Move **RED (`3.3V`)** to `3.3V` / `VCC` / `Vin` on `MPL3115A2` (leave `3Vo`, `INT1`, `INT2` unconnected). |
| `[FS] LittleFS mount failed` | Partition scheme missing SPIFFS/LittleFS slice | Compile & upload with `--fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240`. |
| Garmin / `trainer-eval` cannot find `SaddlePod` | Another BLE central (`web-debugger` browser tab) is still connected | Close `web-debugger` (NimBLE advertises to one central at a time). |
