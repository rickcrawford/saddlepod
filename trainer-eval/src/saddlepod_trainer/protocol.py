"""Binary protocol decoders and domain math for SaddlePod V1 & BLE indoor trainers.

Strictly adheres to docs/PROTOCOL.md and AGENTS.md invariants:
- All multi-byte integers are Little-Endian.
- Live telemetry packet on 6E400003-... is 20 bytes (never >20B).
- Onboard flash record (/ride.bin) is 24 bytes: uint32 unixSec + 20B live payload.
- Stability Efficiency parity with garmin-connectiq and backend-go:
    penalty  = 1.0 + (lurch_g * 4.0) + (sway_deg * 0.08)
    stab_eff = watts / penalty
"""

from __future__ import annotations

from dataclasses import dataclass
import struct
import time

# SaddlePod BLE GATT Profile (docs/PROTOCOL.md)
POD_ADVERTISED_NAME = "SaddlePod"
SVC_POD_UUID = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
CHR_POD_CTRL = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
CHR_POD_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

# Control opcodes written to CHR_POD_CTRL (6E400002-...)
CMD_DUMP_FLASH = b"\x01"
CMD_CLEAR_FLASH = b"\x02"
CMD_AUTO_TARE = b"\x03"
CMD_TOGGLE_KEEPALIVE = b"\x04"

# Standard Bluetooth SIG Indoor Trainer / Cycling Sensor UUIDs (optional fusion)
SVC_CYCLING_POWER = "00001818-0000-1000-8000-00805f9b34fb"
CHR_CYCLING_POWER_MEAS = "00002a63-0000-1000-8000-00805f9b34fb"

SVC_FTMS = "00001826-0000-1000-8000-00805f9b34fb"
CHR_INDOOR_BIKE_DATA = "00002ad2-0000-1000-8000-00805f9b34fb"

SVC_HEART_RATE = "0000180d-0000-1000-8000-00805f9b34fb"
CHR_HEART_RATE_MEAS = "00002a37-0000-1000-8000-00805f9b34fb"

SURFACE_NAMES: tuple[str, ...] = ("SMOOTH", "DIRT", "GRAVEL", "WASHBOARD", "ROCK")
DROPPER_NAMES: tuple[str, ...] = ("UP", "MID", "DOWN")

LIVE_PACKET_STRUCT = struct.Struct("<hhhHHHHHHh")       # 20 bytes
LEGACY_LIVE_STRUCT = struct.Struct("<hhhHHHHHH")        # 18 bytes (pre-baro fallback)
FLASH_RECORD_STRUCT = struct.Struct("<IhhhHHHHHHh")     # 24 bytes (/ride.bin)
LEGACY_FLASH_STRUCT = struct.Struct("<IhhhHHHHHH")      # 22 bytes (legacy /ride.bin)

ACTIVE_PEDALING_MIN_WATTS = 25.0
STANDING_SWAY_THRESHOLD_DEG = 11.0
HIP_ROCK_SWAY_THRESHOLD_DEG = 6.0


def motion_penalty(lurch_g: float, sway_deg: float) -> float:
    """Compute motion waste penalty (exact parity with Garmin CIQ & backend-go)."""
    return 1.0 + (lurch_g * 4.0) + (sway_deg * 0.08)


def stability_efficiency(watts: float | None, lurch_g: float, sway_deg: float) -> float | None:
    """Compute Stability Efficiency (W/G) when power is available."""
    if watts is None:
        return None
    if watts <= 0.0:
        return 0.0
    return watts / motion_penalty(lurch_g, sway_deg)


def classify_indoor_posture(sway_deg: float) -> str:
    """Classify indoor trainer posture from 1s peak-to-peak bike-frame sway."""
    if sway_deg >= STANDING_SWAY_THRESHOLD_DEG:
        return "STANDING"
    if sway_deg >= HIP_ROCK_SWAY_THRESHOLD_DEG:
        return "HIP_ROCK"
    return "SEATED"


def encode_utc_sync(unix_sec: int | None = None) -> bytes:
    """Encode 4-byte Little-Endian uint32 UTC timestamp for CHR_POD_CTRL."""
    ts = int(time.time()) if unix_sec is None else int(unix_sec)
    if ts < 0 or ts > 0xFFFFFFFF:
        raise ValueError(f"unix_sec out of uint32 range: {ts}")
    return struct.pack("<I", ts)


def is_dump_eof(payload: bytes | bytearray | memoryview) -> bool:
    """Return True if notification payload is the 4-byte 'EOF\\0' flash dump terminator."""
    b = bytes(payload)
    return len(b) == 4 and b[:3] == b"EOF"


