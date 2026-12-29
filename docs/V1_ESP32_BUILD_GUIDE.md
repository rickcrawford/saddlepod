# SaddlePod V1 ESP32 Step-by-Step Build Guide (3-Sensor Edition)

End-to-end instructions to wire, flash, bench-test, pack, and calibrate the **SaddlePod V1** prototype using your **`ESP32-WROOM-32D`** (or `ESP32-WROOM-32`) board and all three SparkFun I2C sensors (**`MMA8452Q`** accelerometer + **`SEN-11977` `ITG-3200`** gyroscope + **`MPL3115A2`** barometric altimeter).

---

## What You Are Building

SaddlePod V1 runs a **200 Hz 6-axis IMU fusion loop** paired with **1 Hz non-blocking barometric altimetry** inside your saddle bag, powered by a small 5V USB power bank:
- **Live 1 Hz BLE Telemetry (`20 bytes`):** Streams Saddle Sway, Pedal Lurch, Trail Chatter, Surface Class (`Smooth` / `Dirt` / `Gravel` / `Washboard` / `Rock`), Baro-Assisted Dropper Post State (`Up` / `Mid` / `Down` + actuation count), Barometric Vertical Speed (`m/s` climb/descent), and MTB Jump Airtime / Whip Angle / Landing G to a Garmin head unit (`garmin-connectiq/`) or Web Bluetooth console (`web-debugger/index.html`).
- **Baro + IMU Dropper Fusion:** `MPL3115A2` vertical climb/descent rate (`m/s`) prevents smooth flow-trail descents (`< -0.60 m/s`) from falsely resetting dropper state to `UP`, while confirming seated-pedaling climbs (`> +0.35 m/s`) twice as fast.
- **3D Saddle-Bag Auto-Tare (`0x03`):** Learns the board's resting pitch/cant inside a zipped saddle bag in 0.5 seconds so you don't need a rigid saddle-rail mount for V1.
- **Onboard Blackbox (`/ride.bin`):** Logs 24-byte binary records at 1 Hz to ESP32 `LittleFS` flash (`~86.4 KB/hour`) for post-ride extraction and deterministic Strava merging (`backend-go/`).
- **Proximity-Disarmed Cafe Alarm:** Arms after idle timeout when you walk away with your Garmin/phone, keeps standard 5V USB power banks awake at `80 MHz` (`~28–35 mA`), gives a 2.5-second BLE auto-disarm window on motion, and escalates from a 2-chirp warning (Strike 1) to a 10-chirp siren (Strike 2).

---

## Step 1: Parts List (BOM) & Tools

### Required Parts

| Qty | Component | Part / Spec | Role & Notes |
| :--- | :--- | :--- | :--- |
| **1** | **ESP32 Board** | **`ESP32-WROOM-32D` DevKit** *(use `-32D` for best BLE antenna range; `ESP32-WROOM-32` as spare/bench)* | Classic dual-core ESP32 (`ESP32 Dev Module` in Arduino IDE). Do **not** use the 16-pin `ESP8266` D1 mini (no BLE). |
| **1** | **Sensor 1: Accelerometer** | SparkFun **`MMA8452Q`** Breakout (**`SEN-12756`**) | I2C **`0x1D`**. **3.3V only (`3.6V` max)**. `200 Hz` `±8g` ride mode + `EXT0` wake IRQ (`I1`). |
| **1** | **Sensor 2: Gyroscope** | SparkFun **`ITG-3200`** Breakout (**`SEN-11977`**) | I2C **`0x69`**. **3.3V only (`3.6V` max)**. `200 Hz` `±2000°/s` roll/pitch/whip rates. Requires **both `VDD` and `VIO` on `3V3`**, and **`CLK` on `GND`**. |
| **1** | **Sensor 3: Baro Altimeter** | SparkFun **`MPL3115A2`** Breakout (**`SEN-11084`**) | I2C **`0x60`**. **3.3V only (`3.6V` max)**. `1 Hz` `OSR=128` (`~0.3 m` res) climb/descent vertical speed & dropper descent hold. |
| **1** | **Passive Buzzer** *(optional for initial bench test)* | Same Sky / CUI **`CET12A3.5`** (`12 mm`, `3.5V`, `2048 Hz` magnetic buzzer) | Must be a **passive** transducer driven by `tone(25, 2048)`, not an active DC buzzer. |
| **1** | **Buzzer Driver Parts** | *Bench build:* `1x 100 Ω` resistor<br>*Full 85 dB bag build (recommended):* `1x 2N2222` NPN + `1x 1 kΩ` resistor + `1x 1N4148` diode | Switching `3V3` through a `2N2222` delivers full `85 dB` volume through saddle-bag fabric without overloading `GPIO 25`. |
| **1** | **Breadboard -> Perfboard** | Solderless breadboard + jumper wires (bench test), then small perma-proto board (`~45 x 65 mm`) + `22–26 AWG` wire | Test on a breadboard in Steps 3–5 first, then solder onto perfboard before riding on trails. |
| **1** | **Power & Vented Pouch** | Compact **5V USB power bank** (`2,500–5,000 mAh`) + short USB cable + heavy zip-top bag **with 2 tiny breather pinholes** | Use a **data + power** USB cable for flashing from your computer. |

