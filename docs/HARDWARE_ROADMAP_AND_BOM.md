# Hardware Build Guide, Saddle-Bag Packing & V1-V3 BOM

> **Building V1 on an ESP32 right now?** Follow [`V1_ESP32_BUILD_GUIDE.md`](V1_ESP32_BUILD_GUIDE.md) for the complete step-by-step wiring schematics, Arduino IDE / `arduino-cli` library setup, bench bring-up tests, and chirp-code troubleshooting.

## 1. V1 ESP32 Prototype Wiring (3.3V Logic Strictly!)

**Warning:** Do not connect `5V` to either SparkFun breakout; both sensors are rated up to `3.6V` maximum.

### Pre-Wire Sensor Jumper Check
* **`SEN-11977` (`ITG-3200` Gyroscope, I2C `0x69`):**
  1. Connect **both** `VDD` and `VIO` to `3V3`.
  2. Close the tiny `CLK` solder jumper on the PCB (or wire `CLK` directly to `GND`) so the internal oscillator starts cleanly.
* **`SEN-12756` (`MMA8452Q` Accelerometer, I2C `0x1D`):**
  * Uses default I2C address `0x1D` and provides onboard `4.7k` I2C pull-ups for the shared bus.
  * Mount `MMA8452Q` and `ITG-3200` rigidly relative to each other with their printed **X arrows pointing the same direction** and **Y arrows parallel**.
* **`SEN-11084` (`MPL3115A2` Barometric Altimeter, I2C `0x60`):**
  * Shares `3V3`, `GND`, `SDA (GPIO 21)`, and `SCL (GPIO 22)` for 1 Hz non-blocking climb/descent vertical speed (`m/s`) and descent-aware dropper post hold. Orientation does not matter, but keep its metal pressure vent hole unobstructed and cut its `1 kΩ` `I2C PU` pull-up jumper on permanent perfboard builds so the bus runs on the `4.7k` pull-ups.

### Pin Map

| ESP32 Pin | Target Pin(s) | Function |
| :--- | :--- | :--- |
| `3V3` | Accel `3.3V` + Gyro `VDD` + Gyro `VIO` + Baro `3.3V` | 3.3V power rail |
| `GND` | Accel `GND` + Gyro `GND` + Gyro `CLK` + Baro `GND` | Shared ground |
| `GPIO 21` | Accel `SDA` + Gyro `SDA` + Baro `SDA` | 400 kHz I2C Data |
| `GPIO 22` | Accel `SCL` + Gyro `SCL` + Baro `SCL` | 400 kHz I2C Clock |
| `GPIO 33` | Accel `I1` | RTC `EXT0` wake-from-deep-sleep interrupt |
| `GPIO 25` | `100 ohm` resistor -> `CET12A3.5` Buzzer `+` (use `2N2222` NPN + `1k` base resistor in saddle bag for full 85 dB output) | `2048 Hz` warning chirp & alarm |
| `GND` | `CET12A3.5` Buzzer `-` | Buzzer return |

---

## 2. V1 Saddle-Bag Packing Checklist

1. **Vented Splash & Short Protection:** Slip the wired prototype into a heavy zip-top freezer bag so wet saddle-bag fabric or metal tools cannot short exposed 3.3V headers, and poke **2 tiny breather pinholes** on the sheltered underside so `MPL3115A2` senses real atmospheric pressure changes without bag-squeeze spikes.
2. **High-Forward Placement:** Wedge the pod tightly into the **top-front nose** of the saddle bag (closest to the seatpost head) using a spare inner tube as firm foam-like compression. Keep multi-tools and CO2 cartridges padded separately so they cannot clack against the IMU.
3. **Rough Fore-Aft Alignment + 3D Auto-Tare:** Orient the board so its printed **X arrow points generally forward** along the bike (any pitch angle from `0°` to `60°` is fine). Zip the bag shut, cinch the rail and seatpost straps tight to eliminate pendulum swing, hold the bike upright on level pavement, and tap **Tare Bag Angle** (`0x03`) in `web-debugger/index.html`.
4. **Buzzer Acoustic Path:** Aim the `CET12A3.5` sound hole directly against the closed zipper teeth so Cordura fabric doesn't swallow the 2048 Hz warning chirp.
5. **Dropper Tire Clearance:** Slam your dropper post completely and verify the bottom of the saddle bag clears your rear tire with extra margin for full rear-shock bottom-out.
6. **USB Power-Bank Keepalive:** Leave `POWERBANK_KEEPALIVE_DEFAULT` set to `true` when powering V1 from a standard 5V USB power bank so parked alarm standby (`~28-35 mA` at `80 MHz`) prevents the battery pack from auto-shutting off. Toggle to `false` (or send BLE `0x04`) when running off a direct LiPo or low-current trickle-mode bank.

---

## 3. Head-Unit & Ecosystem Integration Matrix

| Ecosystem | Integration Mechanism | Data Captured |
| :--- | :--- | :--- |
| **Garmin (Edge / Fenix)** | Connect IQ `SimpleDataField` (`garmin-connectiq/`) over BLE + native ANT+ power | Writes Sway, Lurch, Stability Efficiency, Chatter, Airtime, Whip, Landing G, Surface, and Dropper fields directly to `.FIT`. |
| **Hammerhead Karoo** | Open Kotlin `karoo-ext` Android APK reading identical 20-byte BLE packet + `DataType.Type.POWER` | Native Karoo custom data fields + `.FIT` developer records. |
| **Wahoo ELEMNT** | V2/V3 standard ANT+ / BLE Cycling Power Smoothness/Effectiveness spoofing OR post-ride companion merge | Closed OS workaround for live numbers + full post-ride Strava/Intervals.icu telemetry. |
| **SRAM Flight Attendant & Reverb AXS** | Head unit logs live ANT+ suspension (`Open`/`Pedal`/`Lock`) & dropper states; V2/V3 `nRF52`/`nRF54` can optionally sync-listen via ANT+ (`~80 uA`/channel) | Cross-references damper lockout states against trail chatter G and tracks Reverb ActiveRide mid-drop usage + service cycles. |
| **Strava (iOS/Android App)** | `backend-go/` webhook + `LittleFS` binary dump (`24B/sec`) | Deterministic timestamp/cross-correlation join; respects Strava 2026-2027 API rules (`https://api-v3.strava.com`, 7-day cache cap, zero LLM processing on Strava payloads). |

