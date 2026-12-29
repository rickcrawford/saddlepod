# FUTURE.md — High-Value Cyclist Questions, Multi-Sensor Fusion & Low-BOM Sensor Explorations

Product and engineering R&D roadmap exploring **what questions SaddlePod can answer next** across **Mountain Bike, Gravel, Road, and Indoor Trainer** riding — while preserving a **sub-`$6` to `$8` PCBA BOM** and **`800+` hour `CR2032` battery life**.

---

## 1. Design Guardrails for Every New Sensor or Metric

Before adding any silicon or firmware algorithm to SaddlePod, we evaluate it against four constraints:
1. **Actionability Rule:** Every metric must tell a cyclist *what physical adjustment to make* (`±2 psi` tire pressure, `±5 mm` saddle height, `+2 clicks` rebound damping, aero shrug, or core pacing) — never vanity numbers without decisions.
2. **Coin-Cell Microamp Budget (`CR2032` = `225 mAh`):** Any continuous ride sensor on the core CR2032 SKU must draw **`< 25 µA`** average (`< 10%` of the `215–245 µA` system ride budget) and **`< 1 µA`** in garage sleep.
3. **Low-BOM Ceiling:** Core coin-pod sensor additions must stay **`< $1.00`** incremental @ Qty 1,000 and share the existing `8 MHz` SPI bus or ePTFE vent membrane.
4. **Leverage Existing Bike Sensors First (`$0.00` BOM):** Over 80% of target enthusiasts already broadcast **Power (`W`), Cadence (`RPM`), Heart Rate (`BPM`), and GPS/Wheel Speed (`m/s`)**. Fusing SaddlePod's `200 Hz` 3D under-saddle motion + `1 Hz` shaded barometric air density with those existing ANT+/BLE streams unlocks `$500+` lab insights for **`$0.00` extra hardware**.

```mermaid
flowchart TD
    subgraph Pod["SaddlePod Under-Saddle Pod (200 Hz 3D Motion + 1 Hz Shaded Air Density)"]
        IMU["6-Axis IMU (3D Roll, Pitch, Yaw, Jerk, Freefall)"]
        BARO["Baro + Shaded Air Temp (Elevation Rate + Air Density kg/m3)"]
        ADD["Low-BOM Optional Silicon (Qvar Presence / SHT40 RH / 3-Axis Mag)"]
    end

    subgraph Bike["Rider's Existing Bike Sensors (Live ANT+/BLE or Post-Ride .FIT/Strava)"]
        PWR["Power Meter (Watts)"]
        CAD["Cadence (Crank RPM)"]
        HRM["Heart Rate (BPM)"]
        SPD["Wheel / GPS Speed (m/s & Lat/Lon)"]
    end

    IMU & BARO & ADD --> FUSE["Multi-Sensor Biomechanical & Physics Fusion Engine"]
    PWR & CAD & HRM & SPD --> FUSE

    FUSE --> MTB["MTB: Suspension Balance, Pump Free-Watts, Berm G & Crash SOS"]
    FUSE --> GRV["Gravel: Tire PSI Impedance Optimizer & ISO 2631 Spine VDV"]
    FUSE --> RD["Road: Real-Time Aero CdA, L/R Pelvic Fit Symmetry & Lean Angle"]
    FUSE --> IND["Indoor: Rocker-Plate Sprint Phase & Heat-Soak Cardiac Drift"]
```

---

## 2. Tier 1 (`$0.00` Extra BOM): New Questions Answered by Multi-Sensor Fusion

Both `LPS22DF` and `BMP581` already contain a precision **`0.01°C` temperature sensor** breathing shaded ambient air under the saddle (unaffected by `+10°C` direct handlebar sun glare that skews head-unit thermometers). Combining **200 Hz 3D IMU + 1 Hz Baro + Shaded Air Density (`ρ = P / (R · T)`)** with **Power, Cadence, HRM, and Speed** answers high-value questions across all four disciplines:

### A. Mountain Bike (MTB)

