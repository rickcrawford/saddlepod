# SaddlePod Telemetry Reference, State Machine, Integrations & Video Overlays

Comprehensive technical guide covering:
1. **Firmware Lifecycle State Machine** (SRAM-style Shake-to-Wake, Fast-Pair, 200 Hz DSP, Freefall Gyro Gating & Proximity Cafe Alarm)
2. **What SaddlePod Measures & Records** (All 12 motion/altimetry metrics, DSP math, sampling rates, and biomechanical/trail interpretation + example charts)
3. **Head-Unit & Platform Integrations** (Garmin BLE & `4 Hz` ANT+, Strava deterministic joiner, Hammerhead Karoo, Wahoo ELEMNT, Intervals.icu)
4. **Standalone Companion App Blueprint** (Live Bike-Fit Bullseye, Tire/Suspension Chatter Heatmaps, Jump Deck & Smart Alarm)
5. **Action-Camera Video Telemetry Overlays** (GoPro / DJI / Insta360 sync methods, `uv` `/ride.bin` → CSV converter, and 60 fps HUD widget design)

---

## 1. Firmware Lifecycle & Power State Diagram

SaddlePod unifies **SRAM Quarq-style Shake-to-Wake** and the **Proximity-Disarmed Parked Cafe Alarm** around the same hardware motion-interrupt architecture (`LSM6DSO` `INT1` on V2/V3 `CR2032`; `MMA8452Q` `I1` / `80 MHz` USB keepalive on V1):

```mermaid
stateDiagram-v2
    [*] --> GarageSleep: Battery Insert (8s MCUboot BLE DFU Check)

    state "Garage / Shelf Deep Sleep (~8-9.5 uA on CR2032)" as GarageSleep
    state "45s Fast-Pair Wake Burst (100 ms BLE + 4 Hz ANT+)" as FastPair
    state "Active 200 Hz Ride DSP (BLE 1 Hz + ANT+ 4 Hz + Flash 24B/s)" as RideMode
    state "Airborne Gyro Gate (|G| < 0.35g -> 200 Hz Whip + 90 ms Land Peak)" as Airborne
    state "3D Orthonormal Auto-Tare (0.5s Sample + Triple Chirp)" as AutoTare
    state "Parked Cafe Alarm Armed (2 Short Chirps, Screen/LED Off)" as AlarmArmed
    state "2.5s Silent Owner BLE Proximity Check" as GraceCheck
    state "Strike 1: Warning Chirp (2 Long Chirps)" as Strike1
    state "Strike 2: Full 85 dB 4 kHz Piezo Siren" as Strike2

    GarageSleep --> FastPair: Bike Shake > 0.18g (INT1 Wake + 15ms Green/Amber Batt LED)
    FastPair --> RideMode: BLE Connected OR 45s Elapsed (Drops Unconnected BLE to 1285 ms)
    RideMode --> Airborne: Freefall Detected (|G| < 0.35g)
    Airborne --> RideMode: Touchdown (|G| > 0.60g, Hang 160-4500 ms, Peak >= 1.80G)

    FastPair --> AutoTare: Hold BTN1/BOOT 1.5s OR BLE/ANT+ Cmd 0x03
    RideMode --> AutoTare: Hold BTN1/BOOT 1.5s OR BLE/ANT+ Cmd 0x03
    AutoTare --> RideMode: Saved [Forward, Right, Up] Matrix + Gyro Bias

    RideMode --> GarageSleep: 3 Min No Motion (Alarm Disabled / Home Garage)
    RideMode --> AlarmArmed: 3 Min No Motion AND Owner BLE Disconnected

    AlarmArmed --> GraceCheck: Tamper Motion Detected (> 0.18g)
    GraceCheck --> RideMode: Owner Phone / Garmin Reconnects (< 2.5s)
    GraceCheck --> Strike1: No Owner BLE Found (Strike = 1)
    Strike1 --> AlarmArmed: Quiet for 20s (Resets Strikes)
    Strike1 --> GraceCheck: Second Bump Within 20s
    GraceCheck --> Strike2: No Owner BLE Found (Strike >= 2)
    Strike2 --> AlarmArmed: Siren Cycle Complete
```

---

## 2. What SaddlePod Measures & Data Recorded

