# SaddlePod V1 ESP32 Step-by-Step Build & macOS CLI Guide

End-to-end instructions to prep, color-wire, program from the **macOS terminal (`arduino-cli`)**, bench-test, assemble into a split saddle-pack harness, and calibrate **SaddlePod V1** using:
- **`ESP32-WROOM-32D` DevKit** (inside the pack with a 5V USB power bank + buzzer, using onboard **`BOOT`** and **`EN`** buttons)
- **Wemos `0.66" 64×48` `SSD1306` OLED** (on a short external lead outside the pack — *not* on the handlebars)
- **3 SparkFun I2C Sensors on Wires:** **`MMA8452Q`** accelerometer (`0x1D`) + **`ITG-3200`** gyroscope (`0x69`) rigidly co-aligned on a small sled, plus **`MPL3115A2`** barometric altimeter (`0x60`, inside the vented pack or on the sled)

*(Note: **V2 and V3 are strictly headless with zero screen.** Only V1 uses the optional `0.66"` I2C debug OLED. **Building V1 headless without the OLED screen, without the buzzer, and with an uncut `MPL3115A2` on `ESP32-WROOM-32`?** Follow **[`V1_HEADLESS_ESP32_WIRING_GUIDE.md`](V1_HEADLESS_ESP32_WIRING_GUIDE.md)** instead.)*

---

## What You Are Building

![SaddlePod V1 Split-Pack Cutaway Layout](images/v1-saddle-pack-cutaway.jpg)

- **200 Hz 6-Axis IMU + 1 Hz Non-Blocking Barometer:** Computes Saddle Sway, Pedal Lurch, Trail Chatter, Surface Class (`Smooth` / `Dirt` / `Gravel` / `Washboard` / `Rock`), Baro-Assisted Dropper Post State (`Up` / `Mid` / `Down` + drop count), Barometric Vertical Speed (`m/s`), and MTB Jump Airtime / Whip / Landing G.
- **External `0.66" 64×48` Debug OLED + `BOOT` Button (`GPIO 0`):** Zero-library, page-sliced SSD1306 driver flushes at most one 64-byte page (`~1.6 ms`) per `5 ms` frame so the `200 Hz` IMU loop never drops samples. Short-press `BOOT` to cycle 4 live/diagnostic screens + Stealth Off; hold `BOOT` (`1.5s`) for a **hands-free 3-second countdown 3D Auto-Tare** right at the trailhead without needing a phone.
- **Live 20-Byte BLE + `LittleFS` Blackbox (`/ride.bin`):** Streams 1 Hz 20-byte BLE notifications to Garmin Connect IQ (`garmin-connectiq/`) or Web Bluetooth (`web-debugger/index.html`) while recording 24-byte timestamped records (`~86.4 KB/hr`) to flash for Strava merging (`backend-go/`).
- **Proximity-Disarmed Cafe Alarm:** Arms after idle timeout when Garmin/phone BLE walks away, automatically blanks the external OLED, keeps 5V USB power banks awake at `80 MHz` (`~28–35 mA`), and escalates from Strike 1 warning chirps to a Strike 2 siren.

---

## Step 1: Parts List (BOM), Wire Colors & Tools

### Required Hardware

| Qty | Component | Part / Spec | Role & Critical Notes |
| :--- | :--- | :--- | :--- |
| **1** | **ESP32 Board** | **`ESP32-WROOM-32D` DevKit** *(or `ESP32-WROOM-32`)* | Classic dual-core ESP32 (`3.3V` logic). Onboard **`BOOT` (`GPIO 0`)** controls OLED pages & 3D tare; **`EN`** reboots & runs I2C self-test. |
| **1** | **Accelerometer** | SparkFun **`MMA8452Q`** (**`SEN-12756`**) | I2C **`0x1D`**. **3.3V only (`3.6V` max)**. `200 Hz` `±8g` ride mode + `EXT0` wake IRQ (`I1`). |
| **1** | **Gyroscope** | SparkFun **`ITG-3200`** (**`SEN-11977`**) | I2C **`0x69`**. **3.3V only (`3.6V` max)**. Requires **both `VDD` and `VIO` on `3V3`**, and **`CLK` on `GND`**. |
| **1** | **Baro Altimeter** | SparkFun **`MPL3115A2`** (**`SEN-11084`**) | I2C **`0x60`**. **3.3V only (`3.6V` max)**. `1 Hz` `OSR=128` vertical speed (`m/s`) & altitude (`m`). |
| **1** | **Mini Debug OLED** | Wemos **`0.66" 64×48` OLED Shield** (`SSD1306`) | I2C **`0x3C`** *(or `0x3D`)*. **3.3V only (`3V3` pin — never `5V`)**. Sits just outside pack on a `10–15 cm` lead. |
| **1** | **Passive Buzzer** | Same Sky / CUI **`CET12A3.5`** (`12 mm`, `2048 Hz`) | Must be a **passive** magnetic/piezo transducer driven by PWM `tone()`, not a fixed-tone DC buzzer. |
| **1** | **Buzzer Driver** | *Bench:* `1x 100 Ω` resistor<br>*Pack build:* `1x 2N2222` NPN + `1x 1 kΩ` + `1x 1N4148` diode | Switching `3V3` through `2N2222` delivers full `85 dB` volume through pack fabric without overloading `GPIO 25`. |
| **7 colors** | **Hookup Wire** | **`24–28 AWG` stranded silicone wire** (Red, Black, Blue, Yellow, Green, Orange, White) | Flexible silicone insulation resists vibration fatigue on the external OLED and sensor sled harnesses. |
| **1 set** | **Proto & Splash Gear** | Breadboard (Step 3–5 test), 2 small perfboards (pack hub + IMU sled), heat-shrink (incl. clear sleeve for OLED), zip-top pouch, **5V USB power bank**, **USB data cable** | Verify your USB cable carries **data + power** (charge-only cables will not appear in `/dev/cu.*` on macOS). |

