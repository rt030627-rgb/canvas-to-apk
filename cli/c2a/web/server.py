"""FastAPI app for c2a's local web UI and authenticated API."""
from __future__ import annotations

import ipaddress
import json
import secrets
import socket
import struct
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .. import __version__
from .. import adb as adb_module
from .. import analyze as analyze_module
from .. import build as build_module
from .. import metadata as metadata_module
from .. import profiles as profiles_module
from .. import project as project_module
from .. import toolchain as toolchain_module
from ..errors import C2AError
from ..i18n import (
    get_language,
    reset_language,
    set_language,
    translate,
    write_persisted_language,
)
from ..paths import template_apk
from ..state import read_ui_scale_setting, write_ui_scale_setting
from .desktop_jobs import DesktopJobManager
from .guide import guide_payload, template_apk_metadata
from .guide import image_path as guide_image_path
from .jobs import MAX_HTML_BYTES, JobManager, report_summary
from .share import LANShareSession, eligible_lan_addresses

SESSION_COOKIE = "c2a_sess"
STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_ICON_BYTES = 8 * 1024 * 1024
MAX_REQUEST_BYTES = project_module.MAX_TOTAL_BYTES + MAX_ICON_BYTES + 2 * 1024 * 1024
MAX_DESKTOP_REQUEST_BYTES = project_module.MAX_TOTAL_BYTES + MAX_ICON_BYTES + 2 * 1024 * 1024


_ALLOWED_OPTIONS = {
    "slug",
    "profile_id",
    "fresh_package",
    "package_salt",
    "bg",
    "fg",
    "emoji",
    "glyph",
    "orientation",
    "safe",
    "zoom",
    "dark",
    "selectable",
    "select_scope",
    "jsx",
    "transpiler",
    "strict_jsx",
    "allow_multifile",
    "version_name",
    "react",
    "react_version",
    "icon_fit",
    "no_backup",
    "strict",
    "strict_runtime",
    "strict_imports",
    "keep_screen_on",
    "media_autoplay",
    "virtual_dpad",
    "explicit_option_keys",
    "version_code",
    "offline_bundle",
    "font_failure_policy",
}


def lan_ips() -> set[str]:
    candidates: set[str] = set()
    virtual_prefixes = ("docker", "br-", "veth", "virbr", "cni", "podman", "lxc", "tailscale", "zt")
    try:
        candidates.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, type=socket.SOCK_STREAM):
            candidates.add(info[4][0].split("%", 1)[0])
    except OSError:
        pass
    if sys.platform.startswith("linux"):
        try:
            import fcntl

            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                for _index, interface in socket.if_nameindex():
                    if interface.lower().startswith(virtual_prefixes):
                        continue
                    request = struct.pack("256s", interface.encode("utf-8")[:15])
                    response = fcntl.ioctl(probe.fileno(), 0x8915, request)
                    candidates.add(socket.inet_ntoa(response[20:24]))
            interface_file = Path("/proc/net/if_inet6")
            if interface_file.is_file():
                for line in interface_file.read_text(encoding="ascii").splitlines():
                    address_hex, _index, _prefix, scope, _flags, _interface = line.split()
                    address = ipaddress.IPv6Address(bytes.fromhex(address_hex))
                    if scope in {"00", "20"}:
                        candidates.add(str(address))
        except (OSError, ValueError, ImportError):
            pass
    # A UDP route probe discovers the active local address on systems whose
    # hostname does not enumerate all adapters. Binding below rejects DNS-only
    # answers that do not actually belong to this machine.
    for family, destination in (
        (socket.AF_INET, ("198.51.100.1", 9)),
        (socket.AF_INET6, ("2001:db8::1", 9)),
    ):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as probe:
                probe.connect(destination)
                candidates.add(probe.getsockname()[0].split("%", 1)[0])
        except OSError:
            pass
    ips: set[str] = set()
    for candidate in candidates:
        try:
            address = ipaddress.ip_address(candidate.split("%", 1)[0])
        except ValueError:
            continue
        if address.is_loopback or address.is_unspecified or address.is_link_local or address.is_multicast:
            continue
        family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
        bind_address = (str(address), 0, 0, 0) if family == socket.AF_INET6 else (str(address), 0)
        try:
            with socket.socket(family, socket.SOCK_STREAM) as probe:
                probe.bind(bind_address)
        except OSError:
            continue
        ips.add(str(address))
    return ips


def preferred_lan_ip(addresses: set[str], *, version: int | None = None) -> str | None:
    """Pick a LAN-facing address, preferring the active route over private bridges."""
    parsed: dict[str, ipaddress.IPv4Address | ipaddress.IPv6Address] = {}
    for value in addresses:
        try:
            address = ipaddress.ip_address(value.split("%", 1)[0])
        except ValueError:
            continue
        if version is None or address.version == version:
            parsed[str(address)] = address
    if not parsed:
        return None

    family_destinations = {
        4: (socket.AF_INET, ("198.51.100.1", 9)),
        6: (socket.AF_INET6, ("2001:db8::1", 9)),
    }
    versions = (version,) if version in family_destinations else (4, 6)
    for candidate_version in versions:
        family, destination = family_destinations[candidate_version]
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as probe:
                probe.connect(destination)
                route_address = probe.getsockname()[0].split("%", 1)[0]
            if route_address in parsed:
                return route_address
        except OSError:
            continue

    private_networks = (
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
        ipaddress.ip_network("192.168.0.0/16"),
    )

    def priority(item: tuple[str, ipaddress.IPv4Address | ipaddress.IPv6Address]) -> tuple[int, int, str]:
        text, address = item
        private = isinstance(address, ipaddress.IPv4Address) and any(address in network for network in private_networks)
        return (0 if private else 1, 0 if address.version == 4 else 1, text)

    return min(parsed.items(), key=priority)[0]


def build_allowed_hosts(host: str, port: int) -> set[str]:
    """Build Host allow-list from the actual bind address and port (R6)."""
    hosts = {"localhost", "127.0.0.1", "[::1]"}
    normalized = host.strip().lower()
    if normalized in {"0.0.0.0", "::"}:
        hosts.update(f"[{ip}]" if ":" in ip else ip for ip in lan_ips())
    elif normalized not in {"127.0.0.1", "::1", "localhost"}:
        hosts.add(f"[{normalized}]" if ":" in normalized and not normalized.startswith("[") else normalized)
    return {f"{item}:{port}" for item in hosts}


