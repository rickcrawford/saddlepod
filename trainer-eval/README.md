# SaddlePod V1 macOS BLE Capture & Realtime Indoor Trainer Evaluator (`trainer-eval/`)

`uv`-managed Python app for **macOS CoreBluetooth (`bleak`)** that connects directly to **SaddlePod V1** (and optionally a BLE Smart Trainer / Power Meter `0x1818` or FTMS `0x1826` + Heart Rate Strap `0x180D`), serves an **auto-refreshing Realtime Single-Page App (SPA)** in any browser (**Safari, Chrome, Arc, Firefox, or an iPhone/iPad mounted on your handlebars**), streams 1 Hz CSV logs to disk, and evaluates indoor trainer biomechanics.

---

## Why Use `trainer-eval` Instead of Browser Web Bluetooth?

| Capability | `web-debugger/index.html` | `trainer-eval/` (`uv` + macOS CoreBluetooth) |
| :--- | :--- | :--- |
| **Browser support** | Chrome / Edge only (no Safari / iOS Safari) | **Any browser** (Safari, Chrome, Firefox, iPad/iPhone over Wi-Fi) |
| **Realtime telemetry feed** | Manual single-tab Web Bluetooth | **Server-Sent Events (`/api/events`)** + auto-refresh `/api/state` watchdog |
| **BLE auto-reconnect** | Drops on tab reload | **Auto-reconnects** in background without losing session history |
| **Power & Heart Rate fusion** | Pod only | Optional **BLE Cycling Power (`0x1818`), FTMS (`0x1826`), HRM (`0x180D`)**, or **Manual ERG Watts** |
| **Live A/B bike-fit laps** | None | **Named Setup Laps** (`Saddle -5mm`, `Rocker 18psi`) with live delta `%` table |
| **Disk logging & reports** | Manual `/ride.bin` download | Continuous `1 Hz` **`.csv`** + standalone offline **`.html` SPA report** |

---

## Prerequisites & Pre-Ride Checklist on macOS

1. **`uv` installed** (`brew install uv`). All commands use `uv` exclusively — no global `pip` or manual virtualenvs needed.
2. **macOS Bluetooth Permission:** On your first BLE scan/connect, macOS prompts to grant **Bluetooth** permission to your terminal app (`Terminal`, `iTerm2`, `Ghostty`, `VS Code`, `Cursor`, etc.) under **System Settings → Privacy & Security → Bluetooth**.
3. **Single-Central BLE Rule on V1 (`NimBLE`):** V1 stops BLE advertising while another central is connected. Before running `scan` or `capture`:
   - Close any open `web-debugger` (`http://localhost:8000`) Chrome tab.
   - Disconnect Garmin Edge / Fenix if paired over BLE.
   - If V1 has been sitting still and armed its parked alarm (OLED blanked after 2 short chirps), **shake the bike or short-press `BOOT`** so it is awake and advertising `SaddlePod` (`1:LIVE BT-` on the external `0.66"` OLED).

---

## Quick Start (`uv`)

### 1. Install Dependencies

```bash
cd trainer-eval
uv sync
```

### 2. Try the Realtime SPA Immediately Without Hardware (`--simulate`)

Test the live dashboard, charts, lap tagging, and evaluation report right on your Mac before powering on the ESP32:

```bash
cd trainer-eval
uv run saddlepod-trainer capture --simulate --open
```

This launches **`http://localhost:8765`** and streams realistic 20-byte Little-Endian packets across four indoor workout blocks (`Seated Z2 Baseline` → `Saddle +5mm High (Hip Rock)` → `Standing Climb 360W` → `Saddle -5mm Dialed`).

### 3. Scan for V1 SaddlePod & Indoor Trainer Sensors

```bash
cd trainer-eval
uv run saddlepod-trainer scan
# Include non-cycling BLE devices if troubleshooting discovery:
uv run saddlepod-trainer scan --all --timeout 8
```

Example output:
```text
CATEGORY          RSSI  NAME                       COREBLUETOOTH UUID
----------------------------------------------------------------------------------------
SADDLEPOD        -54dB  SaddlePod                  6F2A9C1E-...
POWER_TRAINER    -61dB  KICKR CORE A1B2            9D41B02C-...
HEART_RATE       -66dB  TICKR FIT 4410             3E18A771-...
```

---

## Step-by-Step Indoor Trainer Evaluation Workflow

### Step 1: Mount V1 SaddlePod & Connect from Your Mac

Strap the V1 sensor sled (`MMA8452Q` + `ITG-3200` rigidly co-aligned) under your saddle rails or inside your tight saddle pack, then choose the capture command matching your trainer setup:

```bash
cd trainer-eval

# Option A — SaddlePod V1 standalone (best when Zwift / TrainerRoad holds your smart trainer's BLE):
uv run saddlepod-trainer capture --open

# Option B — SaddlePod V1 + preset ERG target watts (editable live in the SPA anytime):
uv run saddlepod-trainer capture --watts 220 --label "Saddle 745mm Baseline" --open

# Option C — SaddlePod V1 + simultaneous BLE Smart Trainer Power/Cadence + BLE Heart Rate:
uv run saddlepod-trainer capture --with-power --with-hr --open

# Option D — View the Realtime SPA on an iPhone/iPad on your handlebars over local Wi-Fi:
uv run saddlepod-trainer capture --host 0.0.0.0 --port 8765
# Then open http://<your-mac-local-ip>:8765 in Safari on your phone/iPad!
```

Once connected, V1's external `0.66"` OLED switches from `1:LIVE BT-` to **`1:LIVE BT*`**, and the app automatically writes the 4-byte UTC Unix epoch (`6E400002-...`) to anchor `/ride.bin` timestamps.

