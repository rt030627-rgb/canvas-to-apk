"""Text-only static preview server on a separate origin from the API/UI."""
from __future__ import annotations

import ipaddress
import json
import re
import secrets
import socket
import threading
import time
import uuid
from collections.abc import Iterable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
_SESSION_COOKIE = "c2a_sess"
_MAX_LIVE_BYTES = 30 * 1024 * 1024
_MAX_LIVE_REQUESTS = 120
_LIVE_WINDOW_SECONDS = 60.0
_MAX_STORED_BYTES = 256 * 1024 * 1024


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower().strip("[]")
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


class _IPv6ThreadingHTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def ui_origin_from_host(host: str, port: int) -> str:
    normalized = host.strip().lower()
    if normalized.startswith("[") and normalized.endswith("]"):
        authority_host = normalized
    elif ":" in normalized:
        authority_host = f"[{normalized}]"
    else:
        authority_host = normalized
    return f"http://{authority_host}:{port}"


def preview_csp(ui_origin: str | Iterable[str]) -> str:
    origins = [ui_origin] if isinstance(ui_origin, str) else sorted(set(ui_origin))
    valid_origins: list[str] = []
    for origin in origins:
        parsed = urlsplit(origin)
        try:
            valid_port = parsed.port
        except ValueError:
            continue
        if (
            parsed.scheme == "http"
            and bool(parsed.hostname)
            and valid_port is not None
            and parsed.path == ""
            and not parsed.query
            and not parsed.fragment
            and parsed.username is None
            and parsed.password is None
        ):
            # c2a serve and the desktop sidecar bind IPv4 loopback only; IPv6 loopback
            # is unsupported and must not be advertised as an embedding ancestor.
            if parsed.hostname.lower() == "::1":
                continue
            valid_origins.append(origin)
    ancestors = " ".join(sorted(set(valid_origins))) or "'none'"
    return (
        "default-src 'none'; script-src 'unsafe-inline' https:; "
        "style-src 'unsafe-inline' https:; img-src * data: blob:; "
        "font-src https: data:; connect-src https:; "
        f"frame-ancestors {ancestors}; base-uri 'none'"
    )


def _canonical_host(value: str, default_port: int | None = None) -> str | None:
    """Return a normalized host authority, rejecting ambiguous Host values."""
    value = value.strip().lower()
    if not value or "@" in value or any(ch in value for ch in "\r\n/\\"):
        return None
    if value.startswith("["):
        close = value.find("]")
        if close < 0:
            return None
        host = value[1:close]
        rest = value[close + 1:]
        if not rest.startswith(":") or not rest[1:].isdigit():
            return None
        try:
            port = int(rest[1:])
        except ValueError:
            return None
        authority = f"[{host}]:{port}"
    else:
        if value.count(":") != 1:
            return None
        host, port_text = value.rsplit(":", 1)
        if not host or not port_text.isdigit():
            return None
        try:
            port = int(port_text)
        except ValueError:
            return None
        authority = f"{host}:{port}"
    if not 1 <= port <= 65535:
        return None
    return authority


def _stored_preview_bytes(root: Path) -> int:
    total = 0
    try:
        paths = root.glob("*/preview/index.html")
        for path in paths:
            try:
                if path.is_file():
                    total += path.stat().st_size
            except OSError:
                continue
    except OSError:
        return 0
    return total