SaddlePod samples its **3-axis accelerometer + 3-axis gyroscope at `200 Hz` (`208 Hz` hardware FIFO on V2/V3)** and its **barometric altimeter at `1 Hz`**, projecting all motion vectors through the **3D Saddle-Bag / Saddle-Rail Orthonormal Tare Matrix** (`[Forward, Right, Up]`) before condensing each 1-second window into:
- **Live BLE Packet (`20 bytes` @ `1 Hz` on `6E400003-...`)** — fits default BLE ATT `MTU 23` with zero negotiation.
- **Live ANT+ Broadcast (`8-byte` pages @ `4 Hz` on V2/V3)** — multiplexes Pages `0x10`, `0x11`, `0x12` + Common Battery Page `0x52`.
- **Onboard Blackbox Flash (`/ride.bin`, `24 bytes/sec` = `~86.4 KB/hour`)** — prepends `uint32 unixSec` to the exact 20-byte telemetry payload, written only while the bike has moved within the last 15 seconds.

### Complete Metric Catalog & Physics Reference

| Metric | Binary Field & Scale | Range / Res | Underlying 200 Hz / 1 Hz DSP Math | What It Tells the Rider |
| :--- | :--- | :--- | :--- | :--- |
| **1. Saddle Sway** | `sway10` (`int16`, `deg × 10`) | `0.0° .. 180.0°` (`0.1°`) | Complementary filter bike-frame roll (`0.98` gyro + `0.02` `atan2(lat, vert)`), reporting `maxRoll - minRoll` per 1s window. | **Pelvic & Bike-Rocking Stability:** `2°–5°` = locked-in seated pedaling; `7°–12°` = saddle-too-high hip rock or late-ride core fatigue; `14°–24°` = out-of-saddle sprint/climb. |
| **2. Fore-Aft Pedal Lurch** | `lurch100` (`int16`, `G × 100`) | `0.00 .. 10.00 G` (`0.01 G`) | Gravity-compensated horizontal surge `linFore = bikeFore + sin(pitch)` low-pass filtered (`α=0.15`), `maxFore - minFore` per 1s. | **Dead-Spot Smoothness & Surge:** Detects choppy piston-style mashing, low-cadence over-gearing, and indoor rocker-plate fore-aft oscillation. |
| **3. Stability Efficiency** | Computed (`Float`, `W/G`) | `0 .. 600+ W/G` (`1 W/G`) | `penalty = 1.0 + (lurchG × 4.0) + (swayDeg × 0.08)`<br>`stab_eff = watts / penalty` *(identical in Garmin CIQ & Go backend)*. | **Aerodynamic & Biomechanical Economy:** Measures *usable watts per unit of wasted body motion*. Drops sharply when core stabilizers fatigue even if raw power stays flat. |
| **4. Trail Chatter** | `chatter100` (`int16`, `G × 100`) | `0.00 .. 16.00 G` (`0.01 G`) | High-pass true vertical acceleration `hpVert = bikeVert - lpVert`, reporting `RMS = sqrt(Σ hpVert² / N)`. | **Tire Pressure & Suspension Isolation:** Objective A/B metric for comparing tire pressures (`21 vs 24 psi`), inserts, or fork/shock high-speed compression clicks on the same trail. |
| **5. Surface Class** | High byte of `surfAndDrop` (`0..4`) | `5` discrete classes | Decision tree on `RMS Chatter`, `Zero-Crossing Rate (ZCR)`, and `Crest Factor (Peak / RMS)`:<br>• `0 Smooth`: `RMS < 0.08G`<br>• `1 Dirt`: moderate RMS, low ZCR<br>• `2 Gravel`: `ZCR > 42` (high-freq buzz)<br>• `3 Washboard`: `RMS >= 0.38G`, `ZCR 14–38`, `Crest < 2.8`<br>• `4 Rock`: `RMS > 0.85G` or `Peak > 2.2G` & `Crest > 3.5` | **Automatic Terrain Breakdown:** Quantifies exact time/distance spent on Tarmac, Hero Dirt, Chattery Gravel, Braking Bumps, and Technical Rock Gardens. |
| **6. Dropper Post State & Count** | Low byte of `surfAndDrop` (`0..2`) + `dropperDrops` (`uint16`) | `UP (0)`, `MID (1)`, `DOWN (2)` + count | Double-integrates vertical saddle drop stroke (`< -45 mm` Mid, `< -115 mm` Slammed in `120–700 ms`); resets on mechanical top-out jerk (`> 140 G/s`) or seated pedaling, **locked in `DOWN` whenever Baro `VSpd < -0.60 m/s`**. | **Zero-Sensor Dropper Tracking:** Tracks dropper position and total service-interval actuations on *any* mechanical or hydraulic post without magnets or AXS batteries. |
| **7. Barometric Vertical Speed** | `vSpeedCmps` (`int16`, `cm/s`) | `±320.00 m/s` (`0.01 m/s`) | Non-blocking 1 Hz pressure altitude IIR derivative (`< 15 m/s` bag-squeeze spike rejection). | **Grade Rate & Descent Disambiguation:** Feeds live climb/descent speed (`m/s`), total barometric ascent/descent (`m`), and prevents smooth flow descents from resetting dropper state. |
| **8. Jump Airtime** | `airMs` (`uint16`, `ms`) + `totalJumps` | `160 .. 4500 ms` (`1 ms`) | 3D magnitude freefall entry `|G| < 0.35g` to touchdown `|G| > 0.60g`, confirmed only if 90 ms landing peak `>= 1.80 G` (filters light trail unweighting). | **True Hang Time & Send Count:** Orientation-independent freefall timer accurate to `±5 ms` (`200 Hz`). |
| **9. Mid-Air Whip Angle** | `whipDeg10` (`uint16`, `deg × 10`) | `0.0° .. 360.0°` (`0.1°`) | Integrates true bike-vertical yaw rate `∫ bikeYawRate dt` strictly while airborne, latching `max(|yaw|)` before straight-back return. | **Peak Whip Style Score:** Captures maximum sideways tabletop/whip excursion even when you bring the rear wheel cleanly back straight before landing! |
| **10. Peak Landing Impact G** | `landG100` (`uint16`, `G × 100`) | `1.80 .. 32.00 G` (`0.01 G`) | Maximum 3D acceleration vector `max(|G|)` within `90 ms` after touchdown. | **Transition Smoothness vs. Huck-to-Flat:** `1.8–2.6 G` = buttered backside transition; `3.5–6.0+ G` = cased lip or deep bottom-out G-out. |

