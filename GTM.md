# GTM.md — SaddlePod V3 Commercialization, Certification & Go-To-Market Playbook

End-to-end operational roadmap for taking **SaddlePod** from our working **V1 ESP32 Prototype** and **V2 Custom CR2032 2-Button Field PCB** through **V3 (`~24.5 mm` `nRF54L15` CR2032 Coin Pod)** hardware qualification, regulatory certifications, manufacturing tooling, unit economics, pricing, and cycling-market launch.

---

## 1. Hardware Commercialization Pipeline (EVT → DVT → PVT → Mass Production)

```mermaid
flowchart LR
    V1["V1 Split-Pack (N=5, DSP Truth Set)"] --> EVT["V2 CR2032 PCB (EVT, N=25, 2 Btns)"]
    EVT --> DVT1["V2 Field Beta (DVT-1, N=100, MJF PA12)"]
    DVT1 --> DVT2["V3 24.5mm Pod (DVT-2, N=50, FCC/IP67/UL4200A)"]
    DVT2 --> PVT["V3 Pilot Run (PVT, N=500, 4.5s Pogo Jig)"]
    PVT --> MP["Mass Production (MP, N=2500+, Mold + Bare SoC)"]
```

| Gate | Target Build & Quantity | Key Exit Criteria Before Advancing | Est. Budget & Duration |
| :--- | :--- | :--- | :--- |
| **EVT** *(Engineering Validation)* | **V2 Custom CR2032 PCB** (`N=25` PCBA @ JLCPCB/PCBWay) | Verify `245 µA` active BLE+ANT+ current, `< 10 µA` Shake-to-Wake sleep, `-10°C` freezer CR2032 `85 dB` siren without `VDD` brownout, and `40 m` outdoor RF line-of-sight under carbon/alloy saddles. | `$600–$1,200` (`3–4 weeks`) |
| **DVT-1** *(Field Beta)* | **V2 in Vapor-Smoothed MJF PA12 Housing** (`N=75–100`) | `1,000+` cumulative rider hours across MTB, Gravel, Road & Indoor; zero spurious cafe-alarm triggers; Garmin Connect IQ app approved; Strava joiner + Video CSV tested by creators. | `$2,200–$3,500` (`6–8 weeks`) |
| **DVT-2** *(Compliance & Freeze)* | **V3 `24.5 mm` `nRF54L15` Coin Pod** (`N=50` in T1 molded or production MJF shells) | Pass FCC / ISED / CE RED lab testing, Bluetooth SIG listing, ANT+ profile verification, `IP67` (`1 m / 30 min`) immersion, `50,000`-cycle `15G` saddle-rail shock jig, and **UL 4200A (Reese's Law)** coin-cell door test. | `$8,000–$16,000` *(module path)* (`6–8 weeks`) |
| **PVT** *(Production Validation)* | **V3 First Customer Batch** (`N=500`) | `> 98%` first-pass yield on `4.5-second` automated pogo-pin factory test jig; retail box + bitterant CR2032 + child-safety warning labels verified. | `$7,000–$12,000` inventory + optional `$7.5k` mold (`4–6 weeks`) |

---

## 2. Mandatory Regulatory, RF, Protocol & Battery Safety Certifications

Hardware startups most often stall or overspend in certification. Use the **Two-Stage RF Strategy** below to launch Batch 1 legally for **under `$9k` total compliance cost** before investing in bare-SoC intentional-radiator testing at `2,500+` units:

### A. Radio & EMC Compliance (FCC / ISED / CE RED / UKCA / RCM)
* **Smart Capital-Efficient Launch Path (`Batch 1: 500–2,500 Units` — Pre-Certified `nRF54L15` Module):**
  * Using an FCC/ISED/CE pre-certified `nRF54L15` module (`Raytac MDBT54L-15` or `Fanstel BM15`) lets you inherit the module's **Intentional Radiator FCC ID / IC ID** (`"Contains FCC ID: ..."` laser-etched on the bottom housing).
  * You only pay an accredited EMC lab for **FCC Part 15B / ICES-003 Unintentional Radiator + CE RED EMC (`EN 301 489-1/-17`) + RF Exposure SAR Exemption paperwork**: **`~$3,000–$4,500` (`2–3 weeks`)** vs. `$16,000–$24,000` (`8+ weeks`) for a custom bare-chip RF radio grant!
* **Scale Cost-Down Path (`Batch 2+: >= 2,500 Units` — Bare `nRF54L15` QFN + Free PCB Meander Antenna):**
  * Once unit sales prove demand, spin Rev-B with bare `nRF54L15` (`-$1.60/unit` BOM savings) and run full **FCC Part 15.247 / ISED RSS-247 / CE EN 300 328** intentional-radiator testing (`~$15,000`, paid back within one `10,000`-unit run).

### B. Protocol & Ecosystem Licensing
1. **Bluetooth SIG Qualification (Mandatory to Ship or Market Any BLE Product):**
   * Register free **Bluetooth SIG Adopter** account -> file a **Product Declaration** referencing Nordic Semiconductor's pre-qualified `nRF Connect SDK` Host + SoftDevice Controller `QDID`s (`zero` extra Bluetooth RF lab testing required!).
   * *Budget:* **`$2,500–$4,000`** one-time Declaration ID fee (apply for Bluetooth SIG's Small Business / Startup fee tier early — takes `2–3 weeks` to approve).
2. **ANT+ Alliance & Garmin Connect IQ Store (`thisisant.com` / `developer.garmin.com`):**
   * Execute the free **ANT+ Adopter Agreement** to embed the commercial 8-byte ANT+ Network Key and request an official 16-bit Manufacturer ID (`Common Page 0x50`).
   * Publish the **SaddlePod Motion** Data Field to the **Garmin Connect IQ Store** (`$0` fee; test across Garmin's simulator matrix for Edge 540/840/850/1040/1050 & Fenix 7/8 so riders install it in 1 tap from their phone).
3. **Strava Production API Quota Approval:**
   * Apply via Strava Developer Portal to lift the default single-app athlete rate limit before public launch. Emphasize strict compliance already built into `backend-go/` (`https://api-v3.strava.com`, `<= 7-day` stream cache TTL, **zero LLM/AI processing of Strava data**, and clean user opt-in toggle for activity description summaries).
4. **Apple Find My (MFi) & Google Find Hub Sequencing (Don't Let MFi Block Day-1 Ship!):**
   * Apple's MFi Find My Network Accessory Program requires corporate vetting, third-party security/spec audit, and `4–6 months` lead time.
   * **Recommended GTM Sequencing:** Ship **V3.0 Day-1** with **Local BLE Proximity Cafe Siren + Companion-App Last-Parked GPS Pin** (zero MFi gating), and push **Find My / Find Hub** as an **OTA `MCUboot` firmware upgrade (or V3.1 SKU)** once MFi certification clears in parallel.

### C. Coin-Cell Consumer Safety Law (**CRITICAL: US Reese's Law / `UL 4200A`**) & Shipping
1. **Reese's Law (`16 CFR Part 1263` / `ANSI/UL 4200A` — Mandatory in US, EU & Australia for All `CR2032` Products!):**
   * Every consumer device containing a replaceable coin/button battery **legally must** pass `UL 4200A`:
     * **Captive Tool-Opened Battery Door:** Either a **captive stainless screw** (`M2` Torx/hex/Phillips that stays retained in the lid) OR a **dual-simultaneous-motion coin-slot lock** requiring `>= 0.5 Nm` tool torque that survives `10×` `1.0 m` drops onto concrete and `250 N` crush force without releasing the CR2032.
     * **On-Product & Packaging Warnings:** Mold/laser-engrave the ISO/UL `"Keep Out of Reach of Children"` coin-cell pictogram directly onto the bottom housing (`>= 6 mm`) + full Reese's Law warning box on retail packaging.
     * **Child-Deterrent Bitterant Cell:** Ship factory-loaded with a **bitterant-coated `CR2032`** (e.g., Muracell/Duracell/Panasonic child-resistant coated cell, `~$0.38`).
     * *Lab Certificate Cost (`UL 4200A` ISO-17025 report required by Amazon, REI & payment processors):* **`~$1,200–$2,200`**.
2. **Air & Parcel Shipping (`UN 3091`, Packing Instruction `970` Section II):**
   * Because one `CR2032` contains only `~0.07 g` of lithium metal (`<< 1.0 g` per-cell limit) and sits **installed inside the pod** (with a pull-out Mylar battery isolator tab so it draws `0.00 µA` in transit!), shipments of `1–2` pods per box qualify under **IATA `UN 3091` PI 970 Section II — completely exempt from Class 9 Hazmat fees and exempt from outer lithium warning stickers** on single-button-cell parcels (`<= 2` pods/carton)!
3. **Environmental & Waterproofing (`RoHS` / `REACH` / `IP67`):**
   * Specify **Donaldson Tetratex or Gore `VE8`/`GAW325` adhesive ePTFE vent patch** over a `1.8 mm` internal acoustic/baro port + radial **70A Silicone O-ring (`15–22%` squeeze)** on the battery cap. Pressure-decay test `100%` of pods in `3` seconds on the factory jig using the pod's own internal `BMP581`/`LPS22DF` barometer! *(Zero extra leak-test sensor needed — seal the jig cup with a small syringe puff of air and verify `BMP581` sees the exact `+20 hPa` hold!)*

---

## 3. Manufacturing, Factory Test Jig, Unit Economics & Pricing

### A. Bridge Tooling Strategy (`$0` Mold Risk on First 500 Units)
* **Units `1–500` (Batch 1 Validation):** Produce housings in **HP Multi-Jet Fusion (MJF) PA12 Glass-Bead Nylon, dyed & vapor-smoothed matte black** (`~$3.10/set` top + rail cradle + battery cap). Vapor-smoothed MJF PA12 is airtight (`IP67`-capable with an O-ring), virtually indestructible on MTB rock strikes, looks near-injection-molded, and saves `$8,000` upfront before locking mechanical tolerances.
* **Units `500+` (Scale):** Cut a **2-cavity family aluminum/P20 steel injection mold** in **UV-stabilized Glass-Filled Polycarbonate / ASA** (`~$7,500` one-time tooling -> drops plastic housing + quarter-turn saddle-rail mount cost to **`~$0.62/set`**).

### B. 4.5-Second Automated Factory Pogo-Pin Test & Provisioning Jig
Use a V1/ESP32 or Raspberry Pi + Nordic J-Link bed-of-nails fixture pressing onto V3's bottom pogo pads before the CR2032 is inserted:
1. **`0.0–1.8s`:** Flash `MCUboot` + signed production Zephyr/ANT+ image via SWD; read unique `64-bit` Nordic `FICR.DEVICEID` and print matching QR / `SaddlePod-XXXX` serial label.
2. **`1.8–3.0s`:** Verify `8 MHz` SPI `WHO_AM_I` + self-test on `LSM6DSO` and `LPS22DF`/`BMP581`; apply `+15 hPa` pneumatic cup puff to verify baro port & housing seal.
3. **`3.0–4.0s`:** Sweep `4 kHz` piezo chirp (`mic` confirms `>= 82 dB @ 10 cm`) and verify `2.4 GHz` BLE + ANT+ RSSI (`>= -42 dBm`) at jig receiver antenna.
4. **`4.0–4.5s`:** Drop into `System OFF` and verify quiescent current across shunt is **`< 12.0 µA`** (catches any solder flux bridge or leaky MLCC before shipping!).

### C. Landed COGS & Value-Based Pricing Model

| Cost Component | Batch 1 (`Qty 500`, Module + MJF) | Scale (`Qty 5,000`, Bare `nRF54L15` + Molded) |
| :--- | :--- | :--- |
| **PCBA + Sensors + Piezo + Caps (Assembled & Tested)** | `$6.85` | `$4.85` |
| **IP67 Housing + Quarter-Turn Rail Mount + O-Ring + ePTFE Vent + Captive Screw** | `$3.65` *(vapor-smoothed MJF)* | `$0.88` *(injection molded)* |
| **Bitterant-Coated `CR2032` + Pull-Tab + Zip Ties / Silicone Rail Bands** | `$0.75` | `$0.48` |
| **Retail Box (Reese's Law Compliant) + Inbound Freight / Tariffs + Scrap (3%)** | `$2.45` | `$1.65` |
| **Total Landed Unit COGS** | **`$13.70`** | **`$7.86`** |

#### Pricing & Anti-Subscription Wedge (`$99` Launch / `$119` MSRP — Zero Mandatory Subscription)
* **Market Anchors:** Quarq ShockWiz (`$349–$419`, MTB only), Motion Instruments (`$899+`), Garmin Varia (`$199`), Knog Scout (`$59`, alarm/tracker only, zero ride telemetry), Studio Bike Fit (`$250–$400`).
* **SaddlePod Positioning:** **One `$119` coin pod (`$99` Early-Adopter Batch 1; `$199` 2-Bike Road+MTB Bundle) that works across every bike you own — with ZERO subscription required.**
  * **DTC Gross Margin:** `86%` on Batch 1 (`$99` price) → **`93%` at Scale (`$119` MSRP)** (`~$105+` gross profit/unit to fund customer acquisition & R&D).
  * **IBD (Bike Shop / Bike Fitter) Wholesale Margin:** Wholesale at `$68` (`43%` retailer margin, still `88%` gross margin on `$7.86` COGS!).
  * **Optional Pro Software Upsell (Never Gating Core Sensor Data):** 100% of BLE, ANT+, Garmin `.FIT`, Strava auto-summary, Local App, and CSV Video Export stay **free forever**. Offer an optional `$29/yr` *Coach / Fleet / Cloud 4K Auto-Video Render* tier later for bike fitters and coaches managing multiple athletes.

---

## 4. Five-Phase Go-To-Market & ORB Channel Strategy

Using the **ORB Framework (Owned / Rented / Borrowed)** so every viral impression funnels back into owned rider relationships:

### Phase 1 — Ground-Truth Proof & Open Whitepaper (Weeks 1–4, V1 + First V2 PCBs)
* Record side-by-side truth benchmarks:
  1. `240 fps` high-speed iPhone video vs. SaddlePod `airMs` (`±5 ms` match) and `whipDeg` on a local MTB jump line.
  2. Controlled `+10 mm` saddle-height error on an indoor trainer showing `Stability Efficiency (W/G)` & Left/Right Pelvic Dip catching the fit flaw immediately.
  3. Gravel tire-pressure sweep (`28 / 33 / 38 / 44 psi`) showing the exact `Chatter RMS` vs `Speed/Watt` impedance curve.
* Publish these crisp charts on an **Owned** landing page (`saddlepod.cc` / `.com`) with an email waitlist + free **Interactive Browser Ride Replay** (built directly from `web-debugger/`).

### Phase 2 & 3 — Creator & Bike-Fitter Beta Seeding (Weeks 5–12, `50–100` V2/DVT Units)
* **Turn Action-Cam Video Overlays Into Free Viral Distribution:**
  * Put 30 units onto the bikes of mid-size (`10k–150k` sub) **MTB & Gravel POV YouTubers / Instagram Reels creators** alongside a 1-click **GoPro/DJI SaddlePod Video HUD Template** (`AIR 0.74s • WHIP 38° • ROCK 1.1G • DROPPER SLAMMED`).
  * Every POV trail reel they post naturally prompts dozens of comments asking *"What overlay/sensor is tracking your whip angle and dropper?!"*
* **Seed 15 Independent Bike Fitters & Indoor Rocker-Plate Communities:** Fitters become repeat B2B2C evangelists when a `$119` pod lets their clients track pelvic stability after leaving the studio.

### Phase 4 — Independent Media Embargo & Batch-1 Reservation (Weeks 13–18, DVT-2 / PVT)
* **Borrowed Channels (Cycling's High-Trust Technical Gatekeepers):**
  * Ship final production-intent V3 units **4 weeks ahead of launch** (no paid sponsorship, full raw `.FIT` + `/ride.bin` export transparency) to **DC Rainmaker (Ray Maker)**, **Shane Miller (GPLama)**, **Escape Collective (Dave Rome / Ronan Mc Laughlin)**, **Pinkbike**, **TrainerRoad Podcast**, and **Berm Peak**.
  * *Why DC Rainmaker / GPLama accuracy matters:* Having our ground-truth `240 fps` jump correlation and `.FIT` developer charts already rock-solid turns their deep-dive accuracy tests into instant global credibility.
* **De-Risked `$5` VIP Batch-1 Reservation (Better Than Long-Lead Crowdfunding):**
  * Collect `$5` refundable Batch-1 reservations during PVT manufacturing (avoids 10-month Kickstarter hardware stigma while predicting exact Batch-1 vs Batch-2 inventory demand at `35–45%` conversion).

### Phase 5 — Full GA Launch & Compounding Flywheels (Week 19+)
* **Built-In Strava Feed Flywheel (Zero-CAC Viral Loop):** Opted-in Strava rides append a compact 2-line telemetry badge (`SaddlePod: 238 W/G Stability | 9 Jumps (0.71s / 38° max) | 39% Dirt · 24% Rock`). Club mates seeing jump hang-time and stability scores in their daily Strava feed drives organic word-of-mouth after every group ride.
* **Garmin Connect IQ Store Discovery:** Free listing under Cycling Data Fields captures riders browsing new Edge 840/1050 apps.
* **Post-Purchase 3-Email Onboarding Sequence (Owned Retention):**
  * *Day 0 (Delivery):* 30-second GIF — clip under rails, shake bike for green LED, hold upright for 3D Tare.
  * *Day 4:* *"How to find your fastest gravel/MTB tire pressure in 3 laps using Trail Chatter G."*
  * *Day 10:* *"Add Airtime, Whip & G-Force HUD gauges to your GoPro/DJI clips in 60 seconds."*

---

## 5. Master Pre-Ship Go-To-Market Checklist

- [ ] **Engineering & DVT:** V3 `nRF54L15` passes `-10°C` CR2032 siren voltage-droop test, `< 10 µA` sleep check, and `1,000+` multi-discipline beta ride hours
- [ ] **RF & EMC:** Pre-certified module FCC Part 15B / ISED / CE RED lab report signed; `"Contains FCC ID / IC"` laser-etched on bottom case
- [ ] **Coin-Cell Legal Safety:** `UL 4200A` (Reese's Law) test report passed on captive battery door + child-hazard icon on product & box + bitterant-coated `CR2032` + pull-tab isolator (`UN 3091` PI 970 Sec II)
- [ ] **Protocol Listings:** Bluetooth SIG Declaration ID published; ANT+ Commercial Network Key & Manufacturer ID active; Garmin Connect IQ app live in store; Strava API production rate-limit approved
- [ ] **Factory QA:** `4.5-second` SWD + SPI + Baro Pressure-Seal + Acoustic + `< 12 µA` shunt jig running at `> 98%` first-pass yield
- [ ] **Launch Assets:** Ground-truth validation whitepaper, GoPro/DJI Video HUD pack, interactive browser `.bin` demo, and 4-week pre-embargo reviewer units shipped
