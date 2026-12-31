# Hardware Build Guide, V2 Custom CR2032 PCB & Cost/Performance BOM

> **Building V1 on an ESP32 right now?** Follow **[`V1_ESP32_BUILD_GUIDE.md`](V1_ESP32_BUILD_GUIDE.md)** for the full 7-color split-pack build (with external `0.66"` OLED & buzzer), or **[`V1_HEADLESS_ESP32_WIRING_GUIDE.md`](V1_HEADLESS_ESP32_WIRING_GUIDE.md)** for the simplified **5-wire headless/buzzerless `ESP32-WROOM-32` build (with uncut `MPL3115A2`)**.
>
> **Looking for metrics math, state diagrams, Garmin/Strava sync, standalone app & GoPro/DJI video overlays?** See **[`TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md`](TELEMETRY_INTEGRATIONS_AND_OVERLAYS.md)**.
>
> **Exploring multi-sensor fusion (Power/Cadence/HRM/GPS), low-BOM V2.1/V3+ sensors & V3 Go-To-Market?** See **[`../FUTURE.md`](../FUTURE.md)** and **[`../GTM.md`](../GTM.md)**.

---

## 1. V1 ESP32 Split-Pack Prototype Pinout (`3.3V` Logic Strictly!)

**Warning:** Do not connect `5V`/`VIN` to any SparkFun breakout or to the Wemos `0.66"` OLED `5V` pin (`3.6V` max rating).

| ESP32 Pin | Wire Color | Target Pin(s) | Function |
| :--- | :--- | :--- | :--- |
| `3V3` | **RED** | Accel `3.3V` + Gyro `VDD` & `VIO` + Baro `3.3V` *(+ opt `0.66"` OLED `3V3`)* | Regulated `3.3V` rail |
| `GND` | **BLACK** | Accel `GND` + Gyro `GND` & `CLK` + Baro `GND` *(+ opt `0.66"` OLED `G`)* | Shared ground |
| `GPIO 21` | **BLUE** | Accel `SDA` + Gyro `SDA` + Baro `SDA` *(+ opt `0.66"` OLED `D2`)* | `400 kHz` I2C Data |
| `GPIO 22` | **YELLOW** | Accel `SCL` + Gyro `SCL` + Baro `SCL` *(+ opt `0.66"` OLED `D1`)* | `400 kHz` I2C Clock |
| `GPIO 33` | **GREEN** | Accel `I1` | RTC `EXT0` motion wake interrupt |
| `GPIO 4` | **WHITE** *(opt)* | Wemos `0.66"` OLED `RST` *(only needed on older V1.0 shields)* | OLED hardware reset pulse |
| `GPIO 25` | **ORANGE** | `100 Ω` -> `CET12A3.5` `+` *(or `1 kΩ` -> `2N2222` Base for full `85 dB`)* | `2048 Hz` chirp & cafe siren |
| `GPIO 0` | *(Onboard)* | ESP32 DevKit `BOOT` button *(short: OLED pages; `1.5s`: 3s hands-free 3D tare)* | Local OLED & Auto-Tare UI |

---

## 2. What Clocks, Hardware & Stack Are Required for ANT+ (V2 & V3)?

A frequent hardware design question when moving from V1 (ESP32 BLE-only) to **V2 & V3 (Nordic `CR2032` Concurrent BLE + ANT+)** is which oscillators/clocks and components are strictly required:

### A. Clock & RTC Requirements (Don't Spend BOM Money on an External RTC Chip!)

| Clock / Timer | Required? | Cost | Technical Role & PCB Rule |
| :--- | :--- | :--- | :--- |
| **1. `32 MHz` High-Freq RF Crystal (`HFXO`)** | **Yes** *(Built inside `MDBT50Q` on V2; external `$0.14` SMD on bare `nRF54L15` V3)* | `$0.00` (V2)<br>`$0.14` (V3) | Drives the `2.4 GHz` BLE + ANT+ radio carrier (`2457 MHz` for ANT+ RF Ch 57). Already sealed inside Raytac `MDBT50Q-1MV2` on V2. |
| **2. `32.768 kHz ±20 ppm` Low-Freq Crystal (`LFXO`)** | **MANDATORY external part on BOTH V2 & V3!** | **`~$0.12`** *(XTAL + 2× `12 pF` `0402` caps)* | **Critical:** `MDBT50Q-1MV2` does **not** include the `32.768 kHz` crystal inside the module! Place a `2.0 × 1.2 mm` `32.768 kHz` (`±20 ppm`) SMD crystal across `P0.00/XL1` and `P0.01/XL2`. Garmin's `sdk-ant` requires `<= ±50 ppm` sleep clock accuracy (`CONFIG_CLOCK_CONTROL_NRF_K32SRC_XTAL=y`) so `4.00 Hz` (`250.000 ms`) ANT+ TDMA slots stay locked while the MCU sleeps at `~1.5 µA` between packets. |
| **3. Separate External Wall-Clock RTC IC (`DS3231` / `PCF8523` + backup cell)** | **NO — Do NOT add!** | **`$0.00` saved (`-$1.50`)** | That same `$0.12` `32.768 kHz` crystal already clocks Nordic's internal `0.3 µA` hardware `RTC` (`< 1.7 s/day` drift). Live `.FIT` files are GPS-timestamped by the head unit; BLE clients write 4-byte UTC to `6E400002-...`; and completely standalone unsynced `/ride.bin` logs auto-align via `backend-go/` cross-correlation! |