### Master 7-Color Wire Standard (Use Consistently Everywhere)

| Wire Color | Signal | `ESP32-WROOM-32D` Pin | Rule / Routing Tip |
| :--- | :--- | :--- | :--- |
| **RED** | **`3.3V` Power** | **`3V3`** | **3.3V strictly!** Leave `5V` / `VIN` completely empty on ESP32 and OLED. |
| **BLACK** | **`GND` Ground** | **`GND`** | Common ground across pack hub, external OLED, sensor sled, and buzzer. |
| **BLUE** | **`SDA` (I2C Data)** | **`GPIO 21`** (`D21`) | Twist **BLUE + BLACK** together on runs `> 10 cm` to block crosstalk. |
| **YELLOW** | **`SCL` (I2C Clock)** | **`GPIO 22`** (`D22`) | Twist **YELLOW + RED** together on runs `> 10 cm` to block crosstalk. |
| **GREEN** | **`Accel Wake IRQ`** | **`GPIO 33`** (`D33`) | Runs in sensor cable to `MMA8452Q` `I1` (`EXT0` motion wake). |
| **WHITE** *(opt)* | **`OLED Reset`** | **`GPIO 4`** (`D4`) | Optional 5th OLED wire (only needed if an older V1.0 Wemos shield stays dark on 4 wires). |
| **ORANGE** | **`Buzzer PWM`** | **`GPIO 25`** (`D25`) | Stays inside pack -> resistor -> buzzer driver. |

---

## Step 2: Pre-Wire Sensor Prep & Co-Alignment Rules

> **CRITICAL VOLTAGE WARNING (`3.3V` ONLY):** `MMA8452Q`, `ITG-3200`, `MPL3115A2`, and the `0.66"` OLED logic are rated to **`3.6V` max**. Never connect anything to `ESP32 5V/VIN` or `OLED 5V`.

1. **`ITG-3200` Gyroscope (`SEN-11977`, `0x69`):**
   - **Ground `CLK`:** Bridge the tiny 2-pad **`CLK`** solder jumper on the back of the board (or wire `CLK` to **BLACK `GND`**). Never leave `CLK` floating.
   - **Power BOTH `VDD` and `VIO`:** Bridge `VDD` and `VIO` together onto **RED `3.3V`**. Leaving `VIO` open kills gyro I2C (`0x00`).
   - Leave `AD0` untouched (`0x69`).
2. **`MMA8452Q` Accelerometer (`SEN-12756`, `0x1D`):**
   - Leave `SA0` untouched (`0x1D`).
3. **`MPL3115A2` Barometric Altimeter (`SEN-11084`, `0x60`):**
   - **Keep the tiny pinhole on the silver metal cap uncovered** (no tape, glue, or heat-shrink over the port).
   - **Cut the `I2C PU` Pull-Up Trace Jumper Before Final Harness Soldering:** `MPL3115A2` ships with strong `1 kΩ` pull-ups while `MMA8452Q`, `ITG-3200`, and the Wemos OLED carry their own `4.7 kΩ–10 kΩ` pull-ups. On a breadboard you can test as-is first, then use a hobby knife to sever the tiny `I2C PU` jumper traces on `MPL3115A2` so all 4 boards share an ideal `~1.6–2.3 kΩ` bus pull-up.