### Multi-Sensor Fusion with Power, Cadence, Heart Rate & GPS (`$0.00` Extra BOM)

When SaddlePod's `200 Hz` 3D motion + `1 Hz` shaded under-saddle barometric air density (`LPS22DF` / `BMP581` pressure + temperature) are fused with the cyclist's existing **Power (`W`), Cadence (`RPM`), Heart Rate (`BPM`), and GPS/Wheel Speed** (live on Garmin/App or via optional V2/V3 `sdk-ant` background RX channels, and post-ride in `.FIT`/Strava), SaddlePod answers discipline-specific coaching & setup questions detailed in **[`../FUTURE.md`](../FUTURE.md)**:
* **Mountain Bike:** Front/rear suspension pitch-rate rebound-packing & bucking detection, pump-track **"Free Watts"** (`m·v·dv/dt` when `Power = 0 W`), cornering berm G-load, dropper seal-service intervals, and `> 8G` + horizontal-rest **Crash SOS**.
* **Gravel Bike:** **Tire-Pressure Impedance Breakpoint** (`Grade-Adjusted Speed/Watt` vs `15–60 Hz` vertical chatter energy), **ISO 2631-1 Spine Vibration Dose (`VDV`)** for seatpost/tire compliance A/B testing, and GPS course surface breakdown.
* **Road & Time Trial:** Virtual wind-tunnel **Aero `CdA` & `Crr`** (using true shaded air density `ρ(P,T)` + `200 Hz` inertial `dv/dt`), **Cadence-Locked Left/Right Pelvic Dip Asymmetry** (`5 mm` saddle-height fit check), centripetal-compensated **Corner Lean Angle (`0°–48°`)**, auto-posture tagging (`Hoods`/`Drops`/`Aero Tuck`/`Standing`), and **Core (`StabEff`) vs. Cardiac (`Pw:HR`) Fatigue Decoupling**.
* **Indoor Trainer & Rocker Plate:** **Cadence-to-Roll Sprint Phase Angle (`180°` natural vs `0°` bounce)**, out-of-saddle interval auto-tagging at `0` GPS speed, and pain-cave thermal drift (`HR/W` per `+1°C`).

### Example Ride Telemetry Charts (Road Fatigue & MTB Bikepark Run)

![SaddlePod Example Ride Telemetry Charts](images/ride-telemetry-example-charts.svg)

