# V2 & V3 Custom CR2032 Zephyr Firmware (Shake-to-Wake, BLE + ANT+, Headless)

Targets **Nordic nRF Connect SDK (Zephyr RTOS `v2.9.0`)** with Garmin's **`sdk-ant`** add-on for **CR2032 coin-cell** operation across both **V2 (Custom 2-Layer `MDBT50Q-1MV2` `nRF52840` Dev/Field PCB with 2 Buttons + Momentary Status LED)** and **V3 (`~24 mm` `nRF54L15` High-Volume Coin Pod)**.

Both V2 and V3 are **strictly headless (no display, strictly 4-wire `8 MHz` SPI with zero I2C pull-up leakage)** and stream the exact **20-byte 1 Hz BLE packet** (`docs/PROTOCOL.md` Section 1) concurrently alongside the **4 Hz 8-byte ANT+ broadcast profile** (`docs/PROTOCOL.md` Section 4).

## Hardware Target Comparison (V1 -> V2 -> V3)

| Subsystem | V1 ESP32 Split-Pack Prototype | V2 Custom CR2032 PCB (2-Layer, Low-Risk) | V3 Production Coin Pod (High-Volume) |
| :--- | :--- | :--- | :--- |
| **Radio / MCU** | `ESP32-WROOM-32D` (BLE only) | **Raytac `MDBT50Q-1MV2`** (`nRF52840` module, BLE + ANT+) | **Nordic `nRF54L15`** (or `MDBT54L-15` `< 2.5k` qty, BLE + ANT+) |
| **LF Clock (`ANT+`)** | Internal RC | **External `32.768 kHz ±20 ppm` XTAL** (`P0.00`/`P0.01`) | **External `32.768 kHz ±20 ppm` XTAL** |
| **6-Axis IMU** | `MMA8452Q` + `ITG-3200` (I2C) | **ST `LSM6DSO`** (`LGA-14L`, `8 MHz` SPI `CS0`, drop-in ready for `LSM6DSO32` `±32g` & `LSM6DSV16X` `Qvar`) | **ST `LSM6DSO` / `LSM6DSO32` / `LSM6DSV16X`** (`8 MHz` SPI `CS0`, `INT1` wake + optional `Qvar` seated pad) |
| **1 Hz Baro + Shaded Temp** | `MPL3115A2` (I2C) | **ST `LPS22DF`** (`~$0.98`) or **Bosch `BMP581`** (`8 MHz` SPI `CS1`, `0.01°C` shaded air density) | **ST `LPS22DF`** or **Bosch `BMP581`** (`8 MHz` SPI `CS1` + optional `0.4 µA` `SHT40` RH) |
| **Buttons & UI** | `BOOT` btn + `0.66"` OLED | **2 IP67 Buttons (`BTN1`, `BTN2`) + Momentary Bi-Color LED** | **Zero buttons, zero LED, zero screen** (Shake-to-Wake only) |
| **Power & Debug** | 5V USB Power Bank + UART | **`CR2032`** (`~820+` ride hrs) + `TC2030-CTX-NL` SWD pogo pads | **`CR2032`** (`~980+` ride hrs) + 4 bottom pogo pads + BLE OTA |

## Key Architectural Rules for `800–980+` Hour CR2032 Life
1. **SRAM-Style Hardware Shake-to-Wake (`< 80 ms` wake from `~6–10 µA` sleep):** No power switch. After 3 minutes of stillness, the Nordic SoC enters `System OFF` (`~0.7 µA`), barometer enters `0.5 µA` power-down, and `LSM6DSO` watches `WAKE_UP_THS` (`~0.18g`) on `INT1`. Rolling or lifting the bike triggers `INT1` wake, flashes 1 crisp green LED blink on V2 (`>= 2.75V` CR2032 check via internal `SAADC VDD`), and launches a **45-second `100 ms` BLE Fast-Pair burst + `4 Hz` ANT+ broadcast**.
2. **Autonomous `208 Hz` IMU FIFO + Freefall Gyro Gating:** Accelerometer samples into its `9 KB` hardware FIFO while Cortex-M sleeps, waking 1×/sec for `< 2 ms` SPI DMA + FPU DSP. Hardware freefall comparator (`|A| < 0.35g`) gates the `550 µA` gyroscope ON only while airborne (`~175 µA` avg IMU ride draw).
3. **Resonant-Inductor `4 kHz` Piezo + `2 × 100 µF` CR2032 ESR Buffer:** Parallel `10 mH` SMD inductor + `AO3400A` NMOS boosts `PKMCS0909E4000-R1` to `~85 dB` for `$0.64` total without a boost converter IC, while `2 × 100 µF` X5R caps + `10 Ω` series resistor isolate cold CR2032 ESR (`15–60 Ω`) from `VDD`.
4. **Zero-Leakage SWD RTT Bench Logging:** `UART` and `I2C` are disabled by default (`prj.conf`). Pass `-DOVERLAY_CONFIG=prj_bench_rtt.conf` only when a `Tag-Connect TC2030-CTX-NL` SWD cable is attached on the bench.
5. **Zero-BOM Shaded Air Density & Optional ANT+ Multi-Sensor Fusion (`FUTURE.md`):** Reads `0.01°C` shaded under-saddle temperature from `LPS22DF`/`BMP581` alongside pressure (`0.0 µA` extra) for true air density `ρ(P,T)` (`CdA` testing), routes two `$0.00` top-layer `Qvar` copper pads to the `LGA-14L` IMU footprint for `LSM6DSV16X` seated/hover evaluation, and supports optional low-duty `sdk-ant` RX slave channels (`Power`, `Cadence`, `HRM`, `Speed`) for on-pod fusion.

## Build Commands (`west` / nRF Connect SDK `v2.9.0`)

```bash
# V2 Custom CR2032 PCB (coin-cell production-power build):
west build -b nrf52840dk/nrf52840 -- -DDTC_OVERLAY_FILE=boards/v2_custom_cr2032.overlay

# V2 Custom CR2032 PCB with Segger RTT live bench console over Tag-Connect SWD:
west build -b nrf52840dk/nrf52840 -- -DDTC_OVERLAY_FILE=boards/v2_custom_cr2032.overlay -DOVERLAY_CONFIG=prj_bench_rtt.conf

# V3 High-Volume CR2032 Coin Pod (nRF54L15, zero buttons/LED/USB):
west build -b nrf54l15dk/nrf54l15/cpuapp -- -DOVERLAY_CONFIG=prj_v3_cr2032.conf
```