4. **Rigidly Co-Align `MMA8452Q` + `ITG-3200` Together:**
   - **`MMA8452Q` and `ITG-3200` MUST sit rigidly on the same sled/perfboard** with their printed **`+X` arrows pointing the exact same direction** and **`+Y` arrows parallel**. Never let the accel and gyro twist independently on separate loose wires (the 3D Auto-Tare projects both sensors through one shared rotation matrix).
   - **`MPL3115A2` orientation does not matter:** You can keep `MPL3115A2` **inside the vented pack right next to the ESP32** (recommended — keeps the barometer dry and shortens your external cable!) or mount it on the sensor sled.

---

## Step 3: Complete Color-Coded Wiring (Bench Breadboard -> Split-Pack Harness)

> **Recommended Build Order:** Wire everything on a **breadboard with short colored jumpers first** to run Steps 4 & 5 on your desk in 10 minutes. Once verified, solder the exact same color map onto your **Pack Hub + External OLED Lead + Remote Sensor Sled** in Step 6.

![SaddlePod V1 7-Color Split-Pack Wiring Diagram](images/v1-color-wiring-diagram.svg)

### 1. Split-Pack Topology & Front-View Pin Diagram

```text
========================= INSIDE SADDLE PACK =========================
  [ 5V USB Power Bank ] ===(USB Cable)===> [ ESP32-WROOM-32D ]
                                             | 3V3   (RED)    ---> [RED    3.3V Hub Strip]
                                             | GND   (BLACK)  ---> [BLACK  GND  Hub Strip]
                                             | IO21  (BLUE)   ---> [BLUE   SDA  Hub Strip]
                                             | IO22  (YELLOW) ---> [YELLOW SCL  Hub Strip]
                                             | IO33  (GREEN)  ---------------------------\
                                             | IO4   (WHITE, optional) ---\              |
                                             | IO25  (ORANGE) -> Buzzer   |              |
                                                                          |              |
   (Recommended: wire MPL3115A2 0x60 right onto the 4 Hub Strips          |              |
    inside the vented pack on short RED / BLACK / BLUE / YELLOW leads!)   |              |
======================== PACK ZIPPER EXIT ============================    |              |
                                                                          v              v
  HARNESS A: Short External OLED Lead (10-15 cm, outside pack)            |   HARNESS B: Sensor Sled Cable (15-30 cm)
  Twist (BLUE+BLACK) and (YELLOW+RED) + downward drip loop:               |   Twist (BLUE+BLACK) and (YELLOW+RED) + GREEN:
  +---------------------------------------------------+                   |   +--------------------------------------------+
  | Wemos 0.66" 64x48 OLED Shield (Front / Glass Up)  |                   |   | Rigid Co-Aligned Sensor Sled               |
  |   Left 8-Pin Header        Right 8-Pin Header     |                   |   | (+X and +Y arrows parallel on Accel+Gyro!) |
  |   [RST] <-- WHITE (opt)    [TX ] (empty)          |                   \-->|                                            |
  |   [A0 ] (empty)            [RX ] (empty)          |                       | 1. MMA8452Q (0x1D):                        |
  |   [D0 ] (empty)            [D1 ] <-- YELLOW (SCL) |                       |    RED->3.3V  BLACK->GND  GREEN->I1        |
  |   [D5 ] (empty)            [D2 ] <-- BLUE   (SDA) |                       |    BLUE->SDA  YELLOW->SCL (I2 empty)       |
  |   [D6 ] (empty)            [D3 ] (empty)          |                       |                                            |
  |   [D7 ] (empty)            [D4 ] (empty)          |                       | 2. ITG-3200 (0x69) [daisy-chain rails]:    |
  |   [D8 ] (empty)            [G  ] <-- BLACK  (GND) |                       |    RED--->VDD + short RED bridge--->VIO!   |
  |   [3V3] <-- RED (3.3V)     [5V ] (DO NOT CONNECT!)|                       |    BLACK->GND + short BLACK bridge->CLK!   |
  +---------------------------------------------------+                       |    BLUE-->SDA   YELLOW-->SCL (INT empty)   |
                                                                              |                                            |
                                                                              | 3. MPL3115A2 (0x60) [if not inside pack]:  |
                                                                              |    RED->3.3V  BLACK->GND  BLUE->SDA        |
                                                                              |    YELLOW->SCL (cut I2C PU jumper!)        |
                                                                              +--------------------------------------------+
```

### 2. Wire-by-Wire Checklist (Do in Order)

1. **Pack Hub Bus (Breadboard Rails or 4 Perfboard Strips Next to ESP32):**
   - **RED:** `ESP32 3V3` -> **RED (`3.3V`)** bus strip
   - **BLACK:** `ESP32 GND` -> **BLACK (`GND`)** bus strip
   - **BLUE:** `ESP32 GPIO 21` (`D21`) -> **BLUE (`SDA`)** bus strip
   - **YELLOW:** `ESP32 GPIO 22` (`D22`) -> **YELLOW (`SCL`)** bus strip