### Example Suspension & Tire-Pressure A/B Tuning Chart (`Chatter RMS G`)

Riders can run back-to-back laps on the same 90-second rocky descent to find the exact tire pressure and damper setting that minimizes pelvic `Chatter RMS (G)` without spiking `Peak Landing G`:

```mermaid
xychart-beta
    title "Back-to-Back Rock Garden Tuning: Pelvic Chatter RMS (Lower = Smoother)"
    x-axis ["26 psi + Firm HSC", "23 psi + Firm HSC", "21 psi + Mid HSC (Sweet Spot)", "19 psi + Open HSC (Rim Ping)"]
    y-axis "Mean Chatter RMS (G)" 0.0 --> 1.2
    bar [0.98, 0.79, 0.56, 0.71]
```

---

## 3. Ecosystem Integrations (Garmin, Strava, Karoo, Wahoo & Intervals.icu)

### A. Garmin Edge & Fenix (`garmin-connectiq/`)
SaddlePod integrates with Garmin computers (`Edge 540 / 840 / 850 / 1040 / 1050`) and watches (`Fenix 7 / 8`, `Epix`) over **both BLE (V1/V2/V3) and `4 Hz` ANT+ (V2/V3)**:
1. **Zero-Config Live Data Field:** [`SaddlePodApp.mc`](../garmin-connectiq/source/SaddlePodApp.mc) pairs automatically by Service UUID (`6E400001-...`) or ANT+ Device Type (`0x7B`), combines live pod motion with native `Activity.Info.currentPower` from the rider's crank/pedal power meter, and displays live **Stability Efficiency + Sway** on road rides, switching automatically to **`AIR` + `WHIP`** for 5 seconds whenever a jump lands!
2. **12 Native `.FIT` Developer Fields:** Defined in [`fitContributions.xml`](../garmin-connectiq/resources/fitContributions/fitContributions.xml), writing `Saddle Sway`, `Pedal Lurch`, `Stability Efficiency`, `Trail Chatter`, `Jump Airtime`, `Whip Angle`, `Landing Peak G`, `Session Jumps`, `Surface Code`, `Dropper Position`, `Dropper Actuations`, and `Vertical Speed` directly into the `.FIT` activity file so time-series charts and lap summaries appear natively in **Garmin Connect** and **Intervals.icu**.
3. **ANT+ Advantage on V2/V3:** Because ANT+ (`docs/PROTOCOL.md` Section 4) is broadcast-based, an Edge on your handlebars and a Fenix watch on your wrist can record SaddlePod simultaneously, while Common Page `0x52` triggers Garmin's native low-battery alert for the CR2032.