### B. Complete ANT+ Hardware, Firmware & Licensing Checklist
1. **Radio & Multiprotocol Timeslot Arbiter:** Nordic `nRF52840` (`MDBT50Q-1MV2` on V2) or `nRF54L15` (on V3) running **nRF Connect SDK `v2.9.0`** with **`CONFIG_MPSL=y`** (Multiprotocol Service Layer) + **`ant-nrfconnect/sdk-ant`** (`CONFIG_ANT=y`). `MPSL` interleaves `4 Hz` ANT+ master broadcasts (`RF Ch 57`, `2457 MHz`) and `1 Hz` 20-byte BLE notifications on one antenna with zero collisions (`~38 µA` combined radio average!).
2. **DC/DC Buck Converter Enabled (`CONFIG_BOARD_ENABLE_DCDC=y`):** Cuts `3.0V` CR2032 radio TX/RX current by **~45%**. (`MDBT50Q-1MV2` already contains the DC/DC buck inductors internally — zero extra inductors on V2!)
3. **ANT+ Network Key & IDs:** `sdk-ant` includes an evaluation key for V2 engineering prototypes; commercial V3 units register a free **ANT+ Adopter Agreement** (`thisisant.com`) to embed the official 8-byte ANT+ Network Key and a registered 16-bit Manufacturer ID in Common Page `0x50`.

---

## 3. SRAM Quarq-Style "Shake-to-Wake" & Frictionless Pairing Design

V2 and V3 have **no power switch** — riders never turn the pod on or off:

1. **Instant Hardware Shake-to-Wake (`< 80 ms` from `~6–10 µA` Garage Sleep):**
   - After `3 minutes` (`180s`) of zero motion, the MCU drops into `System OFF` (`~0.7 µA`), the barometer enters `0.5 µA` standby, and the `LSM6DSO` watches its hardware `WAKE_UP_THS` (`~0.18g`) comparator on `INT1` (`> 2.5 years` shelf life on one CR2032).
   - Rolling the bike out of the garage or tapping the saddle fires `INT1` -> wakes the SoC -> **pulses V2's Status LED once for `15 ms`** (`Green` if loaded CR2032 `>= 2.75V`; `Amber` if `< 2.75V`, just like checking a SRAM AXS derailleur LED!).
2. **Zero-Hassle Pairing (`45s` Fast-Pair Burst + Unified 4-Digit Device ID):**
   - **Matched BLE & ANT+ Identity:** Both protocols derive the same 16-bit decimal ID from Nordic `FICR.DEVICEID[0]` (e.g., ANT+ Device Number `4821` = BLE name `SaddlePod-4821` alongside primary UUID `6E400001-...`). Because sleeping bikes stay dark, shaking **your** bike wakes only your pod in a crowded trailhead lot.
   - **45-Second `100 ms` Fast-Pair Window:** Immediately after Shake-to-Wake (or holding `BTN2` for `2s` on V2), BLE advertises at a snappy `100 ms` interval (`< 0.3s` discovery on Garmin, Karoo, iPhone, Android, or `web-debugger`), then relaxes to `1285 ms` (`~10 µA`) if only ANT+ is in use.
   - **Native Battery Reporting Everywhere:** Broadcasts both **ANT+ Common Page `0x52`** and **BLE Battery Service (`0x180F`)** measured via Nordic's internal `SAADC VDD` channel (`0` external divider resistors, `0.0 µA` leakage), so Garmin/Karoo/Wahoo automatically warn when the CR2032 is low.

---

## 4. V2 Custom 2-Layer CR2032 PCB BOM & Cost/Performance Optimization