---

## Step 2: Pre-Wire Prep & Physical Layout for All 3 Sensors

> **CRITICAL VOLTAGE WARNING (`3.3V` ONLY):** `MMA8452Q`, `ITG-3200`, and `MPL3115A2` all have an absolute maximum rating of **`3.6V`**. Keep the ESP32's `5V` / `VIN` pin completely disconnected from the sensor rails.

### 1. `SEN-11977` (`ITG-3200` Gyroscope — `0x69`)
1. **Tie `CLK` to `GND`:** Either bridge the tiny 2-pad **`CLK`** solder jumper on the back of `SEN-11977` with a dab of solder, **or** run a jumper wire from the `CLK` pin to `GND`. Never leave `CLK` floating.
2. **Power BOTH `VDD` and `VIO` from `3V3`:** `VDD` powers the gyro core and `VIO` powers its I2C pins. Leaving `VIO` floating causes `ITG-3200: 0x00` and locks up I2C.
3. **Leave `AD0` untouched** (factory default **`0x69`**).

### 2. `MMA8452Q` (Accelerometer — `0x1D`)
1. **Leave `SA0` open** on the back of the board (factory default **`0x1D`**).

### 3. `MPL3115A2` (Barometric Altimeter — `0x60`)
1. **Keep the metal pressure vent hole clear:** Do not put tape, hot glue, or conformal coating over the tiny pinhole on top of the silver `MPL3115A2` metal cap.
2. **I2C Pull-Up Resistor Note (`1 kΩ` onboard):**
   - `MMA8452Q` and `ITG-3200` each have `4.7 kΩ` onboard pull-ups, while SparkFun's `MPL3115A2` (`SEN-11084`) has strong **`1 kΩ`** onboard pull-ups (`~690 Ω` combined in parallel).
   - **On a breadboard:** Plug all three in as-is first — ESP32 and all three sensors usually ACK fine at `400 kHz` on short wires.
   - **For your permanent soldered perfboard (or if `I2C Check` ever fails to ACK):** Use a hobby knife to sever the tiny **`I2C PU`** pull-up jumper traces on the `MPL3115A2` PCB so the bus runs on the ideal `~2.35 kΩ` combined pull-ups from the other two boards (and saves `~3 mA`).

### 4. Co-Aligning the Sensors on Your Breadboard / Perfboard
- **`MMA8452Q` and `ITG-3200` MUST share identical axes:** Place both component-side up with their printed silkscreen **`+X` arrows pointing the exact same direction** and **`+Y` arrows parallel**. (The 3D Saddle-Bag Auto-Tare projects both accel and gyro vectors through one shared rotation matrix.)
- **`MPL3115A2` orientation does NOT matter:** Air pressure is omnidirectional, so you can orient the `MPL3115A2` breakout at any angle that makes wiring neat!

