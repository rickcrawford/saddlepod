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

---

## 4. V2 & V3 Concurrent ANT+ Broadcast Profile (`4 Hz`, 8-Byte Pages)

V2 (`nRF52840` `MDBT50Q-1MV2`) and V3 (`nRF54L15`) run Nordic `MPSL` + Garmin `sdk-ant` to broadcast **ANT+ concurrently alongside the 20-byte 1 Hz BLE GATT stream** (`~35–42 µA` combined BLE + ANT+ average radio draw on a `CR2032`). Because ANT+ is broadcast-based, multiple receivers (e.g., an Edge head unit on the bars and a Fenix watch on the wrist) can listen simultaneously without BLE single-peripheral pairing contention.

### Channel Parameters

| Parameter | Value | Notes |
| :--- | :--- | :--- |
| **Channel Type** | Master TX (`0x10`) | Broadcast mode (`0 dBm` default TX power) |
| **RF Frequency** | Channel `57` (`2457 MHz`) | Standard ANT+ RF frequency |
| **Channel Period** | `8192` counts (`4.00 Hz` / `250 ms`) | Multiplexes 3 telemetry pages + standard ANT+ common battery/mfg pages |
| **Device Type** | `0x7B` (`123`, Custom Motion Pod) | Configurable secondary mode for closed head units (standard Cycling Dynamics) |
| **Device Number** | Lower 16 bits of Nordic `FICR` `DEVICEID` | Non-zero deterministic per-pod hardware ID |

### 8-Byte ANT+ Data Page Schedule (All Multi-Byte Fields Little-Endian)

#### Page `0x10` — Biomechanics, Surface & Dropper (`2 Hz`: slots `0 ms` & `500 ms`)

| Byte | Type | Field | Encoding / Notes |
| :--- | :--- | :--- | :--- |
| `0` | `uint8` | `pageNum` | `0x10` |
| `1` | `uint8` | `packedState` | Bits `0..1`: `dropper` (`0`=Up, `1`=Mid, `2`=Down)<br>Bits `2..4`: `surface` (`0`=Smooth..`4`=Rock)<br>Bit `5`: `hasSavedTare` (`1`=tared)<br>Bit `6`: `gyroAwake` (`1`=freefall gyro active)<br>Bit `7`: `eventFlag` (toggles on V2 `BTN2` marker press) |
| `2..3` | `int16` | `sway10` | `deg * 10` (matches BLE bytes `0..1`) |
| `4..5` | `int16` | `lurch100` | `G * 100` (matches BLE bytes `2..3`) |
| `6..7` | `int16` | `chatter100` | `G * 100` (matches BLE bytes `4..5`) |

#### Page `0x11` — MTB Jump Airtime, Whip & Landing Peak (`1 Hz`: slot `250 ms`, latched 4s on new jump)

| Byte | Type | Field | Encoding / Notes |
| :--- | :--- | :--- | :--- |
| `0` | `uint8` | `pageNum` | `0x11` |
| `1` | `uint8` | `jumpSeq` | Rolling 8-bit jump event counter (`totalJumps & 0xFF`) |
| `2..3` | `uint16` | `airMs` | Latched hang time in `ms` (held for 16 ANT messages / 4s so RF loss cannot miss a jump) |
| `4..5` | `uint16` | `whipDeg10` | Latched peak mid-air yaw in `deg * 10` |
| `6` | `uint8` | `landG20` | Peak 3D landing G scaled by `20` (`0.05 G/LSB`, `0..12.75 G`) |
| `7` | `uint8` | `dropSeq` | Rolling 8-bit dropper drop counter (`dropperDrops & 0xFF`) |

#### Page `0x12` — Barometric Vertical Speed, Session Totals & V2 Button Markers (`1 Hz`: slot `750 ms`)

| Byte | Type | Field | Encoding / Notes |
| :--- | :--- | :--- | :--- |
| `0` | `uint8` | `pageNum` | `0x12` |
| `1` | `uint8` | `markerCount` | Cumulative V2 `BTN2` field-debug event markers (`0` on buttonless V3) |
| `2..3` | `int16` | `vSpeedCmps` | Low-pass barometric vertical speed in `cm/s` (matches BLE bytes `18..19`) |
| `4..5` | `uint16` | `totalJumps` | 16-bit cumulative session jump counter |
| `6..7` | `uint16` | `dropperDrops` | 16-bit cumulative session dropper actuation counter |

#### Standard ANT+ Common Pages & Head-Unit Tare Command
* **Interleaved every 64th message (`16s`):** Standard ANT+ Common **Page `0x50`** (Manufacturer's Info), **Page `0x51`** (Product/Firmware Revision), and **Page `0x52` (Battery Status)** reporting loaded `CR2032` voltage (`1/256 V` resolution via internal `SAADC VDD`) and `Good / Ok / Low / Critical` flags so Garmin/Karoo/Wahoo natively alert on low coin-cell battery.
* **Inbound Command Page `0x49` (`Acknowledge Data` from Head Unit):** Command `0x03` triggers the exact same **3D Auto-Tare** (`0.5s` upright sample + triple piezo chirp) over ANT+ as BLE opcode `0x03` and V2's `BTN1` `1.5s` hold.