@dataclass(slots=True)
class PodTelemetrySample:
    """Decoded 1 Hz SaddlePod sample (live BLE notification or /ride.bin record)."""

    timestamp_s: float
    elapsed_s: float
    sway_deg: float
    lurch_g: float
    chatter_g: float
    air_ms: int
    whip_deg: float
    land_g: float
    total_jumps: int
    surface_code: int
    dropper_code: int
    dropper_drops: int
    vspeed_mps: float
    watts: float | None = None
    cadence_rpm: float | None = None
    heart_rate_bpm: int | None = None
    lap: int = 1
    label: str = "Lap 1"

    @property
    def air_s(self) -> float:
        return self.air_ms / 1000.0

    @property
    def surface_name(self) -> str:
        if 0 <= self.surface_code < len(SURFACE_NAMES):
            return SURFACE_NAMES[self.surface_code]
        return f"UNK({self.surface_code})"

    @property
    def dropper_name(self) -> str:
        if 0 <= self.dropper_code < len(DROPPER_NAMES):
            return DROPPER_NAMES[self.dropper_code]
        return f"UNK({self.dropper_code})"

    @property
    def penalty(self) -> float:
        return motion_penalty(self.lurch_g, self.sway_deg)

    @property
    def stab_eff(self) -> float | None:
        return stability_efficiency(self.watts, self.lurch_g, self.sway_deg)

    @property
    def posture(self) -> str:
        return classify_indoor_posture(self.sway_deg)


def decode_live_packet(
    payload: bytes | bytearray | memoryview,
    *,
    timestamp_s: float | None = None,
    elapsed_s: float = 0.0,
    watts: float | None = None,
    cadence_rpm: float | None = None,
    heart_rate_bpm: int | None = None,
    lap: int = 1,
    label: str = "Lap 1",
) -> PodTelemetrySample:
    """Decode a 20-byte (or 18-byte legacy) Little-Endian notification from 6E400003-..."""
    raw = bytes(payload)
    if len(raw) >= LIVE_PACKET_STRUCT.size:
        (
            sway10,
            lurch100,
            chat100,
            air_ms,
            whip10,
            land100,
            total_jumps,
            surf_and_drop,
            dropper_drops,
            vspd_cmps,
        ) = LIVE_PACKET_STRUCT.unpack_from(raw, 0)
    elif len(raw) >= LEGACY_LIVE_STRUCT.size:
        (
            sway10,
            lurch100,
            chat100,
            air_ms,
            whip10,
            land100,
            total_jumps,
            surf_and_drop,
            dropper_drops,
        ) = LEGACY_LIVE_STRUCT.unpack_from(raw, 0)
        vspd_cmps = 0
    else:
        raise ValueError(f"Expected >=18-byte SaddlePod packet, got {len(raw)} bytes")

    ts = time.time() if timestamp_s is None else timestamp_s
    return PodTelemetrySample(
        timestamp_s=ts,
        elapsed_s=elapsed_s,
        sway_deg=sway10 / 10.0,
        lurch_g=lurch100 / 100.0,
        chatter_g=chat100 / 100.0,
        air_ms=air_ms,
        whip_deg=whip10 / 10.0,
        land_g=land100 / 100.0,
        total_jumps=total_jumps,
        surface_code=(surf_and_drop >> 8) & 0xFF,
        dropper_code=surf_and_drop & 0xFF,
        dropper_drops=dropper_drops,
        vspeed_mps=vspd_cmps / 100.0,
        watts=watts,
        cadence_rpm=cadence_rpm,
        heart_rate_bpm=heart_rate_bpm,
        lap=lap,
        label=label,
    )


def encode_live_packet(sample: PodTelemetrySample) -> bytes:
    """Pack a PodTelemetrySample into the exact 20-byte Little-Endian BLE payload."""
    surf_and_drop = ((sample.surface_code & 0xFF) << 8) | (sample.dropper_code & 0xFF)
    return LIVE_PACKET_STRUCT.pack(
        int(round(sample.sway_deg * 10.0)),
        int(round(sample.lurch_g * 100.0)),
        int(round(sample.chatter_g * 100.0)),
        int(sample.air_ms),
        int(round(sample.whip_deg * 10.0)),
        int(round(sample.land_g * 100.0)),
        int(sample.total_jumps),
        surf_and_drop,
        int(sample.dropper_drops),
        int(round(sample.vspeed_mps * 100.0)),
    )


