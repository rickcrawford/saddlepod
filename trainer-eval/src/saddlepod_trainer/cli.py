"""Command-line interface for SaddlePod V1 macOS BLE capture, realtime SPA, and trainer eval."""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
from pathlib import Path
import signal
import sys
import webbrowser

from .ble_capture import (
    BleTrainerController,
    TrainerSessionHub,
    dump_pod_flash_once,
    run_simulated_trainer,
    scan_ble_devices,
)
from .evaluator import (
    evaluate_session,
    export_standalone_spa_snapshot,
    format_terminal_report,
    load_samples_from_file,
    write_samples_csv,
)
from .protocol import PodTelemetrySample
from .web_server import RealtimeSpaServer, load_spa_html


def _default_sessions_dir() -> Path:
    return Path.cwd() / "sessions"


async def _cmd_scan(args: argparse.Namespace) -> int:
    print(f"Scanning macOS Bluetooth LE for {args.timeout:.1f}s...")
    devices = await scan_ble_devices(timeout_s=args.timeout)
    shown = [d for d in devices if args.all or d.category != "OTHER"]

    if not shown:
        print("\nNo SaddlePod or BLE cycling sensors discovered.")
        print("Checklist for V1 SaddlePod:")
        print("  1. Ensure V1 ESP32 is powered and awake (tap BOOT or shake sensor sled if alarm armed).")
        print("  2. Close Chrome web-debugger / disconnect Garmin (NimBLE stops advertising while connected).")
        print("  3. Confirm macOS System Settings -> Privacy & Security -> Bluetooth allows your Terminal/IDE.")
        return 0

    print(f"\n{'CATEGORY':<15s} {'RSSI':>6s}  {'NAME':<26s} {'COREBLUETOOTH UUID'}")
    print("-" * 88)
    for d in shown:
        print(f"{d.category:<15s} {d.rssi:>4d}dB  {d.name[:26]:<26s} {d.address}")
    print("")
    return 0


async def _stdin_hotkey_loop(hub: TrainerSessionHub, stop_event: asyncio.Event) -> None:
    """Interactive terminal commands while capturing (works in normal line-buffered terminals)."""
    if not sys.stdin.isatty():
        return
    loop = asyncio.get_running_loop()
    while not stop_event.is_set():
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            return
        cmd = line.strip()
        low = cmd.lower()
        if low in ("q", "quit", "exit"):
            stop_event.set()
            return
        if low in ("t", "tare"):
            if hub.cmd_tare is not None:
                msg = await hub.cmd_tare()
                print(f"[tare] {msg}")
        elif low in ("s", "sync"):
            if hub.cmd_sync_clock is not None:
                msg = await hub.cmd_sync_clock()
                print(f"[sync] {msg}")
        elif low in ("k", "keepalive"):
            if hub.cmd_toggle_keepalive is not None:
                msg = await hub.cmd_toggle_keepalive()
                print(f"[cfg] {msg}")
        elif low in ("d", "dump"):
            if hub.cmd_dump_flash is not None:
                msg = await hub.cmd_dump_flash(False)
                print(f"[dump] {msg}")
        elif low == "l" or low.startswith("lap"):
            label = cmd[3:].strip() if low.startswith("lap") else (cmd[1:].strip() or None)
            st = hub.start_new_lap(label)
            print(f"[lap] Started Lap #{st['current_lap']}: {st['current_label']}")
        elif low.startswith("w "):
            val_str = cmd[2:].strip()
            watts = None if val_str in ("", "auto", "off") else float(val_str)
            hub.set_manual_watts(watts)
            print(f"[watts] Manual ERG watts -> {hub.manual_watts}")