def is_loopback_host(host: str) -> bool:
    """Return whether a literal or localhost name resolves only to loopback."""
    normalized = host.strip().lower().strip("[]")
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _error(code: str, detail: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": code, "detail": translate(detail)}, status_code=status_code)


def _options_from_payload(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise C2AError("E0104", "Options must be a JSON object.", "Check the values in the options panel.")
    unexpected = set(value) - _ALLOWED_OPTIONS
    if unexpected:
        raise C2AError("E0104", f"Unsupported options: {', '.join(sorted(unexpected))}", "Specify only P1 build options.")
    options = dict(value)
    if "explicit_option_keys" in options:
        keys = options["explicit_option_keys"]
        if not isinstance(keys, list) or not all(isinstance(item, str) for item in keys):
            raise C2AError("E0104", "explicit_option_keys must be an array of strings.", "Check the option values.")
        unknown_keys = set(keys) - build_module.PROFILE_OPTION_KEYS
        if unknown_keys:
            raise C2AError("E0104", f"Unsupported explicit profile options: {', '.join(sorted(unknown_keys))}", "Check the option values.")
        options["explicit_option_keys"] = frozenset(keys)
    if "select_scope" in options:
        if not isinstance(options["select_scope"], list) or not all(isinstance(item, str) for item in options["select_scope"]):
            raise C2AError("E0104", "select_scope must be an array of strings.", "Check the option values.")
        options["select_scope"] = tuple(options["select_scope"])
    for key in ("keep_screen_on", "media_autoplay", "virtual_dpad", "offline_bundle"):
        if key in options and type(options[key]) is not bool:
            raise C2AError("E0104", f"{key} must be a boolean.", "Check the option values.")
    if "font_failure_policy" in options and (
        not isinstance(options["font_failure_policy"], str)
        or options["font_failure_policy"] not in {"strict", "warn-fallback"}
    ):
        raise C2AError("E0104", "font_failure_policy must be strict or warn-fallback.", "Choose a supported Google Fonts failure policy.")
    if "version_code" in options and (
        isinstance(options["version_code"], bool)
        or not isinstance(options["version_code"], int)
        or not 1 <= options["version_code"] <= adb_module.MAX_ANDROID_VERSION_CODE
    ):
        raise C2AError("E0104", "version_code must be an integer from 1 to 2100000000.", "Specify a positive Android versionCode.")
    return options


def _validate_icon_sources(options: dict[str, Any], *, icon_uploaded: bool) -> None:
    sources = [name for name in ("emoji", "glyph") if options.get(name) is not None]
    if icon_uploaded:
        sources.append("icon")
    if len(sources) > 1:
        raise C2AError(
            "E0104",
            "Choose only one icon input: a file, emoji, or glyph.",
            "Specify only one of an icon file, emoji, or glyph.",
        )


class _HTMLBodyTooLarge(Exception):
    pass


class _JSONHTMLSizeGuard:
    """Count decoded UTF-8 bytes in the top-level JSON `html` string as it streams."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.size = 0
        self.depth = 0
        self.root_kind: str | None = None
        self.expect_key = False
        self.pending_html_key = False
        self.html_value = False
        self.in_string = False
        self.string_role = ""
        self.key_raw = bytearray()
        self.escape = False
        self.unicode_left = 0
        self.unicode_value = 0
        self.pending_high_surrogate = False

    def _add(self, size: int) -> None:
        self.size += size
        if self.size > self.limit:
            raise _HTMLBodyTooLarge

    def _add_codepoint(self, value: int) -> None:
        if 0xD800 <= value <= 0xDBFF:
            self.pending_high_surrogate = True
        elif 0xDC00 <= value <= 0xDFFF:
            if self.pending_high_surrogate:
                self._add(4)
                self.pending_high_surrogate = False
        else:
            self.pending_high_surrogate = False
            self._add(1 if value <= 0x7F else 2 if value <= 0x7FF else 3)

    def feed(self, chunk: bytes) -> None:
        for byte in chunk:
            if self.in_string:
                if byte == 0x22 and not self.escape and self.unicode_left == 0:
                    role = self.string_role
                    self.in_string = False
                    self.string_role = ""
                    if role == "key":
                        try:
                            key = json.loads(b'"' + bytes(self.key_raw) + b'"')
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            key = None
                        self.pending_html_key = key == "html"
                        self.key_raw.clear()
                    continue
                if self.string_role == "key" and len(self.key_raw) < 256:
                    self.key_raw.append(byte)
                if self.unicode_left:
                    digit = chr(byte)
                    if digit not in "0123456789abcdefABCDEF":
                        self.unicode_left = 0
                        self.pending_high_surrogate = False
                        continue
                    self.unicode_value = (self.unicode_value << 4) | int(digit, 16)
                    self.unicode_left -= 1
                    if self.unicode_left == 0 and self.string_role == "html":
                        self._add_codepoint(self.unicode_value)
                    continue
                if self.escape:
                    self.escape = False
                    if byte == 0x75:
                        self.unicode_left = 4
                        self.unicode_value = 0
                    elif self.string_role == "html":
                        self._add(1)
                    continue
                if byte == 0x5C:
                    self.escape = True
                elif self.string_role == "html":
                    self._add(1)
                continue

            if byte in (0x20, 0x09, 0x0A, 0x0D):
                continue
            if self.depth == 0 and self.root_kind is None:
                if byte == 0x7B:
                    self.root_kind = "object"
                    self.depth = 1
                    self.expect_key = True
                elif byte == 0x5B:
                    self.root_kind = "array"
                    self.depth = 1
                continue
            if byte == 0x22 and self.depth == 1 and self.root_kind == "object":
                if self.expect_key:
                    self.in_string = True
                    self.string_role = "key"
                    self.key_raw.clear()
                    self.expect_key = False
                elif self.html_value:
                    self.in_string = True
                    self.string_role = "html"
                    self.html_value = False
                    self.pending_high_surrogate = False
                else:
                    self.in_string = True
                    self.string_role = "other"
                continue
            if byte in (0x7B, 0x5B):
                if self.depth == 1:
                    self.html_value = False
                self.depth += 1
            elif byte in (0x7D, 0x5D):
                self.depth = max(0, self.depth - 1)
                if self.depth == 1:
                    self.html_value = False
            elif self.depth == 1 and self.root_kind == "object" and byte == 0x3A:
                self.html_value = self.pending_html_key
                self.pending_html_key = False
            elif self.depth == 1 and self.root_kind == "object" and byte == 0x2C:
                self.expect_key = True
                self.pending_html_key = False
                self.html_value = False
            elif self.depth == 1 and self.html_value:
                self.html_value = False


def _multipart_html_parser(content_type: str):
    """Return a multipart parser that counts HTML form/file parts while streaming."""
    try:
        from python_multipart import MultipartParser
        from python_multipart.exceptions import FormParserError
        from python_multipart.multipart import parse_options_header

        _media_type, params = parse_options_header(content_type)
        boundary = params.get(b"boundary")
        if not boundary:
            return None
    except ImportError:
        return None
    except (TypeError, ValueError):
        return None

    state: dict[str, object] = {
        "header_name": bytearray(),
        "header_value": bytearray(),
        "headers": {},
        "part_limit": 0,
        "part_size": 0,
        "project_part": False,
        "project_total": 0,
    }

    def on_part_begin() -> None:
        state["headers"] = {}
        state["part_limit"] = 0
        state["part_size"] = 0
        state["project_part"] = False

    def on_header_field(data: bytes, start: int, end: int) -> None:
        name = state["header_name"]
        assert isinstance(name, bytearray)
        name.extend(data[start:end])

    def on_header_value(data: bytes, start: int, end: int) -> None:
        value = state["header_value"]
        assert isinstance(value, bytearray)
        value.extend(data[start:end])

    def on_header_end() -> None:
        name = state["header_name"]
        value = state["header_value"]
        headers = state["headers"]
        assert isinstance(name, bytearray) and isinstance(value, bytearray) and isinstance(headers, dict)
        if name:
            headers[bytes(name).lower()] = bytes(value)
        name.clear()
        value.clear()

    def on_headers_finished() -> None:
        headers = state["headers"]
        assert isinstance(headers, dict)
        _disposition, options = parse_options_header(headers.get(b"content-disposition", b""))
        field_name = options.get(b"name")
        limits = {
            b"file": MAX_HTML_BYTES,
            b"html": MAX_HTML_BYTES,
            b"project_file": project_module.MAX_FILE_BYTES,
            b"project_zip": project_module.MAX_ZIP_BYTES,
        }
        state["part_limit"] = limits.get(field_name, 0)
        state["project_part"] = field_name == b"project_file"

    def on_part_data(data: bytes, start: int, end: int) -> None:
        limit = int(state["part_limit"])
        if not limit:
            return
        size = int(state["part_size"]) + end - start
        state["part_size"] = size
        if size > limit:
            raise _HTMLBodyTooLarge
        if state["project_part"]:
            project_total = int(state["project_total"]) + end - start
            state["project_total"] = project_total
            if project_total > project_module.MAX_TOTAL_BYTES:
                raise _HTMLBodyTooLarge

    callbacks = {
        "on_part_begin": on_part_begin,
        "on_header_field": on_header_field,
        "on_header_value": on_header_value,
        "on_header_end": on_header_end,
        "on_headers_finished": on_headers_finished,
        "on_part_data": on_part_data,
    }
    parser = MultipartParser(boundary, callbacks, max_size=MAX_REQUEST_BYTES)
    parser.body_error_type = FormParserError
    return parser


async def _read_uploaded_project(form: Any, *, allow_unselected: bool):
    """Read and validate the UI's project_zip/project_file multipart contract."""
    entry_value = form.get("entry")
    if entry_value is not None and not isinstance(entry_value, str):
        raise C2AError("E0104", "The entry path is invalid.", "Select an HTML entry from the project list.")
    entry = entry_value.strip() or None if isinstance(entry_value, str) else None
    zip_upload = form.get("project_zip")
    folder_uploads = form.getlist("project_file")
    if zip_upload is not None and folder_uploads:
        raise C2AError("E0104", "Choose one project input type.", "Upload either a folder or a ZIP project.")
    if zip_upload is not None:
        filename = str(getattr(zip_upload, "filename", "") or "")
        if Path(filename).suffix.lower() != ".zip":
            raise C2AError("E0104", "The project archive must be a ZIP file.", "Select a .zip project archive.")
        zip_bytes = await zip_upload.read(project_module.MAX_ZIP_BYTES + 1)
        if len(zip_bytes) > project_module.MAX_ZIP_BYTES:
            raise C2AError("E0703", "The ZIP project exceeds 50MB.", "Upload a ZIP project no larger than 50MB.")
        data = project_module.project_from_zip_bytes(zip_bytes, entry, allow_unselected=allow_unselected)
        return data, None, zip_bytes
    if folder_uploads:
        uploaded: dict[str, bytes] = {}
        seen_names: set[str] = set()
        for upload in folder_uploads:
            filename = str(getattr(upload, "filename", "") or "")
            if not filename:
                raise C2AError("E0104", "A folder upload is missing its relative path.", "Select the project folder again.")
            if filename.casefold() in seen_names:
                raise C2AError("E0104", "The folder upload contains duplicate paths.", "Keep only one file at each project-relative path.")
            seen_names.add(filename.casefold())
            contents = await upload.read(project_module.MAX_FILE_BYTES + 1)
            if len(contents) > project_module.MAX_FILE_BYTES:
                raise C2AError("E0703", "A project file exceeds 30MB.", "Reduce each project file to 30MB or less.")
            uploaded[filename] = contents
        data = project_module.project_from_files(uploaded, entry, allow_unselected=allow_unselected)
        return data, uploaded, None
    return None


def _ui_csp(host: str, preview_port: int = 8788) -> str:
    authority_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    preview_origin = f"http://{authority_host}:{preview_port}"
    return (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        f"connect-src 'self' {preview_origin}; "
        f"frame-src {preview_origin}; "
        "frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )


def create_app(
    *,
    host: str = "127.0.0.1",
    port: int = 8787,
    preview_port: int = 8788,
    token: str | None = None,
    storage_root: Path | None = None,
    job_manager: JobManager | None = None,
    desktop_job_manager: DesktopJobManager | None = None,
    language_override: str | None = None,
) -> FastAPI:
    if not is_loopback_host(host):
        raise C2AError(
            "E0001",
            "The c2a UI, API, and preview server must use a loopback host.",
            "Use --host 127.0.0.1. LAN sharing uses a separate temporary download listener.",
        )
    app = FastAPI(title="c2a local web", docs_url=None, redoc_url=None, openapi_url=None)
    tempdir: tempfile.TemporaryDirectory[str] | None = None
    if job_manager is not None:
        storage_root = job_manager.storage_root
    elif storage_root is None:
        tempdir = tempfile.TemporaryDirectory(prefix="c2a-serve-")
        storage_root = Path(tempdir.name)
    else:
        Path(storage_root).mkdir(parents=True, exist_ok=True)
    app.state.tempdir = tempdir
    app.state.storage_root = Path(storage_root).resolve()
    app.state.jobs = job_manager or JobManager(app.state.storage_root)
    app.state.desktop_jobs = desktop_job_manager or DesktopJobManager(app.state.storage_root)
    app.state.token = token or secrets.token_urlsafe(24)
    app.state.session_id = secrets.token_urlsafe(32)
    app.state.allowed_hosts = build_allowed_hosts(host, port)
    app.state.bind_host = host.strip().lower()
    app.state.port = port
    app.state.preview_port = preview_port
    app.state.language_override = language_override
    app.state.toolchain_lock = threading.Lock()
    app.state.toolchain_setup: dict[str, Any] | None = None
    app.state.adb_setup_lock = threading.Lock()
    app.state.adb_setup: dict[str, Any] | None = None
    app.state.device_plan_lock = threading.Lock()
    app.state.device_plans: dict[str, dict[str, Any]] = {}
    app.state.share_lock = threading.RLock()
    app.state.share_session: LANShareSession | None = None
    app.state.resources_closed = False

    def stop_share(share_id: str | None = None) -> bool:
        with app.state.share_lock:
            session = app.state.share_session
            if session is None:
                return True
            if share_id is not None and not secrets.compare_digest(session.share_id, share_id):
                return False
            app.state.share_session = None
        session.close()
        return True

    def close_resources() -> None:
        if app.state.resources_closed:
            return
        app.state.resources_closed = True
        stop_share()
        app.state.jobs.close()
        app.state.desktop_jobs.close()
        if app.state.tempdir is not None:
            app.state.tempdir.cleanup()

    app.state.close_resources = close_resources
    app.router.add_event_handler("shutdown", close_resources)

    @app.middleware("http")
    async def guard_api(request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        host_header = request.headers.get("host", "").lower()
        if host_header not in app.state.allowed_hosts:
            return _error("E0006", "host", 403)
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        expected_origin = f"http://{host_header}"
        if (origin is not None and origin != expected_origin) or (site is not None and site != "same-origin"):
            return _error("E0007", "origin", 403)
        auth = request.headers.get("authorization", "")
        scheme, _, bearer = auth.partition(" ")
        bearer_ok = scheme.lower() == "bearer" and bool(bearer) and secrets.compare_digest(bearer, app.state.token)
        cookie = request.cookies.get(SESSION_COOKIE, "")
        cookie_ok = bool(cookie) and secrets.compare_digest(cookie, app.state.session_id)
        if not (cookie_ok or bearer_ok):
            return _error("E0008", "token", 401)
        return await call_next(request)

    @app.middleware("http")
    async def bound_job_body(request: Request, call_next):
        """Bound /api/jobs request bytes before the JSON or multipart parser reads them."""
        is_desktop = request.url.path == "/api/desktop/jobs" and request.method == "POST"
        if request.url.path not in {"/api/jobs", "/api/inspect", "/api/device/plan"} and not is_desktop:
            return await call_next(request)
        if is_desktop:
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > MAX_DESKTOP_REQUEST_BYTES:
                        return _error("E0703", "request too large", 413)
                except ValueError:
                    return _error("E0104", "content-length", 400)
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_DESKTOP_REQUEST_BYTES:
                    return _error("E0703", "request too large", 413)
                body.extend(chunk)
            request._body = bytes(body)
            return await call_next(request)
        content_type = request.headers.get("content-type", "")
        json_guard = _JSONHTMLSizeGuard(MAX_HTML_BYTES) if content_type.startswith("application/json") else None
        multipart_parser = _multipart_html_parser(content_type) if content_type.startswith("multipart/form-data") else None
        multipart_error = getattr(multipart_parser, "body_error_type", ())
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                return _error("E0703", "request too large", 413)
            if json_guard is not None:
                try:
                    json_guard.feed(chunk)
                except _HTMLBodyTooLarge:
                    return _error("E0703", "The HTML exceeds 30MB.", 413)
            if multipart_parser is not None:
                try:
                    multipart_parser.write(chunk)
                except _HTMLBodyTooLarge:
                    return _error("E0703", "The HTML exceeds 30MB.", 413)
                except multipart_error:
                    multipart_parser = None
            body.extend(chunk)
        request._body = bytes(body)
        return await call_next(request)

    @app.middleware("http")
    async def language_context_middleware(request: Request, call_next):
        """Bind an explicit API language for this request only."""
        explicit_language = request.query_params.get("lang")
        if explicit_language is None:
            explicit_language = request.headers.get("x-c2a-lang")
        if explicit_language is None:
            explicit_language = app.state.language_override
        language_token = set_language(explicit_language)
        try:
            return await call_next(request)
        finally:
            reset_language(language_token)

    @app.get("/")
    async def index(request: Request, t: str | None = None):
        if t and secrets.compare_digest(t, app.state.token):
            language = request.query_params.get("lang")
            redirect_params = []
            if language in {"en", "ko"}:
                redirect_params.append(f"lang={language}")
            if request.query_params.get("desktop") == "1":
                redirect_params.append("desktop=1")
            redirect_url = "/?" + "&".join(redirect_params) if redirect_params else "/"
            response = RedirectResponse(url=redirect_url, status_code=303)
            response.set_cookie(
                SESSION_COOKIE,
                app.state.session_id,
                httponly=True,
                samesite="lax",
                path="/",
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        response = FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")
        ui_host = request.url.hostname or "127.0.0.1"
        response.headers["Content-Security-Policy"] = _ui_csp(ui_host, app.state.preview_port)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/guide/images/{filename}")
    async def guide_image(filename: str):
        path = guide_image_path(filename)
        if path is None:
            return JSONResponse({"error": "E0001", "detail": "guide image not found"}, status_code=404)
        return FileResponse(path, headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/guide")
    async def installation_guide_data():
        try:
            apk_metadata = template_apk_metadata()
        except (C2AError, OSError, ValueError, KeyError, zipfile.BadZipFile):
            apk_metadata = None
        return guide_payload(
            bind_host=app.state.bind_host,
            port=app.state.port,
            preview_port=app.state.preview_port,
            apk_metadata=apk_metadata,
        )

    @app.get("/api/health")
    async def health():
        try:
            template_apk()
            template_state = "ok"
        except C2AError:
            template_state = "missing"
        return {
            "ok": template_state == "ok",
            "version": __version__,
            "engine": "c",
            "template": template_state,
            "toolchainReady": toolchain_module.toolchain_status()["ready"],
        }

    @app.get("/api/language")
    async def get_language_route():
        return {"language": get_language()}

    @app.post("/api/language")
    async def set_language_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return _error("E0104", "Check the option values.", 422)
        if not isinstance(payload, dict):
            return _error("E0104", "Check the option values.", 422)
        language = payload.get("language")
        if not isinstance(language, str) or language not in {"en", "ko"}:
            return _error("E0104", "Check the option values.", 422)
        try:
            write_persisted_language(language)
        except (C2AError, OSError):
            return _error("E0501", "Check the file permissions of C2A_HOME.", 500)
        return {"language": language}

    @app.get("/api/ui-scale")
    async def get_ui_scale_route():
        return {"scale": read_ui_scale_setting()}

    @app.post("/api/ui-scale")
    async def set_ui_scale_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return _error("E0104", "Check the option values.", 422)
        scale = payload.get("scale") if isinstance(payload, dict) else None
        if type(scale) is not int or scale not in {50, 75, 100}:
            return _error("E0104", "UI scale must be 50, 75, or 100.", 422)
        try:
            write_ui_scale_setting(scale)
        except (C2AError, OSError):
            return _error("E0501", "Check the file permissions of C2A_HOME.", 500)
        return {"scale": scale}

    @app.get("/api/profiles")
    async def list_profiles_route():
        try:
            profiles = profiles_module.list_profiles()
            candidates = profiles_module.recovery_candidates() if not profiles else []
        except C2AError as exc:
            return _error(exc.code, exc.msg, 409)
        return {"schemaVersion": profiles_module.SCHEMA_VERSION, "profiles": profiles, "recoveryCandidates": candidates}

    @app.post("/api/profiles/import")
    async def import_profile_route(request: Request):
        try:
            value = await request.json()
            profile = profiles_module.import_sidecar(value)
        except C2AError as exc:
            return _error(exc.code, exc.msg, 409)
        except (ValueError, TypeError, UnicodeDecodeError):
            return _error("E0104", "The profile sidecar JSON is invalid.", 422)
        return {"profile": profile}

    @app.post("/api/profiles/recover")
    async def recover_profile_route(request: Request):
        try:
            value = await request.json()
        except ValueError:
            return _error("E0104", "The recovery request is invalid.", 422)
        if not isinstance(value, dict) or value.get("confirm") is not True or not isinstance(value.get("package_id"), str):
            return _error("E0104", "Explicitly confirm one exact recovery candidate.", 422)
        try:
            if profiles_module.registry_path().exists() and profiles_module.list_profiles():
                return _error("E0504", "The profile registry already contains records.", 409)
            candidate = next((item for item in profiles_module.recovery_candidates() if item["package_id"] == value["package_id"]), None)
            if candidate is None:
                return _error("E0504", "No exact state/certificate recovery candidate matches this package.", 409)
            name = value.get("display_name")
            if not isinstance(name, str) or not name.strip():
                name = candidate["display_name"]
            profile = profiles_module.create_profile(candidate["package_id"], name)
        except C2AError as exc:
            return _error(exc.code, exc.msg, 409)
        return {"profile": profile, "certificateSha256": candidate["cert_sha256"]}

    def toolchain_snapshot() -> dict[str, Any]:
        status = toolchain_module.toolchain_status()
        with app.state.toolchain_lock:
            setup = dict(app.state.toolchain_setup) if app.state.toolchain_setup else None
        return {"toolchain": status, "setup": setup}

    @app.get("/api/toolchain/status")
    async def toolchain_status_route():
        return toolchain_snapshot()

    @app.get("/api/adb/status")
    async def adb_status_route():
        with app.state.adb_setup_lock:
            setup = dict(app.state.adb_setup) if app.state.adb_setup else None
        return {"adb": await run_in_threadpool(adb_module.status), "setup": setup}

    @app.post("/api/adb/setup", status_code=202)
    async def adb_setup_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            payload = {}
        try:
            adb_module.find_adb()
            return {"status": "skipped", "reason": "adb_already_available"}
        except C2AError:
            pass
        if not isinstance(payload, dict) or payload.get("accept_license") is not True:
            return _error("E0600", "Explicit license and source consent is required before downloading managed Platform-Tools.", 403)
        setup_language = get_language()
        with app.state.adb_setup_lock:
            existing = app.state.adb_setup
            if existing and existing.get("status") in {"queued", "running"}:
                return {"id": existing["id"], "status": existing["status"]}
            setup_id = secrets.token_hex(16)
            app.state.adb_setup = {"id": setup_id, "status": "queued", "progress": 0, "message": "Preparing for installation…"}

        def update_adb_setup(**values: Any) -> None:
            with app.state.adb_setup_lock:
                if app.state.adb_setup and app.state.adb_setup.get("id") == setup_id:
                    app.state.adb_setup.update(values)

        def run_adb_setup() -> None:
            language_token = set_language(setup_language)
            update_adb_setup(status="running", message=translate("Checking the official installation files."))

            def on_progress(item: dict[str, Any]) -> None:
                update_adb_setup(
                    status="running",
                    progress=int(item.get("progress", 0)),
                    stage=str(item.get("stage", "")),
                    message=str(item.get("message", "Installing…")),
                )

            try:
                result = toolchain_module.setup_managed_adb(accept_licenses=True, progress=on_progress)
                update_adb_setup(
                    status="done",
                    progress=100,
                    message=translate("Official Android Platform-Tools are installed."),
                    result={"status": result.get("status"), "manifest": result.get("manifest")},
                )
            except C2AError as exc:
                update_adb_setup(status="error", message=translate(exc.msg, setup_language), error=exc.code)
            except Exception as exc:  # noqa: BLE001 - preserve visible setup state
                update_adb_setup(status="error", message=translate(f"An error occurred during installation: {type(exc).__name__}"), error="E0601")
            finally:
                reset_language(language_token)

        threading.Thread(target=run_adb_setup, name="c2a-adb-setup", daemon=True).start()
        return {"id": setup_id, "status": "queued"}

    @app.post("/api/toolchain/setup", status_code=202)
    async def toolchain_setup_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            payload = {}
        status = toolchain_module.toolchain_status()
        accept_licenses = isinstance(payload, dict) and payload.get("accept_licenses") is True
        if not status["ready"] and not accept_licenses:
            return _error("E0600", "Explicit license and source consent is required before downloading the managed build tools.", 403)
        setup_language = get_language()
        with app.state.toolchain_lock:
            existing = app.state.toolchain_setup
            if existing and existing.get("status") in {"queued", "running"}:
                return {"id": existing["id"], "status": existing["status"]}
            setup_id = secrets.token_hex(16)
            app.state.toolchain_setup = {
                "id": setup_id,
                "status": "queued",
                "progress": 0,
                "message": "Preparing for installation…",
            }

        def update_setup(**values: Any) -> None:
            with app.state.toolchain_lock:
                if app.state.toolchain_setup and app.state.toolchain_setup.get("id") == setup_id:
                    app.state.toolchain_setup.update(values)

        def run_setup() -> None:
            language_token = set_language(setup_language)
            update_setup(status="running", message=translate("Checking for the official installation files."))

            def on_progress(item: dict[str, Any]) -> None:
                update_setup(
                    status="running",
                    progress=int(item.get("progress", 0)),
                    stage=str(item.get("stage", "")),
                    message=str(item.get("message", "Installing…")),
                )

            try:
                result = toolchain_module.setup_toolchain(accept_licenses=accept_licenses, progress=on_progress)
                update_setup(
                    status="done",
                    progress=100,
                    message=translate("The build tools are installed. You can now create an APK."),
                    result={"status": result.get("status"), "metadata": result.get("manifest")},
                )
            except C2AError as exc:
                update_setup(status="error", message=translate(exc.msg, setup_language), error=exc.code)
            except Exception as exc:  # noqa: BLE001 - preserve UI state for unexpected worker errors
                update_setup(status="error", message=translate(f"An error occurred during installation: {exc}"), error="E0001")
            finally:
                reset_language(language_token)

        threading.Thread(target=run_setup, name="c2a-toolchain-setup", daemon=True).start()
        return {"id": setup_id, "status": "queued"}

    @app.post("/api/device/plan")
    async def device_build_plan_route(request: Request):
        content_type = request.headers.get("content-type", "")
        form = None
        try:
            if content_type.startswith("application/json"):
                try:
                    payload = await request.json()
                except ValueError:
                    return _error("E0104", "The device build request is invalid.", 422)
                if not isinstance(payload, dict) or not isinstance(payload.get("html"), str):
                    return _error("E0104", "An HTML string and a selected device serial are required.", 422)
                html_bytes = payload["html"].encode("utf-8")
            elif content_type.startswith("multipart/form-data"):
                try:
                    form = await request.form()
                except (ValueError, RuntimeError):
                    return _error("E0104", "The device build request is invalid.", 422)
                try:
                    uploaded_project = await _read_uploaded_project(form, allow_unselected=False)
                    if uploaded_project is None:
                        raise C2AError("E0104", "A project ZIP or folder upload is required.", "Select a project ZIP or folder and an HTML entry file.")
                    project_data, _project_files, _zip_bytes = uploaded_project
                    if project_data.entry_path is None or project_data.entry_path not in project_data.files:
                        raise C2AError("E0104", "The selected project entry is invalid.", "Select an HTML entry file from the project.")
                    html_bytes = project_data.files[project_data.entry_path]

                    options_value = form.get("options", "{}")
                    if not isinstance(options_value, str):
                        raise C2AError("E0104", "Options must be a JSON object.", "Check the values in the options panel.")
                    try:
                        options_payload = json.loads(options_value)
                    except json.JSONDecodeError as exc:
                        raise C2AError("E0104", "The options JSON is invalid.", "Check the option values.") from exc

                    version_value = form.get("versionCode")
                    if version_value in (None, ""):
                        explicit_code = None
                    elif isinstance(version_value, str) and version_value.isascii() and version_value.isdecimal():
                        explicit_code = int(version_value)
                    else:
                        raise C2AError("E0104", "versionCode must be an integer.", "Specify a positive Android versionCode.")

                    allow_downgrade_value = form.get("allowDowngrade", "false")
                    run_after_install_value = form.get("runAfterInstall", "false")
                    if allow_downgrade_value not in {"true", "false"} or run_after_install_value not in {"true", "false"}:
                        raise C2AError("E0104", "Device install options must be booleans.", "Check the device install options.")
                    payload = {
                        "serial": form.get("serial"),
                        "name": form.get("name", ""),
                        "options": options_payload,
                        "versionCode": explicit_code,
                        "allowDowngrade": allow_downgrade_value == "true",
                        "runAfterInstall": run_after_install_value == "true",
                    }
                finally:
                    await form.close()
            else:
                return _error("E0104", "The device build request format is not supported.", 415)

            if not toolchain_module.toolchain_status()["ready"]:
                return _error("E0001", "The APK build tools are not ready.", 503)
            if len(html_bytes) > MAX_HTML_BYTES:
                return _error("E0703", "The HTML exceeds 30MB.", 413)
            serial = payload.get("serial")
            if not isinstance(serial, str) or not serial.strip():
                return _error("E0104", "A selected device serial is required.", 422)
            name_value = payload.get("name", "")
            if name_value is not None and not isinstance(name_value, str):
                raise C2AError("E0104", "The app name is invalid.", "Enter a valid app name.")
            name = name_value.strip() if isinstance(name_value, str) else ""
            allow_downgrade = payload.get("allowDowngrade", False)
            run_after_install = payload.get("runAfterInstall", False)
            if type(allow_downgrade) is not bool or type(run_after_install) is not bool:
                return _error("E0104", "Device install options must be booleans.", 422)

            options = _options_from_payload(payload.get("options"))
            explicit_code = payload.get("versionCode")
            if explicit_code is not None:
                if (
                    isinstance(explicit_code, bool)
                    or not isinstance(explicit_code, int)
                    or not 1 <= explicit_code <= adb_module.MAX_ANDROID_VERSION_CODE
                ):
                    raise C2AError("E0104", "versionCode must be an integer.", "Specify a positive Android versionCode.")
                options["version_code"] = explicit_code
            options["dry_run"] = False
            options["write_sidecar"] = False
            input_file = app.state.storage_root / f".device-plan-{secrets.token_hex(16)}.html"
            input_file.write_bytes(html_bytes)
            try:
                build_options = build_module.BuildOptions(
                    input_path=str(input_file),
                    name=name or None,
                    out=str(app.state.storage_root / "plan-output"),
                    **options,
                )
                plan = await run_in_threadpool(
                    adb_module.plan_build,
                    build_options,
                    serial,
                    allow_downgrade=allow_downgrade,
                )
            finally:
                input_file.unlink(missing_ok=True)
            plan["runAfterInstall"] = run_after_install
            if plan["requiresDowngrade"] and not plan["allowDowngrade"]:
                return JSONResponse(
                    {"warning": {"code": "VERSION_DOWNGRADE"}, "plan": plan},
                    headers={"Cache-Control": "no-store"},
                )
            plan_id = secrets.token_hex(16)
            with app.state.device_plan_lock:
                now = time.time()
                for stale_id, stale_plan in list(app.state.device_plans.items()):
                    if now - float(stale_plan.get("createdAt", 0)) > 300:
                        app.state.device_plans.pop(stale_id, None)
                if len(app.state.device_plans) >= 64:
                    oldest_id = min(
                        app.state.device_plans,
                        key=lambda item: float(app.state.device_plans[item].get("createdAt", 0)),
                    )
                    app.state.device_plans.pop(oldest_id, None)
                app.state.device_plans[plan_id] = plan
            return JSONResponse(
                {"planId": plan_id, "plan": plan, "requiresConfirmation": True},
                headers={"Cache-Control": "no-store"},
            )
        except C2AError as exc:
            return _error(exc.code, exc.msg, 409 if exc.code.startswith("E06") or exc.code == "E0504" else 422)
        except OSError as exc:
            return _error("E0001", f"Could not prepare the device build plan: {type(exc).__name__}.", 500)

    @app.post("/api/inspect")
    async def inspect_html(request: Request):
        content_type = request.headers.get("content-type", "")
        input_path = "<web-input>"
        project_data = None
        project_entry = None
        if content_type.startswith("application/json"):
            try:
                payload = await request.json()
            except ValueError:
                return _error("E0104", "Check the option values.", 400)
            if not isinstance(payload, dict) or not isinstance(payload.get("html"), str):
                return _error("E0104", "An HTML string is required.", 422)
            html_bytes = payload["html"].encode("utf-8")
        elif content_type.startswith("multipart/form-data"):
            try:
                form = await request.form()
            except (ValueError, RuntimeError):
                return _error("E0104", "Check the option values.", 400)
            try:
                uploaded_project = await _read_uploaded_project(form, allow_unselected=True)
                if uploaded_project is not None:
                    project_data, _folder_files, _zip_bytes = uploaded_project
                    if not project_data.html_paths:
                        raise C2AError("E0104", "The project contains no HTML files.", "Add an .html file to the project.")
                    project_entry = project_data.entry_path or project_data.html_paths[0]
                    html_bytes = project_data.files[project_entry]
                    input_path = "<web-project>"
                else:
                    upload = form.get("file")
                    if isinstance(upload, UploadFile):
                        if not upload.filename:
                            return _error("E0104", "An HTML filename is required.", 422)
                        input_path = upload.filename
                        html_bytes = await upload.read(MAX_HTML_BYTES + 1)
                    elif isinstance(form.get("html"), str):
                        html_bytes = str(form.get("html")).encode("utf-8")
                    else:
                        return _error("E0104", "An HTML file or string is required.", 422)
            except C2AError as exc:
                return _error(exc.code, exc.msg, 422)
            finally:
                await form.close()
        else:
            return _error("E0104", "An HTML file or string is required.", 415)
        if len(html_bytes) > MAX_HTML_BYTES:
            return _error("E0703", "The HTML exceeds 30MB.", 413)
        try:
            result = analyze_module.analyze_bytes(
                html_bytes,
                input_path=input_path,
                allow_multifile=True,
                project_files=project_data.files if project_data is not None else None,
                entry_path=project_entry,
            )
            metadata = metadata_module.extract_metadata(html_bytes)
            profiles = profiles_module.list_profiles()
        except C2AError as exc:
            return _error(exc.code, exc.msg, 409 if exc.code == "E0504" else 422)
        candidate_name, name_source, name_truncated, original_name_length = metadata.name_details()
        suggested_profiles = [
            {"profile_id": item["profile_id"], "display_name": item["display_name"]}
            for item in profiles
            if candidate_name and item["display_name"].casefold() == candidate_name.casefold()
        ]
        metadata_warnings = [translate(warning["detail"]) for warning in metadata.warnings]
        if name_truncated:
            metadata_warnings.append(
                translate(f"Auto-filled app name was {original_name_length} characters; it was truncated to 40 characters.")
            )
        return {
            "schema": 2,
            "mediaAutoplay": any(warning.code == "MEDIA_AUTOPLAY" for warning in result.warnings),
            "virtualDpadSuggestion": any(warning.code == "KEYBOARD_ONLY" for warning in result.warnings),
            "analysis": result.analysis.to_dict(),
            "metadata": {
                "title": metadata.title,
                "manifestName": metadata.manifest_name,
                "name": candidate_name,
                "nameSource": name_source,
                "nameTruncated": name_truncated,
                "nameOriginalLength": original_name_length if name_truncated else None,
                "iconSource": metadata.icon_source,
                "iconDimensions": list(metadata.icon_dimensions) if metadata.icon_dimensions else None,
                "themeColor": metadata.theme_color,
                "themeColorSource": metadata.theme_color_source,
                "orientation": metadata.orientation,
                "orientationSource": metadata.orientation_source,
                "warnings": metadata_warnings,
            },
            "profileSuggestions": suggested_profiles,
            "htmlFiles": project_data.html_paths if project_data is not None else [],
            "suggestedEntry": project_data.recommended_entry if project_data is not None else None,
            "selectedEntry": project_data.entry_path if project_data is not None else None,
            "warnings": [
                {
                    **warning.to_dict(),
                    "detail": translate(warning.detail),
                }
                for warning in result.warnings
            ],
        }

    @app.post("/api/jobs", status_code=202)
    async def create_job(request: Request):
        job_language = get_language()
        body_language_token = None
        if not toolchain_module.toolchain_status()["ready"]:
            return _error("E0001", "The APK build tools are not ready. Click the automatic installation button at the top.", 503)
        content_type = request.headers.get("content-type", "")
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > MAX_REQUEST_BYTES:
                    return _error("E0703", "request too large", 413)
            except ValueError:
                return _error("E0104", "content-length", 400)
        html_bytes: bytes | None = None
        project_files: dict[str, bytes] | None = None
        zip_bytes: bytes | None = None
        entry_path: str | None = None
        name: str
        options: dict[str, Any]
        icon_bytes: bytes | None = None
        icon_suffix = ".png"
        device_plan_id: str | None = None
        device_confirm = False
        try:
            if content_type.startswith("application/json"):
                payload = await request.json()
                if not isinstance(payload, dict):
                    raise C2AError("E0104", "The JSON request must be an object.", "Specify html and name.")
                body_language = payload.get("lang")
                if (
                    isinstance(body_language, str)
                    and request.query_params.get("lang") is None
                    and request.headers.get("x-c2a-lang") is None
                ):
                    body_language_token = set_language(body_language)
                    job_language = get_language()
                html = payload.get("html")
                if not isinstance(html, str):
                    raise C2AError("E0104", "An HTML string is required.", "Check the pasted HTML.")
                html_bytes = html.encode("utf-8")
                if len(html_bytes) > MAX_HTML_BYTES:
                    return _error("E0703", "The HTML exceeds 30MB.", 413)
                name_value = payload.get("name")
                name = name_value.strip() if isinstance(name_value, str) else ""
                options = _options_from_payload(payload.get("options"))
                device_plan_id = payload.get("devicePlanId") if isinstance(payload.get("devicePlanId"), str) else None
                device_confirm = payload.get("deviceConfirm") is True
            elif content_type.startswith("multipart/form-data"):
                form = await request.form()
                body_language = form.get("lang")
                if (
                    isinstance(body_language, str)
                    and request.query_params.get("lang") is None
                    and request.headers.get("x-c2a-lang") is None
                ):
                    body_language_token = set_language(body_language)
                    job_language = get_language()
                uploaded_project = await _read_uploaded_project(form, allow_unselected=False)
                if uploaded_project is not None:
                    project_data, project_files, zip_bytes = uploaded_project
                    entry_path = project_data.entry_path
                else:
                    upload = form.get("file")
                    pasted_html = form.get("html")
                    if upload is not None and hasattr(upload, "read"):
                        filename = str(getattr(upload, "filename", "") or "").lower()
                        if Path(filename).suffix not in {".html", ".htm"}:
                            raise C2AError("E0104", "The file is not an HTML file.", "Select an .html or .htm file.")
                        html_bytes = await upload.read(MAX_HTML_BYTES + 1)
                    elif isinstance(pasted_html, str):
                        html_bytes = pasted_html.encode("utf-8")
                    else:
                        raise C2AError("E0104", "An HTML file or pasted HTML is required.", "Select a single .html/.htm file or paste the complete HTML.")
                    if len(html_bytes) > MAX_HTML_BYTES:
                        return _error("E0703", "The HTML exceeds 30MB.", 413)
                name_value = form.get("name", "")
                name = name_value.strip() if isinstance(name_value, str) else ""
                device_plan_value = form.get("devicePlanId")
                device_plan_id = str(device_plan_value) if device_plan_value else None
                device_confirm = form.get("deviceConfirm") == "true"
                options_raw = form.get("options", "{}")
                try:
                    options = _options_from_payload(json.loads(options_raw))
                except (TypeError, json.JSONDecodeError) as exc:
                    raise C2AError("E0104", "The options JSON is invalid.", "Check the option values.") from exc
                icon_upload = form.get("icon")
                if icon_upload is not None and hasattr(icon_upload, "read"):
                    icon_name = str(getattr(icon_upload, "filename", "") or "").lower()
                    icon_suffix = Path(icon_name).suffix
                    if icon_suffix not in {".png", ".jpg", ".jpeg"}:
                        raise C2AError("E0104", "The file is not a supported icon format.", "Select a PNG or JPEG file.")
                    icon_bytes = await icon_upload.read(MAX_ICON_BYTES + 1)
                    if len(icon_bytes) > MAX_ICON_BYTES:
                        return _error("E0703", "The icon file exceeds 8MB.", 413)
            else:
                return _error("E0104", "The request format is not supported.", 415)
            _validate_icon_sources(options, icon_uploaded=icon_bytes is not None)
            device_plan = None
            if device_plan_id is not None:
                if len(device_plan_id) != 32 or any(char not in "0123456789abcdef" for char in device_plan_id):
                    raise C2AError("E0618", "The device build plan is invalid.", "Refresh the device and confirm the build/install plan again.")
                if not device_confirm:
                    raise C2AError("E0619", "The device build/install action was not confirmed.", "Confirm the selected device and versionCode before submitting the job.")
                with app.state.device_plan_lock:
                    candidate = app.state.device_plans.get(device_plan_id)
                    if candidate is None or time.time() - float(candidate.get("createdAt", 0)) > 300:
                        raise C2AError("E0618", "The device build plan has expired.", "Refresh the device and confirm the build/install plan again.")
                    if candidate.get("requiresDowngrade") and not candidate.get("allowDowngrade"):
                        raise C2AError("E0619", "VERSION_DOWNGRADE", "Enable and explicitly confirm the downgrade option, or choose a higher versionCode.")
                    device_plan = dict(candidate)
                    app.state.device_plans.pop(device_plan_id, None)
                device_plan["confirmed"] = True
                options["version_code"] = int(device_plan["versionCode"])
            job = app.state.jobs.submit(
                html_bytes=html_bytes,
                name=name,
                options=options,
                project_files=project_files,
                zip_bytes=zip_bytes,
                entry=entry_path,
                icon_bytes=icon_bytes,
                icon_suffix=icon_suffix,
                lang=job_language,
                device_plan=device_plan,
            )
            return {"id": job.id, "status": "queued"}
        except C2AError as exc:
            status_code = 429 if exc.code == "E0701" else 422
            return _error(exc.code, translate(exc.msg, job_language), status_code)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return _error("E0104", translate(str(exc), job_language), 422)
        finally:
            if body_language_token is not None:
                reset_language(body_language_token)

    def get_job_or_error(job_id: str):
        if len(job_id) != 32 or any(char not in "0123456789abcdef" for char in job_id):
            return None, _error("E0001", "job id", 404)
        job = app.state.jobs.get(job_id)
        if job is None:
            return None, _error("E0001", "job not found", 404)
        return job, None

    @app.get("/api/jobs/{job_id}")
    async def job_status(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        return app.state.jobs.snapshot(job)

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str):
        _job, failure = get_job_or_error(job_id)
        if failure:
            return failure

        async def stream_events():
            offset = 0
            while True:
                items, terminal = await __import__("asyncio").to_thread(app.state.jobs.events_since, job_id, offset, 15.0)
                if not items and not terminal:
                    yield ": keep-alive\n\n"
                    continue
                for item in items:
                    offset += 1
                    event = item.get("event", "step")
                    data = json.dumps({key: val for key, val in item.items() if key != "event"}, ensure_ascii=False)
                    yield f"event: {event}\ndata: {data}\n\n"
                if terminal:
                    break

        return StreamingResponse(
            stream_events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/jobs/{job_id}/report")
    async def job_report(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        if job.status == "error":
            return JSONResponse({"error": job.error}, status_code=409)
        if job.report is None:
            return _error("E0001", "report not ready", 409)
        return report_summary(job.report, language=job.lang)

    @app.post("/api/jobs/{job_id}/share", status_code=201)
    async def start_phone_share(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        if job.status != "done" or job.apk_path is None or not job.apk_path.is_file():
            return _error("E0001", "The APK is not ready to share.", 409)
        addresses = eligible_lan_addresses(lan_ips())
        if not addresses:
            return _error("E0001", "No supported LAN address is available.", 409)
        with app.state.share_lock:
            existing = app.state.share_session
            if existing is not None and existing.is_active:
                return _error("E0001", "A phone-download share session is already active.", 409)
            if existing is not None:
                app.state.share_session = None
                existing.close()
            preferred = preferred_lan_ip(addresses)
            build_info = (job.report or {}).get("build", {})
            if not isinstance(build_info, dict):
                build_info = {}
            app_name = str(build_info.get("name") or getattr(job, "name", "c2a-app"))
            try:
                session = LANShareSession(job.apk_path, app_name, addresses, preferred)
            except (OSError, ValueError):
                return _error("E0001", "Could not start the temporary download share.", 503)
            app.state.share_session = session
        return JSONResponse(
            {
                "shareId": session.share_id,
                "addresses": session.addresses,
                "preferredAddress": session.preferred_ip,
            },
            status_code=201,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/share/status")
    async def phone_share_status():
        with app.state.share_lock:
            session = app.state.share_session
            if session is None or not session.is_active:
                return JSONResponse(
                    {"active": False},
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
                )
            status = {
                "active": True,
                "shareId": session.share_id,
                "addresses": session.addresses,
                "preferredAddress": session.preferred_ip,
            }
        return JSONResponse(
            status,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.post("/api/share/qr")
    async def phone_share_qr(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return _error("E0104", "The share request is invalid.", 422)
        if not isinstance(payload, dict):
            return _error("E0104", "The share request is invalid.", 422)
        share_id = payload.get("shareId")
        address = payload.get("address")
        if not isinstance(share_id, str) or not isinstance(address, str):
            return _error("E0104", "The share request is invalid.", 422)
        with app.state.share_lock:
            session = app.state.share_session
            if (
                session is None
                or not session.is_active
                or not secrets.compare_digest(session.share_id, share_id)
            ):
                return _error("E0001", "The share session is no longer active.", 404)
            try:
                url, svg = session.qr_for(address)
            except ValueError:
                return _error(
                    "E0001",
                    "The selected network address is not available in this share session.",
                    404,
                )
        return JSONResponse(
            {"url": url, "svg": svg},
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.post("/api/share/stop")
    async def stop_phone_share(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return _error("E0104", "The share request is invalid.", 422)
        share_id = payload.get("shareId") if isinstance(payload, dict) else None
        if not isinstance(share_id, str) or not stop_share(share_id):
            return _error("E0001", "The share session is no longer active.", 404)
        return JSONResponse(
            {"stopped": True},
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/jobs/{job_id}/apk")
    async def job_apk(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        if job.status != "done" or job.apk_path is None or not job.apk_path.is_file():
            return _error("E0001", "APK not ready", 409)
        package = str((job.report or {}).get("build", {}).get("package", "c2a-app"))
        path = job.apk_path
        filename = f"{package}.apk"

        def stream_apk():
            with path.open("rb") as stream:
                while chunk := stream.read(64 * 1024):
                    yield chunk

        return StreamingResponse(
            stream_apk(),
            media_type="application/vnd.android.package-archive",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Accept-Ranges": "none",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/jobs/{job_id}/sidecar")
    async def job_sidecar(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        profile_id = str((job.report or {}).get("build", {}).get("profileId") or "")
        profile = profiles_module.get_profile(profile_id) if profile_id else None
        if job.status != "done" or profile is None:
            return _error("E0001", "Profile sidecar not ready", 409)
        filename = "input.html.c2a.json"
        return JSONResponse(
            profiles_module.sidecar_for(profile),
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    def desktop_job_or_error(job_id: str):
        if len(job_id) != 32 or any(char not in "0123456789abcdef" for char in job_id):
            return None, _error("E0001", "job id", 404)
        job = app.state.desktop_jobs.get(job_id)
        if job is None:
            return None, _error("E0001", "job not found", 404)
        return job, None

    @app.post("/api/desktop/jobs", status_code=202)
    async def create_desktop_job(request: Request):
        content_type = request.headers.get("content-type", "")
        html: str | None = None
        project_files = None
        entry_path = None
        icon_bytes = None
        offline_bundle = False
        font_failure_policy = "strict"
        transparent = False
        always_on_top = False
        frameless = False
        if content_type.startswith("application/json"):
            try:
                payload = await request.json()
            except (ValueError, UnicodeDecodeError):
                return _error("E0104", "The desktop request JSON is invalid.", 400)
            if not isinstance(payload, dict):
                return _error("E0104", "The desktop request must be an object.", 422)
        elif content_type.startswith("multipart/form-data"):
            try:
                form = await request.form()
                uploaded = await _read_uploaded_project(form, allow_unselected=False)
            except C2AError as exc:
                return _error(exc.code, translate(exc.msg), 413 if exc.code == "E0703" else 422)
            if uploaded is not None:
                project_data, _folder_files, _zip_bytes = uploaded
                project_files = project_data.files
                entry_path = project_data.entry_path
            else:
                value = form.get("html")
                html = value if isinstance(value, str) else None
            name = form.get("name")
            desktop_id = form.get("desktop_id")
            platform = form.get("platform")
            output_format = form.get("format")
            lang = form.get("lang")
            offline_value = form.get("offline_bundle", "false")
            if offline_value not in {"true", "false"}:
                return _error("E0104", "offline_bundle must be a boolean.", 422)
            offline_bundle = offline_value == "true"
            font_failure_policy = form.get("font_failure_policy", "strict")
            window_options = {}
            for key in ("transparent", "always_on_top", "frameless"):
                value = form.get(key, "false")
                if not isinstance(value, str) or value not in {"true", "false"}:
                    return _error("E0104", f"{key} must be a boolean.", 422)
                window_options[key] = value == "true"
            transparent = window_options["transparent"]
            always_on_top = window_options["always_on_top"]
            frameless = window_options["frameless"]
            icon_upload = form.get("icon")
            if icon_upload is not None and hasattr(icon_upload, "read"):
                icon_bytes = await icon_upload.read(MAX_ICON_BYTES + 1)
                if len(icon_bytes) > MAX_ICON_BYTES:
                    return _error("E0703", "The icon file exceeds 8MB.", 413)
            payload = None
        else:
            return _error("E0104", "The desktop request format is not supported.", 415)
        if payload is not None:
            html = payload.get("html")
            name = payload.get("name")
            desktop_id = payload.get("desktop_id")
            platform = payload.get("platform")
            output_format = payload.get("format")
            lang = payload.get("lang")
            offline_bundle = payload.get("offline_bundle", False)
            if type(offline_bundle) is not bool:
                return _error("E0104", "offline_bundle must be a boolean.", 422)
            font_failure_policy = payload.get("font_failure_policy", "strict")
            window_options = {}
            for key in ("transparent", "always_on_top", "frameless"):
                value = payload.get(key, False)
                if type(value) is not bool:
                    return _error("E0104", f"{key} must be a boolean.", 422)
                window_options[key] = value
            transparent = window_options["transparent"]
            always_on_top = window_options["always_on_top"]
            frameless = window_options["frameless"]
        if (
            not isinstance(font_failure_policy, str)
            or font_failure_policy not in {"strict", "warn-fallback"}
        ):
            return _error("E0104", "font_failure_policy must be strict or warn-fallback.", 422)
        try:
            job = app.state.desktop_jobs.submit(
                html=html,
                project_files=project_files,
                entry_path=entry_path,
                icon_bytes=icon_bytes,
                name=name,
                desktop_id=desktop_id,
                platform=platform,
                format=output_format,
                lang=lang,
                offline_bundle=offline_bundle,
                font_failure_policy=font_failure_policy,
                transparent=transparent,
                always_on_top=always_on_top,
                frameless=frameless,
            )
        except C2AError as exc:
            return _error(exc.code, translate(exc.msg), 429 if exc.code == "E0701" else 422)
        return JSONResponse({"id": job.id, "status": job.status}, status_code=202, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/desktop/jobs/{job_id}")
    async def desktop_job_status(job_id: str):
        job, failure = desktop_job_or_error(job_id)
        if failure:
            return failure
        return JSONResponse(app.state.desktop_jobs.snapshot(job), headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/desktop/jobs/{job_id}/download")
    async def desktop_job_download(job_id: str):
        job, failure = desktop_job_or_error(job_id)
        if failure:
            return failure
        if job.status != "done":
            return _error("E0001", "Desktop output is not ready.", 409)
        try:
            archive, media_type = app.state.desktop_jobs.archive(job)
        except (C2AError, OSError, ValueError) as exc:
            if isinstance(exc, C2AError):
                return _error(exc.code, exc.msg, 409)
            return _error("E0001", "Desktop output could not be packaged.", 500)
        safe_name = "".join(char if char.isalnum() or char in "._-" else "_" for char in job.name).strip("._") or "c2a-desktop"
        suffix = ".tar.gz" if job.platform == "linux" else ".zip"
        return FileResponse(
            archive,
            media_type=media_type,
            filename=f"{safe_name}{suffix}",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    return app
