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
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import (
    JSONResponse,
)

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
from .csp import ui_csp as _ui_csp
from .desktop_jobs import DesktopJobManager
from .guide import guide_payload, template_apk_metadata
from .guide import image_path as guide_image_path
from .jobs import MAX_HTML_BYTES, JobManager, report_summary
from .routes_desktop import register_desktop_routes
from .routes_device import register_device_plan_routes
from .routes_inspect import register_inspect_routes
from .routes_jobs import register_jobs_routes
from .routes_public import register_public_routes
from .routes_toolchain import register_toolchain_routes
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


def _run_analysis(html_bytes: bytes, **kwargs: Any):
    return analyze_module.analyze_bytes(html_bytes, **kwargs)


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

    register_public_routes(
        app,
        session_cookie=SESSION_COOKIE,
        compare_digest=secrets.compare_digest,
        static_dir=STATIC_DIR,
        ui_csp=_ui_csp,
        error=_error,
        template_apk=template_apk,
        template_apk_metadata=template_apk_metadata,
        guide_payload=guide_payload,
        guide_image_path=guide_image_path,
        version=__version__,
        toolchain_module=toolchain_module,
        get_language=get_language,
        write_persisted_language=write_persisted_language,
        read_ui_scale_setting=read_ui_scale_setting,
        write_ui_scale_setting=write_ui_scale_setting,
        profiles_module=profiles_module,
    )
    register_toolchain_routes(
        app,
        adb_module=adb_module,
        toolchain_module=toolchain_module,
        error=_error,
        get_language=get_language,
        set_language=set_language,
        reset_language=reset_language,
        translate=translate,
    )

    register_device_plan_routes(
        app,
        adb_module=adb_module,
        build_module=build_module,
        toolchain_module=toolchain_module,
        error=_error,
        read_uploaded_project=_read_uploaded_project,
        options_from_payload=_options_from_payload,
        max_html_bytes=lambda: MAX_HTML_BYTES,
        token_hex=lambda size: secrets.token_hex(size),
        now=lambda: time.time(),
    )

    register_inspect_routes(
        app,
        error=_error,
        translate=translate,
        read_uploaded_project=_read_uploaded_project,
        run_analysis=_run_analysis,
        extract_metadata=metadata_module.extract_metadata,
        list_profiles=profiles_module.list_profiles,
        max_html_bytes=lambda: MAX_HTML_BYTES,
    )
    register_jobs_routes(
        app,
        error=_error,
        translate=translate,
        options_from_payload=_options_from_payload,
        validate_icon_sources=_validate_icon_sources,
        read_uploaded_project=_read_uploaded_project,
        max_html_bytes=lambda: MAX_HTML_BYTES,
        max_request_bytes=lambda: MAX_REQUEST_BYTES,
        max_icon_bytes=lambda: MAX_ICON_BYTES,
        get_toolchain_module=lambda: toolchain_module,
        report_summary=report_summary,
        lan_ips=lan_ips,
        eligible_lan_addresses=eligible_lan_addresses,
        preferred_lan_ip=preferred_lan_ip,
        lan_share_session=LANShareSession,
        get_language=get_language,
        set_language=set_language,
        reset_language=reset_language,
        stop_share=stop_share,
        profiles_module=profiles_module,
    )
    register_desktop_routes(
        app,
        error=_error,
        translate=translate,
        read_uploaded_project=_read_uploaded_project,
        max_icon_bytes=MAX_ICON_BYTES,
    )

    return app