Jumping straight to a **2-Layer Single-Sided SMT Custom CR2032 PCB** in V2 (`~28 × 32 mm`, strictly 4-wire `8 MHz` SPI, 2 buttons + momentary bi-color LED, zero USB/LiPo) validates V3's exact coin-cell ESR behavior, `MPSL` BLE+ANT+ radio firmware, and sensor DSP at minimal NRE cost.

![V2 Custom 2-Layer CR2032 PCB Architecture and Power Budget](images/v2-custom-pcb-architecture.svg)

### Cost/Performance Engineering Choices (Why Each Part Beats Alternatives)

* **`ST LSM6DSO` (`~$1.20`) Drop-In `LGA-14L` Family (`LSM6DSO32` `±32g` & `LSM6DSV16X` `Qvar` Ready):** `LSM6DSO`, `LSM6DSOX`, `LSM6DSO32` (`±32g` unclipped bikepark & `> 8G` Crash SOS, `~$1.25`), and `LSM6DSV16X` (`Qvar` electrostatic Seated-vs-Hovering detection via two `$0.00` top-PCB copper electrodes, `~$1.60`) all share the exact `2.5 × 3.0 mm` 14-LGA SPI footprint (`st,lsm6dso` / `st,lsm6dsv16x`). Routing two tiny `Qvar` copper pads on the top layer of V2/V3 costs `$0.00` and lets us A/B test contactless rider-seated presence!
* **`ST LPS22DF` (`~$0.98`) / `Bosch BMP581` (`~$1.35`) + `$0.00` Under-Saddle Shaded Air Density:** Both `8 MHz` SPI barometers include a built-in `0.01°C` thermometer breathing shaded ambient air through the shared ePTFE vent (immune to `+10°C` handlebar sun glare). That yields **true real-time air density `ρ(P, T)` (`kg/m³`) for `$0.00` extra BOM and `0.0 µA` extra draw** — unlocking Road/Gravel aero `CdA` testing and indoor heat-soak tracking. *(V2/V3 PCBs can also include an optional unpopulated `1.5 × 1.5 mm` `Sensirion SHT40` `0.4 µA` humidity pad under the same ePTFE vent for psychrometric `CdA` and O-ring water-ingress self-checks; see [`../FUTURE.md`](../FUTURE.md).)*
* **Resonant-Inductor `4 kHz` Piezo + `2 × 100 µF` ESR Buffer (`~$0.64`) vs `$2.20` Boost Converter IC:** A `10 mH` SMD drum choke across Murata `PKMCS0909E4000-R1` driven by a `$0.03` `AO3400A` NMOS rings the piezo at `~16–20 Vpp` (`~85 dB`) directly from `3.0V`, while `2 × 100 µF` `0805` X5R caps + a `10 Ω` series resistor prevent cold-weather CR2032 internal resistance (`15–60 Ω`) from drooping `VDD`.
* **Single-Sided 2-Layer FR4 + Zero-Cost `Tag-Connect TC2030-CTX-NL` Pogo Pads:** All SMT parts sit on the **top** layer (1 reflow pass cuts JLCPCB/PCBWay assembly labor ~45%), with only the CR2032 retainer and 6 bare gold `TC2030` SWD/RTT pogo pads (`$0.00` BOM, `0.0 µA` leakage) on the bottom.

### V2 Custom CR2032 PCB BOM (`~28 × 32 mm`, 2-Layer Single-Sided SMT)