| Cyclist Question | Sensors Fused | How SaddlePod Answers It (`$0.00` Extra BOM) |
| :--- | :--- | :--- |
| **"Is my rear shock rebounding too fast (bucking me) or packing down on braking bumps?"** | `200 Hz` `bikePitchRate` + `hpVert` + GPS Speed | **Front/Rear Pitch-Balance & Rebound-Packing Score:** A shock rebounding too fast produces a sharp nose-down `-pitchRate` spike (`> 120°/s`) in the `80 ms` before jump takeoff; a shock with over-damped rebound "packs down" (progressive negative pitch drift + rising `Crest Factor`) across consecutive washboard hits. Recommends `±1–2 clicks` rear rebound without `$400–$900` linear potentiometers. |
| **"How much 'free speed' did I generate by pumping rollers and berms?"** | `200 Hz` `linFore` + Baro `vSpeed` + Wheel/GPS Speed + `Power == 0 W` | **Pumping Free-Watts (`W_pump`):** When `Cadence == 0` (`0 W` pedaling), compares actual kinetic + gravitational potential energy change `d/dt(½mv² + mgh)` against expected coasting drag/grade deceleration. Quantifies exact watts added by pumping terrain vs braking losses! |
| **"How hard am I loading berms, and where am I losing time to braking chatter?"** | `200 Hz` `bikeLat` + `bikeVert` + `bikeYawRate` + Speed | **Sustained Cornering G (`1.2–2.1 G` in berms) & Braking-Zone Chatter Penalty:** Flags corners where early heavy braking inside washboard bumps spiked `Chatter > 0.7G` and broke rear traction. |
| **"Did I crash solo in the woods and stop moving?"** | `200 Hz` `|G|` (`±16g`/`±32g`) + `rollAngle` + HRM | **Crash & Immobilization SOS:** Detects an impact spike (`> 8.0 G`) followed immediately by bike horizontal rest (`|roll| > 62°`) and `0` bike motion for `30s` (cross-checked against sudden `Cadence -> 0` + elevated `HRM`). Sounds an `85 dB` local piezo locator beacon (cancels via button tap) and triggers phone/Garmin LiveTrack SOS. |

### B. Gravel Bike