async def _cmd_capture(args: argparse.Namespace) -> int:
    ts_str = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    session_name = args.name or f"trainer_{ts_str}"
    csv_path = Path(args.out) if args.out else (_default_sessions_dir() / f"{session_name}.csv")
    html_path = csv_path.with_suffix(".html")

    mode = "simulate" if args.simulate else "ble"
    hub = TrainerSessionHub(
        session_name=session_name,
        mode=mode,
        csv_path=csv_path,
        initial_watts=args.watts,
        initial_label=args.label,
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    server: RealtimeSpaServer | None = None
    if not args.no_web:
        server = RealtimeSpaServer(hub, host=args.host, port=args.port)
        await server.start()
        print("=" * 86)
        print(f"SaddlePod Realtime Telemetry SPA -> {server.url}")
        print(f"Recording 1 Hz CSV               -> {csv_path}")
        print("Terminal commands (+ press Enter): [t]are  [lap <name>]  [w <watts>]  [d]ump  [q]uit")
        print("=" * 86)
        if args.open:
            webbrowser.open(server.url)

    def _print_sample(s: PodTelemetrySample) -> None:
        if args.quiet:
            return
        eff_txt = f"{s.stab_eff:5.0f} W/G" if s.stab_eff is not None else "   -- W/G"
        w_txt = f"{s.watts:4.0f}W" if s.watts is not None else "  --W"
        cad_txt = f"{s.cadence_rpm:3.0f}rpm" if s.cadence_rpm is not None else " --rpm"
        hr_txt = f"{s.heart_rate_bpm:3d}bpm" if s.heart_rate_bpm is not None else " --bpm"
        print(
            f"[{int(s.elapsed_s):4d}s | L{s.lap} {s.label[:16]:<16s}] "
            f"Sway:{s.sway_deg:5.1f}° ({s.posture:<8s}) | Lurch:{s.lurch_g:4.2f}G | "
            f"Chat:{s.chatter_g:4.2f}G | Pen:{s.penalty:5.3f}x | {w_txt} {cad_txt} {hr_txt} -> {eff_txt}"
        )

    tasks: list[asyncio.Task[object]] = []
    if args.simulate:
        tasks.append(
            asyncio.create_task(
                run_simulated_trainer(
                    hub,
                    stop_event,
                    duration_s=args.duration,
                    tick_interval_s=args.sim_interval,
                    on_sample_callback=_print_sample,
                )
            )
        )
    else:
        ctrl = BleTrainerController(
            hub,
            pod_query=args.device,
            with_power=args.with_power,
            power_query=args.power_device,
            with_hr=args.with_hr,
            hr_query=args.hr_device,
            tare_on_connect=args.tare_on_connect,
            output_dir=csv_path.parent,
            on_sample_callback=_print_sample,
        )
        tasks.append(asyncio.create_task(ctrl.run(stop_event)))
        if args.duration is not None:
            async def _auto_stop() -> None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=float(args.duration))
                except TimeoutError:
                    stop_event.set()

            tasks.append(asyncio.create_task(_auto_stop()))

    if not args.no_stdin:
        tasks.append(asyncio.create_task(_stdin_hotkey_loop(hub, stop_event)))

    try:
        await stop_event.wait()
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if server is not None:
            await server.stop()
        hub.close()

    ev = evaluate_session(hub.samples, name=session_name)
    print("\n" + format_terminal_report([ev]))
    if hub.samples:
        export_standalone_spa_snapshot(load_spa_html(), hub.samples, ev, html_path)
        print(f"Saved CSV session       -> {csv_path}")
        print(f"Saved offline SPA HTML  -> {html_path}")
    return 0


async def _cmd_dump(args: argparse.Namespace) -> int:
    ts_str = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    bin_path = Path(args.out) if args.out else (_default_sessions_dir() / f"ride_dump_{ts_str}.bin")
    csv_path = bin_path.with_suffix(".csv")
    html_path = bin_path.with_suffix(".html")

    print("Scanning & connecting to SaddlePod V1 over macOS BLE for /ride.bin dump (0x01)...")
    raw, samples = await dump_pod_flash_once(
        pod_query=args.device,
        out_bin_path=bin_path,
        clear_after=args.clear,
        scan_timeout_s=args.timeout,
    )
    write_samples_csv(samples, csv_path)
    ev = evaluate_session(samples, name=bin_path.stem)
    export_standalone_spa_snapshot(load_spa_html(), samples, ev, html_path)

    print(f"Downloaded {len(raw)} bytes ({len(samples)} 1Hz RideRecords)")
    print(f"  Raw binary : {bin_path}")
    print(f"  CSV export : {csv_path}")
    print(f"  HTML report: {html_path}")
    if args.clear:
        print("  Cleared /ride.bin on V1 ESP32 (opcode 0x02).")
    print("\n" + format_terminal_report([ev]))
    if args.open:
        webbrowser.open(html_path.resolve().as_uri())
    return 0