```text
   +--------------------------------------------------------------------+
   |  BREADBOARD / PERFBOARD TOP VIEW                                   |
   |                                                                    |
   |   +---------------+   +---------------+   +-----------------+      |
   |   |  MMA8452Q     |   |  ITG-3200     |   |  MPL3115A2      |      |
   |   |  (0x1D Accel) |   |  (0x69 Gyro)  |   |  (0x60 Baro)    |      |
   |   |      ^ +Y     |   |      ^ +Y     |   |   [ (o) Vent ]  |      |
   |   |      |        |   |      |        |   |  (Any rotation  | ---> Rough Bike
   |   |      +---> +X |   |      +---> +X |   |   is fine; keep |      Forward
   |   +---------------+   +---------------+   |   hole clear!)  |      |
   |    (Co-align +X and +Y on these two!)     +-----------------+      |
   |                                                                    |
   |   +---------------------------------------------+         (O)      |
   |   |          ESP32-WROOM-32D DevKit             |        Buzzer    |
   |   +---------------------------------------------+                  |
   +--------------------------------------------------------------------+
```

---

## Step 3: Complete 3-Sensor Wiring Guide

### Master Pin Map

| `ESP32-WROOM-32D` Pin | `MMA8452Q` (`0x1D`) | `ITG-3200` (`0x69`) | `MPL3115A2` (`0x60`) | `CET12A3.5` Buzzer | Function |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`3V3`** | `3.3V` | `VDD` **and** `VIO` | `3.3V` *(or `VCC`/`VDD`)* | *(Option B: Buzzer `+` & diode stripe)* | Regulated `3.3V` rail |
| **`GND`** | `GND` | `GND` **and** `CLK` | `GND` | Buzzer `-` *(or `2N2222` Emitter)* | Common ground |
| **`GPIO 21`** (`D21`/`G21`/`21`) | `SDA` | `SDA` | `SDA` | — | `400 kHz` Shared I2C Data |
| **`GPIO 22`** (`D22`/`G22`/`22`) | `SCL` | `SCL` | `SCL` | — | `400 kHz` Shared I2C Clock |
| **`GPIO 33`** (`D33`/`G33`/`33`) | `I1` *(or `INT1`)* | — | — | — | Motion Wake IRQ (`EXT0`) |
| **`GPIO 25`** (`D25`/`G25`/`25`) | — | — | — | `100 Ω` -> `+` *(Opt A)*<br>`1 kΩ` -> `2N2222` Base *(Opt B)* | `2048 Hz` PWM chirp & alarm |

*(Leave `MMA8452Q` `I2`, `ITG-3200` `INT`, and `MPL3115A2` `INT1`/`INT2` unconnected.)*

### 3-Sensor Shared Bus Schematic

```text
ESP32-WROOM-32D        MMA8452Q (0x1D)        ITG-3200 (0x69)        MPL3115A2 (0x60)
---------------        ---------------        ---------------        ----------------
3V3  o-----------------+---o 3.3V             +---o VDD              +---o 3.3V (VCC)
                       |                      +---o VIO (REQUIRED!)  |
                       +----------------------+----------------------+

GND  o-----------------+---o GND              +---o GND              +---o GND
                       |                      +---o CLK (REQUIRED!)  |
                       +----------------------+----------------------+

IO21 o-----------------+---o SDA              +---o SDA              +---o SDA
                       +----------------------+----------------------+

IO22 o-----------------+---o SCL              +---o SCL              +---o SCL
                       +----------------------+----------------------+

IO33 o---------------------o I1 (INT1)
```

### Step-by-Step Breadboard Wiring Checklist (Do in Order)

1. **Power & Ground Rails (2 wires):**
   - Connect `ESP32 3V3` to your breadboard red (`+`) rail.
   - Connect `ESP32 GND` to your breadboard blue/black (`-`) rail.
2. **Sensor 1 — `MMA8452Q` (5 wires):**
   - `3.3V` -> breadboard `+` (`3.3V`) rail
   - `GND` -> breadboard `-` (`GND`) rail
   - `SDA` -> `ESP32 GPIO 21`
   - `SCL` -> `ESP32 GPIO 22`
   - `I1` -> `ESP32 GPIO 33`
3. **Sensor 2 — `SEN-11977` `ITG-3200` (6 wires — or 5 if `CLK` solder jumper is bridged):**
   - `VDD` -> breadboard `+` (`3.3V`) rail
   - `VIO` -> breadboard `+` (`3.3V`) rail
   - `GND` -> breadboard `-` (`GND`) rail
   - `CLK` -> breadboard `-` (`GND`) rail
   - `SDA` -> shared `GPIO 21` (`SDA`) row
   - `SCL` -> shared `GPIO 22` (`SCL`) row
