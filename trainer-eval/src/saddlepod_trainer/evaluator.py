"""Indoor trainer biomechanics evaluation engine, CSV I/O, and report formatter.

Computes real-time and post-ride metrics for both the live SSE/HTTP Single-Page App
and the CLI `eval` subcommand.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
import datetime as dt
import html
import json
import math
from pathlib import Path
import statistics
from typing import Any

from .protocol import (
    ACTIVE_PEDALING_MIN_WATTS,
    HIP_ROCK_SWAY_THRESHOLD_DEG,
    STANDING_SWAY_THRESHOLD_DEG,
    PodTelemetrySample,
    parse_ride_bin,
)

CSV_COLUMNS: tuple[str, ...] = (
    "iso_utc",
    "timestamp_s",
    "elapsed_s",
    "lap",
    "label",
    "posture",
    "sway_deg",
    "lurch_g",
    "chatter_g",
    "penalty",
    "watts",
    "stab_eff",
    "cadence_rpm",
    "heart_rate_bpm",
    "surface_code",
    "surface_name",
    "dropper_code",
    "dropper_name",
    "dropper_drops",
    "vspeed_mps",
    "air_ms",
    "whip_deg",
    "land_g",
    "total_jumps",
)


def _iso_utc(ts: float) -> str:
    if ts <= 1_000_000_000:
        return ""
    return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).isoformat(timespec="milliseconds")


def sample_to_dict(s: PodTelemetrySample) -> dict[str, Any]:
    """Convert sample to JSON-friendly dict for SSE / REST responses."""
    eff = s.stab_eff
    return {
        "iso_utc": _iso_utc(s.timestamp_s),
        "timestamp_s": round(s.timestamp_s, 3),
        "elapsed_s": round(s.elapsed_s, 1),
        "lap": s.lap,
        "label": s.label,
        "posture": s.posture,
        "sway_deg": round(s.sway_deg, 1),
        "lurch_g": round(s.lurch_g, 2),
        "chatter_g": round(s.chatter_g, 2),
        "penalty": round(s.penalty, 3),
        "watts": round(s.watts, 1) if s.watts is not None else None,
        "stab_eff": round(eff, 1) if eff is not None else None,
        "cadence_rpm": round(s.cadence_rpm, 1) if s.cadence_rpm is not None else None,
        "heart_rate_bpm": s.heart_rate_bpm,
        "surface_code": s.surface_code,
        "surface_name": s.surface_name,
        "dropper_code": s.dropper_code,
        "dropper_name": s.dropper_name,
        "dropper_drops": s.dropper_drops,
        "vspeed_mps": round(s.vspeed_mps, 2),
        "air_ms": s.air_ms,
        "whip_deg": round(s.whip_deg, 1),
        "land_g": round(s.land_g, 2),
        "total_jumps": s.total_jumps,
    }


class SessionCsvWriter:
    """Streaming CSV writer that flushes 1 Hz trainer records safely to disk."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._fh, fieldnames=list(CSV_COLUMNS))
        self._writer.writeheader()
        self._fh.flush()
        self._rows_written = 0

    def append(self, sample: PodTelemetrySample) -> None:
        row = sample_to_dict(sample)
        self._writer.writerow({k: ("" if row[k] is None else row[k]) for k in CSV_COLUMNS})
        self._rows_written += 1
        if self._rows_written % 5 == 0:
            self._fh.flush()

    def flush(self) -> None:
        if not self._fh.closed:
            self._fh.flush()

    def close(self) -> None:
        if not self._fh.closed:
            self._fh.flush()
            self._fh.close()


def write_samples_csv(samples: list[PodTelemetrySample], path: Path) -> None:
    """Write a complete list of samples to a CSV file."""
    writer = SessionCsvWriter(path)
    try:
        for s in samples:
            writer.append(s)
    finally:
        writer.close()


def _opt_float(val: str | None) -> float | None:
    if val is None or val.strip() == "":
        return None
    return float(val)


def _opt_int(val: str | None) -> int | None:
    if val is None or val.strip() == "":
        return None
    return int(float(val))


