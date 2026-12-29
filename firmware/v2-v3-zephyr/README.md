# V2 & V3 Custom Zephyr Firmware (BLE + ANT+ + Find My)

Targets **Nordic nRF Connect SDK (Zephyr RTOS)** with Garmin's **`sdk-ant`** add-on for `nRF52840` and `nRF54L15`.

## Key Architectural Rules for CR2032 Life (`600+` Ride Hours)
1. **Autonomous IMU FIFO (`LSM6DSOX` over 8 MHz SPI):** Run accelerometer at `208 Hz` low-power into its 9 KB hardware FIFO while the Cortex-M core sleeps. Wake once per second on FIFO watermark `INT2` (`< 2 ms` DMA burst + FPU DSP).
2. **Freefall Gyro Gating:** Keep the gyroscope powered down during seated pedaling (`~0.18 mA` total ride draw). Route the `LSM6DSOX` hardware freefall detector (`|A| < 0.35g`) on `INT1` to wake the gyroscope only while airborne to integrate whip angle.
3. **8-Second Battery-Insert Bootloader Rescue:** Because V3 has zero USB port, `MCUboot` advertises BLE SMP DFU for 8 seconds on cold `POWER_ON` battery insertion and auto-reverts unconfirmed firmware slots on watchdog reset.