### B. Strava Deterministic Blackbox Sync (`backend-go/`)
Even if you ride **completely minimalist with zero head unit and zero phone on the bars** (or use the Strava phone app, which doesn't record third-party motion fields), SaddlePod logs every active second to `/ride.bin` (`24 bytes/sec`).

```mermaid
sequenceDiagram
    participant Pod as SaddlePod (/ride.bin)
    participant App as Web Debugger / Mobile App
    participant Go as Go Server (backend-go)
    participant Strava as Strava API v3

    Pod->>App: BLE 0x01 Bulk Dump (240B chunks -> EOF)
    App->>Go: POST /api/pod-logs?athlete_id=ID (raw 24B records)
    App->>Pod: BLE 0x02 Clear /ride.bin (after HTTP 202)
    Strava->>Go: Webhook POST /webhooks/strava (activity.create)
    Go->>Strava: GET /activities/{id}/streams (time, watts, moving)
    Note over Go: UTC Timestamp Join (or Motion Cross-Correlation Fallback)
    Go->>Strava: PUT /activities/{id} (Appends Stability Eff, Sway, Jumps, Dropper, Baro & Surface Mix)
```

* **Strict Strava API Compliance:** [`backend-go/main.go`](../backend-go/main.go) communicates exclusively with `https://api-v3.strava.com`, enforces a maximum 7-day cache TTL if persistent storage is attached, and **never routes Strava activity or stream payloads through LLMs or external AI APIs**.

### C. Hammerhead Karoo, Wahoo ELEMNT & Intervals.icu
* **Hammerhead Karoo (`karoo-ext`):** Open Android Kotlin extension subscribes to the identical 20-byte BLE characteristic (`6E400003-...`) or V2/V3 ANT+ channel, rendering native Karoo graphic gauges (Dropper state pill, Surface color tile, Jump popup) and writing identical `.FIT` developer fields.
* **Wahoo ELEMNT:** Consumes post-ride merged `.FIT` / Strava summaries via `backend-go/`, with an optional V2/V3 standard ANT+ Cycling Dynamics compatibility mode for live head-unit numbers on closed firmware.
* **Intervals.icu & GoldenCheetah:** Automatically index all 12 Garmin `.FIT` developer fields by name (`stab_eff`, `saddle_sway`, `trail_chatter`, `airtime`, `whip_deg`, `vspeed`) so coaches can plot multi-month `Stability Efficiency` progression and suspension chatter histograms with zero plugins.

---

## 4. Standalone Mobile Companion App Blueprint (iOS & Android)

When paired directly to a smartphone (without any Garmin/Wahoo head unit), SaddlePod enables five standalone experiences:

![Standalone Companion App Views and Action-Cam Video Telemetry HUD Overlay](images/app-and-video-overlay-mockups.svg)

1. **Instant Shake-to-Pair, One-Tap 3D Tare & Battery Health:**
   - Shake the bike -> `SaddlePod-XXXX` appears at the top of the app within `0.3s` during its 45-second `100 ms` Fast-Pair window.
   - Automatically writes 4-byte UTC epoch on connect so `/ride.bin` timestamps are locked to sub-second UTC, displays loaded `CR2032` percentage, and offers a 1-tap **3D Auto-Tare** button.
2. **Live Indoor Rocker-Plate & Bike-Fit Bullseye:**
   - Pairs simultaneously with SaddlePod and any BLE Cycling Power meter / smart trainer (`0x1818`).
   - Plots a live **2D Pelvic Stability Bullseye** (X-axis = lateral roll sway, Y-axis = fore-aft pedal lurch) + live **Stability Efficiency (`W/G`)**. Lowering a saddle by `5 mm` immediately shows hip-rocking sway drop from `9.5°` to `3.8°` in real time.
3. **GPS Trail Surface & Chatter Heatmap:**
   - Joins `/ride.bin` against phone GPS (or Strava/Apple Health route) to color-code every meter of trail by **Surface Class** (`Rock` red, `Washboard` amber, `Dirt` cyan) or **Chatter RMS `G`**, letting riders compare tire pressures and suspension settings segment-by-segment.
4. **MTB Jump & Whip Session Card Deck:**
   - Auto-extracts every jump (`airMs >= 160 ms`, `landG >= 1.80 G`) into shareable cards ranked by Hang Time, Whip Angle, and Landing Smoothness, plus cumulative Dropper Post actuation tracking toward a `500-drop` lower-leg/seal service reminder.
5. **Smart Proximity Cafe Alarm & BLE OTA (`MCUboot`):**
   - Auto-disarms silently in your pocket as you walk back toward your bike, supports an optional "Home Garage Geofence" so the bike sleeps silently at home without arming the siren, and pushes Zephyr firmware updates over BLE SMP (`mcumgr`).

---

## 5. Action-Camera Video Telemetry Overlays (GoPro, DJI, Insta360)

Creators filming POV rides on **GoPro Hero**, **DJI Osmo Action**, or **Insta360** can turn SaddlePod's `/ride.bin` blackbox (or `.FIT` file) into rich **60 fps video HUD gauges** using tools like **Telemetry Overlay**, **DashWare**, **Remotion**, or **FFmpeg**.

### Step 1: Convert `/ride.bin` (`24 Bytes/Sec`) to Video Overlay CSV (Using `uv`)

Dump `saddlepod_<timestamp>.bin` via [`web-debugger/index.html`](../web-debugger/index.html) (`Dump /ride.bin` button) and convert it to a standard timestamped telemetry CSV using `uv` (zero external packages required):

```bash
uv run python -c '
import csv, datetime, struct, sys

SURF = ["SMOOTH", "DIRT", "GRAVEL", "WASHBOARD", "ROCK"]
DROP = ["UP", "MID", "SLAMMED"]
REC  = struct.Struct("<IhhhHHHHHHh")  # 24-byte Little-Endian RideRecord (1x uint32 + 10x 16-bit)

in_path, out_path = sys.argv[1], sys.argv[2]
data = open(in_path, "rb").read()
t0 = None

with open(out_path, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow([
        "date", "elapsed_s", "sway_deg", "lurch_g", "chatter_g",
        "air_ms", "air_s", "whip_deg", "land_g", "total_jumps",
        "surface_code", "surface_name", "dropper_code", "dropper_name",
        "dropper_drops", "vspeed_mps"
    ])
    for off in range(0, (len(data) // 24) * 24, 24):
        (ts, sway10, lurch100, chat100, air_ms, whip10,
         land100, jumps, surf_drop, drops, vspd_cmps) = REC.unpack_from(data, off)
        if t0 is None:
            t0 = ts
        surf = (surf_drop >> 8) & 0xFF
        drp  = surf_drop & 0xFF
        iso  = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat() if ts > 1_000_000_000 else ""
        w.writerow([
            iso, ts - t0, round(sway10 / 10, 1), round(lurch100 / 100, 2), round(chat100 / 100, 2),
            air_ms, round(air_ms / 1000, 3), round(whip10 / 10, 1), round(land100 / 100, 2), jumps,
            surf, SURF[surf] if surf < len(SURF) else "UNK",
            drp,  DROP[drp]  if drp  < len(DROP) else "UP",
            drops, round(vspd_cmps / 100, 2)
        ])
print(f"Exported {len(data)//24} 1Hz rows -> {out_path}")
' saddlepod_ride.bin saddlepod_overlay.csv
```

### Step 2: Synchronize Telemetry to Your `.MP4` Video (`±1 Frame` Precision)

Choose whichever sync workflow matches your camera setup:

1. **Automatic GPS / UTC Clock Join (GoPro GPMF or DJI `.SRT` Enabled):**
   - Connect `web-debugger` (or the companion app) once before dropping in so SaddlePod anchors `unixSec` to UTC.
   - Import your `.MP4` and `saddlepod_overlay.csv` into **Telemetry Overlay** — it automatically aligns the `date` (`ISO-8601 UTC`) column against GoPro's embedded GPMF GPS clock (or DJI's sidecar `.SRT` UTC timestamps).