### Step 2: Zero the Mount Angle (`3D Auto-Tare`)

Sit or hold the bike **upright and stationary** on the indoor trainer for half a second and click **`3D Auto-Tare (0.5s)`** in the SPA toolbar (or type `t` + `Enter` in the terminal).
- Sends opcode `0x03` to V1 SaddlePod.
- V1 samples 100 readings (`0.5s`), computes gyro bias + the orthonormal `[Forward, Right, Up]` rotation matrix, and plays **3 fast confirmation chirps**.

### Step 3: Ride & Tag A/B Setup Laps in Real Time

Use the Realtime SPA while pedaling to evaluate bike-fit, rocker-plate, or cadence changes:

- **2D Pelvic Stability Target (Left Panel):** Plots trailing 45-second motion (`X = Lateral Saddle Sway °`, `Y = Fore-Aft Pedal Lurch G`).
  - **Green `LOCKED-IN` Box (`Sway < 6°`, `Lurch < 0.10 G`):** Stable pelvis and smooth dead-spot pedal stroke.
  - **Amber `HIP ROCK` Zone (`6°–11°`):** Lateral pelvic rocking (often saddle `3–8 mm` too high, under-inflated rocker-plate bladders, or late-session core fatigue).
  - **Violet `STANDING` Zone (`>= 11°`):** Out-of-saddle climbing/sprinting (auto-tagged at `0` GPS speed).
- **Tag Setup Changes Live (`+ Start Setup Lap`):** Type a label (e.g., `Saddle -5mm`, `Rocker 18psi`, `95rpm Spin`, `ERG 260W`) and click **`+ Start Setup Lap`**. The **Live Per-Lap / A-B Bike-Fit Comparison** table immediately tracks seated sway, lurch, motion waste penalty (`Δ% vs Lap 1`), and `Stability Efficiency (W/G)` for every lap.
- **Set / Change ERG Watts (`Set ERG W`):** If Zwift/TrainerRoad is controlling your trainer in ERG mode over single-channel BLE, enter your current ERG target watts in **`ERG W`** so `Stability Efficiency (W/G)` computes live. Click **`Auto`** to return to live BLE power.

### Step 4: Stop & Review Saved CSV + Offline Interactive HTML Report

Press **`Ctrl + C`** (or type `q` + `Enter` in the terminal) when finished. The app prints a full terminal summary and saves two files in `trainer-eval/sessions/` (gitignored):

1. `sessions/trainer_<YYYYMMDD_HHMMSS>.csv` — Every 1 Hz sample (`iso_utc`, `elapsed_s`, `lap`, `label`, `posture`, `sway_deg`, `lurch_g`, `chatter_g`, `penalty`, `watts`, `stab_eff`, `cadence_rpm`, `heart_rate_bpm`, `surface_name`, `dropper_name`, `vspeed_mps`, `air_ms`, `whip_deg`, `land_g`, `total_jumps`).
2. `sessions/trainer_<YYYYMMDD_HHMMSS>.html` — Self-contained interactive SPA snapshot you can open anytime in Safari/Chrome without running a server.

---

## Live Terminal Commands (During `capture`)

While `capture` is running in an interactive terminal, type a command and press `Enter`:

| Command | Action |
| :--- | :--- |
| `t` or `tare` | Trigger V1 **3D Saddle-Bag Auto-Tare (`0x03`)** (`0.5s` still sample + 3 chirps) |
| `lap <label>` *(or `l`)* | Start a new numbered Setup Lap (e.g. `lap Saddle -5mm`) |
| `w <watts>` *(or `w auto`)* | Set manual ERG target watts (e.g. `w 240`) or clear back to live BLE (`w auto`) |
| `d` or `dump` | Stream V1 onboard `/ride.bin` flash (`0x01`) to `sessions/ride_dump_<ts>.bin` & `.csv` |
| `k` or `keepalive` | Toggle V1 `80 MHz` USB power-bank keepalive vs `EXT0` deep sleep (`0x04`) |
| `s` or `sync` | Re-anchor V1 clock to Mac UTC Unix epoch |
| `q` or `Ctrl + C` | Stop session, print evaluation report, and save `.csv` + offline `.html` |

---

## Dumping `/ride.bin` & Offline A/B Session Comparison

### Download V1 Onboard `/ride.bin` Flash Blackbox (`dump`)

If you rode an indoor session without your Mac connected, V1 logged every active second (`24 bytes/sec`) to LittleFS `/ride.bin`. Extract and evaluate it afterward:

```bash
cd trainer-eval

# Download /ride.bin -> saves .bin, .csv, and .html report, then opens in browser:
uv run saddlepod-trainer dump --open

# Also wipe /ride.bin on V1 ESP32 after verifying download (sends opcode 0x02):
uv run saddlepod-trainer dump --clear --open
```

### Side-by-Side A/B Evaluation & Replay (`eval`)

```bash
cd trainer-eval

# Compare two or more saved .csv or /ride.bin sessions side-by-side:
uv run saddlepod-trainer eval sessions/saddle_745mm.csv sessions/saddle_740mm.csv --html sessions/ab_report.html --open

# Backfill constant ERG watts onto a pod-only recording or /ride.bin dump:
uv run saddlepod-trainer eval sessions/ride_dump.bin --watts 225 --html sessions/ride_dump.html --open

# Re-open any saved .csv or /ride.bin inside the local SPA server:
uv run saddlepod-trainer eval sessions/trainer_20261229.csv --serve --open
```

---

## Running Tests

```bash
cd trainer-eval
uv run pytest -v
```
