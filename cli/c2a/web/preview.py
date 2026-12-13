"""Text-only static preview server on a separate origin from the API/UI."""
from __future__ import annotations

import json
import re
import socket
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

_JOB_ID = re.compile(r"^[0-9a-f]{32}$")


class _IPv6ThreadingHTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def ui_origin_from_host(host: str, port: int) -> str:
    """Return the one UI origin advertised to the user by ``c2a serve``."""
    normalized = host.strip().lower()
    if normalized.startswith("[") and normalized.endswith("]"):
        authority_host = normalized
    elif ":" in normalized:
        authority_host = f"[{normalized}]"
    else:
        authority_host = normalized
    return f"http://{authority_host}:{port}"


def preview_csp(ui_origin: str) -> str:
    """Restrict preview framing to the single actual UI origin."""
    parsed = urlsplit(ui_origin)
    try:
        valid_port = parsed.port
    except ValueError:
        valid_port = None
    valid_origin = (
        parsed.scheme == "http"
        and bool(parsed.hostname)
        and valid_port is not None
        and parsed.path == ""
        and not parsed.query
        and not parsed.fragment
        and parsed.username is None
        and parsed.password is None
    )
    ancestors = ui_origin if valid_origin else "'none'"
    return (
        "default-src 'none'; "
        "script-src 'unsafe-inline' https:; "
        "style-src 'unsafe-inline' https:; "
        "img-src * data: blob:; "
        "font-src https: data:; "
        "connect-src https:; "
        f"frame-ancestors {ancestors}; "
        "base-uri 'none'"
    )


def _preview_authority(ui_origin: str, preview_port: int) -> str | None:
    parsed = urlsplit(ui_origin)
    if not parsed.hostname:
        return None
    host = parsed.hostname
    authority_host = f"[{host}]" if ":" in host else host
    return f"{authority_host}:{preview_port}"


class _PreviewHandler(BaseHTTPRequestHandler):
    server_version = "c2a-preview"
    sys_version = ""

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        parts = [unquote(part) for part in parsed.path.split("/") if part]
        if len(parts) != 2 or parts[0] != "preview" or not _JOB_ID.fullmatch(parts[1]):
            self.send_error(404)
            return
        file_path = self.server.storage_root / parts[1] / "preview" / "index.html"  # type: ignore[attr-defined]
        try:
            body = file_path.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", self.server.csp)  # type: ignore[attr-defined]
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/preview-live":
            self.send_error(404)
            return
        if (
            self.headers.get("Origin") != self.server.ui_origin  # type: ignore[attr-defined]
            or self.headers.get("Host") != self.server.preview_authority  # type: ignore[attr-defined]
        ):
            self.send_error(403)
            return
        if self.headers.get_content_type() != "text/plain":
            self.send_error(415)
            return
        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.send_error(411)
            return
        from .jobs import MAX_HTML_BYTES, _with_preview_fit

        if content_length < 0 or content_length > MAX_HTML_BYTES:
            self.send_error(413)
            return
        raw = self.rfile.read(content_length)
        if len(raw) != content_length:
            self.send_error(400)
            return
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            self.send_error(400)
            return

        preview_id = uuid.uuid4().hex
        directory = self.server.storage_root / preview_id  # type: ignore[attr-defined]
        preview_dir = directory / "preview"
        preview_dir.mkdir(parents=True, mode=0o700)
        (directory / ".created_at").write_text(str(time.time()), encoding="ascii")
        (preview_dir / "index.html").write_bytes(_with_preview_fit(raw))
        body = json.dumps({"id": preview_id}).encode("utf-8")
        self.send_response(201)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", self.server.ui_origin)  # type: ignore[attr-defined]
        self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.send_error(405)

    def log_message(self, _format: str, *_args: object) -> None:
        return


class PreviewServer:
    def __init__(self, host: str, port: int, storage_root: Path, ui_origin: str) -> None:
        server_type = _IPv6ThreadingHTTPServer if ":" in host else ThreadingHTTPServer
        self.httpd = server_type((host, port), _PreviewHandler)
        self.httpd.daemon_threads = True
        self.httpd.storage_root = Path(storage_root).resolve()  # type: ignore[attr-defined]
        self.httpd.ui_origin = ui_origin  # type: ignore[attr-defined]
        actual_port = int(self.httpd.server_address[1])
        self.httpd.preview_authority = _preview_authority(ui_origin, actual_port)  # type: ignore[attr-defined]
        self.httpd.csp = preview_csp(ui_origin)  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="c2a-preview", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