2. **Harness A — External Wemos `0.66" 64×48` OLED (`0x3C`, `10–15 cm` lead):**
   *(Hold the Wemos OLED shield with the glass screen facing you)*
   - **RED** (from `3.3V` strip) -> OLED **`3V3`** *(bottom-left pin — **do NOT touch `5V` on bottom-right!**)*
   - **BLACK** (from `GND` strip) -> OLED **`G`** *(7th pin down on right header, directly above `5V`)*
   - **YELLOW** (from `GPIO 22 / SCL` strip) -> OLED **`D1`** *(3rd pin down on right header)*
   - **BLUE** (from `GPIO 21 / SDA` strip) -> OLED **`D2`** *(4th pin down on right header)*
   - **WHITE** *(optional, from `ESP32 GPIO 4`)* -> OLED **`RST`** *(top-left pin; leave unconnected unless an older V1.0 shield won't wake on 4 wires)*

3. **Harness B — Remote Sensor Sled (`15–30 cm`, 5-wire bundle):**
   - **On `MMA8452Q` (`0x1D`):**
     - **RED** -> **`3.3V`**
     - **BLACK** -> **`GND`**
     - **BLUE** -> **`SDA`**
     - **YELLOW** -> **`SCL`**
     - **GREEN** (direct from `ESP32 GPIO 33`) -> **`I1`** *(leave `I2` empty)*
   - **On `ITG-3200` (`SEN-11977`, `0x69` — daisy-chained from `MMA8452Q` rails on the sled):**
     - **RED** -> **`VDD`** **+ short RED jumper across to `VIO`** *(both required!)*
     - **BLACK** -> **`GND`** **+ short BLACK jumper across to `CLK`** *(required unless back `CLK` solder jumper is bridged; leave `INT` empty)*
     - **BLUE** -> **`SDA`**
     - **YELLOW** -> **`SCL`**
   - **On `MPL3115A2` (`SEN-11084`, `0x60` — wired at the Pack Hub strips OR daisy-chained on the sled):**
     - **RED** -> **`3.3V`** *(labeled `3.3V` or `VCC`/`VDD`; if board also has `VDDIO`, tie short **RED** bridge to `3.3V`)*
     - **BLACK** -> **`GND`** *(leave `INT1` and `INT2` empty)*
     - **BLUE** -> **`SDA`**
     - **YELLOW** -> **`SCL`**

4. **Harness C — Inside-Pack Buzzer (`CET12A3.5`):**
   - **Option A (Simple Bench Direct Drive — 2 wires):**
     ```text
     ESP32 GPIO 25 --- (ORANGE) ---> [ 100 Ω ] ---> (+) CET12A3.5 (-) --- (BLACK) ---> GND Strip
     ```
   - **Option B (Full `85 dB` Saddle-Pack NPN Driver — Recommended for Bike):**
     ```text
     RED (3.3V Strip) o----------------+-------------------o (+) CET12A3.5
                                       |                          |
                                   [1N4148] (stripe/cathode up)  Buzzer
                                       |                          |
                                       +-------------------+------o (-)
                                                           |
                                                         |/  Collector
     ESP32 GPIO 25 --- (ORANGE) ---> [ 1 kΩ ] -----------|   2N2222 / PN2222A (NPN)
                                                         |\  Emitter
                                                           |
     BLACK (GND Strip) o-----------------------------------+
     ```

### 3. 30-Second Multimeter Check (Before Plugging Into Your Mac!)
1. **No power short:** Resistance between **RED (`3.3V`)** and **BLACK (`GND`)** reads `> 1 kΩ` (**never `0 Ω`**).
2. **Zero `5V` connections:** Confirm nothing is connected to `ESP32 5V/VIN` or `OLED 5V`.
3. **Gyro jump-outs:** Verify `0 Ω` continuity from **RED** to **both** `ITG-3200 VDD` and `VIO`, and `0 Ω` from **BLACK** to **both** `ITG-3200 GND` and `CLK`.

---

## Step 4: Step-by-Step Programming on macOS CLI (`arduino-cli`)

> **Library Rule (`NimBLE-Arduino 1.4.3` Only):**
> `SaddlePodV1.ino` requires **only one** external library: **`NimBLE-Arduino` pinned to `1.4.3`** (`2.x` breaks BLE callback signatures). All sensor (`MMA8452Q`, `ITG-3200`, `MPL3115A2`) and `0.66"` `SSD1306` OLED drivers are built directly into `SaddlePodV1.ino`.

### 4.1 Install `arduino-cli` & Add Espressif Board Index (One-Time Setup)
Open **Terminal** on your Mac and run:

```bash
brew install arduino-cli
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
```
*(If `arduino-cli config init` says a config file already exists, skip `init` and run the `config add` line.)*

### 4.2 Install the ESP32 Core & Pinned `NimBLE-Arduino@1.4.3`

```bash
arduino-cli core install esp32:esp32@2.0.17
arduino-cli lib install "NimBLE-Arduino@1.4.3"
arduino-cli lib list
```
Confirm `arduino-cli lib list` shows **`NimBLE-Arduino 1.4.3`**.

### 4.3 Plug In Your ESP32 & Find Its macOS `/dev/cu.*` Port

1. Leave the ESP32 **unplugged** and list current macOS serial devices:
   ```bash
   ls /dev/cu.*
   ```
2. Plug the `ESP32-WROOM-32D` into your Mac with a **USB data cable** (laying the sensors flat on your desk) and run:
   ```bash
   ls /dev/cu.*
   arduino-cli board list
   ```
3. Note the **new** `/dev/cu.*` port that appeared (always use **`/dev/cu.*`**, never `/dev/tty.*` which blocks on macOS):
   - CP2102 USB-UART chip: `/dev/cu.usbserial-0001` or `/dev/cu.SLAB_USBtoUART`
   - CH9102 / CH340 chip: `/dev/cu.wchusbserial*` or `/dev/cu.usbmodem*`
   - *(If **no** new `/dev/cu.*` device appears when you plug in the ESP32, swap your USB cable — charge-only cables lack `D+`/`D-` data wires.)*

4. Store your port in a shell variable for the next steps:
   ```bash
   PORT=/dev/cu.usbserial-0001   # <-- replace with your exact /dev/cu.* path!
   ```

### 4.4 Compile `SaddlePodV1.ino` (With `LittleFS` Partition & `240 MHz` Enabled)

From the root of your `saddlepod` repository:

```bash
cd /Users/rick/projects/saddlepod

arduino-cli compile \
  --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
  firmware/v1-esp32-prototype/SaddlePodV1
```
*(Setting `PartitionScheme=default` explicitly guarantees the `1.2MB APP / 1.5MB SPIFFS` layout required for `LittleFS` `/ride.bin` logging.)*

### 4.5 Flash (Upload) Firmware to the ESP32

Keep the sensor sled **flat and still** on your desk and run:

```bash
arduino-cli upload \
  -p "$PORT" \
  --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
  firmware/v1-esp32-prototype/SaddlePodV1
```

- **If Terminal pauses at `Connecting........_____`:** Hold down the **`BOOT`** button on the ESP32, tap and release **`EN`**, wait until `Writing at 0x00010000... (xx %)` begins, then release **`BOOT`**.
- **If a CH340/CH9102 board errors mid-upload at `921600`:** Re-run with `UploadSpeed=115200`:
  ```bash
  arduino-cli upload \
    -p "$PORT" \
    --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=115200 \
    firmware/v1-esp32-prototype/SaddlePodV1
  ```

### 4.6 Open the Live `115200` Serial Monitor in macOS Terminal

```bash
arduino-cli monitor -p "$PORT" -c baudrate=115200
```
- Tap **`EN`** once on the ESP32 (keeping sensors still) to watch the clean boot self-test.
- **Important:** Always press **`Ctrl + C`** to close `arduino-cli monitor` before running another `arduino-cli upload` (otherwise macOS reports `Resource busy` on `$PORT`).

<details>
<summary><strong>Alternative: Flashing via Arduino IDE 2.x GUI</strong></summary>

1. **Preferences -> Additional Boards Manager URLs:** `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
2. **Boards Manager:** Install **`esp32`** by Espressif Systems (`2.0.17`).
3. **Library Manager:** Install **`NimBLE-Arduino`** version **`1.4.3`** by h2zero.
4. Open `firmware/v1-esp32-prototype/SaddlePodV1/SaddlePodV1.ino`, select **Board:** `ESP32 Dev Module`, **CPU Frequency:** `240MHz`, **Partition Scheme:** `Default 4MB with spiffs (1.2MB APP/1.5MB SPIFFS)`, **Port:** `/dev/cu.usbserial-*`, and click **Upload**.
</details>

---

## Step 5: Bench Verification — Serial, External OLED, `BOOT` Button & BLE

### 5.1 Verify Boot Self-Test on Serial & `0.66"` OLED
Press **`EN`** once while the sensors sit flat and still:
1. You hear **1 short boot chirp (`40 ms`)**.
2. The external **`0.66"` OLED** lights up for `3.5s` with the **`SADDLEPOD`** self-test card showing `ACC 1D: OK`, `GYR 69: OK`, `BAR 60: OK`, `FS : OK`. *(If an accel/gyro wire is loose, it displays **`I2C FAULT!`** naming the exact sensor and auto-recovers as soon as you fix the wire!)*
3. Your macOS terminal (`arduino-cli monitor`) prints:
   ```text
   [OLED] Wemos 0.66" 64x48 SSD1306 online at 0x3C
   I2C Check -> MMA8452Q: 0x2A (expect 0x2A) | ITG-3200: 0x69 (expect 0x68/0x69) | MPL3115A2: 0xC4 (expect 0xC4)
   [TARE] Hold bike upright & still for 0.5s (zeroing gyro + 3D saddle-bag angle)...
   [TARE] Up:(0.00,0.00,1.00) Fwd:(1.00,0.00,0.00) GyroOff:(-0.4,0.2,-0.1)
   Sway: 0.2d | Lurch:0.01G | Surf:SMOOTH    | Drop:UP  (0) | VSpd:+0.00m/s | Air:   0ms Whip: 0.0d Jumps:0
   ```

### 5.2 Test the Onboard `BOOT` Button (`GPIO 0`) & All 5 OLED Views

![External 0.66" OLED Screens and BOOT Button Controls](images/v1-oled-screens-and-buttons.svg)

```mermaid
flowchart LR
  Boot["Power On / EN Reset"] --> SelfTest["3.5s Boot Self-Test Card"]
  SelfTest --> P1["1:LIVE (1Hz Telemetry)"]
  P1 -- "Short Press BOOT (<1.5s)" --> P2["2:IMU 4HZ (Roll/Pitch/Mount)"]
  P2 -- "Short Press BOOT" --> P3["3:MTB (Latched Jump + Alt)"]
  P3 -- "Short Press BOOT" --> P4["4:DIAG BUS (I2C Err + Flash REC)"]
  P4 -- "Short Press BOOT" --> P5["5:STEALTH (OLED 0xAE Off)"]
  P5 -- "Short Press BOOT" --> P1
  P1 & P2 & P3 & P4 & P5 -- "Hold BOOT 1.5s" --> Tare["3s Hands-Free Tare Countdown"]
  Tare -- "0.5s Sample + 3 Chirps" --> TareOK["4s TARE OK! Card"] --> P1
  P1 & P2 & P3 & P4 -- "BLE Away + Idle Timeout" --> Parked["Parked Alarm Armed (OLED Blanked)"]
  Parked -- "BLE Reconnect or BOOT Click" --> P1
```

1. **Short-press `BOOT` (`< 1.5s`) repeatedly** to cycle through all 5 screens:
   - **`1:LIVE`** — 1 Hz live BLE/flash metrics (`BT-` advertising / `BT*` connected).
   - **`2:IMU 4HZ`** — 4 Hz real-time `ROL`, `PIT`, `MAG` (`1.00G` at rest), `CHT`, and `MNT` (sensor mount tilt angle). Tilt the sensor sled left/right and fore/aft to watch `ROL` and `PIT` respond smoothly!
   - **`3:MTB`** — Latched **last jump** `AIR`, `WHP`, and `LND` (held until the next jump so you can read the OLED behind the saddle after stopping), plus `DRP` and live barometric `ALT` in meters.
   - **`4:DIAG BUS`** — Confirm **`1D+69+ 60+`**, **`I2CErr   0`** while gently flexing your wires, **`REC`** ticking up `1, 2, 3...` once per active second into `/ride.bin`, and **`ARM IN XXs`** counting down when BLE is disconnected.
   - **`STEALTH` (`OLED OFF`)** — Blanks the OLED (`0xAE`, `0 mA`). Click **`BOOT`** once more to wake back to **`1:LIVE`**.
2. **Test Hands-Free 3D Auto-Tare (`1.5s` Long Press on `BOOT`):**
   - Prop the sensor sled at a `25°–45°` pitched angle.
   - Hold **`BOOT`** for **`1.5 seconds`** until it chirps and the OLED displays **`3D TARE / IN 3s...`**.
   - Let go of `BOOT` during the `3.. 2.. 1..` tick chirps. At `0`, it samples for `0.5s`, plays **3 fast chirps**, flashes **`TARE OK!`** (`TILT ~30d`), and zeros `ROL` and `PIT` to `0.0d` on **`2:IMU 4HZ`**! *(Tip: tapping `BOOT` during the 3s countdown cancels the tare.)*

### 5.3 Test Baro, BLE Gauges (`web-debugger`) & Parked Alarm
1. **Barometer Lift Test:** Lift the `MPL3115A2` smoothly `~1.8 m` from floor to overhead over 2 seconds -> watch `VSP` hit **`+0.40` to `+0.90m`** on `1:LIVE` and `ALT` rise `~2m` on `3:MTB`.
2. **Web Bluetooth Console (in a second macOS Terminal tab):**
   ```bash
   cd /Users/rick/projects/saddlepod
   uv run python -m http.server 8000 -d web-debugger
   ```
   Open **`http://localhost:8000`** in **Google Chrome** or **Edge**, click **Connect SaddlePod**, confirm `1:LIVE BT*` appears on the OLED, test **Dump `/ride.bin`**, and click **Clear Flash Log** (`REC` resets to `0` on `4:DIAG BUS`).
3. **Parked Cafe Alarm Check:** Close the `http://localhost:8000` tab and leave the sensors still for `30s` (watch `ARM IN` count down to `0s` on `4:DIAG BUS`). Listen for **2 short chirps** and confirm the external OLED **blanks automatically**. Click **`BOOT`** (or reconnect BLE during a bump's `2.5s` grace window) to wake and disarm.

---

## Step 6: Solder Split-Pack Harness, Set 3-Min Ride Timeout & Mount on Bike

### 6.1 Set the 3-Minute Outdoor Alarm Timeout & Re-Flash via macOS CLI
1. Open `firmware/v1-esp32-prototype/SaddlePodV1/SaddlePodV1.ino` and change line 16 from `30s` bench timeout to `3 minutes` (`180000UL`):
   ```cpp
   #define ALARM_IDLE_MS 180000UL
   ```
2. Make sure `arduino-cli monitor` is closed (`Ctrl + C`), then compile and upload from Terminal:
   ```bash
   arduino-cli compile \
     --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
     firmware/v1-esp32-prototype/SaddlePodV1 && \
   arduino-cli upload \
     -p "$PORT" \
     --fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240,UploadSpeed=921600 \
     firmware/v1-esp32-prototype/SaddlePodV1
   ```

### 6.2 Solder & Strain-Relieve the Harnesses
1. **Cut `MPL3115A2`'s `I2C PU` Jumper:** Sever the tiny `1 kΩ` `I2C PU` jumper trace on `MPL3115A2` so your two I2C branches run on clean `~1.6–2.3 kΩ` pull-ups.
2. **Twist the Two I2C Pairs:** On both Harness A (`10–15 cm` to OLED) and Harness B (`15–30 cm` to sensor sled), twist **BLUE (`SDA`) + BLACK (`GND`)** together and twist **YELLOW (`SCL`) + RED (`3.3V`)** together, then bundle with heat-shrink collars and zip-tie strain relief at every board edge so trail vibration never pulls directly on solder joints.
3. **Rigid IMU Sled:** Solder or bolt `MMA8452Q` and `ITG-3200` onto the same small perfboard with **`+X` and `+Y` arrows parallel**.

### 6.3 Splash Protection & Bike Installation
1. **Inside the Pack (Vented Pouch):** Slip the ESP32 + Hub (`+ MPL3115A2` if housed inside the pack) into a heavy zip-top pouch **with 2 tiny breather pinholes poked on the sheltered underside** so `MPL3115A2` senses real hill climbs/descents without trapped-air spikes. Plug into your 5V USB power bank, pad metal tools separately, and aim the `CET12A3.5` buzzer at the zipper teeth.
2. **External `0.66"` OLED (Outside Pack, Not on Handlebar):** Slip clear heat-shrink tubing over the Wemos `0.66"` OLED board, route its short `10–15 cm` wire out of the zipper corner with a **downward drip loop** (so rain drips off the wire instead of wicking into the pack or screen pins), and velcro/strap it neatly against the rear/side of the pack where you can glance at it when stopped.
3. **Wired Sensor Sled:** Strap or foam-tape the rigid `MMA8452Q` + `ITG-3200` sled firmly under the saddle rails, seatpost head, or tight top-front nose of the pack with its **`+X` arrows pointing roughly forward** (`0°–60°` pitch is fine). Slam your dropper post completely to verify full rear-tire clearance!

### 6.4 Hands-Free Trailhead 3D Auto-Tare (No Phone Needed)
1. Hold **`BOOT`** (`GPIO 0`) inside the pack for **`1.5 seconds`** until you hear the high confirmation beep (`3D TARE / IN 3s...` on the external OLED).
2. Let go, zip/settle the pack, and hold the bike **upright and stationary on level ground** through the `3.. 2.. 1..` ticks until you hear the **triple fast chirp** (`TARE OK!`).
3. Click **`BOOT`** to check **`2:IMU 4HZ`** (`ROL +0.0d`, `PIT +0.0d`) and **`4:DIAG BUS`** (`1D+69+ 60+`, `I2CErr   0`). Optionally click once more onto **`STEALTH`** to turn the OLED off while riding.

---

## Step 7: Garmin Head-Unit & Post-Ride Strava Sync (Optional)

- **Garmin Edge / Fenix (`garmin-connectiq/`):** Compile `SaddlePod.prg` (`monkeyc -d edge840 -f garmin-connectiq/monkey.jungle -o garmin-connectiq/bin/SaddlePod.prg -y developer_key.der`), copy to `GARMIN/APPS/`, and add the **SaddlePod Motion** field (make sure `web-debugger` is closed so BLE is advertising). Records all **12 developer `.FIT` fields**.
- **Post-Ride Strava Blackbox (`backend-go/`):** Dump `/ride.bin` via `web-debugger/index.html` and `POST` it to `http://localhost:8080/api/pod-logs?athlete_id=<ID>`.

---

## Step 8: Troubleshooting & Chirp / OLED Fault Reference

### Buzzer Chirp Decoder

| Chirp Pattern | Meaning |
| :--- | :--- |
| **1 short chirp** (`40 ms`) | Cold boot complete |
| **1 short high click** (`20 ms @ 2.5 kHz`) | **`BOOT` Short Press:** Woke OLED or advanced to next debug page |
| **1 low click** (`35 ms @ 1.6 kHz`) | **`BOOT` Short Press -> `STEALTH`:** Turning external OLED off (`0xAE`) |
| **1 high beep + 1 Hz ticks** (`90 ms` -> `3.. 2.. 1..`) | **`BOOT` Long Press (`1.5s`):** Hands-free 3s countdown before 3D Auto-Tare |
| **3 chirps every 2s** (`80 ms x 3` loop) | **I2C Fault:** `MMA8452Q` (`0x1D`) or `ITG-3200` (`0x69`) missing — check external OLED `I2C FAULT!` screen for exact sensor |
| **3 fast chirps** (`45 ms x 3`) | **3D Saddle-Bag Auto-Tare (`BOOT` 1.5s hold or BLE `0x03`)** saved |
| **1 medium chirp** (`70 ms`) | Toggled (`0x04`) to **USB Power-Bank Keepalive Mode** (`80 MHz`) |
| **2 medium chirps** (`70 ms x 2`) | Toggled (`0x04`) to **EXT0 Microamp Deep-Sleep Mode** (LiPo only) |
| **2 short chirps** (`60 ms x 2`) | **Parked Bike Alarm ARMED** (external OLED blanks automatically) |
| **2 long chirps** (`180 ms x 2`) | **Alarm Strike 1:** Warning chirp (after 2.5s BLE grace window) |
| **10 long chirps** (`300 ms x 10`) | **Alarm Strike 2:** Full siren |

### Common Hardware & macOS CLI Fixes

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| No `/dev/cu.usbserial*` or `/dev/cu.wchusbserial*` appears on macOS | Charge-only USB cable | Swap to a verified USB data cable and re-run `ls /dev/cu.*`. |
| `arduino-cli upload` fails with `Resource busy` | `arduino-cli monitor` (or Arduino IDE Serial Monitor) is still open | Press **`Ctrl + C`** in the monitor terminal tab, then re-run `upload`. |
| `arduino-cli upload` stalls at `Connecting........_____` | ESP32 auto-reset transistor didn't trigger bootloader | Hold **`BOOT`**, tap **`EN`**, wait for `Writing at 0x00010000...`, then release **`BOOT`**. |
| Upload fails partway (`Timed out waiting for packet header`) | `921600` baud too fast for CH340/CH9102 USB bridge | Change `UploadSpeed=921600` to `UploadSpeed=115200` in the `--fqbn` flag. |
| OLED stays dark on boot (Serial works fine) | `D1`/`D2` swapped, wired to `5V` instead of `3V3`, or V1.0 shield needs `RST` | Check **RED -> `3V3`** (bottom-left), **BLACK -> `G`**, **YELLOW -> `D1`**, **BLUE -> `D2`**; add **WHITE (`GPIO 4`) -> `RST`** if V1.0 shield, then click `BOOT`. |
| OLED shows `I2C FAULT! / GYR 69:ERR` & 3-chirp loop | `ITG-3200` `VIO` or `CLK` missing | Bridge **RED (`3.3V`)** to **both `VDD` and `VIO`**, and **BLACK (`GND`)** to **both `GND` and `CLK`**. |
| `I2CErr` climbs above `0` on `4:DIAG BUS` when shaking wires | Combined pull-up too strong (`1 kΩ` on `MPL3115A2`) or untwisted loose wire | Cut `MPL3115A2` `I2C PU` jumper trace, twist `(BLUE+BLACK)` and `(YELLOW+RED)`, and inspect solder joints. |
| `[FS] LittleFS mount failed` (`FS : ERR` on OLED boot card) | Missing `PartitionScheme=default` flag | Re-compile & upload with `--fqbn esp32:esp32:esp32:PartitionScheme=default,CPUFreq=240`. |
| Garmin stuck on `POD SCAN` | `web-debugger/index.html` still connected on laptop/phone | Close the `web-debugger` browser tab so ESP32 resumes BLE advertising. |
