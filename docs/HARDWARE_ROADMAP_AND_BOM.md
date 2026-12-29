# Hardware Build Guide, Saddle-Bag Packing & V1-V3 BOM

## 1. V1 ESP32 Prototype Wiring (3.3V Logic Strictly!)

**Warning:** Do not connect `5V` to either SparkFun breakout; both sensors are rated up to `3.6V` maximum.

### Pre-Wire Sensor Jumper Check
* **`SEN-11977` (`ITG-3200` Gyroscope):**
  1. Connect **both** `VDD` and `VIO` to `3V3`.
  2. Close the tiny `CLK` solder jumper on the PCB (or wire `CLK` directly to `GND`) so the internal oscillator starts cleanly.
* **`SEN-12756` (`MMA8452Q` Accelerometer):**
  * Uses default I2C address `0x1D` (`ITG-3200` uses `0x69`) and provides onboard `4.7k` I2C pull-ups for the shared bus.
  * Mount both breakouts rigidly relative to each other with their printed **X arrows pointing the same direction** and **Y arrows parallel**.

### Pin Map

| ESP32 Pin | Target Pin(s) | Function |
| :--- | :--- | :--- |
| `3V3` | Accel `3.3V` + Gyro `VDD` + Gyro `VIO` | 3.3V power rail |
| `GND` | Accel `GND` + Gyro `GND` + Gyro `CLK` | Shared ground |
| `GPIO 21` | Accel `SDA` + Gyro `SDA` | 400 kHz I2C Data |
| `GPIO 22` | Accel `SCL` + Gyro `SCL` | 400 kHz I2C Clock |
| `GPIO 33` | Accel `I1` | RTC `EXT0` wake-from-deep-sleep interrupt |
| `GPIO 25` | `100 ohm` resistor -> `CET12A3.5` Buzzer `+` (use `2N2222` NPN + `1k` base resistor in saddle bag for full 85 dB output) | `2048 Hz` warning chirp & alarm |
| `GND` | `CET12A3.5` Buzzer `-` | Buzzer return |

---

## 2. V1 Saddle-Bag Packing Checklist

1. **Splash & Short Protection:** Slip the wired prototype into a heavy zip-top freezer bag or heat-shrink sleeve so wet saddle-bag fabric or metal tools cannot short exposed 3.3V headers.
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
| **Hammerhead Karoo** | Open Kotlin `karoo-ext` Android APK reading identical 18-byte BLE packet + `DataType.Type.POWER` | Native Karoo custom data fields + `.FIT` developer records. |
| **Wahoo ELEMNT** | V2/V3 standard ANT+ / BLE Cycling Power Smoothness/Effectiveness spoofing OR post-ride companion merge | Closed OS workaround for live numbers + full post-ride Strava/Intervals.icu telemetry. |
| **SRAM Flight Attendant & Reverb AXS** | Head unit logs live ANT+ suspension (`Open`/`Pedal`/`Lock`) & dropper states; V2/V3 `nRF52`/`nRF54` can optionally sync-listen via ANT+ (`~80 uA`/channel) | Cross-references damper lockout states against trail chatter G and tracks Reverb ActiveRide mid-drop usage + service cycles. |
| **Strava (iOS/Android App)** | `backend-go/` webhook + `LittleFS` binary dump (`22B/sec`) | Deterministic timestamp/cross-correlation join; respects Strava 2026-2027 API rules (`https://api-v3.strava.com`, 7-day cache cap, zero LLM processing on Strava payloads). |

---

## 4. V3 Production Single-PCB BOM (CR2032, Zero USB)

Designed for a `~24 mm` circular 2-layer PCB inside an IP67 quarter-turn saddle-rail housing with a bottom coin-slot O-ring battery door.

| Subsystem | Part Number / Spec | Est. Cost (@ Qty 50) | Design Role |
| :--- | :--- | :--- | :--- |
| **Multiprotocol SoC** | Nordic **`nRF54L15`** (or `MDBT50Q-1MV2` `nRF52840` module) | ~$2.40 - $4.20 | Concurrent BLE + ANT+ (`MPSL`), 1.5 MB internal NVM (no external SPI flash needed), Apple Find My & Google Find Hub support, DC/DC buck enabled. |
| **LF Crystal (Mandatory)** | `32.768 kHz`, **`±50 ppm` or tighter** (`2.0 x 1.2 mm` SMD) | ~$0.12 | Required by Garmin/Nordic `sdk-ant` stack for accurate 4 Hz ANT+ timeslot sync. |
| **6-Axis SPI IMU** | ST **`LSM6DSOX`** (wired via **8-16 MHz 4-wire SPI**) | ~$1.65 | `208 Hz` low-power accel into 9 KB hardware FIFO while MCU sleeps; hardware Freefall `INT1` gates gyroscope ON only during jumps (`~0.18 mA` avg ride draw -> `600+` ride hrs on CR2032). |
| **Piezo Alarm + Buffer** | Murata `PKMCS0909E4000-R1` (`4 kHz` SMD piezo) + `AO3400` MOSFET + **`220 uF` 6.3V X5R cap** | ~$0.85 | Reservoir capacitor absorbs alarm chirp current pulses so cold CR2032 internal resistance (`15-25 ohm`) never browns out `VDD`. |
| **Battery & Factory Flash** | SMT CR2032 retainer (`BAT-HLD-003-SMT`) over 4 flat `1.2 mm` SWD pogo pads (`SWDIO`, `SWDCLK`, `VDD`, `GND`) | ~$0.35 | Zero USB port; 2-second pogo-jig flash loads `MCUboot` (`CONFIG_MCUMGR_TRANSPORT_BT=y`) with 8-second battery-insert BLE DFU rescue window. |
| **PCB & Acoustic Vent** | 2-layer ENIG PCB + IP67 ePTFE breathable sound membrane + quarter-turn polycarbonate/ASA shell | ~$2.10 | Waterproof jet-wash protection while letting 85 dB 4 kHz piezo tone out. |