4. **Sensor 3 — `MPL3115A2` (4 wires):**
   - `3.3V` *(labeled `3.3V` or `VCC`/`VDD`)* -> breadboard `+` (`3.3V`) rail *(if your breakout has both `3.3V` and `VDDIO`/`VDD` pads, tie both to `3.3V`)*
   - `GND` -> breadboard `-` (`GND`) rail
   - `SDA` -> shared `GPIO 21` (`SDA`) row
   - `SCL` -> shared `GPIO 22` (`SCL`) row
5. **Buzzer Circuit (`GPIO 25` — can be added now or after Step 5 I2C check):**
   - **Option A (Simple Bench Direct Drive):**
     ```text
     ESP32 GPIO 25 o----[ 100 Ω ]----o (+) CET12A3.5 (-) o----o GND
     ```
   - **Option B (Full `85 dB` Saddle-Bag NPN Driver — Recommended for Bike):**
     ```text
     ESP32 3V3 o---------------------+-------------------o (+) CET12A3.5
                                     |                          |
                                 [1N4148] (stripe/cathode up)  Buzzer
                                     |                          |
                                     +-------------------+------o (-)
                                                         |
                                                       |/  Collector
     ESP32 GPIO 25 o----[ 1 kΩ ]-----------------------|   2N2222 / PN2222A (NPN)
                                                       |\  Emitter
                                                         |
     ESP32 GND o-----------------------------------------+
     ```

### Pre-Power Multimeter Check (30 Seconds Before First USB Plug-In)
1. **No rail short:** Resistance between breadboard `+` (`3.3V`) and `-` (`GND`) reads in the kilo-ohms, **not** `0 Ω`.
2. **No `5V` leak:** Confirm nothing is plugged into the ESP32 `5V` / `VIN` pin.
3. **Gyro `VIO` & `CLK` check:** Verify continuity from `3V3` to **both** `VDD` and `VIO` on `SEN-11977`, and from `GND` to `CLK`.

---

## Step 4: Arduino Setup & Flashing (`ESP32-WROOM-32D`)

> **PINNED LIBRARY VERSION (`NimBLE-Arduino 1.4.3`):**
> Install **`NimBLE-Arduino` version `1.4.3`** (`1.4.x`). Do **not** install `NimBLE-Arduino 2.x` — version `2.x` changed callback virtual method signatures (`NimBLEConnInfo&`) and breaks BLE connect/write callbacks. No external sensor libraries are needed (`SaddlePodV1.ino` talks to all three sensors directly over `Wire` I2C registers).

### Option A: Arduino IDE 2.x (GUI)

1. **Add ESP32 Board Manager URL:**
   - Open **Arduino IDE -> Settings / Preferences**, and add to **Additional Boards Manager URLs**:
     ```text
     https://espressif.github.io/arduino-esp32/package_esp32_index.json
     ```
2. **Install ESP32 Core:**
   - Open **Tools -> Board -> Boards Manager**, search **`esp32`** by **Espressif Systems**, and install **`2.0.17`** (or `3.0.x` with `NimBLE-Arduino 1.4.3`).
3. **Install `NimBLE-Arduino 1.4.3`:**
   - Open **Tools -> Manage Libraries**, search **`NimBLE-Arduino`** by **h2zero**, pick **`1.4.3`** from the version dropdown, and click **Install**.
4. **Open Sketch & Select `Tools` Settings:**
   - Open `firmware/v1-esp32-prototype/SaddlePodV1/SaddlePodV1.ino`.
   - **Board:** **`ESP32 Dev Module`** *(matches your `ESP32-WROOM-32D` and `ESP32-WROOM-32`)*
   - **CPU Frequency:** `240MHz (WiFi/BT)`
   - **Partition Scheme:** **`Default 4MB with spiffs (1.2MB APP/1.5MB SPIFFS)`** *(required so `LittleFS` mounts `/ride.bin`)*
   - **Upload Speed:** `921600` *(drop to `115200` if upload fails)*
   - **Port:** Select `/dev/cu.usbserial-*` or `/dev/cu.SLAB_USBtoUART` (macOS) / `COMx` (Windows) / `/dev/ttyUSB0` (Linux).
