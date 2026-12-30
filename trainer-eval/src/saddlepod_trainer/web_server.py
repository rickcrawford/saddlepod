"""Zero-dependency asyncio HTTP + Server-Sent Events (SSE) server for the Realtime SPA."""

from __future__ import annotations

import asyncio
import csv
from http import HTTPStatus
import io
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .ble_capture import TrainerSessionHub
from .evaluator import CSV_COLUMNS


def load_spa_html() -> str:
    spa_path = Path(__file__).with_name("spa.html")
    return spa_path.read_text(encoding="utf-8")


class RealtimeSpaServer:
    """Lightweight asyncio HTTP/1.1 + SSE server sharing the event loop with bleak."""

    def __init__(self, hub: TrainerSessionHub, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.hub = hub
        self.host = host
        self.port = port
        self._server: asyncio.AbstractServer | None = None
        self._client_tasks: set[asyncio.Task[Any]] = set()

    @property
    def url(self) -> str:
        disp_host = "localhost" if self.host in ("127.0.0.1", "0.0.0.0") else self.host
        return f"http://{disp_host}:{self.port}"

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._on_client, self.host, self.port)
        sockets = self._server.sockets or []
        if sockets:
            self.port = int(sockets[0].getsockname()[1])

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
        for t in list(self._client_tasks):
            t.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)

    def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.create_task(self._handle_connection(reader, writer))
        self._client_tasks.add(task)
        task.add_done_callback(self._client_tasks.discard)

    async def _send_response(
        self,
        writer: asyncio.StreamWriter,
        status: HTTPStatus,
        content_type: str,
        body: bytes,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        headers = [
            f"HTTP/1.1 {status.value} {status.phrase}",
            f"Content-Type: {content_type}",
            f"Content-Length: {len(body)}",
            "Cache-Control: no-store, no-cache, must-revalidate",
            "Connection: close",
        ]
        if extra_headers:
            for k, v in extra_headers.items():
                headers.append(f"{k}: {v}")
        headers.append("")
        headers.append("")
        writer.write("\r\n".join(headers).encode("utf-8") + body)
        await writer.drain()

    async def _send_json(
        self,
        writer: asyncio.StreamWriter,
        payload: dict[str, Any],
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        raw = json.dumps(payload).encode("utf-8")
        await self._send_response(writer, status, "application/json; charset=utf-8", raw)

    def _build_csv_bytes(self) -> bytes:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(CSV_COLUMNS))
        w.writeheader()
        for row in self.hub.sample_dicts:
            w.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in CSV_COLUMNS})
        return buf.getvalue().encode("utf-8")

    async def _stream_sse(self, writer: asyncio.StreamWriter) -> None:
        headers = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: text/event-stream; charset=utf-8\r\n"
            "Cache-Control: no-cache, no-transform\r\n"
            "Connection: keep-alive\r\n"
            "X-Accel-Buffering: no\r\n\r\n"
        )
        writer.write(headers.encode("utf-8"))
        await writer.drain()

        queue = self.hub.subscribe()
        try:
            init_json = json.dumps(self.hub.snapshot_dict())
            writer.write(f"retry: 1500\nevent: init\ndata: {init_json}\n\n".encode("utf-8"))
            await writer.drain()

            while True:
                try:
                    event_name, payload = await asyncio.wait_for(queue.get(), timeout=12.0)
                    msg = f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
                    writer.write(msg.encode("utf-8"))
                    await writer.drain()
                except TimeoutError:
                    writer.write(b": heartbeat\n\n")
                    await writer.drain()
        except (ConnectionError, BrokenPipeError, asyncio.CancelledError):
            pass
        finally:
            self.hub.unsubscribe(queue)

    async def _handle_post(
        self, path: str, body_bytes: bytes, writer: asyncio.StreamWriter
    ) -> None:
        data: dict[str, Any] = {}
        if body_bytes:
            try:
                data = json.loads(body_bytes.decode("utf-8"))
            except json.JSONDecodeError:
                await self._send_json(
                    writer, {"ok": False, "error": "Invalid JSON body"}, HTTPStatus.BAD_REQUEST
                )
                return

        try:
            if path == "/api/lap":
                label = str(data.get("label") or "").strip() or None
                status = self.hub.start_new_lap(label)
                await self._send_json(
                    writer,
                    {"ok": True, "status": status, "evaluation": self.hub.evaluation.to_dict()},
                )
                return

            if path == "/api/watts":
                raw_w = data.get("watts")
                watts = None if raw_w in (None, "") else float(raw_w)
                status = self.hub.set_manual_watts(watts)
                await self._send_json(writer, {"ok": True, "status": status})
                return

            if path == "/api/tare":
                if self.hub.cmd_tare is None:
                    raise RuntimeError("Tare command not available in replay mode")
                msg = await self.hub.cmd_tare()
                await self._send_json(
                    writer, {"ok": True, "message": msg, "status": self.hub.status_dict()}
                )
                return

            if path == "/api/sync-clock":
                if self.hub.cmd_sync_clock is None:
                    raise RuntimeError("Clock sync not available in replay mode")
                msg = await self.hub.cmd_sync_clock()
                await self._send_json(
                    writer, {"ok": True, "message": msg, "status": self.hub.status_dict()}
                )
                return

            if path == "/api/toggle-keepalive":
                if self.hub.cmd_toggle_keepalive is None:
                    raise RuntimeError("Keepalive toggle not available in replay mode")
                msg = await self.hub.cmd_toggle_keepalive()
                await self._send_json(
                    writer, {"ok": True, "message": msg, "status": self.hub.status_dict()}
                )
                return

            if path == "/api/dump-flash":
                if self.hub.cmd_dump_flash is None:
                    raise RuntimeError("Flash dump not available in replay mode")
                clear_after = bool(data.get("clear", False))
                msg = await self.hub.cmd_dump_flash(clear_after)
                await self._send_json(
                    writer, {"ok": True, "message": msg, "status": self.hub.status_dict()}
                )
                return

            await self._send_json(
                writer, {"ok": False, "error": f"Unknown endpoint: {path}"}, HTTPStatus.NOT_FOUND
            )
        except Exception as exc:
            await self._send_json(
                writer, {"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST
            )

    async def _handle_connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            req_line = await asyncio.wait_for(reader.readline(), timeout=10.0)
            if not req_line:
                return
            parts = req_line.decode("latin-1").strip().split(" ")
            if len(parts) < 2:
                return
            method, raw_target = parts[0].upper(), parts[1]
            path = urlsplit(raw_target).path

            content_length = 0
            while True:
                hline = await asyncio.wait_for(reader.readline(), timeout=10.0)
                if not hline or hline in (b"\r\n", b"\n"):
                    break
                decoded = hline.decode("latin-1")
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    if k.strip().lower() == "content-length":
                        content_length = max(0, min(1_048_576, int(v.strip())))

            body = await asyncio.wait_for(reader.readexactly(content_length), timeout=10.0) if content_length > 0 else b""

            if method == "GET":
                if path in ("/", "/index.html"):
                    html_bytes = load_spa_html().encode("utf-8")
                    await self._send_response(
                        writer, HTTPStatus.OK, "text/html; charset=utf-8", html_bytes
                    )
                elif path == "/api/state":
                    await self._send_json(writer, self.hub.snapshot_dict())
                elif path == "/api/events":
                    await self._stream_sse(writer)
                elif path == "/api/export.csv":
                    safe_name = "".join(
                        c if (c.isalnum() or c in "-_") else "_" for c in self.hub.session_name
                    )
                    csv_bytes = self._build_csv_bytes()
                    await self._send_response(
                        writer,
                        HTTPStatus.OK,
                        "text/csv; charset=utf-8",
                        csv_bytes,
                        extra_headers={
                            "Content-Disposition": f'attachment; filename="{safe_name}.csv"'
                        },
                    )
                else:
                    await self._send_json(
                        writer, {"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND
                    )
            elif method == "POST":
                await self._handle_post(path, body, writer)
            else:
                await self._send_json(
                    writer,
                    {"ok": False, "error": f"Unsupported method {method}"},
                    HTTPStatus.METHOD_NOT_ALLOWED,
                )
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