async def _cmd_eval(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.files]
    loaded: list[tuple[Path, list[PodTelemetrySample], object]] = []
    evaluations = []
    for p in paths:
        if not p.exists():
            print(f"Error: file not found: {p}", file=sys.stderr)
            return 1
        samples = load_samples_from_file(p)
        if args.watts is not None:
            for s in samples:
                if s.watts is None:
                    s.watts = float(args.watts)
        ev = evaluate_session(samples, name=p.stem)
        loaded.append((p, samples, ev))
        evaluations.append(ev)

    print(format_terminal_report(evaluations))

    if args.html:
        out_html = Path(args.html)
        _p, first_samples, first_ev = loaded[0]
        export_standalone_spa_snapshot(load_spa_html(), first_samples, first_ev, out_html)
        print(f"Saved standalone interactive HTML report -> {out_html}")
        if args.open and not args.serve:
            webbrowser.open(out_html.resolve().as_uri())

    if args.serve:
        _p, first_samples, _first_ev = loaded[0]
        hub = TrainerSessionHub(session_name=paths[0].stem, mode="replay")
        hub.load_replay_samples(first_samples)
        server = RealtimeSpaServer(hub, host=args.host, port=args.port)
        await server.start()
        print(f"Serving recorded session in SPA -> {server.url} (press Ctrl+C to stop)")
        if args.open:
            webbrowser.open(server.url)

        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except NotImplementedError:
                pass
        try:
            await stop_event.wait()
        finally:
            await server.stop()

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="saddlepod-trainer",
        description="macOS BLE capture, auto-refreshing Realtime SPA & indoor trainer evaluator for SaddlePod V1",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # 1. scan
    p_scan = sub.add_parser("scan", help="Scan macOS CoreBluetooth for SaddlePod V1 & indoor trainer sensors")
    p_scan.add_argument("--timeout", type=float, default=5.0, help="BLE scan duration in seconds (default: 5.0)")
    p_scan.add_argument("--all", action="store_true", help="Include non-cycling BLE peripherals")

    # 2. capture (and alias `serve`)
    for cmd_name, help_txt in (
        ("capture", "Connect to V1 SaddlePod via BLE, launch Realtime SPA, and record trainer session"),
        ("serve", "Alias for `capture`: run live BLE (or --simulate) with the auto-refreshing Realtime SPA"),
    ):
        p_cap = sub.add_parser(cmd_name, help=help_txt)
        p_cap.add_argument("--device", type=str, default=None, help="Filter SaddlePod by name or CoreBluetooth UUID")
        p_cap.add_argument("--with-power", action="store_true", help="Also pair a BLE Cycling Power (0x1818) or FTMS (0x1826) trainer")
        p_cap.add_argument("--power-device", type=str, default=None, help="Specific BLE power meter / smart trainer name or UUID")
        p_cap.add_argument("--with-hr", action="store_true", help="Also pair a BLE Heart Rate strap (0x180D)")
        p_cap.add_argument("--hr-device", type=str, default=None, help="Specific BLE heart-rate strap name or UUID")
        p_cap.add_argument("--watts", type=float, default=None, help="Fixed / ERG target watts (editable live in the SPA)")
        p_cap.add_argument("--label", type=str, default="Baseline", help="Initial setup / lap label (default: Baseline)")
        p_cap.add_argument("--name", type=str, default=None, help="Session name prefix")
        p_cap.add_argument("--out", type=str, default=None, help="Output CSV path (default: sessions/trainer_<timestamp>.csv)")
        p_cap.add_argument("--tare-on-connect", action="store_true", help="Trigger 3D Auto-Tare (0x03) automatically on connect")
        p_cap.add_argument("--host", type=str, default="127.0.0.1", help="SPA HTTP bind host (use 0.0.0.0 for phone/iPad on Wi-Fi)")
        p_cap.add_argument("--port", type=int, default=8765, help="SPA HTTP port (default: 8765)")
        p_cap.add_argument("--open", action="store_true", help="Automatically open the Realtime SPA in your browser")
        p_cap.add_argument("--no-web", action="store_true", help="Disable web SPA server (CLI capture only)")
        p_cap.add_argument("--quiet", action="store_true", help="Suppress 1 Hz terminal sample lines")
        p_cap.add_argument("--no-stdin", action="store_true", help="Disable interactive stdin command reader")
        p_cap.add_argument("--simulate", action="store_true", help="Run realistic 20B BLE indoor trainer simulation without hardware")
        p_cap.add_argument("--sim-interval", type=float, default=1.0, help="Seconds per simulated packet (default: 1.0)")
        p_cap.add_argument("--duration", type=int, default=None, help="Auto-stop capture after N seconds")

    # 3. dump
    p_dump = sub.add_parser("dump", help="Download V1 LittleFS /ride.bin over BLE (0x01) and evaluate")
    p_dump.add_argument("--device", type=str, default=None, help="Filter SaddlePod by name or CoreBluetooth UUID")
    p_dump.add_argument("--out", type=str, default=None, help="Output .bin path (also writes .csv and .html)")
    p_dump.add_argument("--clear", action="store_true", help="Clear /ride.bin on V1 ESP32 after download (0x02)")
    p_dump.add_argument("--timeout", type=float, default=8.0, help="BLE scan timeout in seconds")
    p_dump.add_argument("--open", action="store_true", help="Open generated HTML report in browser")

    # 4. eval
    p_eval = sub.add_parser("eval", help="Evaluate one or more captured .csv or /ride.bin trainer files (supports A/B)")
    p_eval.add_argument("files", nargs="+", help="One or more .csv or /ride.bin files to evaluate / A-B compare")
    p_eval.add_argument("--watts", type=float, default=None, help="Backfill constant ERG watts if session had no power stream")
    p_eval.add_argument("--html", type=str, default=None, help="Write standalone interactive SPA snapshot HTML report")
    p_eval.add_argument("--serve", action="store_true", help="Serve session in local SPA web server")
    p_eval.add_argument("--host", type=str, default="127.0.0.1", help="SPA HTTP host when --serve is used")
    p_eval.add_argument("--port", type=int, default=8765, help="SPA HTTP port when --serve is used")
    p_eval.add_argument("--open", action="store_true", help="Open HTML report or served SPA in browser")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "scan":
            return asyncio.run(_cmd_scan(args))
        if args.command in ("capture", "serve"):
            return asyncio.run(_cmd_capture(args))
        if args.command == "dump":
            return asyncio.run(_cmd_dump(args))
        if args.command == "eval":
            return asyncio.run(_cmd_eval(args))
    except KeyboardInterrupt:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