5. **Bench vs. Ride Alarm Timeout (Line 14):**
   - Leave `#define ALARM_IDLE_MS 30000UL` (`30s`) for Step 5 bench testing.
   - Change to `#define ALARM_IDLE_MS 180000UL` (`3 minutes`) and re-upload before riding outdoors.
6. **Upload:**
   - Keep the breadboard **flat and stationary** on your desk and click **Upload**. *(If it stalls at `Connecting........_____`, hold the `BOOT` button on the ESP32 for 2 seconds.)*

### Option B: Command Line (`arduino-cli` on macOS / Linux)

```bash
brew install arduino-cli
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install esp32:esp32@2.0.17
arduino-cli lib install "NimBLE-Arduino@1.4.3"

arduino-cli board list
PORT=/dev/cu.usbserial-0001   # <-- replace with your ESP32 port
arduino-cli compile --fqbn esp32:esp32:esp32 firmware/v1-esp32-prototype/SaddlePodV1
arduino-cli upload -p "$PORT" --fqbn esp32:esp32:esp32 firmware/v1-esp32-prototype/SaddlePodV1
arduino-cli monitor -p "$PORT" -c baudrate=115200
```

---

## Step 5: Bench Bring-Up & 3-Sensor Verification

### 1. Confirm All Three `WHO_AM_I` IDs on Serial (`115200` Baud)
Open Serial Monitor at **`115200` baud** and press `EN` / `RST` on the `ESP32-WROOM-32D` while keeping the board flat and still. You should see all three hex IDs match (`0x2A`, `0x68`/`0x69`, and `0xC4`):

```text
I2C Check -> MMA8452Q: 0x2A (expect 0x2A) | ITG-3200: 0x69 (expect 0x68/0x69) | MPL3115A2: 0xC4 (expect 0xC4)
[TARE] Hold bike upright & still for 0.5s (zeroing gyro + 3D saddle-bag angle)...
[TARE] Up:(0.00,0.00,1.00) Fwd:(1.00,0.00,0.00) GyroOff:(-0.4,0.2,-0.1)
Sway: 0.2d | Lurch:0.01G | Surf:SMOOTH    | Drop:UP  (0) | VSpd:+0.00m/s | Air:   0ms Whip: 0.0d Jumps:0
```

### 2. Test Each Sensor Subsystem on Your Desk
- **Roll / Sway (`MMA8452Q` + `ITG-3200`):** Tilt the breadboard left and right `~15°` -> `Sway` climbs to `~25–30d`.
- **Chatter / Surface (`MMA8452Q`):** Tap the board rapidly on your desk -> `Surf` shifts from `SMOOTH` to `GRAVEL` / `WASHBOARD` / `ROCK`.
- **Barometric Vertical Speed (`MPL3115A2`):** Hold the breadboard near the floor, lift it smoothly overhead (`~1.8 m`) over 2 seconds -> watch `VSpd` rise to **`+0.40` to `+0.90m/s`**! Lower it smoothly back down -> watch `VSpd` dip to **`-0.40` to `-0.90m/s`**!
- **Jump & Whip (`MMA8452Q` + `ITG-3200`):** Once soldered (or holding jumpers secure), a quick `~20 cm` toss & firm catch (`>= 160 ms` freefall + `>= 1.8G` catch) latches `Air`, `Whip`, and increments `Jumps`.

### 3. Verify Live BLE Gauges, 3D Tare & Flash Dump in `web-debugger/index.html`
1. From the repository root, serve the Web Bluetooth console using `uv`:
   ```bash
   uv run python -m http.server 8000 -d web-debugger
   ```