def _canonical_origin(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "http"
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
        port = parsed.port or 80
    except ValueError:
        return None
    host = parsed.hostname.lower()
    authority_host = f"[{host}]" if ":" in host else host
    return f"http://{authority_host}:{port}"


def _preview_authority(host: str, preview_port: int) -> str:
    normalized = host.strip().lower().strip("[]")
    return f"[{normalized}]:{preview_port}" if ":" in normalized else f"{normalized}:{preview_port}"


class _PreviewHandler(BaseHTTPRequestHandler):
    server_version = "c2a-preview"
    sys_version = ""

    def _authorized(self, *, require_origin: bool = False) -> bool:
        authority = _canonical_host(self.headers.get("Host", ""))
        allowed = self.server.allowed_hosts  # type: ignore[attr-defined]
        if authority is None or authority not in allowed:
            return False
        origin = self.headers.get("Origin")
        if require_origin and _canonical_origin(origin or "") not in self.server.allowed_origins:  # type: ignore[attr-defined]
            return False
        # A session cookie is mandatory for every route, including direct callers.
        session_id = self.server.session_id  # type: ignore[attr-defined]
        if not isinstance(session_id, str) or not session_id:
            return False
        cookie = self.headers.get("Cookie", "")
        cookie_ok = any(
            part.strip().startswith(f"{_SESSION_COOKIE}=")
            and secrets.compare_digest(part.strip().split("=", 1)[1], session_id)
            for part in cookie.split(";")
        )
        return cookie_ok

    def _send_simple(self, status: int, detail: str) -> None:
        body = json.dumps({"error": detail}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if not self._authorized():
            self._send_simple(403, "forbidden")
            return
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
        if not self._authorized(require_origin=True):
            self._send_simple(403, "forbidden")
            return
        if self.headers.get_content_type() != "text/plain":
            self._send_simple(415, "content type")
            return
        now = time.monotonic()
        session_id = self.server.session_id  # type: ignore[attr-defined]
        with self.server.quota_lock:  # type: ignore[attr-defined]
            quotas = self.server.quota  # type: ignore[attr-defined]
            stamps = [stamp for stamp in quotas.get(session_id, []) if now - stamp < _LIVE_WINDOW_SECONDS]
            if len(stamps) >= _MAX_LIVE_REQUESTS:
                self._send_simple(429, "preview quota")
                return
            stamps.append(now)
            quotas[session_id] = stamps
        try:
            declared = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            declared = -1
        if declared > _MAX_LIVE_BYTES:
            self._send_simple(413, "request too large")
            return
        raw = bytearray()
        if declared >= 0:
            raw.extend(self.rfile.read(declared))
        elif self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            # BaseHTTPRequestHandler does not decode chunked bodies. Decode
            # each framing line ourselves and enforce the limit per chunk.
            while True:
                line = self.rfile.readline(128)
                try:
                    size = int(line.split(b";", 1)[0].strip(), 16)
                except (ValueError, IndexError):
                    self._send_simple(400, "invalid chunked body")
                    return
                if size < 0:
                    self._send_simple(400, "invalid chunked body")
                    return
                if size == 0:
                    self.rfile.readline(2)
                    break
                if len(raw) + size > _MAX_LIVE_BYTES:
                    self._send_simple(413, "request too large")
                    return
                raw.extend(self.rfile.read(size))
                if self.rfile.read(2) != b"\r\n":
                    self._send_simple(400, "invalid chunked body")
                    return
        else:
            self._send_simple(411, "content length required")
            return
        if len(raw) > _MAX_LIVE_BYTES:
            self._send_simple(413, "request too large")
            return
        try:
            bytes(raw).decode("utf-8")
        except UnicodeDecodeError:
            self._send_simple(400, "utf-8")
            return
        from .jobs import _with_preview_fit
        preview_id = uuid.uuid4().hex
        directory = self.server.storage_root / preview_id  # type: ignore[attr-defined]
        preview_dir = directory / "preview"
        stored_html = _with_preview_fit(bytes(raw))
        with self.server.storage_lock:  # type: ignore[attr-defined]
            storage_root = self.server.storage_root  # type: ignore[attr-defined]
            if _stored_preview_bytes(storage_root) + len(stored_html) > _MAX_STORED_BYTES:
                self._send_simple(413, "preview storage quota")
                return
            try:
                preview_dir.mkdir(parents=True, mode=0o700)
                (directory / ".created_at").write_text(str(time.time()), encoding="ascii")
                (preview_dir / "index.html").write_bytes(stored_html)
            except OSError:
                import shutil

                shutil.rmtree(directory, ignore_errors=True)
                self._send_simple(500, "storage")
                return
        body = json.dumps({"id": preview_id}).encode("utf-8")
        self.send_response(201)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", ""))
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.send_error(405)

    def log_message(self, _format: str, *_args: object) -> None:
        return


class PreviewServer:
    def __init__(
        self, host: str, port: int, storage_root: Path, ui_origin: str,
        allowed_hosts: set[str] | None = None, session_id: str | None = None,
    ) -> None:
        if not _is_loopback_host(host):
            raise ValueError("PreviewServer must bind to a loopback host")
        ui_host = urlsplit(ui_origin).hostname or ""
        if not _is_loopback_host(ui_host):
            raise ValueError("PreviewServer requires a loopback UI origin")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("PreviewServer requires a non-empty session_id")
        server_type = _IPv6ThreadingHTTPServer if ":" in host else ThreadingHTTPServer
        self.httpd = server_type((host, port), _PreviewHandler)
        self.httpd.daemon_threads = True
        self.httpd.storage_root = Path(storage_root).resolve()  # type: ignore[attr-defined]
        self.httpd.ui_origin = ui_origin  # type: ignore[attr-defined]
        actual_port = int(self.httpd.server_address[1])
        if allowed_hosts is None:
            # Compatibility for direct loopback users; production passes the
            # validated UI allowlist from create_app.
            ui_host = urlsplit(ui_origin).hostname or host
            ui_origins = {_canonical_origin(ui_origin)} - {None}
            preview_authorities = {_preview_authority(ui_host, actual_port)}
            if host.strip().lower() not in {"0.0.0.0", "::"}:
                preview_authorities.add(_preview_authority(host, actual_port))
        else:
            ui_authorities = {
                canonical
                for item in allowed_hosts
                if (canonical := _canonical_host(item)) is not None
            }
            ui_origins = {f"http://{authority}" for authority in ui_authorities}
            preview_authorities = set()
            for authority in ui_authorities:
                if authority.startswith("["):
                    host_authority = authority[: authority.find("]") + 1]
                else:
                    host_authority = authority.rsplit(":", 1)[0]
                preview_authorities.add(f"{host_authority}:{actual_port}")
        derived = preview_authorities
        self.httpd.allowed_hosts = derived  # type: ignore[attr-defined]
        self.httpd.allowed_origins = ui_origins  # type: ignore[attr-defined]
        self.httpd.session_id = session_id  # type: ignore[attr-defined]
        self.httpd.preview_authority = _preview_authority(host, actual_port)  # type: ignore[attr-defined]
        self.httpd.csp = preview_csp(ui_origins)  # type: ignore[attr-defined]
        self.httpd.storage_lock = threading.Lock()  # type: ignore[attr-defined]
        self.httpd.quota_lock = threading.Lock()  # type: ignore[attr-defined]
        self.httpd.quota = {}  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="c2a-preview", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
