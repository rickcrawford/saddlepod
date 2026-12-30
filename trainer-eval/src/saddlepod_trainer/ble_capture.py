"""macOS CoreBluetooth (bleak) capture manager, session hub, and trainer simulator."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import datetime as dt
import math
from pathlib import Path
import random
import time
from typing import Any

from .evaluator import (
    SessionCsvWriter,
    SessionEvaluation,
    evaluate_session,
    sample_to_dict,
    write_samples_csv,
)
from .protocol import (
    CHR_CYCLING_POWER_MEAS,
    CHR_HEART_RATE_MEAS,
    CHR_INDOOR_BIKE_DATA,
    CHR_POD_CTRL,
    CHR_POD_TX,
    CMD_AUTO_TARE,
    CMD_CLEAR_FLASH,
    CMD_DUMP_FLASH,
    CMD_TOGGLE_KEEPALIVE,
    POD_ADVERTISED_NAME,
    SVC_CYCLING_POWER,
    SVC_FTMS,
    SVC_HEART_RATE,
    SVC_POD_UUID,
    CrankCadenceTracker,
    PodTelemetrySample,
    decode_cycling_power_measurement,
    decode_ftms_indoor_bike_data,
    decode_heart_rate_measurement,
    decode_live_packet,
    encode_live_packet,
    encode_utc_sync,
    is_dump_eof,
    parse_ride_bin,
)


@dataclass(slots=True)
class DiscoveredBleDevice:
    category: str  # "SADDLEPOD" | "POWER_TRAINER" | "HEART_RATE" | "OTHER"
    name: str
    address: str
    rssi: int
    service_uuids: list[str]


class TrainerSessionHub:
    """Central state hub connecting BLE notifications, CSV persistence, and SSE web clients."""

    def __init__(
        self,
        *,
        session_name: str,
        mode: str,
        csv_path: Path | None = None,
        initial_watts: float | None = None,
        initial_label: str = "Baseline",
    ) -> None:
        self.session_name = session_name
        self.mode = mode  # "ble" | "simulate" | "replay"
        self.started_monotonic = time.monotonic()
        self.started_wall_s: float | None = None

        self.pod_connected = False
        self.pod_name = ""
        self.pod_address = ""

        self.power_connected = False
        self.power_name = ""
        self.hr_connected = False
        self.hr_name = ""

        self.live_ble_watts: float | None = None
        self.live_ble_cadence: float | None = None
        self.live_ble_hr: int | None = None
        self.manual_watts: float | None = initial_watts

        self.current_lap = 1
        self.current_label = initial_label.strip() or "Lap 1"

        self.dump_in_progress = False
        self.dump_bytes = 0
        self.last_dump_csv: str | None = None

        self.last_event = "Initializing SaddlePod session..."
        self.samples: list[PodTelemetrySample] = []
        self.sample_dicts: list[dict[str, Any]] = []
        self.evaluation: SessionEvaluation = evaluate_session([], name=self.session_name)

        self.csv_path = csv_path
        self._csv_writer = SessionCsvWriter(csv_path) if csv_path is not None else None
        self._subscribers: set[asyncio.Queue[tuple[str, dict[str, Any]]]] = set()

        # Async hardware command hooks attached by BleTrainerController or Simulator
        self.cmd_tare: Callable[[], Awaitable[str]] | None = None
        self.cmd_sync_clock: Callable[[], Awaitable[str]] | None = None
        self.cmd_toggle_keepalive: Callable[[], Awaitable[str]] | None = None
        self.cmd_dump_flash: Callable[[bool], Awaitable[str]] | None = None

    def close(self) -> None:
        if self._csv_writer is not None:
            self._csv_writer.close()

    def subscribe(self) -> asyncio.Queue[tuple[str, dict[str, Any]]]:
        q: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(maxsize=128)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[tuple[str, dict[str, Any]]]) -> None:
        self._subscribers.discard(q)

    def _broadcast(self, event_name: str, payload: dict[str, Any]) -> None:
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait((event_name, payload))
            except asyncio.QueueFull:
                pass

    def status_dict(self) -> dict[str, Any]:
        return {
            "session_name": self.session_name,
            "mode": self.mode,
            "pod_connected": self.pod_connected,
            "pod_name": self.pod_name,
            "pod_address": self.pod_address,
            "power_connected": self.power_connected,
            "power_name": self.power_name,
            "hr_connected": self.hr_connected,
            "hr_name": self.hr_name,
            "live_ble_watts": self.live_ble_watts,
            "live_ble_cadence": self.live_ble_cadence,
            "live_ble_hr": self.live_ble_hr,
            "manual_watts": self.manual_watts,
            "current_lap": self.current_lap,
            "current_label": self.current_label,
            "sample_count": len(self.samples),
            "csv_path": str(self.csv_path) if self.csv_path is not None else None,
            "dump_in_progress": self.dump_in_progress,
            "dump_bytes": self.dump_bytes,
            "last_dump_csv": self.last_dump_csv,
            "last_event": self.last_event,
        }

    def snapshot_dict(self) -> dict[str, Any]:
        snap = self.status_dict()
        snap["samples"] = self.sample_dicts
        snap["evaluation"] = self.evaluation.to_dict()
        return snap

    def emit_status(self, message: str | None = None) -> None:
        if message:
            self.last_event = message
        self._broadcast(
            "status",
            {
                "status": self.status_dict(),
                "evaluation": self.evaluation.to_dict(),
            },
        )

    def start_new_lap(self, label: str | None = None) -> dict[str, Any]:
        self.current_lap += 1
        clean_label = (label or "").strip()
        self.current_label = clean_label if clean_label else f"Lap {self.current_lap}"
        self.emit_status(f"Started Lap {self.current_lap}: {self.current_label}")
        return self.status_dict()

    def set_manual_watts(self, watts: float | None) -> dict[str, Any]:
        if watts is None or watts < 0:
            self.manual_watts = None
            self.emit_status("Cleared manual ERG watts (using live BLE power if connected)")
        else:
            self.manual_watts = round(float(watts), 1)
            self.emit_status(f"Set manual / ERG target power to {self.manual_watts:.0f} W")
        return self.status_dict()

    def ingest_raw_pod_packet(
        self,
        payload: bytes | bytearray | memoryview,
        *,
        override_timestamp_s: float | None = None,
        override_elapsed_s: float | None = None,
        override_watts: float | None = None,
        override_cadence: float | None = None,
        override_hr: int | None = None,
    ) -> PodTelemetrySample:
        now = override_timestamp_s if override_timestamp_s is not None else time.time()
        if self.started_wall_s is None:
            self.started_wall_s = now
        elapsed = (
            override_elapsed_s
            if override_elapsed_s is not None
            else max(0.0, now - self.started_wall_s)
        )

        effective_watts = (
            self.manual_watts
            if self.manual_watts is not None
            else (override_watts if override_watts is not None else self.live_ble_watts)
        )
        effective_cad = override_cadence if override_cadence is not None else self.live_ble_cadence
        effective_hr = override_hr if override_hr is not None else self.live_ble_hr

        sample = decode_live_packet(
            payload,
            timestamp_s=now,
            elapsed_s=elapsed,
            watts=effective_watts,
            cadence_rpm=effective_cad,
            heart_rate_bpm=effective_hr,
            lap=self.current_lap,
            label=self.current_label,
        )
        return self.append_sample(sample)

    def append_sample(self, sample: PodTelemetrySample) -> PodTelemetrySample:
        self.samples.append(sample)
        s_dict = sample_to_dict(sample)
        self.sample_dicts.append(s_dict)
        if self._csv_writer is not None:
            self._csv_writer.append(sample)
        self.evaluation = evaluate_session(self.samples, name=self.session_name)
        self._broadcast(
            "sample",
            {
                "sample": s_dict,
                "status": self.status_dict(),
                "evaluation": self.evaluation.to_dict(),
            },
        )
        return sample

    def load_replay_samples(self, samples: list[PodTelemetrySample]) -> None:
        self.samples = list(samples)
        self.sample_dicts = [sample_to_dict(s) for s in self.samples]
        if self.samples:
            self.current_lap = self.samples[-1].lap
            self.current_label = self.samples[-1].label
        self.evaluation = evaluate_session(self.samples, name=self.session_name)
        self.last_event = f"Loaded {len(self.samples)} recorded samples ({self.session_name})"


def _categorize_adv(name: str, uuids: list[str]) -> str:
    lower_uuids = {u.lower() for u in uuids}
    if SVC_POD_UUID in lower_uuids or name.lower().startswith(POD_ADVERTISED_NAME.lower()):
        return "SADDLEPOD"
    if SVC_CYCLING_POWER in lower_uuids or SVC_FTMS in lower_uuids:
        return "POWER_TRAINER"
    if SVC_HEART_RATE in lower_uuids:
        return "HEART_RATE"
    return "OTHER"


async def scan_ble_devices(timeout_s: float = 5.0) -> list[DiscoveredBleDevice]:
    """Scan macOS CoreBluetooth for SaddlePod V1 and nearby BLE indoor trainers / sensors."""
    from bleak import BleakScanner

    discovered = await BleakScanner.discover(timeout=timeout_s, return_adv=True)
    results: list[DiscoveredBleDevice] = []
    for _addr, (dev, adv) in discovered.items():
        name = (adv.local_name or dev.name or "").strip()
        uuids = list(adv.service_uuids or [])
        cat = _categorize_adv(name, uuids)
        rssi = int(adv.rssi if adv.rssi is not None else -99)
        results.append(
            DiscoveredBleDevice(
                category=cat,
                name=name or "(unnamed)",
                address=dev.address,
                rssi=rssi,
                service_uuids=uuids,
            )
        )

    priority = {"SADDLEPOD": 0, "POWER_TRAINER": 1, "HEART_RATE": 2, "OTHER": 3}
    results.sort(key=lambda d: (priority.get(d.category, 9), -d.rssi))
    return results


def _matches_target(
    dev_name: str,
    dev_addr: str,
    uuids: list[str],
    required_service_uuids: set[str],
    target_query: str | None = None,
    name_prefix: str | None = None,
) -> bool:
    if target_query:
        q = target_query.strip().lower()
        return q == dev_addr.lower() or q in dev_name.lower()
    lower_uuids = {u.lower() for u in uuids}
    if lower_uuids & required_service_uuids:
        return True
    if name_prefix and dev_name.lower().startswith(name_prefix.lower()):
        return True
    return False


class BleTrainerController:
    """Manages macOS BLE connections to V1 SaddlePod + optional Power/FTMS trainer & HRM."""

    def __init__(
        self,
        hub: TrainerSessionHub,
        *,
        pod_query: str | None = None,
        with_power: bool = False,
        power_query: str | None = None,
        with_hr: bool = False,
        hr_query: str | None = None,
        tare_on_connect: bool = False,
        output_dir: Path | None = None,
        on_sample_callback: Callable[[PodTelemetrySample], None] | None = None,
    ) -> None:
        self.hub = hub
        self.pod_query = pod_query
        self.with_power = with_power or bool(power_query)
        self.power_query = power_query
        self.with_hr = with_hr or bool(hr_query)
        self.hr_query = hr_query
        self.tare_on_connect = tare_on_connect
        self.output_dir = output_dir or Path("sessions")
        self.on_sample_callback = on_sample_callback

        self._pod_client: Any = None
        self._write_lock = asyncio.Lock()
        self._dump_chunks: list[bytes] = []
        self._dump_done_evt: asyncio.Event | None = None
        self._did_initial_tare = False

        # Bind live SPA / CLI commands
        self.hub.cmd_tare = self.trigger_tare
        self.hub.cmd_sync_clock = self.sync_utc_clock
        self.hub.cmd_toggle_keepalive = self.toggle_keepalive
        self.hub.cmd_dump_flash = self.dump_flash_to_disk

    async def _write_pod_ctrl(self, data: bytes) -> None:
        client = self._pod_client
        if client is None or not client.is_connected:
            raise RuntimeError("SaddlePod V1 is not currently connected over BLE")
        async with self._write_lock:
            await client.write_gatt_char(CHR_POD_CTRL, data, response=True)

    async def sync_utc_clock(self) -> str:
        unix_now = int(time.time())
        await self._write_pod_ctrl(encode_utc_sync(unix_now))
        msg = f"Anchored SaddlePod V1 clock to UTC {unix_now}"
        self.hub.emit_status(msg)
        return msg

    async def trigger_tare(self) -> str:
        await self._write_pod_ctrl(CMD_AUTO_TARE)
        msg = "3D Saddle-Bag Auto-Tare (0x03) sent — hold bike upright & still for 0.5s (listen for 3 chirps)"
        self.hub.emit_status(msg)
        return msg

    async def toggle_keepalive(self) -> str:
        await self._write_pod_ctrl(CMD_TOGGLE_KEEPALIVE)
        msg = "Toggled V1 parked power mode (0x04): 1 chirp = 80MHz USB Keepalive, 2 chirps = EXT0 Deep Sleep"
        self.hub.emit_status(msg)
        return msg

    async def dump_flash_to_disk(self, clear_after: bool = False) -> str:
        if self.hub.dump_in_progress:
            return "Flash dump is already in progress"
        self._dump_chunks = []
        self._dump_done_evt = asyncio.Event()
        self.hub.dump_in_progress = True
        self.hub.dump_bytes = 0
        self.hub.emit_status("Streaming /ride.bin from V1 SaddlePod (opcode 0x01)...")

        try:
            await self._write_pod_ctrl(CMD_DUMP_FLASH)
            await asyncio.wait_for(self._dump_done_evt.wait(), timeout=45.0)
            merged = b"".join(self._dump_chunks)
            ts_tag = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            self.output_dir.mkdir(parents=True, exist_ok=True)
            bin_path = self.output_dir / f"ride_dump_{ts_tag}.bin"
            csv_path = self.output_dir / f"ride_dump_{ts_tag}.csv"
            bin_path.write_bytes(merged)
            records = parse_ride_bin(merged)
            write_samples_csv(records, csv_path)
            self.hub.last_dump_csv = str(csv_path)

            if clear_after:
                await self._write_pod_ctrl(CMD_CLEAR_FLASH)

            msg = (
                f"Downloaded /ride.bin ({len(merged)} B, {len(records)} 1Hz records) -> "
                f"{bin_path.name} & {csv_path.name}"
                + (" (cleared flash)" if clear_after else "")
            )
            self.hub.emit_status(msg)
            return msg
        except TimeoutError:
            msg = "Timed out waiting for EOF on /ride.bin flash dump"
            self.hub.emit_status(msg)
            return msg
        finally:
            self.hub.dump_in_progress = False
            self._dump_done_evt = None
            self._dump_chunks = []

    def _on_pod_notify(self, _sender: Any, data: bytearray) -> None:
        if self.hub.dump_in_progress:
            if is_dump_eof(data):
                if self._dump_done_evt is not None:
                    self._dump_done_evt.set()
                return
            chunk = bytes(data)
            self._dump_chunks.append(chunk)
            self.hub.dump_bytes += len(chunk)
            if len(self._dump_chunks) % 5 == 0:
                self.hub.emit_status(f"Dumping /ride.bin... {self.hub.dump_bytes} bytes received")
            return

        if len(data) >= 18:
            sample = self.hub.ingest_raw_pod_packet(data)
            if self.on_sample_callback is not None:
                self.on_sample_callback(sample)

    async def _pod_loop(self, stop_event: asyncio.Event) -> None:
        from bleak import BleakClient, BleakScanner

        while not stop_event.is_set():
            self.hub.pod_connected = False
            self.hub.emit_status(
                "Scanning macOS Bluetooth for SaddlePod V1 (ensure Chrome web-debugger / Garmin are disconnected)..."
            )
            try:
                discovered = await BleakScanner.discover(timeout=4.0, return_adv=True)
                candidate = None
                best_rssi = -999
                for _addr, (dev, adv) in discovered.items():
                    name = (adv.local_name or dev.name or "").strip()
                    uuids = list(adv.service_uuids or [])
                    rssi = int(adv.rssi if adv.rssi is not None else -99)
                    if _matches_target(
                        name,
                        dev.address,
                        uuids,
                        {SVC_POD_UUID},
                        target_query=self.pod_query,
                        name_prefix=POD_ADVERTISED_NAME,
                    ):
                        if rssi > best_rssi:
                            best_rssi = rssi
                            candidate = (dev, name or POD_ADVERTISED_NAME)

                if candidate is None:
                    await asyncio.sleep(1.5)
                    continue

                dev, disp_name = candidate
                disconnect_evt = asyncio.Event()

                def _on_disconnect(_c: Any) -> None:
                    disconnect_evt.set()

                self.hub.emit_status(f"Connecting to {disp_name} ({dev.address})...")
                async with BleakClient(dev, disconnected_callback=_on_disconnect) as client:
                    self._pod_client = client
                    self.hub.pod_connected = True
                    self.hub.pod_name = disp_name
                    self.hub.pod_address = dev.address
                    await client.start_notify(CHR_POD_TX, self._on_pod_notify)
                    await self.sync_utc_clock()

                    if self.tare_on_connect and not self._did_initial_tare:
                        self._did_initial_tare = True
                        await asyncio.sleep(0.25)
                        await self.trigger_tare()
                    else:
                        self.hub.emit_status(f"Connected to {disp_name} — streaming 20B 1 Hz telemetry")

                    wait_stop = asyncio.create_task(stop_event.wait())
                    wait_disc = asyncio.create_task(disconnect_evt.wait())
                    done, pending = await asyncio.wait(
                        {wait_stop, wait_disc}, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in pending:
                        task.cancel()
                    if wait_disc in done and not stop_event.is_set():
                        self.hub.emit_status("SaddlePod BLE link dropped — reconnecting...")
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.hub.emit_status(f"BLE scan/connect retry ({exc})")
                await asyncio.sleep(2.0)
            finally:
                self._pod_client = None
                self.hub.pod_connected = False

    async def _power_loop(self, stop_event: asyncio.Event) -> None:
        from bleak import BleakClient, BleakScanner

        tracker = CrankCadenceTracker()
        while not stop_event.is_set():
            self.hub.power_connected = False
            try:
                discovered = await BleakScanner.discover(timeout=4.5, return_adv=True)
                candidate = None
                best_rssi = -999
                for _addr, (dev, adv) in discovered.items():
                    name = (adv.local_name or dev.name or "").strip()
                    uuids = list(adv.service_uuids or [])
                    rssi = int(adv.rssi if adv.rssi is not None else -99)
                    if _matches_target(
                        name,
                        dev.address,
                        uuids,
                        {SVC_CYCLING_POWER, SVC_FTMS},
                        target_query=self.power_query,
                    ):
                        if rssi > best_rssi:
                            best_rssi = rssi
                            candidate = (dev, name or "BLE Trainer Power")

                if candidate is None:
                    await asyncio.sleep(3.0)
                    continue

                dev, disp_name = candidate
                disconnect_evt = asyncio.Event()
                async with BleakClient(
                    dev, disconnected_callback=lambda _c: disconnect_evt.set()
                ) as client:
                    svc_uuids = {s.uuid.lower() for s in client.services}
                    subscribed = False

                    if SVC_CYCLING_POWER in svc_uuids:
                        def _on_cps(_s: Any, payload: bytearray) -> None:
                            w, cad = decode_cycling_power_measurement(payload, tracker)
                            self.hub.live_ble_watts = w
                            if cad is not None:
                                self.hub.live_ble_cadence = cad

                        await client.start_notify(CHR_CYCLING_POWER_MEAS, _on_cps)
                        subscribed = True
                    elif SVC_FTMS in svc_uuids:
                        def _on_ftms(_s: Any, payload: bytearray) -> None:
                            w, cad = decode_ftms_indoor_bike_data(payload)
                            if w is not None:
                                self.hub.live_ble_watts = w
                            if cad is not None:
                                self.hub.live_ble_cadence = cad

                        await client.start_notify(CHR_INDOOR_BIKE_DATA, _on_ftms)
                        subscribed = True

                    if not subscribed:
                        await asyncio.sleep(4.0)
                        continue

                    self.hub.power_connected = True
                    self.hub.power_name = disp_name
                    self.hub.emit_status(f"Paired trainer power sensor: {disp_name}")

                    wait_stop = asyncio.create_task(stop_event.wait())
                    wait_disc = asyncio.create_task(disconnect_evt.wait())
                    _done, pending = await asyncio.wait(
                        {wait_stop, wait_disc}, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in pending:
                        task.cancel()
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(3.0)
            finally:
                self.hub.power_connected = False
                self.hub.live_ble_watts = None
                self.hub.live_ble_cadence = None

    async def _hr_loop(self, stop_event: asyncio.Event) -> None:
        from bleak import BleakClient, BleakScanner

        while not stop_event.is_set():
            self.hub.hr_connected = False
            try:
                discovered = await BleakScanner.discover(timeout=4.5, return_adv=True)
                candidate = None
                best_rssi = -999
                for _addr, (dev, adv) in discovered.items():
                    name = (adv.local_name or dev.name or "").strip()
                    uuids = list(adv.service_uuids or [])
                    rssi = int(adv.rssi if adv.rssi is not None else -99)
                    if _matches_target(
                        name,
                        dev.address,
                        uuids,
                        {SVC_HEART_RATE},
                        target_query=self.hr_query,
                    ):
                        if rssi > best_rssi:
                            best_rssi = rssi
                            candidate = (dev, name or "BLE Heart Rate")

                if candidate is None:
                    await asyncio.sleep(3.0)
                    continue

                dev, disp_name = candidate
                disconnect_evt = asyncio.Event()
                async with BleakClient(
                    dev, disconnected_callback=lambda _c: disconnect_evt.set()
                ) as client:
                    def _on_hr(_s: Any, payload: bytearray) -> None:
                        self.hub.live_ble_hr = decode_heart_rate_measurement(payload)

                    await client.start_notify(CHR_HEART_RATE_MEAS, _on_hr)
                    self.hub.hr_connected = True
                    self.hub.hr_name = disp_name
                    self.hub.emit_status(f"Paired heart-rate strap: {disp_name}")

                    wait_stop = asyncio.create_task(stop_event.wait())
                    wait_disc = asyncio.create_task(disconnect_evt.wait())
                    _done, pending = await asyncio.wait(
                        {wait_stop, wait_disc}, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in pending:
                        task.cancel()
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(3.0)
            finally:
                self.hub.hr_connected = False
                self.hub.live_ble_hr = None

    async def run(self, stop_event: asyncio.Event) -> None:
        tasks = [asyncio.create_task(self._pod_loop(stop_event))]
        if self.with_power:
            tasks.append(asyncio.create_task(self._power_loop(stop_event)))
        if self.with_hr:
            tasks.append(asyncio.create_task(self._hr_loop(stop_event)))
        try:
            await stop_event.wait()
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def dump_pod_flash_once(
    *,
    pod_query: str | None = None,
    out_bin_path: Path,
    clear_after: bool = False,
    scan_timeout_s: float = 8.0,
) -> tuple[bytes, list[PodTelemetrySample]]:
    """Connect to V1 SaddlePod on macOS, dump `/ride.bin` (0x01), and return raw bytes + records."""
    from bleak import BleakClient, BleakScanner

    discovered = await BleakScanner.discover(timeout=scan_timeout_s, return_adv=True)
    candidate = None
    best_rssi = -999
    for _addr, (dev, adv) in discovered.items():
        name = (adv.local_name or dev.name or "").strip()
        uuids = list(adv.service_uuids or [])
        rssi = int(adv.rssi if adv.rssi is not None else -99)
        if _matches_target(
            name,
            dev.address,
            uuids,
            {SVC_POD_UUID},
            target_query=pod_query,
            name_prefix=POD_ADVERTISED_NAME,
        ):
            if rssi > best_rssi:
                best_rssi = rssi
                candidate = dev

    if candidate is None:
        raise RuntimeError(
            "Could not find SaddlePod V1 over BLE. Ensure it is powered, awake, and disconnected from Chrome/Garmin."
        )

    chunks: list[bytes] = []
    eof_evt = asyncio.Event()

    def _on_notify(_sender: Any, data: bytearray) -> None:
        if is_dump_eof(data):
            eof_evt.set()
        else:
            chunks.append(bytes(data))

    async with BleakClient(candidate) as client:
        await client.start_notify(CHR_POD_TX, _on_notify)
        await client.write_gatt_char(CHR_POD_CTRL, encode_utc_sync(), response=True)
        await asyncio.sleep(0.1)
        await client.write_gatt_char(CHR_POD_CTRL, CMD_DUMP_FLASH, response=True)
        await asyncio.wait_for(eof_evt.wait(), timeout=45.0)
        if clear_after:
            await client.write_gatt_char(CHR_POD_CTRL, CMD_CLEAR_FLASH, response=True)

    raw = b"".join(chunks)
    out_bin_path.parent.mkdir(parents=True, exist_ok=True)
    out_bin_path.write_bytes(raw)
    return raw, parse_ride_bin(raw)


async def run_simulated_trainer(
    hub: TrainerSessionHub,
    stop_event: asyncio.Event,
    *,
    duration_s: int | None = None,
    tick_interval_s: float = 1.0,
    on_sample_callback: Callable[[PodTelemetrySample], None] | None = None,
) -> None:
    """Stream realistic 1 Hz indoor trainer packets (round-tripped through 20B binary protocol)."""
    rng = random.Random(42)
    hub.pod_connected = True
    hub.pod_name = "SaddlePod-V1 (Simulated)"
    hub.pod_address = "SIM-COREBLUETOOTH-V1"
    hub.power_connected = True
    hub.power_name = "Smart Trainer ERG (Simulated)"
    hub.hr_connected = True
    hub.hr_name = "BLE HRM (Simulated)"

    tare_bias_deg = 0.0

    async def _sim_tare() -> str:
        nonlocal tare_bias_deg
        tare_bias_deg = 0.0
        msg = "[SIM] 3D Saddle-Bag Auto-Tare (0x03) complete — orthonormal basis zeroed"
        hub.emit_status(msg)
        return msg

    async def _sim_sync() -> str:
        msg = f"[SIM] Anchored simulated SaddlePod clock to UTC {int(time.time())}"
        hub.emit_status(msg)
        return msg

    async def _sim_keepalive() -> str:
        msg = "[SIM] Toggled V1 USB Power-Bank Keepalive mode (0x04)"
        hub.emit_status(msg)
        return msg

    async def _sim_dump(_clear: bool = False) -> str:
        msg = f"[SIM] Active session already streaming live ({len(hub.samples)} 1Hz samples captured)"
        hub.emit_status(msg)
        return msg

    hub.cmd_tare = _sim_tare
    hub.cmd_sync_clock = _sim_sync
    hub.cmd_toggle_keepalive = _sim_keepalive
    hub.cmd_dump_flash = _sim_dump
    hub.emit_status("Connected to simulated V1 SaddlePod + Smart Trainer (streaming 20B 1 Hz packets)")

    auto_stage = 0
    tick = 0
    sim_base_ts = time.time()
    while not stop_event.is_set():
        if duration_s is not None and tick >= duration_s:
            stop_event.set()
            break

        phase_t = tick % 90
        # Auto-advance named workout laps during first 90s cycle if user hasn't manually changed laps
        if tick == 0 and hub.current_lap == 1 and hub.current_label == "Baseline":
            hub.current_label = "Seated Z2 Baseline"
        elif tick == 25 and hub.current_lap == 1 and auto_stage == 0:
            auto_stage = 1
            hub.start_new_lap("Saddle +5mm High (Hip Rock)")
        elif tick == 50 and hub.current_lap == 2 and auto_stage == 1:
            auto_stage = 2
            hub.start_new_lap("Standing Climb 360W")
        elif tick == 65 and hub.current_lap == 3 and auto_stage == 2:
            auto_stage = 3
            hub.start_new_lap("Saddle -5mm Dialed")

        if phase_t < 25:
            # Locked-in seated endurance
            sway = 3.4 + 0.5 * math.sin(tick * 0.45) + rng.uniform(-0.3, 0.3) + tare_bias_deg
            lurch = 0.06 + rng.uniform(-0.015, 0.015)
            chatter = 0.04 + rng.uniform(-0.01, 0.01)
            watts = 195.0 + rng.uniform(-6.0, 6.0)
            cad = 91.0 + rng.uniform(-1.5, 1.5)
            hr = int(134 + min(10, phase_t * 0.3))
        elif phase_t < 50:
            # Saddle-too-high / hip rocking threshold block
            sway = 7.8 + 0.9 * math.sin(tick * 0.6) + rng.uniform(-0.4, 0.5)
            lurch = 0.15 + rng.uniform(-0.02, 0.03)
            chatter = 0.05 + rng.uniform(-0.01, 0.015)
            watts = 255.0 + rng.uniform(-8.0, 8.0)
            cad = 83.0 + rng.uniform(-2.0, 2.0)
            hr = int(154 + (phase_t - 25) * 0.35)
        elif phase_t < 65:
            # Out-of-saddle standing interval (0 GPS speed!)
            sway = 15.6 + 1.6 * math.sin(tick * 0.8) + rng.uniform(-0.6, 0.8)
            lurch = 0.23 + rng.uniform(-0.03, 0.03)
            chatter = 0.06 + rng.uniform(-0.01, 0.02)
            watts = 365.0 + rng.uniform(-12.0, 12.0)
            cad = 73.0 + rng.uniform(-2.0, 2.0)
            hr = int(167 + (phase_t - 50) * 0.4)
        else:
            # Dialed saddle height (-5mm): high watts WITH tight pelvic stability!
            sway = 3.8 + 0.45 * math.sin(tick * 0.5) + rng.uniform(-0.25, 0.25)
            lurch = 0.07 + rng.uniform(-0.015, 0.015)
            chatter = 0.04 + rng.uniform(-0.01, 0.01)
            watts = 258.0 + rng.uniform(-7.0, 7.0)
            cad = 93.0 + rng.uniform(-1.5, 1.5)
            hr = int(159 + rng.uniform(-1.0, 1.5))

        hub.live_ble_watts = round(watts, 1)
        hub.live_ble_cadence = round(cad, 1)
        hub.live_ble_hr = hr

        proto_sample = PodTelemetrySample(
            timestamp_s=time.time(),
            elapsed_s=float(tick),
            sway_deg=max(0.2, sway),
            lurch_g=max(0.01, lurch),
            chatter_g=max(0.01, chatter),
            air_ms=0,
            whip_deg=0.0,
            land_g=0.0,
            total_jumps=0,
            surface_code=0,
            dropper_code=0,
            dropper_drops=0,
            vspeed_mps=0.0,
        )
        # Round-trip through exact 20-byte Little-Endian BLE packet format
        raw_20b = encode_live_packet(proto_sample)
        decoded = hub.ingest_raw_pod_packet(
            raw_20b,
            override_timestamp_s=sim_base_ts + float(tick),
            override_elapsed_s=float(tick),
        )
        if on_sample_callback is not None:
            on_sample_callback(decoded)

        tick += 1
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=tick_interval_s)
        except TimeoutError:
            pass