2. Open **`http://localhost:8000`** in **Google Chrome** or **Microsoft Edge** (or **Bluefy** on iOS).
3. Click **Connect SaddlePod** and pair **`SaddlePod`**.
4. Verify all **7 live telemetry cards** update at 1 Hz — including **`Vert Speed (Baro)`** switching between `(FLT)`, `(CLB)` when lifted, and `(DSC)` when lowered!
5. Prop the board at a `30°–45°` tilt angle, hold still, and click **Tare Bag Angle (0.5s)** -> listen for **3 quick chirps** (or check `[TARE]` on Serial) and verify `Saddle Sway` zeros cleanly around the tilted angle.
6. Click **Dump `/ride.bin`** to verify a `saddlepod_<timestamp>.bin` download (`24 bytes` per active second), then click **Clear Flash Log**.

### 4. Verify the Parked Cafe Alarm
1. Close the `http://localhost:8000` tab so BLE disconnects, and leave the board still for `30 seconds`.
2. Listen for **2 short chirps** (`[ALARM] Armed in USB Power-Bank Keepalive Mode (80MHz)`).
3. Bump the board -> `2.5s` BLE grace window -> **Strike 1 (2 warning chirps)**. Bump again within 20s -> **Strike 2 (10-chirp siren)**. Reconnecting `web-debugger` during the `2.5s` window disarms silently.

---

## Step 6: Solder, Pack in Saddle Bag & Calibrate on Bike

