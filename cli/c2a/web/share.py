"""Opt-in, single-APK LAN download sessions isolated from the local UI server."""
from __future__ import annotations

import ipaddress
import secrets
import socket
import threading
import time
import unicodedata
from collections import OrderedDict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit

import qrcode
from qrcode.image.svg import SvgPathImage

SESSION_TTL_SECONDS = 10 * 60
FAILURE_WINDOW_SECONDS = 60.0
MAX_FAILURES_PER_WINDOW = 10
# Maximum number of IPs retained in the failure tracker; the least-recently used entry is evicted when full.
MAX_FAILURE_TRACKED_IPS = 1024
SOCKET_TIMEOUT_SECONDS = 30.0
MAX_ACTIVE_CONNECTIONS = 16
DOWNLOAD_PATH = "/download.apk"
_CHUNK_SIZE = 64 * 1024
_ULA_NETWORK = ipaddress.ip_network("fc00::/7")


def eligible_lan_addresses(values: set[str]) -> set[str]:
    """Keep IPv4 and global/ULA IPv6; exclude loopback, link-local and unusable scopes."""
    result: set[str] = set()
    for value in values:
        try:
            address = ipaddress.ip_address(value.split("%", 1)[0])
        except ValueError:
            continue
        if address.is_loopback or address.is_unspecified or address.is_link_local or address.is_multicast:
            continue
        if address.version == 6 and not (address.is_global or address in _ULA_NETWORK):
            continue
        result.add(str(address))
    return result


def sanitized_download_names(app_name: str) -> tuple[str, str]:
    """Return a safe ASCII fallback and UTF-8 filename without controls or path separators."""
    cleaned = "".join(
        char
        for char in str(app_name)
        if char not in "/\\" and unicodedata.category(char) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
    ).strip()
    if not cleaned or cleaned in {".", ".."}:
        cleaned = "c2a-app"
    utf8_name = f"{cleaned}.apk"
    ascii_stem = unicodedata.normalize("NFKD", cleaned).encode("ascii", "ignore").decode("ascii")
    ascii_stem = "".join(char if char.isalnum() or char in " ._-" else "_" for char in ascii_stem).strip(" .")
    if not ascii_stem or ascii_stem in {".", ".."}:
        ascii_stem = "download"
    ascii_name = f"{ascii_stem[:120]}.apk"
    return ascii_name, utf8_name


def content_disposition(app_name: str) -> str:
    ascii_name, utf8_name = sanitized_download_names(app_name)
    encoded = quote(utf8_name, safe="!#$&+-.^_`|~")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def make_download_url(address: str, port: int, token: str) -> str:
    ip = ipaddress.ip_address(address)
    host = f"[{ip.compressed}]" if ip.version == 6 else ip.compressed
    return f"http://{host}:{port}{DOWNLOAD_PATH}?token={quote(token, safe='')}"


