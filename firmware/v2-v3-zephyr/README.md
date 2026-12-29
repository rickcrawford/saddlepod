# V2 & V3 Custom Zephyr Firmware (BLE + ANT+ + Find My, Headless)

Targets **Nordic nRF Connect SDK (Zephyr RTOS `v2.9.0`)** with Garmin's **`sdk-ant`** add-on for `nRF52840` and `nRF54L15`. Both **V2 and V3 are strictly headless (no display/screen)** and emit the exact 20-byte BLE live packet (`docs/PROTOCOL.md`) alongside concurrent ANT+ telemetry.

## Sensor Mapping (V1 -> V2 -> V3)

| Sensing Function | V1 ESP32 Saddle-Bag Prototype | V2 USB-C LiPo Thumb-Pod | V3 CR2032 Production Coin Pod |
| :--- | :--- | :--- | :--- |
| **3-Axis Accel + 3-Axis Gyro** | `MMA8452Q` (`0x1D`) + `ITG-3200` (`0x69`) over 400 kHz I2C | Onboard `LSM6DS3TR-C` (`Seeed XIAO nRF52840 Sense`) or `LSM6DSOX` | **ST `LSM6DSOX`** (`st,lsm6dso`) on **8 MHz 4-wire SPI** (`CS_IMU`) |
| **Barometric Altimeter (`1 Hz`)** | `MPL3115A2` (`0x60`) over 400 kHz I2C | **Bosch `BMP581`** (`bosch,bmp581`) or **ST `LPS22DF`** (`st,lps22df-press`) | **Bosch `BMP581`** on **shared 8 MHz 4-wire SPI** (`CS_BARO`, `1.3 µA` @ 1 Hz) |
| **Display / Screen** | Optional bench-only `0.66" 64x48` OLED (`0x3C`) | **None (Headless)** | **None (Headless)** |

## Key Architectural Rules for CR2032 Life (`600+` Ride Hours)
1. **Autonomous IMU FIFO (`LSM6DSOX` over 8 MHz SPI):** Run accelerometer at `208 Hz` low-power into its 9 KB hardware FIFO while the Cortex-M core sleeps. Wake once per second on FIFO watermark `INT2` (`< 2 ms` DMA burst + FPU DSP).
2. **Freefall Gyro Gating:** Keep the gyroscope powered down during seated pedaling (`~180 µA` IMU ride draw). Route the `LSM6DSOX` hardware freefall detector (`|A| < 0.35g`) on `INT1` to wake the gyroscope only while airborne to integrate whip angle.
3. **Sub-2 µA Shared-SPI Barometer (`BMP581` @ `1.3 µA` 1 Hz):** Share the `8 MHz` SPI bus (`SCK`/`MOSI`/`MISO` + `CS_BARO`) so there are zero I2C pull-up resistor leakage losses. Sample `BMP581` once per second during the `INT2` FIFO wake tick (`0.5 µA` deep standby when parked) to compute `vSpeedCmps` (`~7 cm` altitude noise floor) and lock dropper `DOWN` state on smooth descents. Equalize pressure through the housing's existing IP67 ePTFE piezo acoustic vent membrane.
4. **8-Second Battery-Insert Bootloader Rescue:** Because V3 has zero USB port and zero screen, `MCUboot` advertises BLE SMP DFU for 8 seconds on cold `POWER_ON` battery insertion and auto-reverts unconfirmed firmware slots on watchdog reset.