1. **Solder & Set 3-Minute Ride Timeout:** Transfer the verified breadboard circuit onto a small solderable perfboard (keeping `MMA8452Q` and `ITG-3200` `+X`/`+Y` arrows co-aligned and `MPL3115A2`'s metal vent hole unobstructed). Optionally cut the `I2C PU` jumper on `MPL3115A2`, set `#define ALARM_IDLE_MS 180000UL` (`3 min`), and re-flash.
2. **Vented Splash Protection (Critical for `MPL3115A2`!):**
   - Slip the soldered board into a heavy zip-top freezer bag to prevent shorts against tools or damp fabric, **and poke 2 tiny pinholes on the sheltered bottom side** of the plastic pouch.
   - *Why:* An airtight sealed pouch traps pressurized air when you cinch the saddle-bag straps, blocking `MPL3115A2` from sensing real hill climbs and descents.
3. **High-Forward Saddle-Bag Placement:**
   - Plug into your 5V USB power bank inside the saddle bag.
   - Wedge the pod firmly into the **top-front nose** of the saddle bag against a rolled spare inner tube, with the **`+X` arrows pointing roughly forward** (`0°–60°` bag pitch is fine), metal tools padded separately, and the buzzer facing the zipper teeth.
   - Cinch saddle-rail and seatpost straps tight to eliminate bag swing, and slam your dropper post to verify full rear-tire clearance.
4. **On-Bike 3D Auto-Tare (`0x03`):**
   - Hold the bike **upright and stationary on level pavement**.
   - Connect `web-debugger/index.html`, tap **Tare Bag Angle (0.5s)**, and wait for the **triple chirp**.
   - **Disconnect/close `web-debugger`** right after taring if you are riding with a Garmin head unit (V1 pauses BLE advertising while a client is connected).

---

## Step 7: Garmin Head-Unit & Post-Ride Strava Sync (Optional)

- **Garmin Edge / Fenix (`garmin-connectiq/`):** Compile `SaddlePod.prg` (`monkeyc -d edge840 -f garmin-connectiq/monkey.jungle -o garmin-connectiq/bin/SaddlePod.prg -y developer_key.der`), copy to `GARMIN/APPS/`, and add the **SaddlePod Motion** field. Records all **12 developer `.FIT` fields** (including `Vertical Speed` in `m/s`).
- **Post-Ride Strava Blackbox (`backend-go/`):** Dump `/ride.bin` via `web-debugger/index.html` and `POST` it to `http://localhost:8080/api/pod-logs?athlete_id=<ID>`. The Go joiner appends Stability Efficiency, Sway, Jumps, Dropper count, Barometric Climb/Descent (`Baro: +Xm/-Ym`), and Surface breakdown to your Strava activity description.

---

## Step 8: Troubleshooting & Chirp Code Reference

### Buzzer Chirp Decoder

| Chirp Pattern | Meaning |
| :--- | :--- |
| **1 short chirp** (`40 ms`) | Cold boot complete |
| **3 chirps every 2s** (`80 ms x 3` loop) | **I2C Fault:** `MMA8452Q` (`0x1D`) or `ITG-3200` (`0x69`) missing on I2C |
| **3 fast chirps** (`45 ms x 3`) | **3D Saddle-Bag Auto-Tare (`0x03`)** saved |
| **1 medium chirp** (`70 ms`) | Toggled (`0x04`) to **USB Power-Bank Keepalive Mode** (`80 MHz`) |
| **2 medium chirps** (`70 ms x 2`) | Toggled (`0x04`) to **EXT0 Microamp Deep-Sleep Mode** (LiPo only) |
| **2 short chirps** (`60 ms x 2`) | **Parked Bike Alarm ARMED** |
| **2 long chirps** (`180 ms x 2`) | **Alarm Strike 1:** Warning chirp (after 2.5s BLE grace window) |
| **10 long chirps** (`300 ms x 10`) | **Alarm Strike 2:** Full siren |

### Common 3-Sensor Build Issues & Fixes

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `ITG-3200: 0x00` & 3-chirp loop | `SEN-11977` `VIO` or `CLK` left floating | Connect **both `VDD` and `VIO`** to `3V3`, and connect **`CLK` to `GND`**. |
| `MPL3115A2: 0x00` (`[WARN] MPL3115A2 not detected`) | Missing `3.3V`/`VDD` power or `SDA`/`SCL` loose on `MPL3115A2` | Verify `3.3V`, `GND`, `SDA (21)`, and `SCL (22)` on the `MPL3115A2` header. |
| Intermittent I2C read glitches with all 3 boards wired | Combined I2C pull-up too strong (`1 kΩ` on `MPL3115A2` + `2x 4.7 kΩ` = `690 Ω`) | Cut the `I2C PU` pull-up solder jumper traces on the `MPL3115A2` breakout so the bus runs at `2.35 kΩ`. |
| `VSpd` stays `0.00 m/s` on climbs/descents or jumps wildly when strapping bag | Splash pouch is sealed airtight or metal port hole on `MPL3115A2` is covered | Poke 2 tiny breather pinholes on the dry underside of the zip-top pouch and uncover the silver cap's vent hole. |
| Compile error or BLE buttons don't respond | `NimBLE-Arduino 2.x` installed instead of `1.4.3` | Downgrade `NimBLE-Arduino` to **`1.4.3`** in Arduino Library Manager. |
| `[FS] LittleFS mount failed` | Partition scheme has no SPIFFS/LittleFS space | Select **Tools -> Partition Scheme -> `Default 4MB with spiffs`** and re-flash. |
| Garmin stuck on `POD SCAN` | `web-debugger/index.html` still connected on phone/laptop | Close the `web-debugger` browser tab so ESP32 resumes BLE advertising. |

---

## Optional Appendix: V1 Bench-Only `0.66" 64×48` OLED Debug Screen (`0x3C`)

*(Note: **V2 and V3 are strictly headless with no screen.** Only V1 optionally uses the Wemos `0.66" 64×48` `SSD1306` OLED shield during breadboard or handlebar field tuning.)*

If wired onto the shared I2C bus (`3V3`, `G -> GND`, `D1 -> GPIO 22`, `D2 -> GPIO 21` at address `0x3C`), `64×48` pixels fits **`10 characters × 6 lines`** (`6×8` font), updated only at **1 Hz** so it never blocks the `200 Hz` IMU loop:

```text
1. Boot I2C Self-Test   2. Live 1 Hz Telemetry   3. 5s Jump / Tare Popup   4. Parked Alarm Armed
   +----------+            +----------+             +----------+              +----------+
   |SADDLEPOD |            |BT* LOG240|             |  JUMP!   |              |          |
   |ACC 1D OK |            |SWY  3.4d |             |  0.48s   |              | (DISPLAY |
   |GYR 69 OK |            |LRC 0.12G |             |WHP   22d |              |  OFF 0xAE|
   |BAR 60 OK |            |VSP+0.65m |             |LND  2.4G |              |  0 mA /  |
   |FS  OK    |            |DRP:UP  0x|             |TOT   #4  |              |  STEALTH)|
   |TARE  OK  |            |DIRT  J:0 |             |          |              |          |
   +----------+            +----------+             +----------+              +----------+
```