---

## 4. V2 Field Thumb-Pod Sensor & Board BOM (USB-C + LiPo, Headless / No Screen)

V2 shrinks the 3-board V1 saddle-bag rig into a headless quarter-turn saddle-rail thumb-pod using off-the-shelf modules before committing to custom V3 PCB tooling:

| Subsystem | Recommended Module / Sensor | Role & Notes |
| :--- | :--- | :--- |
| **MCU + 6-Axis IMU** | **`Seeed XIAO nRF52840 Sense`** (`21 x 17.5 mm`, onboard `LSM6DS3TR-C` 6-axis IMU + LiPo charger + USB-C)<br>*Alt all-in-one:* `Adafruit Feather nRF52840 Sense` (onboard `LSM6DS3TR-C` + `BMP280`) | Runs Nordic `MPSL` concurrent **BLE + ANT+** (`sdk-ant`) + `MCUboot` BLE OTA. **No display/screen.** |
| **Barometric Altimeter** | **Bosch `BMP581`** breakout (SparkFun `SEN-20170` / Qwiic) *or* **ST `LPS22DF`** | Replaces V1's `MPL3115A2` with `~7 cm` RMS altitude noise at `1.3 µA` (`1 Hz`) for `vSpeedCmps` & descent-locked dropper tracking. |
| **Battery & Audio** | `150–250 mAh` `3.7V` LiPo pouch + `12 mm` `4 kHz` external-drive piezo + `2N2222` / `AO3400` | `30–50+ hr` rechargeable field testing; vent housing with a small stick-on IP67 ePTFE acoustic/pressure patch. |

---

## 5. V3 Production Single-PCB BOM (CR2032, Zero Screen, Zero USB)

Designed for a `~24 mm` circular 2-layer headless PCB inside an IP67 quarter-turn saddle-rail housing with a bottom coin-slot O-ring battery door.

| Subsystem | Part Number / Spec | Est. Cost (@ Qty 50) | Design Role |
| :--- | :--- | :--- | :--- |
| **Multiprotocol SoC** | Nordic **`nRF54L15`** (or `MDBT50Q-1MV2` `nRF52840` module) | ~$2.40 - $4.20 | Concurrent BLE + ANT+ (`MPSL`), 1.5 MB internal NVM (no external SPI flash needed), Apple Find My & Google Find Hub support, DC/DC buck enabled. |
| **LF Crystal (Mandatory)** | `32.768 kHz`, **`±50 ppm` or tighter** (`2.0 x 1.2 mm` SMD) | ~$0.12 | Required by Garmin/Nordic `sdk-ant` stack for accurate 4 Hz ANT+ timeslot sync. |
| **6-Axis SPI IMU** | ST **`LSM6DSOX`** (or `LSM6DSV16X`, `2.5 x 3.0 mm` LGA-14L, **8-16 MHz 4-wire SPI** `CS_IMU`) | ~$1.65 | `208 Hz` low-power accel into 9 KB hardware FIFO while MCU sleeps; hardware Freefall `INT1` gates gyroscope ON only during jumps (`~180 µA` avg ride draw). |
| **Nano-Power SPI Baro** | Bosch **`BMP581`** (`2.0 x 2.0 x 0.75 mm` LGA-10, shared **8 MHz 4-wire SPI** `CS_BARO`)<br>*Alt:* ST **`LPS22DF`** (`1.7 µA`) or gel-filled **`BMP585`** | ~$1.35 | **`1.3 µA` @ `1 Hz`** (`0.5 µA` standby -> `< 1%` impact on `600+` hr CR2032 budget), `~7 cm` altitude noise, 32-frame FIFO, zero I2C pull-up leakage, breathes through the shared ePTFE piezo vent. |
| **Piezo Alarm + Buffer** | Murata `PKMCS0909E4000-R1` (`4 kHz` SMD piezo) + `AO3400` MOSFET + **`220 uF` 6.3V X5R cap** | ~$0.85 | Reservoir capacitor absorbs alarm chirp current pulses so cold CR2032 internal resistance (`15-25 ohm`) never browns out `VDD`. |
| **Battery & Factory Flash** | SMT CR2032 retainer (`BAT-HLD-003-SMT`) over 4 flat `1.2 mm` SWD pogo pads (`SWDIO`, `SWDCLK`, `VDD`, `GND`) | ~$0.35 | Zero USB port, zero screen; 2-second pogo-jig flash loads `MCUboot` (`CONFIG_MCUMGR_TRANSPORT_BT=y`) with 8-second battery-insert BLE DFU rescue window. |
| **PCB & Shared ePTFE Vent** | 2-layer ENIG PCB + IP67 ePTFE breathable acoustic/baro membrane + quarter-turn polycarbonate/ASA shell | ~$2.10 | Waterproof jet-wash protection that simultaneously lets `85 dB` `4 kHz` piezo sound out **and** equalizes atmospheric pressure for `BMP581`. |