| Cyclist Question | Sensors Fused | How SaddlePod Answers It (`$0.00` Extra BOM) |
| :--- | :--- | :--- |
| **"Are my gravel tires 4 psi too high (bouncing and wasting watts via suspension impedance)?"** | `200 Hz` `hpVert` (`15–60 Hz` PSD) + Power + Speed + Baro Grade | **Tire-Pressure Impedance Breakpoint Finder:** Above the "impedance breakpoint" PSI on rough gravel, high-frequency vertical vibration (`20–60 Hz`) spikes sharply while `Grade-Adjusted Speed per Watt` drops (`10–25 W` lost shaking the rider's soft tissue!). Plots `Chatter Energy` vs `Speed/Watt` to pinpoint each tire's fastest PSI. |
| **"Did switching to a leaf-spring carbon post or 45 mm tires actually save my lower back?"** | `200 Hz` `hpVert` + `linFore` (`4–12 Hz` ISO human spine band) | **ISO 2631-1 Vibration Dose Value (`VDV`, `m/s^1.75`):** Applies standard human whole-body fourth-power vibration weighting (`∫ a_w^4 dt)^(1/4)` so riders objectively measure compliance gains across 100-mile gravel events. |
| **"What tire tread should I run for this race course?"** | 5-Class Surface Classifier + GPX Coordinates | **Crowdsourced / Recon Surface Map:** Exports exact `% Tarmac / Hardpack Dirt / Fine Gravel / Washboard / Chunky Rock` per climb and descent segment. |

### C. Road Bike & Time Trial / Triathlon

| Cyclist Question | Sensors Fused | How SaddlePod Answers It (`$0.00` Extra BOM) |
| :--- | :--- | :--- |
| **"Did slamming my stem, shrugging my shoulders, or changing helmets actually lower my `CdA`?"** | `BMP581` `7 cm` Alt + **Shaded Air Density `ρ(P,T)`** + `200 Hz` `linFore` `dv/dt` + Power + Wheel Speed | **Virtual Wind-Tunnel Aero `CdA` (`m²`) & `Crr`:** Traditional Chung virtual-elevation tests suffer from sunny handlebar temp errors (`+8°C` = `~3%` air-density error!) and sluggish 1 Hz GPS acceleration. SaddlePod supplies **true shaded air density `ρ`** + **`200 Hz` inertial `dv/dt`** + **`7 cm` baro elevation** for repeatable field `CdA` runs (`±0.003 m²`). |
| **"Is my saddle 5 mm too high, or am I dropping my right hip on every downstroke?"** | `200 Hz` `rollAngle(t)` phase-locked to `Cadence (RPM)` | **Left vs. Right Pelvic Dip Asymmetry (`deg L / deg R`):** Band-pass filters saddle roll at `1× Cadence Hz` (`1.2–1.8 Hz`). A saddle set `5–8 mm` too high or a leg-length discrepancy shows up immediately as asymmetric lateral hip rock (e.g., `4.8° Right Dip vs 1.9° Left Dip`) — a `$300` studio bike-fit check on every ride. |
| **"What riding posture am I holding (`Hoods` vs `Drops` vs `Aero Tuck` vs `Out-of-Saddle`), and what does each cost in Heart Rate?"** | `pitchAngle` micro-shift + `Sway` + `Chatter` + Power + HRM | **Automatic Posture Efficiency Breakdown:** Tracks `% time in Aero Tuck / Drops / Hoods / Standing` and reports **`Watts per BPM` (`W/HR`)** in each position so TT/road riders ensure an aggressive aero tuck isn't choking hip-angle power output. |
| **"How fast and deep am I leaning through alpine switchbacks?"** | `200 Hz` 3D Gyro Yaw/Roll + Wheel/GPS Speed | **Centripetal-Compensated Corner Lean Angle (`0°–48°`) & Trail-Braking Smoothness (`-G`):** Combines `atan(v · ω_yaw / g)` with `200 Hz` gyro integration so corner lean never gets fooled by steady-state turn G-forces. |
| **"Did I bonk aerobically, or did my core/back give out first?"** | Power + HRM (`Pw:HR`) + `Stability Efficiency (W/G)` | **Cardiac vs. Neuromuscular Fatigue Decoupling:** Compares when `HR/Watt` drifts `> 5%` against when `Sway & Lurch Penalty` drifts `> 15%`. Tells coaches whether to prescribe Z2 endurance/fueling or off-bike core/glute stability work. |

### D. Indoor Trainer & Rocker Plate

| Cyclist Question | Sensors Fused | How SaddlePod Answers It (`$0.00` Extra BOM) |
| :--- | :--- | :--- |
| **"Why does my indoor standing sprint feel awkward and 100 W lower than outdoors?"** | `200 Hz` `rollAngle(t)` + Trainer `Cadence` & `Power` | **Cadence-to-Roll Sprint Phase Coach (`Δφ`):** Outdoors, riders throw the bike *counter-phase* (`~180°`) to the pushing foot. Indoors on rocker plates, riders frequently rock *in-phase* (`~0°`). Live `Δφ` feedback fixes indoor sprint timing in one session. |
| **"How much seated vs. standing climbing did I do on Zwift (where GPS speed is 0)?"** | `Sway` (`> 11°`) + `Lurch` + Cadence | **Automatic Indoor Standing Interval Tagger:** Tags every out-of-saddle effort (`duration`, `avg W`, `HR response`, `torque smoothness`). |
| **"Are my pain-cave fans strong enough, or is room heat buildup killing my threshold intervals?"** | Under-saddle `Temp` *(+ `SHT40` RH)* + `Power` + `HRM` | **Thermal Drift Index (`BPM/Watt` rise per `+1°C` room temp):** Quantifies exact watt/HR penalty from indoor heat soak. |

---

## 3. Tier 2 (`+$0.35` to `+$0.60` BOM, `< 20 µA` CR2032-Safe): Candidate Silicon for V2.1 / V3+

These drop-in or near-zero-power sensors preserve **CR2032 coin-cell operation (`> 750` ride hours)** and fit inside the existing `~24.5 mm` V3 coin-pod envelope:

| Candidate Sensor | Added BOM (@ 1k) | Ride Current | Packaging / Bus Fit | New Cyclist Value Unlocked |
| :--- | :--- | :--- | :--- | :--- |
| **1. `ST LSM6DSV16X` (`Qvar` Electrostatic Charge Channel)** | **`+$0.40`** *(replaces `LSM6DSO`)* | `+15 µA` | **Exact same `2.5 × 3.0 mm` `LGA-14L` SPI pads!** Uses 2 `$0.00` top-PCB copper pads facing up toward saddle shell. | **100% Certain "Seated vs. Hovering Attack Position" Detection:** Senses the rider's pelvic electrostatic field within `1–3 cm` of the saddle — instantly distinguishing light-seated coasting from hovering `2 cm` off the saddle on descents, plus zero-hole waterproof touch control through the plastic shell! |
| **2. `ST LSM6DSO32` (`±32g` High-G Accel Variant)** | **`+$0.05`** *(replaces `LSM6DSO`)* | `+0 µA` | **Exact same `LGA-14L` SPI pads & `st,lsm6dso` driver.** | **Unclipped Big-Hit MTB & Crash Forensics:** Doubles full-scale range from `±16g` to `±32g` so extreme bikepark flat-landings and crash impacts never saturate. |
| **3. `Sensirion SHT40` (Digital Humidity + `±0.2°C` Temp)** | **`+$0.55`** | **`+0.4 µA`** (@ 1 Hz!) | `1.5 × 1.5 mm` DFN4; sits next to `BMP581` under the **existing shared IP67 ePTFE vent**. | **1. Psychrometric Moist-Air `CdA` Density:** Gold-standard velodrome/TT air density `ρ(P, T, RH)`.<br>**2. Heat-Index Hydration Pacing:** Alerts on high wet-bulb thermal stress.<br>**3. Waterproof O-Ring Leak Self-Test:** Warns rider if internal pod `RH > 92%` after a battery change before moisture damages electronics! |
| **4. `MEMSIC MMC5603NJ` / `ST LIS2MDL` (3-Axis Magnetometer)** | **`+$0.45`** | `+12 µA` *(10 Hz / gated)* | `0.8 × 0.8 mm` WLCSP / `2 × 2 mm` LGA | **1. MTB Rear-Wheel Drift / Slip Angle:** Compares true magnetic frame heading against GPS travel vector in loose corners!<br>**2. Drift-Free `360°` Whip / Tabletop Spins.**<br>**3. `1 mm` Continuous Dropper Travel:** Reads a `$0.08` magnet ring on the seatpost collar with zero moving parts. |
| **5. Reversible Piezo Acoustic Bottom-Out Listen (`SAADC`)** | **`+$0.00`** | `+2 µA` *(event-gated)* | Reuses the existing `4 kHz` SMD piezo disc as a contact microphone during `> 2.5G` landings! | **Rear-Tire Saddle-Buzz / Frame Bottom-Out Detector:** Detects the unmistakable high-frequency acoustic rub of a `29"` rear tire kissing the saddle/bag at full shock bottom-out! |

---

## 4. Tier 3 ("SaddlePod Pro" Rechargeable Sibling SKU — Features Exceeding CR2032 Power)

Sensors requiring **`2–25 mW`** cannot run on a `CR2032`, but fit naturally into a **`~$179–$199` "SaddlePod Pro"** powered by a `350 mAh` USB-C LiPo (or a clip-on **SRAM AXS battery** footprint!):

1. **`60 GHz` Pulsed Coherent Micro-Radar (`Acconeer A121`, `~$4.80` BOM, `~2–4 mW` duty-cycled):**
   - **Rear Approaching Vehicle Radar** (lighter, smaller alternative to `$199` Garmin Varia) **AND Peloton / Gravel Group-Ride Draft-Distance Sensor** (`0.3 m .. 15 m` gap to wheel behind, correlating drafting distance with `Watts` saved!).
2. **`940 nm` Downward Time-of-Flight Laser (`ST VL53L4CD`, `~$1.90` BOM, `~12 mW` active on descents):**
   - Measures real-time **millimeter distance from the under-saddle pod straight down to the rear tire crown / linkage** at `100 Hz` — delivering true **Rear Suspension Travel Histogram, Dynamic Sag %, and Bottom-Out Count** with zero frame clamps or shock magnets!
3. **Ultra-Wideband (`UWB` `Qorvo DW3110` / Apple `U1`-Compatible Precision Finding):**
   - Centimeter-accurate directional arrow homing (`"14 ft → behind van"`) when locating a stolen bike inside an apartment complex or race venue.

---

## 5. Prioritized R&D Experiment Backlog (ICE Score)

| Rank | Exploration | Added BOM | CR2032 Impact | ICE Score (1–10) | Next Validation Step |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Shaded Air-Density (`P, T`) + 200 Hz Inertial `CdA` & Gravel PSI Impedance** | **`$0.00`** | `0.0 µA` | **9.4** | Already supported by V2/V3 `LPS22DF`/`BMP581` temp+pressure registers; prototype post-ride solver in `backend-go/` using `.FIT` Power + Speed streams. |
| **2** | **Cadence-Locked Left/Right Pelvic Dip Asymmetry & Rocker Sprint Phase** | **`$0.00`** | `0.0 µA` *(App/CIQ)* | **9.2** | Test on indoor smart trainer by raising saddle `+10 mm` and verifying 1× cadence roll-asymmetry detection. |
| **3** | **MTB Pitch-Rate Rebound-Packing & "Pumping Free-Watts" Metric** | **`$0.00`** | `0.0 µA` | **8.8** | Log `200 Hz` raw pitch-rate + vertical G on V1 `/ride.bin` across 3 rear-shock rebound settings (full fast, baseline, full slow). |
| **4** | **Crash & Immobilization `> 8G` + Horizontal-Rest SOS Beacon** | **`$0.05`** (`LSM6DSO32`) | `0.0 µA` | **8.7** | Populate pin-compatible `LSM6DSO32` (`±32g`) on 5 V2 PCBs to validate zero false triggers on hard bikepark landings. |
| **5** | **`LSM6DSV16X` `Qvar` Electrostatic Seated vs. Hovering Detector** | **`+$0.40`** | `+15 µA` | **8.3** | Add 2 tiny top-layer `Qvar` test pads on V2 Rev-B PCB (`LGA-14L` pin-compatible) and test through polycarbonate shell + chamois shorts. |
| **6** | **`SHT40` (`0.4 µA`) Humidity + O-Ring Water-Ingress Self-Test** | **`+$0.55`** | `+0.4 µA` | **7.9** | Bench-test `SHT40` response time behind the shared IP67 ePTFE piezo/baro membrane. |