def parse_ride_bin(raw: bytes | bytearray | memoryview) -> list[PodTelemetrySample]:
    """Parse sequential 24-byte RideRecord structs from /ride.bin (matches backend-go)."""
    buf = bytes(raw)
    if not buf:
        return []

    stride = FLASH_RECORD_STRUCT.size
    if len(buf) % FLASH_RECORD_STRUCT.size != 0 and len(buf) % LEGACY_FLASH_STRUCT.size == 0:
        stride = LEGACY_FLASH_STRUCT.size

    out: list[PodTelemetrySample] = []
    t0: int | None = None
    for off in range(0, (len(buf) // stride) * stride, stride):
        unix_sec = struct.unpack_from("<I", buf, off)[0]
        if t0 is None:
            t0 = unix_sec
        sample = decode_live_packet(
            buf[off + 4 : off + stride],
            timestamp_s=float(unix_sec),
            elapsed_s=float(unix_sec - t0),
        )
        out.append(sample)
    return out


@dataclass(slots=True)
class CrankCadenceTracker:
    """Stateful crank-revolution decoder for BLE Cycling Power (0x2A63, 1/1024s ticks)."""

    prev_revs: int | None = None
    prev_event_1024: int | None = None
    last_cadence_rpm: float | None = None
    stale_packets: int = 0

    def update(self, cum_revs: int, event_time_1024: int) -> float | None:
        if self.prev_revs is not None and self.prev_event_1024 is not None:
            d_revs = (cum_revs - self.prev_revs) & 0xFFFF
            d_ticks = (event_time_1024 - self.prev_event_1024) & 0xFFFF
            if d_revs > 0 and d_ticks > 0:
                rpm = (d_revs / (d_ticks / 1024.0)) * 60.0
                if 0.0 <= rpm <= 260.0:
                    self.last_cadence_rpm = round(rpm, 1)
                    self.stale_packets = 0
            else:
                self.stale_packets += 1
                if self.stale_packets >= 3:
                    self.last_cadence_rpm = 0.0
        self.prev_revs = cum_revs
        self.prev_event_1024 = event_time_1024
        return self.last_cadence_rpm


def decode_cycling_power_measurement(
    payload: bytes | bytearray | memoryview,
    tracker: CrankCadenceTracker | None = None,
) -> tuple[float, float | None]:
    """Decode BLE Cycling Power Measurement (0x2A63) -> (watts, optional cadence_rpm)."""
    b = bytes(payload)
    if len(b) < 4:
        raise ValueError(f"Cycling Power Measurement too short: {len(b)} bytes")

    flags, watts = struct.unpack_from("<Hh", b, 0)
    idx = 4
    if flags & (1 << 0):  # Pedal Power Balance Present (uint8)
        idx += 1
    if flags & (1 << 2):  # Accumulated Torque Present (uint16)
        idx += 2
    if flags & (1 << 4):  # Wheel Revolution Data Present (uint32 + uint16)
        idx += 6

    cadence: float | None = None
    if (flags & (1 << 5)) and len(b) >= idx + 4:  # Crank Revolution Data Present
        cum_revs, evt_1024 = struct.unpack_from("<HH", b, idx)
        if tracker is not None:
            cadence = tracker.update(cum_revs, evt_1024)

    return float(max(0, watts)), cadence


def decode_ftms_indoor_bike_data(
    payload: bytes | bytearray | memoryview,
) -> tuple[float | None, float | None]:
    """Decode BLE FTMS Indoor Bike Data (0x2AD2) -> (optional watts, optional cadence_rpm)."""
    b = bytes(payload)
    if len(b) < 2:
        raise ValueError(f"FTMS Indoor Bike Data too short: {len(b)} bytes")

    flags = struct.unpack_from("<H", b, 0)[0]
    idx = 2

    # FTMS quirk: Bit 0 == 0 ("More Data = False") means Instantaneous Speed IS present
    if (flags & (1 << 0)) == 0:
        idx += 2
    if flags & (1 << 1):  # Average Speed (uint16)
        idx += 2

    cadence: float | None = None
    if (flags & (1 << 2)) and len(b) >= idx + 2:  # Instantaneous Cadence (0.5 rpm)
        raw_cad = struct.unpack_from("<H", b, idx)[0]
        cadence = round(raw_cad * 0.5, 1)
        idx += 2
    elif flags & (1 << 2):
        return None, None

    if flags & (1 << 3):  # Average Cadence (uint16)
        idx += 2
    if flags & (1 << 4):  # Total Distance (uint24, 3 bytes)
        idx += 3
    if flags & (1 << 5):  # Resistance Level (int16)
        idx += 2

    watts: float | None = None
    if (flags & (1 << 6)) and len(b) >= idx + 2:  # Instantaneous Power (int16 W)
        raw_watts = struct.unpack_from("<h", b, idx)[0]
        watts = float(max(0, raw_watts))

    return watts, cadence


def decode_heart_rate_measurement(payload: bytes | bytearray | memoryview) -> int:
    """Decode BLE Heart Rate Measurement (0x2A37) -> BPM."""
    b = bytes(payload)
    if len(b) < 2:
        raise ValueError(f"Heart Rate Measurement too short: {len(b)} bytes")
    flags = b[0]
    if flags & 0x01:
        if len(b) < 3:
            raise ValueError("Heart Rate uint16 flag set, but only 2 bytes present")
        return int(struct.unpack_from("<H", b, 1)[0])
    return int(b[1])