def load_samples_from_file(path: Path) -> list[PodTelemetrySample]:
    """Load telemetry samples from either a captured `.csv` or a V1 `/ride.bin` dump."""
    if path.suffix.lower() == ".bin":
        return parse_ride_bin(path.read_bytes())

    samples: list[PodTelemetrySample] = []
    with path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        t0: float | None = None
        for idx, row in enumerate(reader):
            ts = _opt_float(row.get("timestamp_s"))
            elapsed = _opt_float(row.get("elapsed_s"))
            if ts is None and elapsed is not None:
                ts = elapsed
            elif ts is None:
                ts = float(idx)
            if t0 is None:
                t0 = ts
            if elapsed is None:
                elapsed = ts - t0

            samples.append(
                PodTelemetrySample(
                    timestamp_s=ts,
                    elapsed_s=elapsed,
                    sway_deg=float(row.get("sway_deg") or 0.0),
                    lurch_g=float(row.get("lurch_g") or 0.0),
                    chatter_g=float(row.get("chatter_g") or 0.0),
                    air_ms=int(float(row.get("air_ms") or 0)),
                    whip_deg=float(row.get("whip_deg") or 0.0),
                    land_g=float(row.get("land_g") or 0.0),
                    total_jumps=int(float(row.get("total_jumps") or 0)),
                    surface_code=int(float(row.get("surface_code") or 0)),
                    dropper_code=int(float(row.get("dropper_code") or 0)),
                    dropper_drops=int(float(row.get("dropper_drops") or 0)),
                    vspeed_mps=float(row.get("vspeed_mps") or 0.0),
                    watts=_opt_float(row.get("watts")),
                    cadence_rpm=_opt_float(row.get("cadence_rpm")),
                    heart_rate_bpm=_opt_int(row.get("heart_rate_bpm")),
                    lap=int(float(row.get("lap") or 1)),
                    label=(row.get("label") or f"Lap {int(float(row.get('lap') or 1))}").strip(),
                )
            )
    return samples


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def _mean_or_zero(values: list[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _mean_or_none(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 1) if values else None


@dataclass(slots=True)
class StandingInterval:
    index: int
    start_elapsed_s: float
    end_elapsed_s: float
    duration_s: int
    avg_sway_deg: float
    max_sway_deg: float
    avg_lurch_g: float
    avg_watts: float | None
    lap: int
    label: str


@dataclass(slots=True)
class LapSummary:
    lap: int
    label: str
    sample_count: int
    duration_s: float
    sway_mean: float
    seated_sway_mean: float
    sway_p90: float
    lurch_mean: float
    chatter_mean: float
    penalty_mean: float
    wasted_motion_pct: float
    watts_mean: float | None
    stab_eff_mean: float | None
    cadence_mean: float | None
    hr_mean: float | None
    locked_seated_pct: float
    hip_rock_pct: float
    standing_pct: float
    delta_sway_vs_lap1: float | None = None
    delta_penalty_pct_vs_lap1: float | None = None
    delta_stab_eff_vs_lap1: float | None = None


@dataclass(slots=True)
class FatigueDrift:
    available: bool
    seated_samples: int
    first_half_sway_deg: float = 0.0
    second_half_sway_deg: float = 0.0
    sway_drift_pct: float = 0.0
    first_half_penalty: float = 1.0
    second_half_penalty: float = 1.0
    penalty_drift_pct: float = 0.0
    first_half_stab_eff: float | None = None
    second_half_stab_eff: float | None = None
    stab_eff_drift_pct: float | None = None
    first_half_pw_hr: float | None = None
    second_half_pw_hr: float | None = None
    cardiac_decoupling_pct: float | None = None
    limiting_system: str = "INSUFFICIENT_DATA"


@dataclass(slots=True)
class Finding:
    severity: str  # "good" | "warn" | "info"
    title: str
    detail: str


@dataclass(slots=True)
class SessionEvaluation:
    name: str
    sample_count: int
    duration_s: float
    sway_mean: float
    sway_median: float
    sway_p90: float
    sway_max: float
    seated_sway_mean: float
    lurch_mean: float
    lurch_median: float
    lurch_p90: float
    lurch_max: float
    chatter_mean: float
    chatter_p90: float
    chatter_max: float
    penalty_mean: float
    wasted_motion_pct: float
    watts_mean: float | None
    watts_active_mean: float | None
    stab_eff_mean: float | None
    cadence_mean: float | None
    hr_mean: float | None
    hr_max: int | None
    locked_seated_s: int
    hip_rock_s: int
    standing_s: int
    locked_seated_pct: float
    hip_rock_pct: float
    standing_pct: float
    total_jumps: int
    dropper_drops: int
    standing_intervals: list[StandingInterval]
    laps: list[LapSummary]
    fatigue_drift: FatigueDrift
    findings: list[Finding]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _detect_standing_intervals(samples: list[PodTelemetrySample]) -> list[StandingInterval]:
    if not samples:
        return []

    flags = [s.sway_deg >= STANDING_SWAY_THRESHOLD_DEG for s in samples]
    # Bridge single-second dips inside an out-of-saddle effort
    for i in range(1, len(flags) - 1):
        if not flags[i] and flags[i - 1] and flags[i + 1]:
            flags[i] = True

    intervals: list[StandingInterval] = []
    start_idx: int | None = None

    def _emit(i0: int, i1: int) -> None:
        seg = samples[i0 : i1 + 1]
        if len(seg) < 3:
            return
        watts_vals = [s.watts for s in seg if s.watts is not None]
        intervals.append(
            StandingInterval(
                index=len(intervals) + 1,
                start_elapsed_s=round(seg[0].elapsed_s, 1),
                end_elapsed_s=round(seg[-1].elapsed_s, 1),
                duration_s=len(seg),
                avg_sway_deg=round(_mean_or_zero([s.sway_deg for s in seg]), 1),
                max_sway_deg=round(max(s.sway_deg for s in seg), 1),
                avg_lurch_g=round(_mean_or_zero([s.lurch_g for s in seg]), 2),
                avg_watts=_mean_or_none(watts_vals),
                lap=seg[0].lap,
                label=seg[0].label,
            )
        )

    for idx, is_standing in enumerate(flags):
        if is_standing and start_idx is None:
            start_idx = idx
        elif not is_standing and start_idx is not None:
            _emit(start_idx, idx - 1)
            start_idx = None
    if start_idx is not None:
        _emit(start_idx, len(flags) - 1)

    return intervals


def _compute_fatigue_drift(samples: list[PodTelemetrySample]) -> FatigueDrift:
    seated = [s for s in samples if s.sway_deg < STANDING_SWAY_THRESHOLD_DEG]
    if len(seated) < 12:
        return FatigueDrift(available=False, seated_samples=len(seated))

    mid = len(seated) // 2
    first, second = seated[:mid], seated[mid:]

    s1 = _mean_or_zero([s.sway_deg for s in first])
    s2 = _mean_or_zero([s.sway_deg for s in second])
    sway_drift = ((s2 - s1) / s1 * 100.0) if s1 > 0.2 else 0.0

    p1 = _mean_or_zero([s.penalty for s in first])
    p2 = _mean_or_zero([s.penalty for s in second])
    pen_drift = ((p2 - p1) / p1 * 100.0) if p1 > 0 else 0.0

    e1_vals = [
        s.watts / s.penalty
        for s in first
        if s.watts is not None and s.watts > ACTIVE_PEDALING_MIN_WATTS
    ]
    e2_vals = [
        s.watts / s.penalty
        for s in second
        if s.watts is not None and s.watts > ACTIVE_PEDALING_MIN_WATTS
    ]
    e1 = _mean_or_none(e1_vals)
    e2 = _mean_or_none(e2_vals)
    eff_drift: float | None = None
    if e1 is not None and e2 is not None and e1 > 0:
        eff_drift = round((e2 - e1) / e1 * 100.0, 1)

    pwhr1_vals = [
        s.watts / s.heart_rate_bpm
        for s in first
        if s.watts is not None
        and s.watts > ACTIVE_PEDALING_MIN_WATTS
        and s.heart_rate_bpm is not None
        and s.heart_rate_bpm > 40
    ]
    pwhr2_vals = [
        s.watts / s.heart_rate_bpm
        for s in second
        if s.watts is not None
        and s.watts > ACTIVE_PEDALING_MIN_WATTS
        and s.heart_rate_bpm is not None
        and s.heart_rate_bpm > 40
    ]
    pwhr1 = round(statistics.fmean(pwhr1_vals), 3) if pwhr1_vals else None
    pwhr2 = round(statistics.fmean(pwhr2_vals), 3) if pwhr2_vals else None
    cardiac_decoupling: float | None = None
    if pwhr1 is not None and pwhr2 is not None and pwhr1 > 0:
        # Positive decoupling % = loss in Watts/BPM efficiency from 1st to 2nd half
        cardiac_decoupling = round((pwhr1 - pwhr2) / pwhr1 * 100.0, 1)

    limiting = "BALANCED"
    if cardiac_decoupling is not None:
        if pen_drift > 8.0 and pen_drift > cardiac_decoupling + 3.0:
            limiting = "CORE_STABILIZERS_FIRST"
        elif cardiac_decoupling > 5.0 and cardiac_decoupling > pen_drift:
            limiting = "CARDIAC_ENGINE_FIRST"
    elif pen_drift > 8.0:
        limiting = "CORE_STABILIZERS_DRIFTING"

    return FatigueDrift(
        available=True,
        seated_samples=len(seated),
        first_half_sway_deg=round(s1, 2),
        second_half_sway_deg=round(s2, 2),
        sway_drift_pct=round(sway_drift, 1),
        first_half_penalty=round(p1, 3),
        second_half_penalty=round(p2, 3),
        penalty_drift_pct=round(pen_drift, 1),
        first_half_stab_eff=e1,
        second_half_stab_eff=e2,
        stab_eff_drift_pct=eff_drift,
        first_half_pw_hr=pwhr1,
        second_half_pw_hr=pwhr2,
        cardiac_decoupling_pct=cardiac_decoupling,
        limiting_system=limiting,
    )


def _summarize_laps(samples: list[PodTelemetrySample]) -> list[LapSummary]:
    if not samples:
        return []

    by_lap: dict[int, list[PodTelemetrySample]] = {}
    labels: dict[int, str] = {}
    for s in samples:
        by_lap.setdefault(s.lap, []).append(s)
        labels[s.lap] = s.label or f"Lap {s.lap}"

    out: list[LapSummary] = []
    for lap_num in sorted(by_lap):
        seg = by_lap[lap_num]
        n = len(seg)
        dur = max(float(n), seg[-1].elapsed_s - seg[0].elapsed_s + 1.0) if n > 1 else float(n)
        sways = [s.sway_deg for s in seg]
        seated_sways = [s.sway_deg for s in seg if s.sway_deg < STANDING_SWAY_THRESHOLD_DEG]
        lurches = [s.lurch_g for s in seg]
        chatters = [s.chatter_g for s in seg]
        penalties = [s.penalty for s in seg]
        watts_all = [s.watts for s in seg if s.watts is not None]
        eff_active = [
            s.watts / s.penalty
            for s in seg
            if s.watts is not None and s.watts > ACTIVE_PEDALING_MIN_WATTS
        ]
        cads = [s.cadence_rpm for s in seg if s.cadence_rpm is not None and s.cadence_rpm > 0]
        hrs = [float(s.heart_rate_bpm) for s in seg if s.heart_rate_bpm is not None and s.heart_rate_bpm > 0]

        locked = sum(1 for s in seg if s.sway_deg < HIP_ROCK_SWAY_THRESHOLD_DEG)
        hip_rock = sum(
            1
            for s in seg
            if HIP_ROCK_SWAY_THRESHOLD_DEG <= s.sway_deg < STANDING_SWAY_THRESHOLD_DEG
        )
        standing = n - locked - hip_rock
        pen_mean = _mean_or_zero(penalties)

        out.append(
            LapSummary(
                lap=lap_num,
                label=labels[lap_num],
                sample_count=n,
                duration_s=round(dur, 1),
                sway_mean=round(_mean_or_zero(sways), 1),
                seated_sway_mean=round(_mean_or_zero(seated_sways), 1) if seated_sways else round(_mean_or_zero(sways), 1),
                sway_p90=round(_percentile(sways, 0.90), 1),
                lurch_mean=round(_mean_or_zero(lurches), 2),
                chatter_mean=round(_mean_or_zero(chatters), 2),
                penalty_mean=round(pen_mean, 3),
                wasted_motion_pct=round((pen_mean - 1.0) * 100.0, 1),
                watts_mean=_mean_or_none(watts_all),
                stab_eff_mean=_mean_or_none(eff_active),
                cadence_mean=_mean_or_none(cads),
                hr_mean=_mean_or_none(hrs),
                locked_seated_pct=round(locked * 100.0 / n, 1),
                hip_rock_pct=round(hip_rock * 100.0 / n, 1),
                standing_pct=round(standing * 100.0 / n, 1),
            )
        )

    if len(out) >= 2:
        base = out[0]
        for item in out[1:]:
            item.delta_sway_vs_lap1 = round(item.seated_sway_mean - base.seated_sway_mean, 1)
            if base.penalty_mean > 0:
                item.delta_penalty_pct_vs_lap1 = round(
                    (item.penalty_mean - base.penalty_mean) / base.penalty_mean * 100.0, 1
                )
            if item.stab_eff_mean is not None and base.stab_eff_mean is not None:
                item.delta_stab_eff_vs_lap1 = round(item.stab_eff_mean - base.stab_eff_mean, 1)

    return out


def _generate_findings(
    samples: list[PodTelemetrySample],
    seated_sway_mean: float,
    lurch_mean: float,
    chatter_mean: float,
    hip_rock_pct: float,
    standing_intervals: list[StandingInterval],
    laps: list[LapSummary],
    drift: FatigueDrift,
) -> list[Finding]:
    if not samples:
        return [
            Finding(
                severity="info",
                title="Waiting for SaddlePod BLE telemetry",
                detail="Pedal on the indoor trainer to stream 1 Hz biomechanics packets.",
            )
        ]

    findings: list[Finding] = []

    # 1. Pelvic roll / saddle-height stability
    if seated_sway_mean < 4.8 and hip_rock_pct < 15.0:
        findings.append(
            Finding(
                severity="good",
                title=f"Locked-in seated pelvis ({seated_sway_mean:.1f}° avg seated sway)",
                detail=(
                    "Lateral saddle roll stayed tight (< 5°). Saddle height and rocker-plate "
                    "lateral support look well dialed for seated power."
                ),
            )
        )
    elif seated_sway_mean >= 6.2 or hip_rock_pct >= 25.0:
        findings.append(
            Finding(
                severity="warn",
                title=f"Elevated seated hip rock ({seated_sway_mean:.1f}° seated avg, {hip_rock_pct:.0f}% time 6°–11°)",
                detail=(
                    "Frequent lateral pelvic rocking detected while seated. Try lowering saddle "
                    "height by 3–5 mm (tag a new Lap to A/B test!) or adding +1–2 psi to rocker-plate bladders."
                ),
            )
        )
    else:
        findings.append(
            Finding(
                severity="info",
                title=f"Moderate seated sway ({seated_sway_mean:.1f}° seated avg)",
                detail="Seated roll is within normal endurance range (4.8°–6.2°); watch if hip-rock % climbs during threshold blocks.",
            )
        )

    # 2. Fore-aft pedal lurch / dead-spot smoothness
    if lurch_mean <= 0.09:
        findings.append(
            Finding(
                severity="good",
                title=f"Smooth pedal torque delivery ({lurch_mean:.2f} G fore-aft lurch)",
                detail="Minimal fore-aft surge across top/bottom dead centers.",
            )
        )
    elif lurch_mean >= 0.16:
        findings.append(
            Finding(
                severity="warn",
                title=f"High fore-aft pedal lurch ({lurch_mean:.2f} G surge)",
                detail=(
                    "Noticeable fore-aft surge per pedal stroke. Check for low-cadence piston mashing, "
                    "excessive fore-aft rocker Elastomer play, or saddle setback."
                ),
            )
        )
    else:
        findings.append(
            Finding(
                severity="info",
                title=f"Normal fore-aft pedal lurch ({lurch_mean:.2f} G)",
                detail="Moderate horizontal surge; higher-cadence spin drills (90–95 rpm) typically drop lurch below 0.09 G.",
            )
        )

    # 3. Standing interval auto-tagging (at 0 GPS speed)
    if standing_intervals:
        tot_stand = sum(iv.duration_s for iv in standing_intervals)
        max_sway = max(iv.max_sway_deg for iv in standing_intervals)
        findings.append(
            Finding(
                severity="info",
                title=f"Auto-tagged {len(standing_intervals)} out-of-saddle effort(s) ({tot_stand}s total, peak {max_sway:.1f}°)",
                detail="Detected standing intervals purely from 200 Hz bike-frame roll sway (>= 11°) at zero GPS speed.",
            )
        )

    # 4. First-half vs Second-half fatigue decoupling
    if drift.available:
        if drift.limiting_system == "CORE_STABILIZERS_FIRST":
            findings.append(
                Finding(
                    severity="warn",
                    title=f"Core stabilizers drifted before heart rate (+{drift.penalty_drift_pct:.1f}% motion penalty)",
                    detail=(
                        f"Seated sway shifted from {drift.first_half_sway_deg:.1f}° to {drift.second_half_sway_deg:.1f}° "
                        f"while cardiac decoupling was {drift.cardiac_decoupling_pct or 0.0:.1f}%. Prioritize trunk/glute endurance."
                    ),
                )
            )
        elif drift.limiting_system == "CARDIAC_ENGINE_FIRST":
            findings.append(
                Finding(
                    severity="warn",
                    title=f"Cardiac/thermal drift led fatigue ({drift.cardiac_decoupling_pct:.1f}% Pw:HR decoupling)",
                    detail=(
                        f"Pelvic stability held steady ({drift.penalty_drift_pct:+.1f}% penalty drift), "
                        "but Watts/BPM dropped — check indoor fan cooling and hydration."
                    ),
                )
            )
        elif drift.penalty_drift_pct > 8.0:
            findings.append(
                Finding(
                    severity="warn",
                    title=f"Second-half stability drift (+{drift.penalty_drift_pct:.1f}% motion penalty)",
                    detail=(
                        f"Seated sway increased from {drift.first_half_sway_deg:.1f}° (1st half) "
                        f"to {drift.second_half_sway_deg:.1f}° (2nd half)."
                    ),
                )
            )

    # 5. Multi-lap A/B setup winner
    comparable_laps = [lp for lp in laps if lp.sample_count >= 10]
    if len(comparable_laps) >= 2:
        best_pen = min(comparable_laps, key=lambda lp: lp.penalty_mean)
        findings.append(
            Finding(
                severity="good",
                title=f"Lowest motion waste in '{best_pen.label}' (Lap {best_pen.lap}: {best_pen.penalty_mean:.3f}x penalty)",
                detail=(
                    f"Seated sway {best_pen.seated_sway_mean:.1f}°, lurch {best_pen.lurch_mean:.2f} G"
                    + (
                        f", Stability Efficiency {best_pen.stab_eff_mean:.0f} W/G."
                        if best_pen.stab_eff_mean is not None
                        else "."
                    )
                ),
            )
        )

    # 6. Trainer / drivetrain vibration check
    if chatter_mean >= 0.12:
        findings.append(
            Finding(
                severity="warn",
                title=f"Elevated vertical vibration on trainer ({chatter_mean:.2f} G RMS chatter)",
                detail="Indoor trainers usually read < 0.08 G (SMOOTH). Check sensor sled strap tightness, dry chain, or trainer flywheel resonance.",
            )
        )

    return findings


def evaluate_session(samples: list[PodTelemetrySample], name: str = "Session") -> SessionEvaluation:
    """Compute comprehensive indoor trainer evaluation metrics in O(N) time."""
    if not samples:
        return SessionEvaluation(
            name=name,
            sample_count=0,
            duration_s=0.0,
            sway_mean=0.0,
            sway_median=0.0,
            sway_p90=0.0,
            sway_max=0.0,
            seated_sway_mean=0.0,
            lurch_mean=0.0,
            lurch_median=0.0,
            lurch_p90=0.0,
            lurch_max=0.0,
            chatter_mean=0.0,
            chatter_p90=0.0,
            chatter_max=0.0,
            penalty_mean=1.0,
            wasted_motion_pct=0.0,
            watts_mean=None,
            watts_active_mean=None,
            stab_eff_mean=None,
            cadence_mean=None,
            hr_mean=None,
            hr_max=None,
            locked_seated_s=0,
            hip_rock_s=0,
            standing_s=0,
            locked_seated_pct=0.0,
            hip_rock_pct=0.0,
            standing_pct=0.0,
            total_jumps=0,
            dropper_drops=0,
            standing_intervals=[],
            laps=[],
            fatigue_drift=FatigueDrift(available=False, seated_samples=0),
            findings=_generate_findings([], 0.0, 0.0, 0.0, 0.0, [], [], FatigueDrift(False, 0)),
        )

    n = len(samples)
    duration_s = max(float(n), samples[-1].elapsed_s - samples[0].elapsed_s + 1.0) if n > 1 else 1.0

    sways = [s.sway_deg for s in samples]
    seated_sways = [s.sway_deg for s in samples if s.sway_deg < STANDING_SWAY_THRESHOLD_DEG]
    lurches = [s.lurch_g for s in samples]
    chatters = [s.chatter_g for s in samples]
    penalties = [s.penalty for s in samples]

    watts_all = [s.watts for s in samples if s.watts is not None]
    watts_active = [s.watts for s in samples if s.watts is not None and s.watts > ACTIVE_PEDALING_MIN_WATTS]
    eff_active = [
        s.watts / s.penalty
        for s in samples
        if s.watts is not None and s.watts > ACTIVE_PEDALING_MIN_WATTS
    ]
    cads = [s.cadence_rpm for s in samples if s.cadence_rpm is not None and s.cadence_rpm > 0]
    hrs = [s.heart_rate_bpm for s in samples if s.heart_rate_bpm is not None and s.heart_rate_bpm > 0]

    locked_s = sum(1 for s in samples if s.sway_deg < HIP_ROCK_SWAY_THRESHOLD_DEG)
    hip_rock_s = sum(
        1 for s in samples if HIP_ROCK_SWAY_THRESHOLD_DEG <= s.sway_deg < STANDING_SWAY_THRESHOLD_DEG
    )
    standing_s = n - locked_s - hip_rock_s

    locked_pct = round(locked_s * 100.0 / n, 1)
    hip_rock_pct = round(hip_rock_s * 100.0 / n, 1)
    standing_pct = round(standing_s * 100.0 / n, 1)

    seated_sway_mean = round(_mean_or_zero(seated_sways), 1) if seated_sways else round(_mean_or_zero(sways), 1)
    lurch_mean = round(_mean_or_zero(lurches), 2)
    chatter_mean = round(_mean_or_zero(chatters), 2)
    penalty_mean = round(_mean_or_zero(penalties), 3)

    standing_intervals = _detect_standing_intervals(samples)
    laps = _summarize_laps(samples)
    drift = _compute_fatigue_drift(samples)
    findings = _generate_findings(
        samples,
        seated_sway_mean=seated_sway_mean,
        lurch_mean=lurch_mean,
        chatter_mean=chatter_mean,
        hip_rock_pct=hip_rock_pct,
        standing_intervals=standing_intervals,
        laps=laps,
        drift=drift,
    )

    return SessionEvaluation(
        name=name,
        sample_count=n,
        duration_s=round(duration_s, 1),
        sway_mean=round(_mean_or_zero(sways), 1),
        sway_median=round(statistics.median(sways), 1),
        sway_p90=round(_percentile(sways, 0.90), 1),
        sway_max=round(max(sways), 1),
        seated_sway_mean=seated_sway_mean,
        lurch_mean=lurch_mean,
        lurch_median=round(statistics.median(lurches), 2),
        lurch_p90=round(_percentile(lurches, 0.90), 2),
        lurch_max=round(max(lurches), 2),
        chatter_mean=chatter_mean,
        chatter_p90=round(_percentile(chatters, 0.90), 2),
        chatter_max=round(max(chatters), 2),
        penalty_mean=penalty_mean,
        wasted_motion_pct=round((penalty_mean - 1.0) * 100.0, 1),
        watts_mean=_mean_or_none(watts_all),
        watts_active_mean=_mean_or_none(watts_active),
        stab_eff_mean=_mean_or_none(eff_active),
        cadence_mean=_mean_or_none(cads),
        hr_mean=round(statistics.fmean(hrs), 1) if hrs else None,
        hr_max=max(hrs) if hrs else None,
        locked_seated_s=locked_s,
        hip_rock_s=hip_rock_s,
        standing_s=standing_s,
        locked_seated_pct=locked_pct,
        hip_rock_pct=hip_rock_pct,
        standing_pct=standing_pct,
        total_jumps=max(s.total_jumps for s in samples),
        dropper_drops=max(s.dropper_drops for s in samples),
        standing_intervals=standing_intervals,
        laps=laps,
        fatigue_drift=drift,
        findings=findings,
    )


def _fmt_dur(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def format_terminal_report(evaluations: list[SessionEvaluation]) -> str:
    """Format one or more SessionEvaluations (including multi-file A/B comparison) for terminal."""
    lines: list[str] = []
    for ev in evaluations:
        lines.append("=" * 86)
        lines.append(f"SADDLEPOD INDOOR TRAINER EVALUATION — {ev.name}")
        lines.append("=" * 86)
        if ev.sample_count == 0:
            lines.append("  No telemetry samples recorded.")
            continue

        eff_str = f"{ev.stab_eff_mean:.0f} W/G" if ev.stab_eff_mean is not None else "n/a (no power)"
        pwr_str = f"{ev.watts_active_mean:.0f} W" if ev.watts_active_mean is not None else "n/a"
        cad_str = f"{ev.cadence_mean:.0f} rpm" if ev.cadence_mean is not None else "n/a"
        hr_str = f"{ev.hr_mean:.0f} bpm (max {ev.hr_max})" if ev.hr_mean is not None else "n/a"

        lines.append(
            f"  Duration: {_fmt_dur(ev.duration_s)} ({ev.sample_count} samples @ 1 Hz) | "
            f"Stability Eff: {eff_str} | Motion Penalty: {ev.penalty_mean:.3f}x (+{ev.wasted_motion_pct:.1f}%)"
        )
        lines.append(
            f"  Saddle Sway: {ev.sway_mean:.1f}° avg | {ev.seated_sway_mean:.1f}° seated avg | "
            f"P90 {ev.sway_p90:.1f}° | Max {ev.sway_max:.1f}°"
        )
        lines.append(
            f"  Pedal Lurch: {ev.lurch_mean:.2f} G avg | P90 {ev.lurch_p90:.2f} G | Max {ev.lurch_max:.2f} G | "
            f"Chatter RMS: {ev.chatter_mean:.2f} G"
        )
        lines.append(
            f"  Posture Split: Locked Seated (<6°) {ev.locked_seated_pct:.1f}% ({ev.locked_seated_s}s) | "
            f"Hip-Rock (6°-11°) {ev.hip_rock_pct:.1f}% ({ev.hip_rock_s}s) | "
            f"Standing (>=11°) {ev.standing_pct:.1f}% ({ev.standing_s}s)"
        )
        lines.append(f"  Trainer Sensors: Active Power {pwr_str} | Cadence {cad_str} | Heart Rate {hr_str}")

        if len(ev.laps) >= 1:
            lines.append("")
            lines.append("  Lap / Setup Breakdown:")
            lines.append(
                "    Lap  Label                 Dur    SeatedSway  Lurch   Penalty   StabEff   Locked%  HipRock%  Stand%"
            )
            lines.append("    " + "-" * 98)
            for lp in ev.laps:
                lp_eff = f"{lp.stab_eff_mean:6.0f} W/G" if lp.stab_eff_mean is not None else "      n/a"
                delta_tag = ""
                if lp.delta_penalty_pct_vs_lap1 is not None:
                    delta_tag = f" ({lp.delta_penalty_pct_vs_lap1:+.1f}%)"
                lines.append(
                    f"    #{lp.lap:<3d} {lp.label[:20]:<20s} {_fmt_dur(lp.duration_s):>5s}  "
                    f"{lp.seated_sway_mean:7.1f}°   {lp.lurch_mean:5.2f}G  "
                    f"{lp.penalty_mean:6.3f}x{delta_tag:<9s} {lp_eff}   "
                    f"{lp.locked_seated_pct:5.1f}%    {lp.hip_rock_pct:5.1f}%   {lp.standing_pct:5.1f}%"
                )

        if ev.standing_intervals:
            lines.append("")
            lines.append("  Auto-Tagged Out-of-Saddle Intervals (0 GPS Speed):")
            for iv in ev.standing_intervals:
                w_txt = f" | {iv.avg_watts:.0f} W" if iv.avg_watts is not None else ""
                lines.append(
                    f"    #{iv.index} [{_fmt_dur(iv.start_elapsed_s)} -> {_fmt_dur(iv.end_elapsed_s)}] "
                    f"({iv.duration_s}s, {iv.label}): Sway {iv.avg_sway_deg:.1f}° (peak {iv.max_sway_deg:.1f}°), "
                    f"Lurch {iv.avg_lurch_g:.2f} G{w_txt}"
                )

        if ev.fatigue_drift.available:
            fd = ev.fatigue_drift
            lines.append("")
            drift_line = (
                f"  1st vs 2nd Half Seated Drift: Sway {fd.first_half_sway_deg:.1f}° -> {fd.second_half_sway_deg:.1f}° "
                f"({fd.sway_drift_pct:+.1f}%) | Penalty {fd.first_half_penalty:.3f}x -> {fd.second_half_penalty:.3f}x "
                f"({fd.penalty_drift_pct:+.1f}%)"
            )
            if fd.stab_eff_drift_pct is not None:
                drift_line += f" | StabEff {fd.stab_eff_drift_pct:+.1f}%"
            if fd.cardiac_decoupling_pct is not None:
                drift_line += f" | Pw:HR Decoupling {fd.cardiac_decoupling_pct:+.1f}%"
            lines.append(drift_line)

        lines.append("")
        lines.append("  Actionable Findings:")
        for f in ev.findings:
            icon = "[OK]  " if f.severity == "good" else ("[WARN]" if f.severity == "warn" else "[INFO]")
            lines.append(f"    {icon} {f.title}")
            lines.append(f"           {f.detail}")
        lines.append("")

    if len(evaluations) >= 2:
        lines.append("=" * 86)
        lines.append("SIDE-BY-SIDE A/B SESSION COMPARISON")
        lines.append("=" * 86)
        lines.append(
            f"  {'Session':<28s} {'Dur':>6s} {'SeatedSway':>11s} {'Lurch':>8s} {'Penalty':>9s} {'StabEff':>10s} {'HipRock%':>9s}"
        )
        lines.append("  " + "-" * 84)
        for ev in evaluations:
            eff_s = f"{ev.stab_eff_mean:.0f} W/G" if ev.stab_eff_mean is not None else "n/a"
            lines.append(
                f"  {ev.name[:28]:<28s} {_fmt_dur(ev.duration_s):>6s} "
                f"{ev.seated_sway_mean:>10.1f}° {ev.lurch_mean:>7.2f}G "
                f"{ev.penalty_mean:>8.3f}x {eff_s:>10s} {ev.hip_rock_pct:>8.1f}%"
            )
        lines.append("")

    return "\n".join(lines)


def export_standalone_spa_snapshot(
    spa_template: str,
    samples: list[PodTelemetrySample],
    evaluation: SessionEvaluation,
    out_path: Path,
) -> None:
    """Embed a static JSON snapshot into the SPA HTML so a saved report works offline as a file://."""
    snapshot = {
        "mode": "static_snapshot",
        "pod_connected": False,
        "pod_name": evaluation.name,
        "pod_address": "",
        "power_connected": evaluation.watts_mean is not None,
        "power_name": "Recorded Power" if evaluation.watts_mean is not None else "",
        "hr_connected": evaluation.hr_mean is not None,
        "hr_name": "Recorded HR" if evaluation.hr_mean is not None else "",
        "current_lap": samples[-1].lap if samples else 1,
        "current_label": samples[-1].label if samples else "Lap 1",
        "manual_watts": None,
        "csv_path": str(out_path.with_suffix(".csv").name),
        "last_event": f"Offline evaluation snapshot ({evaluation.sample_count} samples)",
        "samples": [sample_to_dict(s) for s in samples],
        "evaluation": evaluation.to_dict(),
    }
    injected_json = json.dumps(snapshot).replace("</", "<\\/")
    boot_script = f"<script>window.__SADDLEPOD_STATIC_SNAPSHOT__ = {injected_json};</script>"
    rendered = spa_template.replace("<!--__STATIC_SNAPSHOT__-->", boot_script, 1)
    rendered = rendered.replace(
        "<title>SaddlePod // Realtime Indoor Trainer Telemetry</title>",
        f"<title>SaddlePod Report // {html.escape(evaluation.name)}</title>",
        1,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
