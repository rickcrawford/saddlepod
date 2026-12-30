"""Unit and live HTTP/SSE integration tests for saddlepod-trainer."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import socket
import struct

import pytest

from saddlepod_trainer.ble_capture import TrainerSessionHub, run_simulated_trainer
from saddlepod_trainer.evaluator import (
    evaluate_session,
    export_standalone_spa_snapshot,
    format_terminal_report,
    load_samples_from_file,
    write_samples_csv,
)
from saddlepod_trainer.protocol import (
    CrankCadenceTracker,
    FLASH_RECORD_STRUCT,
    LIVE_PACKET_STRUCT,
    PodTelemetrySample,
    decode_cycling_power_measurement,
    decode_ftms_indoor_bike_data,
    decode_heart_rate_measurement,
    decode_live_packet,
    encode_live_packet,
    encode_utc_sync,
    is_dump_eof,
    motion_penalty,
    parse_ride_bin,
    stability_efficiency,
)
from saddlepod_trainer.web_server import RealtimeSpaServer, load_spa_html


def test_20b_live_packet_roundtrip_and_signed_fields() -> None:
    sample = PodTelemetrySample(
        timestamp_s=1_735_500_000.0,
        elapsed_s=12.0,
        sway_deg=4.3,
        lurch_g=0.08,
        chatter_g=0.05,
        air_ms=420,
        whip_deg=18.5,
        land_g=2.35,
        total_jumps=3,
        surface_code=2,   # GRAVEL
        dropper_code=1,   # MID
        dropper_drops=5,
        vspeed_mps=-0.75, # negative descending baro vertical speed
    )
    raw = encode_live_packet(sample)
    assert len(raw) == 20 == LIVE_PACKET_STRUCT.size

    decoded = decode_live_packet(raw, timestamp_s=sample.timestamp_s, elapsed_s=sample.elapsed_s)
    assert decoded.sway_deg == pytest.approx(4.3)
    assert decoded.lurch_g == pytest.approx(0.08)
    assert decoded.chatter_g == pytest.approx(0.05)
    assert decoded.air_ms == 420
    assert decoded.whip_deg == pytest.approx(18.5)
    assert decoded.land_g == pytest.approx(2.35)
    assert decoded.total_jumps == 3
    assert decoded.surface_name == "GRAVEL"
    assert decoded.dropper_name == "MID"
    assert decoded.dropper_drops == 5
    assert decoded.vspeed_mps == pytest.approx(-0.75)


def test_24b_ride_bin_and_control_helpers() -> None:
    sync_bytes = encode_utc_sync(1_735_500_100)
    assert sync_bytes == struct.pack("<I", 1_735_500_100)
    assert is_dump_eof(b"EOF\x00")
    assert not is_dump_eof(b"EOF_EXTRA")

    rec0 = FLASH_RECORD_STRUCT.pack(1_735_500_100, 35, 6, 4, 0, 0, 0, 0, (0 << 8) | 0, 0, 12)
    rec1 = FLASH_RECORD_STRUCT.pack(1_735_500_101, 142, 21, 7, 0, 0, 0, 0, (1 << 8) | 2, 1, -45)
    parsed = parse_ride_bin(rec0 + rec1)
    assert len(parsed) == 2
    assert parsed[0].elapsed_s == 0.0
    assert parsed[0].sway_deg == pytest.approx(3.5)
    assert parsed[0].posture == "SEATED"
    assert parsed[1].elapsed_s == 1.0
    assert parsed[1].sway_deg == pytest.approx(14.2)
    assert parsed[1].posture == "STANDING"
    assert parsed[1].surface_name == "DIRT"
    assert parsed[1].dropper_name == "DOWN"
    assert parsed[1].vspeed_mps == pytest.approx(-0.45)


def test_stability_efficiency_parity() -> None:
    # AGENTS.md invariant: penalty = 1.0 + (lurchG * 4.0) + (swayDeg * 0.08)
    pen = motion_penalty(lurch_g=0.10, sway_deg=5.0)
    assert pen == pytest.approx(1.0 + 0.40 + 0.40)
    eff = stability_efficiency(watts=252.0, lurch_g=0.10, sway_deg=5.0)
    assert eff == pytest.approx(252.0 / 1.80)
    assert stability_efficiency(watts=0.0, lurch_g=0.10, sway_deg=5.0) == 0.0
    assert stability_efficiency(watts=None, lurch_g=0.10, sway_deg=5.0) is None


def test_ble_trainer_power_ftms_and_hr_decoders() -> None:
    tracker = CrankCadenceTracker()
    # Flags: Bit 5 (0x0020) = Crank Revolution Data Present
    pkt1 = struct.pack("<HhHH", 0x0020, 240, 100, 1024)
    # 1.5 revolutions in 1024 ticks (1.0s) -> 90 rpm, or 3 revs in 2048 ticks (2.0s) -> 90.0 rpm
    pkt2 = struct.pack("<HhHH", 0x0020, 248, 103, 3072)
    w1, c1 = decode_cycling_power_measurement(pkt1, tracker)
    w2, c2 = decode_cycling_power_measurement(pkt2, tracker)
    assert w1 == 240.0 and c1 is None
    assert w2 == 248.0 and c2 == pytest.approx(90.0)

    # FTMS Indoor Bike Data (0x2AD2): Bit 0 = 0 (Speed present: 2B), Bit 2 = 1 (Cadence: 0.5 rpm), Bit 6 = 1 (Power: int16)
    ftms_flags = (1 << 2) | (1 << 6)
    ftms_pkt = struct.pack("<HHHh", ftms_flags, 3250, 184, 265)  # 32.50 km/h, 92.0 rpm, 265 W
    fw, fcad = decode_ftms_indoor_bike_data(ftms_pkt)
    assert fw == 265.0
    assert fcad == pytest.approx(92.0)

    # Heart Rate Measurement (0x2A37): uint8 & uint16
    assert decode_heart_rate_measurement(bytes([0x00, 152])) == 152
    assert decode_heart_rate_measurement(struct.pack("<BH", 0x01, 168)) == 168


def test_evaluator_standing_laps_drift_and_csv_roundtrip(tmp_path: Path) -> None:
    samples: list[PodTelemetrySample] = []
    t0 = 1_735_510_000.0
    # Lap 1 (0..14s): High saddle hip-rocking (sway ~8.0 deg, lurch 0.15G, 240W, HR 145)
    for i in range(15):
        samples.append(
            PodTelemetrySample(
                timestamp_s=t0 + i,
                elapsed_s=float(i),
                sway_deg=8.0,
                lurch_g=0.15,
                chatter_g=0.04,
                air_ms=0,
                whip_deg=0.0,
                land_g=0.0,
                total_jumps=0,
                surface_code=0,
                dropper_code=0,
                dropper_drops=0,
                vspeed_mps=0.0,
                watts=240.0,
                cadence_rpm=85.0,
                heart_rate_bpm=145,
                lap=1,
                label="Saddle 745mm",
            )
        )
    # Standing interval inside Lap 1 (15..20s, 6 seconds >= 11 deg, with a 1s dip at i=17)
    for i in range(15, 21):
        sway = 10.4 if i == 17 else 15.5
        samples.append(
            PodTelemetrySample(
                timestamp_s=t0 + i,
                elapsed_s=float(i),
                sway_deg=sway,
                lurch_g=0.22,
                chatter_g=0.05,
                air_ms=0,
                whip_deg=0.0,
                land_g=0.0,
                total_jumps=0,
                surface_code=0,
                dropper_code=0,
                dropper_drops=0,
                vspeed_mps=0.0,
                watts=350.0,
                cadence_rpm=74.0,
                heart_rate_bpm=164,
                lap=1,
                label="Saddle 745mm",
            )
        )
    # Lap 2 (21..35s): Lowered saddle -5mm (sway 3.6 deg, lurch 0.06G, 240W, HR 144)
    for i in range(21, 36):
        samples.append(
            PodTelemetrySample(
                timestamp_s=t0 + i,
                elapsed_s=float(i),
                sway_deg=3.6,
                lurch_g=0.06,
                chatter_g=0.04,
                air_ms=0,
                whip_deg=0.0,
                land_g=0.0,
                total_jumps=0,
                surface_code=0,
                dropper_code=0,
                dropper_drops=0,
                vspeed_mps=0.0,
                watts=240.0,
                cadence_rpm=92.0,
                heart_rate_bpm=144,
                lap=2,
                label="Saddle 740mm (-5mm)",
            )
        )

    csv_path = tmp_path / "trainer_test.csv"
    write_samples_csv(samples, csv_path)
    reloaded = load_samples_from_file(csv_path)
    assert len(reloaded) == len(samples)

    ev = evaluate_session(reloaded, name="BikeFit_AB")
    assert ev.sample_count == 36
    assert len(ev.standing_intervals) == 1
    assert ev.standing_intervals[0].duration_s == 6
    assert len(ev.laps) == 2
    assert ev.laps[1].penalty_mean < ev.laps[0].penalty_mean
    assert ev.laps[1].stab_eff_mean is not None and ev.laps[0].stab_eff_mean is not None
    assert ev.laps[1].stab_eff_mean > ev.laps[0].stab_eff_mean
    assert ev.laps[1].delta_penalty_pct_vs_lap1 is not None and ev.laps[1].delta_penalty_pct_vs_lap1 < 0

    txt_report = format_terminal_report([ev])
    assert "Saddle 740mm (-5mm)" in txt_report
    assert "Auto-Tagged Out-of-Saddle Intervals" in txt_report

    html_path = tmp_path / "trainer_test.html"
    export_standalone_spa_snapshot(load_spa_html(), reloaded, ev, html_path)
    rendered = html_path.read_text(encoding="utf-8")
    assert "window.__SADDLEPOD_STATIC_SNAPSHOT__" in rendered
    assert "Saddle 740mm (-5mm)" in rendered


def test_realtime_spa_server_and_sse_end_to_end(tmp_path: Path) -> None:
    async def _raw_http_request(
        server: RealtimeSpaServer,
        method: str,
        path: str,
        json_body: dict[str, object] | None = None,
    ) -> tuple[str, bytes]:
        c_sock, s_sock = socket.socketpair()
        s_reader, s_writer = await asyncio.open_connection(sock=s_sock)
        server._on_client(s_reader, s_writer)

        c_reader, c_writer = await asyncio.open_connection(sock=c_sock)
        payload = json.dumps(json_body).encode("utf-8") if json_body is not None else b""
        req = (
            f"{method} {path} HTTP/1.1\r\n"
            "Host: localhost\r\n"
            "Content-Type: application/json\r\n"
            f"Content-Length: {len(payload)}\r\n\r\n"
        ).encode("utf-8") + payload
        c_writer.write(req)
        await c_writer.drain()

        raw_resp = await asyncio.wait_for(c_reader.read(), timeout=3.0)
        c_writer.close()
        await c_writer.wait_closed()
        head, _, body = raw_resp.partition(b"\r\n\r\n")
        return head.decode("latin-1"), body

    async def _scenario() -> None:
        hub = TrainerSessionHub(
            session_name="sim_e2e",
            mode="simulate",
            csv_path=tmp_path / "sim_e2e.csv",
        )
        server = RealtimeSpaServer(hub, host="127.0.0.1", port=0)
        stop_evt = asyncio.Event()
        sim_task = asyncio.create_task(
            run_simulated_trainer(hub, stop_evt, duration_s=5, tick_interval_s=0.04)
        )

        try:
            # 1. Verify SPA root HTML
            head, body = await _raw_http_request(server, "GET", "/")
            assert "200 OK" in head
            html_body = body.decode("utf-8")
            assert "EventSource('/api/events')" in html_body
            assert "bullseyeCanvas" in html_body

            # 2. Verify SSE stream delivers init + live sample events in realtime
            c_sock, s_sock = socket.socketpair()
            s_reader, s_writer = await asyncio.open_connection(sock=s_sock)
            server._on_client(s_reader, s_writer)
            c_reader, c_writer = await asyncio.open_connection(sock=c_sock)
            c_writer.write(b"GET /api/events HTTP/1.1\r\nHost: localhost\r\n\r\n")
            await c_writer.drain()

            saw_init = False
            saw_sample = False
            for _ in range(40):
                line = await asyncio.wait_for(c_reader.readline(), timeout=2.0)
                txt = line.decode("utf-8", errors="ignore").strip()
                if txt == "event: init":
                    saw_init = True
                elif txt == "event: sample":
                    saw_sample = True
                    break
            c_writer.close()
            await c_writer.wait_closed()
            assert saw_init and saw_sample

            # 3. Verify interactive POST controls (/api/lap, /api/watts, /api/tare)
            _, lap_body = await _raw_http_request(
                server, "POST", "/api/lap", {"label": "Rocker 18psi"}
            )
            lap_resp = json.loads(lap_body.decode("utf-8"))
            assert lap_resp["ok"] is True
            assert lap_resp["status"]["current_label"] == "Rocker 18psi"

            _, watts_body = await _raw_http_request(
                server, "POST", "/api/watts", {"watts": 245}
            )
            watts_resp = json.loads(watts_body.decode("utf-8"))
            assert watts_resp["ok"] is True
            assert watts_resp["status"]["manual_watts"] == 245.0

            _, tare_body = await _raw_http_request(server, "POST", "/api/tare", {})
            tare_resp = json.loads(tare_body.decode("utf-8"))
            assert tare_resp["ok"] is True

            await asyncio.wait_for(sim_task, timeout=3.0)

            # 4. Verify /api/state and /api/export.csv
            _, state_body = await _raw_http_request(server, "GET", "/api/state")
            state_snap = json.loads(state_body.decode("utf-8"))
            assert len(state_snap["samples"]) == 5
            assert state_snap["evaluation"]["sample_count"] == 5

            csv_head, csv_body = await _raw_http_request(server, "GET", "/api/export.csv")
            assert "text/csv" in csv_head
            csv_text = csv_body.decode("utf-8")
            assert "sway_deg" in csv_text
            assert len(csv_text.strip().splitlines()) == 6  # header + 5 rows
        finally:
            stop_evt.set()
            sim_task.cancel()
            await asyncio.gather(sim_task, return_exceptions=True)
            await server.stop()
            hub.close()

    asyncio.run(_scenario())
