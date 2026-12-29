# SaddlePod BLE & Flash Binary Protocol

All multi-byte integers are **Little-Endian**.

## BLE GATT Profile

* **Advertised Name:** `SaddlePod`
* **Primary Service UUID:** `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`
* **Control / Clock RX Characteristic (`WRITE` / `WRITE_NR`):** `6E400002-B5A3-F393-E0A9-E50E24DCCA9E`
* **Telemetry / Dump TX Characteristic (`NOTIFY`):** `6E400003-B5A3-F393-E0A9-E50E24DCCA9E`

---

## 1. Live 1 Hz Telemetry Packet (20 Bytes on `6E400003-...`)

Fits inside the maximum 20-byte default BLE ATT payload without requiring MTU negotiation (ideal for Garmin Connect IQ and Hammerhead `karoo-ext`). Motion axes (`MMA8452Q` + `ITG-3200`) are projected through the 3D Saddle-Bag Tare matrix (`Forward`, `Right`, `Up`), while barometric vertical speed (`MPL3115A2`) is sampled non-blockingly at 1 Hz.

| Byte Offset | Type | Field | Scale / Encoding | Units / Notes |
| :--- | :--- | :--- | :--- | :--- |
| `0..1` | `int16` | `sway10` | `deg * 10` | Peak-to-peak bike-frame roll (`maxRoll - minRoll`) in 1s window |
| `2..3` | `int16` | `lurch100` | `G * 100` | Peak-to-peak low-pass true horizontal fore-aft surge |
| `4..5` | `int16` | `chatter100` | `G * 100` | High-pass true vertical RMS vibration |
| `6..7` | `uint16` | `airMs` | `1 ms` | Latched MTB jump hang time (`>= 160 ms` freefall + `>= 1.8G` landing) |
| `8..9` | `uint16` | `whipDeg10` | `deg * 10` | Peak integrated mid-air yaw angle around true bike vertical axis |
| `10..11` | `uint16` | `landG100` | `G * 100` | Peak 3D landing acceleration within 90 ms of touchdown |
| `12..13` | `uint16` | `totalJumps` | `count` | Cumulative session jump counter |
| `14..15` | `uint16` | `surfAndDrop` | `(surface << 8) \| dropper` | High byte: `0`=Smooth, `1`=Dirt, `2`=Gravel, `3`=Washboard, `4`=Rock; Low byte: `0`=Up, `1`=Mid, `2`=Down |
| `16..17` | `uint16` | `dropperDrops` | `count` | Cumulative session dropper post drop actuations |
| `18..19` | `int16` | `vSpeedCmps` | `m/s * 100` (`cm/s`) | Low-pass barometric vertical speed (`+` climbing, `-` descending; `0` if baro absent) |

---

## 2. Control & Clock Sync Commands (`6E400002-...`)

| Payload Length | Value | Action |
| :--- | :--- | :--- |
| **4 bytes** | `uint32` Unix Epoch (UTC seconds) | Anchors internal ride-log clock to UTC and resets alarm strikes. |
| **1 byte** | `0x01` | Streams `/ride.bin` over `6E400003-...` in `240-byte` chunks (10 records/packet @ MTU 247), ending with 4-byte `"EOF\0"`. |
| **1 byte** | `0x02` | Deletes `/ride.bin` after mobile/web client confirms `HTTP 202` upload. |
| **1 byte** | `0x03` | **3D Saddle-Bag Auto-Tare:** Samples 100 readings (0.5s) while bike is held upright & still, re-computing gyro bias + 3D `Forward/Right/Up` rotation matrix and confirming with a triple chirp. |
| **1 byte** | `0x04` | **Toggle Power-Bank Keepalive vs. Deep Sleep:** Switches parked bike alarm between `80 MHz` USB power-bank keepalive mode (1 confirmation chirp) and `EXT0` microamp deep sleep (2 confirmation chirps). |

---

## 3. Onboard Flash Record (`RideRecord`, 24 Bytes Packed)

Stored sequentially in `/ride.bin` (`~86.4 KB/hour` at 1 Hz):

* Bytes `0..3`: `uint32 unixSec` (UTC Unix timestamp if synced, or seconds since boot for cross-correlation fallback).
* Bytes `4..23`: Exact 20-byte telemetry payload defined in Section 1.