def make_qr_svg(url: str) -> str:
    """Render an SVG QR locally; no remote QR service is contacted."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.make_image(image_factory=SvgPathImage).to_string(encoding="unicode")


class _BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Bound request threads so idle LAN clients cannot exhaust the process."""

    def __init__(self, *args, **kwargs) -> None:
        self._connection_slots = threading.BoundedSemaphore(MAX_ACTIVE_CONNECTIONS)
        super().__init__(*args, **kwargs)

    def process_request(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        if not self._connection_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._connection_slots.release()
            raise

    def process_request_thread(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._connection_slots.release()


class _DualStackHTTPServer(_BoundedThreadingHTTPServer):
    address_family = socket.AF_INET6
    daemon_threads = True
    allow_reuse_address = False


class _IPv4HTTPServer(_BoundedThreadingHTTPServer):
    address_family = socket.AF_INET
    daemon_threads = True
    allow_reuse_address = False


class LANShareSession:
    """A temporary HTTP listener serving exactly one APK from one random query token."""

    def __init__(
        self,
        apk_path: Path,
        app_name: str,
        addresses: set[str],
        preferred_ip: str | None,
        *,
        ttl_seconds: float = SESSION_TTL_SECONDS,
    ) -> None:
        self.apk_path = Path(apk_path).resolve(strict=True)
        if not self.apk_path.is_file():
            raise FileNotFoundError(self.apk_path)
        self.app_name = app_name
        self.token = secrets.token_urlsafe(32)
        self.share_id = secrets.token_urlsafe(18)
        self.expires_at = time.monotonic() + ttl_seconds
        self._lock = threading.RLock()
        self._closed = False
        self._consumed = False
        self._active_get = False
        self._failures: OrderedDict[str, deque[float]] = OrderedDict()
        self._addresses = eligible_lan_addresses(addresses)
        if not self._addresses:
            raise ValueError("No eligible LAN addresses were found.")

        self.httpd, ipv6_available = self._create_http_server()
        if not ipv6_available:
            self._addresses = {address for address in self._addresses if ipaddress.ip_address(address).version == 4}
        if not self._addresses:
            self.httpd.server_close()
            raise OSError("No eligible address matches the available listener.")
        self.port = int(self.httpd.server_address[1])
        self.preferred_ip = preferred_ip if preferred_ip in self._addresses else None
        if self.preferred_ip is None:
            self.preferred_ip = min(
                self._addresses,
                key=lambda item: (ipaddress.ip_address(item).version != 4, item),
            )
        self._handler = self._make_handler()
        self.httpd.RequestHandlerClass = self._handler
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="c2a-lan-download", daemon=True)
        self._thread.start()
        self._expiry_timer = threading.Timer(ttl_seconds, self.close)
        self._expiry_timer.daemon = True
        self._expiry_timer.start()

    @staticmethod
    def _create_http_server() -> tuple[ThreadingHTTPServer, bool]:
        """Ask the OS for an ephemeral dual-stack port, falling back to IPv4 only."""
        server: ThreadingHTTPServer | None = None
        try:
            server = _DualStackHTTPServer(("::", 0), BaseHTTPRequestHandler, bind_and_activate=False)
            server.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            if server.socket.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) != 0:
                raise OSError("The IPv6 socket is not dual-stack.")
            server.server_bind()
            server.server_activate()
            return server, True
        except OSError:
            if server is not None:
                server.server_close()
        server = _IPv4HTTPServer(("0.0.0.0", 0), BaseHTTPRequestHandler, bind_and_activate=False)
        server.server_bind()
        server.server_activate()
        return server, False

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        session = self

        class DownloadHandler(BaseHTTPRequestHandler):
            server_version = "c2a-download"
            sys_version = ""

            def setup(self) -> None:
                self.request.settimeout(SOCKET_TIMEOUT_SECONDS)
                super().setup()

            def log_message(self, _format: str, *_args: object) -> None:
                # Never emit the request target: it contains the bearer query token.
                return

            def log_request(self, _code: int | str = "-", _size: int | str = "-") -> None:
                return

            def log_error(self, _format: str, *_args: object) -> None:
                # Keep request targets out of error logs as well.
                return

            def send_error(
                self,
                _code: int,
                _message: str | None = None,
                _explain: str | None = None,
            ) -> None:
                # BaseHTTPRequestHandler otherwise emits a 501 HTML page for unknown verbs.
                self._send_empty(404)

            def _send_empty(self, status: int) -> None:
                self.close_connection = True
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()

            def _token_from_target(self) -> str | None:
                try:
                    parsed = urlsplit(self.path)
                    pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
                except ValueError:
                    return None
                if parsed.path != DOWNLOAD_PATH or len(pairs) != 1 or pairs[0][0] != "token":
                    return None
                token = pairs[0][1]
                return token if 1 <= len(token) <= 256 else None

            def _request_ip(self) -> str:
                raw = str(self.client_address[0])
                try:
                    address = ipaddress.ip_address(raw.split("%", 1)[0])
                    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                        return str(address.ipv4_mapped)
                    return str(address)
                except ValueError:
                    return raw

            def _headers(self, size: int) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.android.package-archive")
                self.send_header("Content-Length", str(size))
                self.send_header("Content-Disposition", content_disposition(session.app_name))
                self.send_header("Accept-Ranges", "none")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True

            def _authorized(self, *, get: bool) -> tuple[bool, int]:
                supplied = self._token_from_target()
                client_ip = self._request_ip()
                now = time.monotonic()
                with session._lock:
                    if session._is_rate_limited_locked(client_ip, now):
                        return False, 0
                    valid = (
                        supplied is not None
                        and not session._closed
                        and now < session.expires_at
                        and not session._consumed
                        and secrets.compare_digest(supplied, session.token)
                    )
                    if valid and get and session._active_get:
                        valid = False
                    if not valid:
                        session._record_failure_locked(client_ip, now)
                        return False, 0
                    try:
                        size = session.apk_path.stat().st_size
                    except OSError:
                        return False, 0
                    if get:
                        session._active_get = True
                    return True, size

            def do_HEAD(self) -> None:
                valid, size = self._authorized(get=False)
                if not valid:
                    self._send_empty(404)
                    return
                self._headers(size)

            def do_GET(self) -> None:
                valid, expected_size = self._authorized(get=True)
                if not valid:
                    self._send_empty(404)
                    return
                sent = 0
                complete = False
                try:
                    with session.apk_path.open("rb") as stream:
                        size = session.apk_path.stat().st_size
                        if size != expected_size:
                            self._send_empty(404)
                            return
                        self._headers(size)
                        while True:
                            chunk = stream.read(_CHUNK_SIZE)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            sent += len(chunk)
                        self.wfile.flush()
                        complete = sent == size
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    complete = False
                finally:
                    session._finish_get(complete)

            def do_POST(self) -> None:
                self._send_empty(404)

            def do_PUT(self) -> None:
                self._send_empty(404)

            def do_DELETE(self) -> None:
                self._send_empty(404)

            def do_OPTIONS(self) -> None:
                self._send_empty(404)

        return DownloadHandler

    def _failure_attempts_locked(self, client_ip: str, now: float) -> deque[float]:
        for tracked_ip, tracked_attempts in list(self._failures.items()):
            # Compare expiration deadlines directly; subtracting the window can round the boundary down.
            while tracked_attempts and tracked_attempts[0] + FAILURE_WINDOW_SECONDS <= now:
                tracked_attempts.popleft()
            if not tracked_attempts:
                del self._failures[tracked_ip]
        attempts = self._failures.get(client_ip)
        if attempts is None:
            if len(self._failures) >= MAX_FAILURE_TRACKED_IPS:
                self._failures.popitem(last=False)
            attempts = deque()
            self._failures[client_ip] = attempts
        else:
            self._failures.move_to_end(client_ip)
        return attempts

    def _is_rate_limited_locked(self, client_ip: str, now: float) -> bool:
        attempts = self._failure_attempts_locked(client_ip, now)
        return len(attempts) >= MAX_FAILURES_PER_WINDOW

    def _record_failure_locked(self, client_ip: str, now: float) -> bool:
        attempts = self._failure_attempts_locked(client_ip, now)
        if len(attempts) >= MAX_FAILURES_PER_WINDOW:
            return False
        attempts.append(now)
        return True

    def _finish_get(self, complete: bool) -> None:
        with self._lock:
            if complete:
                self._consumed = True
            self._active_get = False

    @property
    def is_active(self) -> bool:
        with self._lock:
            return not self._closed and time.monotonic() < self.expires_at

    @property
    def addresses(self) -> list[str]:
        return sorted(self._addresses)

    def qr_for(self, address: str) -> tuple[str, str]:
        with self._lock:
            if self._closed or time.monotonic() >= self.expires_at or address not in self._addresses:
                raise ValueError("The selected address is not available in this share session.")
            url = make_download_url(address, self.port, self.token)
        return url, make_qr_svg(url)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            timer = getattr(self, "_expiry_timer", None)
            if timer is not None and timer is not threading.current_thread():
                timer.cancel()
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