2. **"Jump Touchdown Clapper" Sync (Zero Camera GPS Needed — Best for Woods / Bikepark!):**
   - Scrub your video timeline to the **first clean jump landing** — find the exact frame where the tires slap dirt (loud audio transient peak + visible fork/shock compression).
   - Find the matching row in `saddlepod_overlay.csv` where `total_jumps` increments (`land_g >= 1.80` spike).
   - Set your overlay tool's time offset to `offset_sec = video_touchdown_time_sec - csv_elapsed_s`. Every jump, whip, rock garden, and dropper actuation for the rest of the run locks into sync!
3. **Pre-Run "3-Tap Saddle Clapper" (Flat-Trail / Road Sync):**
   - With the camera rolling before you start pedaling, tap the top of your saddle firmly **3 times** (`~1 second` apart) in view of the lens or mic. Align the 3 audio taps to the 3 `chatter_g` spikes at the start of `saddlepod_overlay.csv`.

### Step 3: Recommended 30/60 fps HUD Gauge Rendering Rules

Because `saddlepod_overlay.csv` is recorded at `1 Hz` while video renders at `30 fps` or `60 fps`:
* **Continuous Gauges (`sway_deg`, `lurch_g`, `chatter_g`, `vspeed_mps`, `stab_eff`):** Apply **Catmull-Rom or cubic spline interpolation** (clamped `>= 0` for `sway_deg`, `lurch_g`, `chatter_g`) with a `250 ms` visual EMA damper so needle/bar gauges sweep fluidly at 60 fps without 1-second stair-stepping.
* **Discrete State Pills (`surface_name`, `dropper_name`):** Render with **step-hold (zero interpolation)** and color-coded pill badges (`SMOOTH` `#64748B`, `DIRT` `#0EA5E9`, `GRAVEL` `#14B8A6`, `WASHBOARD` `#EAB308`, `ROCK` `#EF4444`; Dropper `UP` `#10B981`, `MID` `#F59E0B`, `SLAMMED` `#7C3AED`).
* **Jump Send Callout Banner (`air_s`, `whip_deg`, `land_g`, `total_jumps`):** Trigger an animated HUD popup whenever `total_jumps` increments (`row[i].total_jumps > row[i-1].total_jumps`) and **hold the banner on screen for `3.5 seconds`** (since `air_ms` is non-zero only on the 1-second landing record!) so viewers have plenty of time to read Hang Time, Whip Angle, and Peak Landing G after touchdown.