| Subsystem | Part Number / Spec | Est. Cost (@ Qty 50) | Pin / Design Role (`boards/v2_custom_cr2032.overlay`) |
| :--- | :--- | :--- | :--- |
| **BLE + ANT+ Module** | Raytac **`MDBT50Q-1MV2`** (`nRF52840`, `1 MB` Flash, FCC/CE chip antenna, internal DC/DC + `32 MHz` XTAL) | ~$4.30 | Zero RF matching risk on 2-layer FR4; `1 MB` internal flash holds dual-bank `MCUboot` OTA + `/ride.bin` ring buffer (no external flash IC needed). |
| **LF Crystal (`ANT+`)** | `32.768 kHz`, **`±20 ppm`** (`2.0 × 1.2 mm` SMD) + `2× 12 pF` `0402` C0G | ~$0.12 | Wired to `P0.00/XL1` & `P0.01/XL2`; mandatory `<= 50 ppm` clock for Garmin `sdk-ant` + `0.3 µA` RTC. |
| **6-Axis SPI IMU** | **ST `LSM6DSO`** (`2.5 × 3.0 mm` `LGA-14L`, `8 MHz` 4-wire SPI) | ~$1.20 | `SCK`=`P0.15`, `MOSI`=`P0.17`, `MISO`=`P0.20`, `CS0`=`P0.22`, `INT1`=`P0.29` (Shake-to-Wake + Freefall Gyro Gate). |
| **1 Hz SPI Barometer** | **ST `LPS22DF`** (`HLGA-10L`, `1.7 µA`) *or* **Bosch `BMP581`** (`1.3 µA`) | ~$0.98 | Shares `8 MHz` SPI (`CS1`=`P0.23`), zero I2C pull-ups; breathes via shared IP67 ePTFE acoustic vent. |
| **2 Sealed Buttons + LED** | `2×` IP67 SMD tactile (`EVP-AA` / `PTS810`) + `1×` Green/Amber `0605` bi-color LED + `2× 1.5 kΩ` | ~$0.32 | `BTN1`=`P0.11` (Status blink / `1.5s` 3D Tare), `BTN2`=`P0.12` (Event marker / `2s` Fast-Pair / `BTN1+2` 5s OTA DFU); internal pull-ups (`0 µA` sleep). |
| **Piezo + CR2032 Buffer** | Murata `PKMCS0909E4000-R1` (`4 kHz`) + `10 mH` SMD inductor + `AO3400A` + `2× 100 µF` 6.3V X5R + `10 Ω` | ~$0.64 | `PWM0`=`P0.24`; `~85 dB` cafe alarm siren with cold-CR2032 brownout isolation. |
| **CR2032 Clip, PCB & Vent** | `BAT-HLD-001` SMT CR2032 clip + 2-layer ENIG FR4 + `TC2030-CTX-NL` pads + ePTFE vent patch | ~$0.65 | **Total V2 PCBA BOM: `~$8.21` @ Qty 50 (`~$7.15` @ Qty 250)**. |

---

## 5. V3 High-Volume Cost Optimization (`~24 mm` Coin Pod) & CR2032 Power Budget

Once field DSP and ANT+/BLE profiles are locked on V2, **V3** drops the 2 debug buttons and LED to shrink into a **`~24.5 mm` circular quarter-turn IP67 coin housing** and migrates to **`nRF54L15`** (50% lower radio energy, `128 MHz` Cortex-M33, `1.5 MB` RRAM, integrated RF balun):

* **Volume Break-Even Rule for V3 Radio Selection:**
  * **`< 2,500 units/yr`:** Use a pre-certified **`nRF54L15` module** (`Raytac MDBT54L-15` / `Fanstel BM15`, `~$3.55`) on a 2-layer PCB to avoid `$10k–$15k` intentional-radiator FCC lab fees (**Total V3 BOM `~$6.10`**).
  * **`>= 2,500 units/yr`:** Switch to bare **`nRF54L15-QFAA`** (`~$1.95`) + `$0.14` `32 MHz` XTAL + **`$0.00` PCB meander trace antenna** (**Total V3 BOM `~$4.85`**).

### CR2032 (`225 mAh`) Current Budget — V2 (`nRF52840`) vs. V3 (`nRF54L15`)

| Subsystem / Operating State | V2 Custom PCB (`nRF52840`) | V3 Coin Pod (`nRF54L15`) | Duty Cycle / Notes |
| :--- | :--- | :--- | :--- |
| **`LSM6DSO` `208 Hz` FIFO + Freefall Gyro Gate** | `175 µA` | `175 µA` | `~45 µA` LP accel + gyro gated ON `< 8%` of ride + 1 Hz SPI DMA burst |
| **`LPS22DF` / `BMP581` `1 Hz` SPI Altimetry** | `1.7 µA` | `1.3 µA` | Shared `8 MHz` SPI (`0.0 µA` bus pull-up leakage) |
| **`4 Hz` ANT+ Master TX + `1 Hz` BLE Notify** | `42 µA` | `24 µA` | `0 dBm` concurrent `MPSL` timeslots (`32.768 kHz ±20 ppm` XTAL) |
| **1 Hz Cortex-M FPU DSP + Flash Ring Write** | `26 µA` | `15 µA` | `< 2 ms` active FPU window per second; `LFXO` RTC `0.3 µA` |
| **Total Active Riding Draw** | **`~245 µA`** | **`~215 µA`** | **`~820+` ride hrs (V2) / `~950+` ride hrs (V3)** *(with 10% safety derating)* |
| **Garage / Parked Shake-to-Wake Standby** | **`~9.5 µA`** | **`~8.2 µA`** | `System OFF` + `LSM6DSO` `INT1` `WAKE_UP_THS` -> **`> 2.4 years` standby** |
