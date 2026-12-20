from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import posixpath
import re
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from .errors import C2AError
from .esm_graph import (
    ESMGraphError,
    ParsedImportMap,
    find_import_edges,
    resolve_specifier,
    rewrite_import_specifiers,
    rewrite_module_scripts,
    strongly_connected_components,
)

ALLOWED_HOSTS = frozenset(
    {
        "cdnjs.cloudflare.com",
        "cdn.jsdelivr.net",
        "esm.sh",
        "unpkg.com",
        "ajax.googleapis.com",
        "cdn.tailwindcss.com",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
    }
)
CHROME_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MIB = 1024 * 1024
MODULE_HOSTS = frozenset({"cdn.jsdelivr.net", "esm.sh", "unpkg.com"})


@dataclass(frozen=True)
class Limits:
    max_resource_bytes: int = 5 * MIB
    max_total_bytes: int = 20 * MIB
    max_requests: int = 150
    max_seconds: float = 60.0
    max_redirects: int = 10
    max_html_bytes: int = 5 * MIB
    max_font_resource_bytes: int = 10 * MIB
    max_font_total_bytes: int = 100 * MIB
    max_font_requests: int = 512
    max_module_depth: int = 64
    max_module_requests: int = 150
    max_module_resource_bytes: int = 5 * MIB
    max_module_total_bytes: int = 20 * MIB


@dataclass(frozen=True)
class ClientResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    peer_ip: str | None = None
    final_url: str | None = None


class RequestClient(Protocol):
    def request_once(
        self,
        url: str,
        *,
        headers: dict[str, str],
        timeout: float,
        max_bytes: int,
        check_deadline: Callable[[], None],
    ) -> ClientResponse: ...


class BundleFailure(Exception):
    """A limit or fatal failure that invalidates the entire output."""


class NetworkPolicyError(Exception):
    """A URL or socket destination violates the fail-closed policy."""


class SecurityPolicyError(NetworkPolicyError):
    """A network destination or integrity check must never be downgraded to fallback."""


class ResourceLimitError(BundleFailure):
    """A hard resource or time budget was exceeded."""


class FontBudgetExceeded(ResourceLimitError):
    """The independent Google Fonts request or byte budget was exceeded."""


def _header(headers: dict[str, str], key: str) -> str | None:
    wanted = key.lower()
    return next((value for name, value in headers.items() if name.lower() == wanted), None)


def _public_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError as exc:
        raise SecurityPolicyError(f"invalid peer IP: {value}") from exc
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if (
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    ):
        raise SecurityPolicyError(f"non-public destination IP blocked: {address}")
    return address


def validate_url(url: str) -> tuple[str, int, str]:
    """Validate a single HTTPS hop and return host, port, request target."""
    try:
        parts = urlsplit(url)
        raw_host = parts.hostname or ""
        if raw_host.endswith("."):
            raise SecurityPolicyError("trailing-dot hostnames are not allowed")
        host = raw_host.lower()
        port = parts.port if parts.port is not None else 443
    except ValueError as exc:
        raise SecurityPolicyError("malformed URL or port") from exc
    if parts.scheme.lower() != "https":
        raise SecurityPolicyError("HTTPS is required")
    if parts.username is not None or parts.password is not None:
        raise SecurityPolicyError("URL user-info is not allowed")
    if host not in ALLOWED_HOSTS:
        if host.endswith(".googleapis.com"):
            raise SecurityPolicyError("Google Fonts and non-approved Google hosts are out of scope")
        raise SecurityPolicyError(f"host is not allowlisted: {host or '(empty)'}")
    if port != 443:
        raise SecurityPolicyError("non-default HTTPS ports are not allowed")
    path = parts.path or "/"
    if host == "fonts.googleapis.com" and path not in {"/css", "/css2"}:
        raise SecurityPolicyError("only the Google Fonts CSS API paths /css and /css2 are supported")
    if host == "fonts.gstatic.com" and not path.lower().endswith(".woff2"):
        raise SecurityPolicyError("only .woff2 files from fonts.gstatic.com are supported")
    target = path
    if parts.query:
        target += "?" + parts.query
    return host, port, target


def resolve_public_ips(host: str, port: int) -> list[str]:
    """Resolve once, reject any unsafe answer, then pin the selected address."""
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SecurityPolicyError(f"DNS resolution failed for {host}: {exc}") from exc
    addresses: list[str] = []
    for answer in answers:
        raw_address = answer[4][0]
        address = str(_public_ip(raw_address))
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise SecurityPolicyError(f"DNS returned no addresses for {host}")
    return addresses


class PinnedHTTPSClient:
    """One-hop HTTPS transport with pinned DNS and peer-IP revalidation.

    It deliberately does not use urllib, requests, proxy environment variables,
    automatic redirects, or connection pooling. TLS SNI and the Host header use
    the original allowlisted hostname while TCP connects to the pinned IP.
    """

    def __init__(
        self,
        *,
        resolver: Callable[[str, int], list[str]] = resolve_public_ips,
        socket_factory: Callable[..., socket.socket] = socket.create_connection,
        tls_context: ssl.SSLContext | None = None,
    ) -> None:
        self.resolver = resolver
        self.socket_factory = socket_factory
        self.tls_context = tls_context or ssl.create_default_context()

    def request_once(
        self,
        url: str,
        *,
        headers: dict[str, str],
        timeout: float,
        max_bytes: int,
        check_deadline: Callable[[], None],
    ) -> ClientResponse:
        host, port, target = validate_url(url)
        pinned_ips = self.resolver(host, port)
        if not pinned_ips:
            raise NetworkPolicyError(f"DNS returned no address for {host}")
        pinned_ip = str(_public_ip(pinned_ips[0]))
        raw_socket: socket.socket | None = None
        tls_socket: socket.socket | None = None
        connection: http.client.HTTPConnection | None = None
        try:
            check_deadline()
            raw_socket = self.socket_factory((pinned_ip, port), timeout=timeout)
            peer_ip = raw_socket.getpeername()[0]
            actual_peer = str(_public_ip(peer_ip))
            if actual_peer != pinned_ip:
                raise NetworkPolicyError(
                    f"connected peer {actual_peer} differs from pinned IP {pinned_ip}"
                )
            tls_socket = self.tls_context.wrap_socket(raw_socket, server_hostname=host)
            raw_socket = None
            peer_ip = tls_socket.getpeername()[0]
            actual_peer = str(_public_ip(peer_ip))
            if actual_peer != pinned_ip:
                raise NetworkPolicyError(
                    f"TLS peer {actual_peer} differs from pinned IP {pinned_ip}"
                )
            connection = http.client.HTTPConnection(host, port=port, timeout=timeout)
            connection.sock = tls_socket
            tls_socket = None
            connection.request("GET", target, headers=headers)
            response = connection.getresponse()
            response_headers = {name: value for name, value in response.getheaders()}
            content_length = _header(response_headers, "Content-Length")
            if content_length is not None:
                try:
                    if int(content_length) > max_bytes:
                        raise ResourceLimitError(
                            f"response Content-Length exceeds remaining byte budget ({max_bytes})"
                        )
                except ValueError:
                    pass
            body = bytearray()
            while True:
                check_deadline()
                chunk = response.read(min(64 * 1024, max_bytes - len(body) + 1))
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise ResourceLimitError(
                        f"response body exceeds remaining byte budget ({max_bytes})"
                    )
            return ClientResponse(
                status=response.status,
                headers=response_headers,
                body=bytes(body),
                peer_ip=actual_peer,
            )
        finally:
            if connection is not None:
                connection.close()
            if tls_socket is not None:
                tls_socket.close()
            if raw_socket is not None:
                raw_socket.close()


@dataclass
class BundleResult:
    html: str
    assets: dict[str, bytes]
    report: dict[str, object]

    @property
    def successful(self) -> bool:
        offline = self.report.get("offline", {})
        return isinstance(offline, dict) and not offline.get("unresolved") and not offline.get("limit_exceeded")

    def write(self, output_dir: Path) -> None:
        if not self.successful:
            raise BundleFailure("refusing to write a partial or unresolved offline bundle")
        output_dir.mkdir(parents=True, exist_ok=False)
        (output_dir / "index.html").write_text(self.html, encoding="utf-8")
        for relative_path, data in self.assets.items():
            destination = output_dir / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        (output_dir / "report.json").write_text(
            json.dumps(self.report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


@dataclass
class _Resource:
    url: str
    path: str
    original_bytes: bytes
    output_bytes: bytes
    content_sha256: str
    headers: dict[str, str]
    kind: str


@dataclass
class _ModuleResource:
    requested_url: str
    response_url: str
    path: str
    original_bytes: bytes
    output_bytes: bytes
    content_sha256: str
    headers: dict[str, str]


@dataclass
class _Budget:
    limits: Limits
    clock: Callable[[], float]
    font_budget: bool = False
    started: float = field(init=False)
    deadline: float = field(init=False)
    request_count: int = 0
    downloaded_bytes: int = 0

    def __post_init__(self) -> None:
        self.started = self.clock()
        self.deadline = self.started + self.limits.max_seconds

    def check_time(self) -> None:
        if self.clock() >= self.deadline:
            raise ResourceLimitError("overall download time limit exceeded (60-second budget)")

    def _limit_error(self, message: str) -> ResourceLimitError:
        return FontBudgetExceeded(message) if self.font_budget else ResourceLimitError(message)

    def request_slot(self) -> None:
        self.check_time()
        if self.request_count >= self.limits.max_requests:
            label = "Google Fonts " if self.font_budget else ""
            raise self._limit_error(f"{label}request limit exceeded ({self.limits.max_requests}-request budget)")
        self.request_count += 1

    def remaining_bytes(self, resource_bytes: int) -> int:
        self.check_time()
        resource_remaining = self.limits.max_resource_bytes - resource_bytes
        total_remaining = self.limits.max_total_bytes - self.downloaded_bytes
        if resource_remaining < 0:
            label = "Google Fonts " if self.font_budget else ""
            raise self._limit_error(f"{label}single-resource byte limit exceeded ({self.limits.max_resource_bytes} bytes)")
        if total_remaining < 0:
            label = "Google Fonts " if self.font_budget else ""
            raise self._limit_error(f"{label}total download byte limit exceeded ({self.limits.max_total_bytes} bytes)")
        return min(resource_remaining, total_remaining)


class Bundler:
    def __init__(
        self,
        client: RequestClient | None = None,
        *,
        limits: Limits | None = None,
        clock: Callable[[], float] = time.monotonic,
        font_failure_policy: str = "strict",
    ) -> None:
        self.client = client or PinnedHTTPSClient()
        self.limits = limits or Limits()
        if font_failure_policy not in {"strict", "warn-fallback"}:
            raise ValueError("font_failure_policy must be strict or warn-fallback")
        self.font_failure_policy = font_failure_policy
        self.clock = clock
        self.budget = _Budget(self.limits, clock)
        font_limits = Limits(
            max_resource_bytes=self.limits.max_font_resource_bytes,
            max_total_bytes=self.limits.max_font_total_bytes,
            max_requests=self.limits.max_font_requests,
            max_seconds=self.limits.max_seconds,
            max_redirects=self.limits.max_redirects,
            max_html_bytes=self.limits.max_html_bytes,
        )
        self.font_budget = _Budget(font_limits, clock, font_budget=True)
        self.assets: dict[str, bytes] = {}
        self.resources: dict[str, _Resource] = {}
        self.module_resources: dict[str, _ModuleResource] = {}
        self.module_graph: dict[str, list[str]] = {}
        self.module_request_count = 0
        self.module_downloaded_bytes = 0
        self.react_module_instances: set[str] = set()
        self.local_files: dict[str, bytes] = {}
        self._module_document_url = ""
        self._inline_css_base_url = ""
        self._module_entry_parent = ""
        self._module_import_map = ParsedImportMap("", {}, {})
        self._module_entry_path = ""
        self.download_records: list[dict[str, object]] = []
        self.unresolved: list[dict[str, str]] = []
        self.warnings: list[dict[str, str]] = []
        self._html_base_url = ""
        self._result: BundleResult | None = None

    def bundle(
        self,
        html: str,
        *,
        base_url: str = "https://cdnjs.cloudflare.com/",
        local_files: Mapping[str, bytes] | None = None,
        entry_path: str | None = None,
    ) -> BundleResult:
        encoded = html.encode("utf-8")
        report = self._new_report()
        if len(encoded) > self.limits.max_html_bytes:
            self._unresolved(base_url, "input HTML exceeds parser size limit")
            return self._finish("", report)
        self._html_base_url = base_url
        try:
            self._configure_module_context(local_files, entry_path)
            rewritten = rewrite_module_scripts(html, self)
            parser = _HTMLRewriter(self)
            parser.feed(rewritten)
            parser.close()
            self.budget.check_time()
            return self._finish(parser.output(), report)
        except ESMGraphError as exc:
            self._unresolved(exc.url or base_url, str(exc))
            if "depth limit exceeded" in str(exc):
                offline = report["offline"]
                assert isinstance(offline, dict)
                offline["limit_exceeded"] = str(exc)
            self.assets.clear()
            return self._finish("", report)
        except BundleFailure as exc:
            if not self.unresolved:
                self._unresolved(base_url, str(exc))
            offline = report["offline"]
            assert isinstance(offline, dict)
            offline["limit_exceeded"] = str(exc)
            self.assets.clear()
            return self._finish("", report)

    def _new_report(self) -> dict[str, object]:
        return {
            "schema": 1,
            "offline": {
                "enabled": True,
                "user_agent": CHROME_USER_AGENT,
                "unresolved": self.unresolved,
                "warnings": self.warnings,
                "downloads": self.download_records,
                "removed_sri": [],
                "removed_attributes": [],
                "total_bytes": 0,
                "requests": 0,
                "base_bytes": 0,
                "base_requests": 0,
                "font_bytes": 0,
                "font_requests": 0,
                "font_failure_policy": self.font_failure_policy,
                "font_limits": {
                    "max_requests": self.limits.max_font_requests,
                    "max_resource_bytes": self.limits.max_font_resource_bytes,
                    "max_total_bytes": self.limits.max_font_total_bytes,
                },
                "modules": [],
                "module_cycles": [],
                "module_bytes": 0,
                "module_requests": 0,
                "module_limits": {
                    "max_depth": self.limits.max_module_depth,
                    "max_requests": self.limits.max_module_requests,
                    "max_resource_bytes": self.limits.max_module_resource_bytes,
                    "max_total_bytes": self.limits.max_module_total_bytes,
                },
                "elapsed_seconds": 0.0,
                "tailwind_play_cdn_dev_only": False,
                "cdn_access_notice": "When opted in, c2a connects to allowlisted external CDNs to retrieve resources.",
            },
        }

    def _finish(self, rewritten_html: str, report: dict[str, object]) -> BundleResult:
        offline = report["offline"]
        assert isinstance(offline, dict)
        offline["base_bytes"] = self.budget.downloaded_bytes
        offline["base_requests"] = self.budget.request_count
        offline["font_bytes"] = self.font_budget.downloaded_bytes
        offline["font_requests"] = self.font_budget.request_count
        offline["module_bytes"] = self.module_downloaded_bytes
        offline["module_requests"] = self.module_request_count
        offline["modules"] = [
            {
                "url": resource.requested_url,
                "final_url": resource.response_url,
                "local_path": resource.path,
                "bytes": len(resource.original_bytes),
                "content_sha256": resource.content_sha256,
            }
            for resource in self.module_resources.values()
        ]
        components = strongly_connected_components(self.module_graph)
        offline["module_cycles"] = [
            component
            for component in components
            if len(component) > 1
            or any(node in self.module_graph.get(node, []) for node in component)
        ]
        offline["total_bytes"] = self.budget.downloaded_bytes + self.font_budget.downloaded_bytes
        offline["requests"] = self.budget.request_count + self.font_budget.request_count
        offline["elapsed_seconds"] = round(max(0.0, self.clock() - self.budget.started), 3)
        offline["tailwind_play_cdn_dev_only"] = any(
            record.get("host") == "cdn.tailwindcss.com" for record in self.download_records
        )
        offline["removed_sri"] = [
            {"url": record["url"], "integrity": value}
            for record in self.download_records
            for value in record.get("removed_sri", [])
        ]
        offline["removed_attributes"] = [
            {"url": record["url"], "attribute": value}
            for record in self.download_records
            for value in record.get("removed_attributes", [])
        ]
        if offline["tailwind_play_cdn_dev_only"]:
            self._warn(
                "TAILWIND_PLAY_CDN_DEV_ONLY",
                "Tailwind Play CDN is for development only and is not intended for production.",
            )
        result = BundleResult(rewritten_html, self.assets, report)
        self._result = result
        return result

    def _unresolved(self, url: str, reason: str) -> None:
        self.unresolved.append({"url": url, "reason": reason})

    def _warn(self, code: str, detail: str, url: str = "") -> None:
        warning = {"code": code, "detail": detail}
        if url:
            warning["url"] = url
        if warning not in self.warnings:
            self.warnings.append(warning)

    def _record_removed_attribute(self, url: str, attribute: str) -> None:
        for record in self.download_records:
            if record.get("url") == url:
                removed = record.setdefault("removed_attributes", [])
                assert isinstance(removed, list)
                if attribute not in removed:
                    removed.append(attribute)

    def _absolute_reference(self, reference: str, base_url: str) -> str | None:
        value = reference.strip().strip("\"'")
        if not value or value.startswith(("#", "data:", "blob:", "javascript:")):
            return None
        if value.startswith("//"):
            return "https:" + value
        parts = urlsplit(value)
        if not parts.scheme and not parts.netloc:
            base_parts = urlsplit(base_url)
            base_host = (base_parts.hostname or "").lower()
            if base_parts.scheme.lower() != "https" or base_host not in ALLOWED_HOSTS:
                return None
        if parts.scheme and parts.scheme.lower() not in {"http", "https"}:
            return None
        absolute = urljoin(base_url, value)
        absolute_parts = urlsplit(absolute)
        # Fragments are not sent in HTTP requests, but remain part of the source URL
        # only when the HTML itself is not rewritten (the fragment has no asset bytes).
        return urlunsplit(
            (absolute_parts.scheme, absolute_parts.netloc, absolute_parts.path, absolute_parts.query, "")
        )

    def _is_module_url(self, url: str) -> bool:
        parts = urlsplit(url)
        path = parts.path.lower()
        query = parts.query.lower()
        host = (parts.hostname or "").lower()
        return host == "esm.sh" or "+esm" in path or path.endswith(".mjs") or bool(
            re.search(r"(?:^|&)module(?:=|&|$)", query)
        )

    def _request(self, url: str, *, resource_bytes: int, module: bool = False) -> ClientResponse:
        visited: set[str] = set()
        current = url
        redirect_count = 0
        if module and _looks_like_google_fonts(url):
            raise SecurityPolicyError("Google Fonts resources are not JavaScript modules")
        budget = self.font_budget if _looks_like_google_fonts(url) else self.budget
        while True:
            self.budget.check_time()
            host, _, _ = validate_url(current)
            if module and host in {"fonts.googleapis.com", "fonts.gstatic.com"}:
                raise SecurityPolicyError("Google Fonts resources are not JavaScript modules")
            if self._is_module_url(current) and host in MODULE_HOSTS and not module:
                raise NetworkPolicyError("ESM/module URL is out of scope")
            if current in visited:
                raise SecurityPolicyError("redirect loop detected")
            visited.add(current)
            if module and self.module_request_count >= self.limits.max_module_requests:
                raise ResourceLimitError(
                    f"ESM module request limit exceeded ({self.limits.max_module_requests}-request budget)"
                )
            budget.request_slot()
            remaining = budget.remaining_bytes(resource_bytes)
            module_byte_limit: str | None = None
            if module:
                module_resource_remaining = self.limits.max_module_resource_bytes - resource_bytes
                module_total_remaining = self.limits.max_module_total_bytes - self.module_downloaded_bytes
                if module_resource_remaining < 0:
                    raise ResourceLimitError(
                        f"ESM module single-resource byte limit exceeded ({self.limits.max_module_resource_bytes} bytes)"
                    )
                if module_total_remaining < 0:
                    raise ResourceLimitError(
                        f"ESM module total byte limit exceeded ({self.limits.max_module_total_bytes} bytes)"
                    )
                if module_resource_remaining <= min(remaining, module_total_remaining):
                    module_byte_limit = (
                        "ESM module single-resource byte limit exceeded "
                        f"({self.limits.max_module_resource_bytes} bytes)"
                    )
                elif module_total_remaining <= remaining:
                    module_byte_limit = (
                        "ESM module total byte limit exceeded "
                        f"({self.limits.max_module_total_bytes} bytes)"
                    )
                remaining = min(remaining, module_resource_remaining, module_total_remaining)
                self.module_request_count += 1
            headers = {
                "User-Agent": CHROME_USER_AGENT,
                "Accept-Encoding": "identity",
                "Accept": "*/*",
                "Connection": "close",
            }
            try:
                response = self.client.request_once(
                    current,
                    headers=headers,
                    timeout=max(0.05, min(10.0, budget.deadline - self.clock())),
                    max_bytes=remaining,
                    check_deadline=self.budget.check_time,
                )
            except ResourceLimitError as exc:
                self.budget.check_time()
                if budget.font_budget:
                    raise FontBudgetExceeded(str(exc)) from exc
                if module and module_byte_limit:
                    raise ResourceLimitError(module_byte_limit) from exc
                raise
            self.budget.check_time()
            body_size = len(response.body)
            resource_bytes += body_size
            budget.downloaded_bytes += body_size
            if module:
                self.module_downloaded_bytes += body_size
            if body_size > budget.limits.max_resource_bytes:
                label = "Google Fonts " if budget.font_budget else ""
                raise budget._limit_error(f"{label}single-resource byte limit exceeded ({budget.limits.max_resource_bytes} bytes)")
            if budget.downloaded_bytes > budget.limits.max_total_bytes:
                label = "Google Fonts " if budget.font_budget else ""
                raise budget._limit_error(f"{label}total download byte limit exceeded ({budget.limits.max_total_bytes} bytes)")
            if module and resource_bytes > self.limits.max_module_resource_bytes:
                raise ResourceLimitError(
                    f"ESM module single-resource byte limit exceeded ({self.limits.max_module_resource_bytes} bytes)"
                )
            if module and self.module_downloaded_bytes > self.limits.max_module_total_bytes:
                raise ResourceLimitError(
                    f"ESM module total byte limit exceeded ({self.limits.max_module_total_bytes} bytes)"
                )
            response_headers = dict(response.headers)
            if response.status in {301, 302, 303, 307, 308}:
                location = _header(response_headers, "Location")
                if not location:
                    raise SecurityPolicyError("redirect response is missing Location")
                redirect_count += 1
                if redirect_count > self.limits.max_redirects:
                    raise SecurityPolicyError("redirect hop limit exceeded")
                current = urljoin(current, location)
                # Validate every next hop before opening a socket; fallback cannot bypass this.
                validate_url(current)
                continue
            if response.status != 200:
                raise NetworkPolicyError(f"CDN returned HTTP {response.status}")
            encoding = _header(response_headers, "Content-Encoding")
            if encoding and encoding.lower() not in {"identity"}:
                raise NetworkPolicyError("compressed Content-Encoding is unsupported")
            return ClientResponse(
                response.status, response_headers, response.body, response.peer_ip, current
            )

    def _local_path(self, url: str) -> str:
        name = Path(urlsplit(url).path).name
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-") or "resource.bin"
        if safe_name in {".", ".."}:
            safe_name = "resource.bin"
        token = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        return f"c2a-offline-assets/{token}-{safe_name}"

    def _normalize_module_url(self, url: str) -> str:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme == "file":
            if parts.netloc:
                raise ESMGraphError("local module URL must not contain a host", url=url)
            netloc = ""
        elif scheme in {"http", "https"}:
            if parts.username is not None or parts.password is not None:
                raise ESMGraphError("module URL user-info is not allowed", url=url)
            host = (parts.hostname or "").lower()
            netloc = host
            try:
                port = parts.port
            except ValueError as exc:
                raise ESMGraphError("malformed module URL port", url=url) from exc
            if port and port != 443:
                netloc = f"{host}:{port}"
        else:
            raise ESMGraphError(f"unsupported module URL scheme: {scheme or '(empty)'}", url=url)
        # Keep the query as part of module identity and cache/local-asset keys.
        return urlunsplit((scheme, netloc, parts.path, parts.query, ""))

    def _configure_module_context(
        self,
        local_files: Mapping[str, bytes] | None,
        entry_path: str | None,
    ) -> None:
        self.local_files = {}
        if local_files:
            for raw_path, payload in local_files.items():
                if not isinstance(raw_path, str) or "\\" in raw_path or raw_path.startswith("/"):
                    raise ESMGraphError("project module paths must be relative POSIX paths")
                normalized = posixpath.normpath(raw_path)
                if normalized != raw_path or normalized in {"", ".", ".."} or normalized.startswith("../"):
                    raise ESMGraphError(f"unsafe project module path: {raw_path}")
                if not isinstance(payload, (bytes, bytearray)):
                    raise ESMGraphError(f"project module is not bytes: {raw_path}")
                self.local_files[normalized] = bytes(payload)
        if self.local_files:
            selected = entry_path or "index.html"
            if "\\" in selected or selected.startswith("/"):
                raise ESMGraphError("entry path must be a relative POSIX path")
            normalized_entry = posixpath.normpath(selected)
            if normalized_entry != selected or selected not in self.local_files:
                raise ESMGraphError(f"project entry is missing or unsafe: {selected}")
            self._module_entry_path = selected
            self._module_document_url = "file:///" + quote(selected, safe="/")
            self._module_entry_parent = posixpath.dirname(selected) or "."
        else:
            self._module_entry_path = ""
            self._module_document_url = self._html_base_url
            self._module_entry_parent = "."
        self._inline_css_base_url = self._module_document_url
        self._module_import_map = ParsedImportMap(self._module_document_url, {}, {})

    def _local_file_path(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme != "file" or parts.netloc:
            raise ESMGraphError("module does not refer to a project-local file", url=url)
        path = unquote(parts.path).lstrip("/")
        normalized = posixpath.normpath(path)
        if (
            not path
            or path.startswith("/")
            or normalized in {"", ".", ".."}
            or normalized.startswith("../")
            or normalized not in self.local_files
        ):
            raise ESMGraphError(f"local module is not present in the project: {path}", url=url)
        return normalized

    def _resolve_html_module_reference(self, reference: str, document_url: str) -> str:
        value = reference.strip()
        if not value or value.startswith(("#", "data:", "blob:", "javascript:")):
            raise ESMGraphError("empty or non-fetchable module script src", url=document_url)
        if value.startswith("//"):
            value = "https:" + value
        parts = urlsplit(value)
        if parts.scheme.lower() in {"http", "https", "file"}:
            return self._normalize_module_url(value)
        if parts.scheme:
            raise ESMGraphError(f"unsupported module script URL scheme: {parts.scheme}", url=value)
        if not self.local_files:
            raise ESMGraphError(
                "relative module script src requires a validated project file mapping",
                url=document_url,
            )
        return self._normalize_module_url(urljoin(document_url, value))

    def _module_local_path(self, identity_url: str, response_url: str) -> str:
        name = posixpath.basename(urlsplit(response_url).path) or "module"
        stem = Path(name).stem or name
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or "module"
        token = hashlib.sha256(identity_url.encode("utf-8")).hexdigest()[:16]
        return f"c2a-offline-assets/{token}-{safe_stem}.mjs"

    @staticmethod
    def _module_local_reference(parent: str, target_path: str) -> str:
        relative = posixpath.relpath(target_path, start=parent or ".")
        if not relative.startswith((".", "/")):
            relative = "./" + relative
        return relative

    def _account_local_module_bytes(self, body: bytes, url: str) -> None:
        if len(body) > self.limits.max_module_resource_bytes:
            raise ResourceLimitError(
                f"ESM module single-resource byte limit exceeded ({self.limits.max_module_resource_bytes} bytes): {url}"
            )
        if self.module_downloaded_bytes + len(body) > self.limits.max_module_total_bytes:
            raise ResourceLimitError(
                f"ESM module total byte limit exceeded ({self.limits.max_module_total_bytes} bytes)"
            )
        self.module_downloaded_bytes += len(body)

    @staticmethod
    def _react_root_candidate(url: str) -> bool:
        parts = urlsplit(url)
        segments = [unquote(segment).lower() for segment in parts.path.split("/") if segment]
        for index, segment in enumerate(segments):
            package_segment = segment.lstrip("*")
            is_react_package = package_segment == "react" or package_segment.startswith(
                "react@"
            )
            if is_react_package:
                rest = segments[index + 1 :]
                if rest in (
                    [],
                    ["+esm"],
                    ["index.js"],
                    ["react.mjs"],
                    ["react.development.mjs"],
                    ["react.production.min.mjs"],
                    ["es2022", "react.mjs"],
                    ["es2022", "react.development.mjs"],
                    ["es2022", "react.production.min.mjs"],
                ):
                    return True
                return (
                    len(rest) == 2
                    and rest[0].startswith("es")
                    and (rest[0] == "esnext" or (len(rest[0]) == 6 and rest[0][2:].isdigit()))
                    and rest[1] in {"react.mjs", "react.development.mjs", "react.production.min.mjs"}
                )
            if (
                segment == "node_modules"
                and index + 1 < len(segments)
                and segments[index + 1].lstrip("*") == "react"
            ):
                rest = segments[index + 2 :]
                return rest in (["index.js"], ["cjs", "react.production.min.js"])
        return False

    def _register_react_instance(
        self,
        resource: _ModuleResource,
        dependencies: list[_ModuleResource],
    ) -> None:
        if not self._react_root_candidate(resource.response_url) and not self._react_root_candidate(
            resource.requested_url
        ):
            return
        if any(
            self._react_root_candidate(dependency.response_url)
            or self._react_root_candidate(dependency.requested_url)
            for dependency in dependencies
        ):
            return
        self.react_module_instances.add(resource.requested_url)
        if len(self.react_module_instances) > 1:
            instances = ", ".join(sorted(self.react_module_instances))
            raise ESMGraphError(
                f"duplicate React module instances detected; all imports must resolve to one URL: {instances}",
                url=resource.requested_url,
            )

    def _bundle_inline_module(
        self,
        source: str,
        *,
        source_url: str,
        depth: int,
        import_map: ParsedImportMap,
        module_id: str,
        output_parent: str,
        source_location: str,
    ) -> str:
        if depth > self.limits.max_module_depth:
            raise ESMGraphError(
                f"ESM module depth limit exceeded ({self.limits.max_module_depth}) at {source_location}",
                url=source_url,
            )
        body = source.encode("utf-8")
        self._account_local_module_bytes(body, source_url)
        identity = f"{module_id}@{source_url}"
        self.module_graph.setdefault(identity, [])
        edges = find_import_edges(source)
        replacements = []
        for edge in edges:
            try:
                resolved = resolve_specifier(edge.specifier, source_url, import_map)
            except ESMGraphError as exc:
                raise ESMGraphError(
                    f"{source_location}:{edge.line}:{edge.column}: {exc}", url=source_url
                ) from exc
            dependency = self._bundle_module_entry(
                resolved,
                depth=depth + 1,
                import_map=import_map,
                integrity=None,
                source_location=f"{source_location}:{edge.line}:{edge.column}",
            )
            self.module_graph[identity].append(dependency.requested_url)
            replacements.append(
                (
                    edge,
                    self._module_local_reference(output_parent, dependency.path),
                )
            )
        return rewrite_import_specifiers(source, replacements)

    def _bundle_module_entry(
        self,
        url: str,
        *,
        depth: int,
        import_map: ParsedImportMap,
        integrity: str | None,
        source_location: str,
    ) -> _ModuleResource:
        identity_url = self._normalize_module_url(url)
        existing = self.module_resources.get(identity_url)
        if existing is not None:
            if integrity:
                self._verify_sri(identity_url, existing.original_bytes, integrity)
                for record in self.download_records:
                    if record.get("url") == identity_url and integrity not in record.get("removed_sri", []):
                        values = record.get("removed_sri")
                        assert isinstance(values, list)
                        values.append(integrity)
                        record["sri_verified"] = True
            return existing
        if depth > self.limits.max_module_depth:
            raise ESMGraphError(
                f"ESM module depth limit exceeded ({self.limits.max_module_depth}) at {source_location}",
                url=identity_url,
            )

        parts = urlsplit(identity_url)
        is_local = parts.scheme == "file"
        if is_local:
            local_path = self._local_file_path(identity_url)
            if local_path.lower().endswith((".css", ".json", ".wasm")):
                raise ESMGraphError(
                    f"non-JavaScript module dependency is unsupported: {local_path}", url=identity_url
                )
            body = self.local_files[local_path]
            final_url = identity_url
            headers = {"Content-Type": "application/javascript"}
            self._account_local_module_bytes(body, identity_url)
        else:
            try:
                host, _, _ = validate_url(identity_url)
                if host in {"fonts.googleapis.com", "fonts.gstatic.com"}:
                    raise SecurityPolicyError("Google Fonts URLs cannot be used as ESM modules")
                response = self._request(identity_url, resource_bytes=0, module=True)
            except BundleFailure as exc:
                self._unresolved(identity_url, str(exc))
                raise
            except NetworkPolicyError as exc:
                self._unresolved(identity_url, str(exc))
                raise ESMGraphError(str(exc), url=identity_url) from exc
            except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
                self._unresolved(identity_url, str(exc))
                raise ESMGraphError(f"module request failed: {exc}", url=identity_url) from exc
            body = response.body
            final_url = self._normalize_module_url(response.final_url or identity_url)
            headers = response.headers
            content_type = (_header(headers, "Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type and content_type not in {
                "application/javascript",
                "text/javascript",
                "application/ecmascript",
                "text/ecmascript",
                "application/x-javascript",
            }:
                raise ESMGraphError(
                    f"module response has unsupported Content-Type {content_type!r}", url=identity_url
                )

        if urlsplit(final_url).scheme != "file":
            try:
                validate_url(final_url)
            except NetworkPolicyError as exc:
                self._unresolved(final_url, str(exc))
                raise ESMGraphError(str(exc), url=final_url) from exc
        path = self._module_local_path(identity_url, final_url)
        resource = _ModuleResource(
            requested_url=identity_url,
            response_url=final_url,
            path=path,
            original_bytes=body,
            output_bytes=body,
            content_sha256=hashlib.sha256(body).hexdigest(),
            headers=dict(headers),
        )
        # Register the node before walking dependencies so cycles terminate by identity URL.
        self.module_resources[identity_url] = resource
        self.module_graph.setdefault(identity_url, [])
        self.assets[path] = body
        record: dict[str, object] | None = None
        if not is_local:
            record = {
                "url": identity_url,
                "original_url": identity_url,
                "final_url": final_url,
                "host": (urlsplit(identity_url).hostname or "").lower(),
                "status": 200,
                "bytes": len(body),
                "content_sha256": resource.content_sha256,
                "local_path": path,
                "removed_sri": [],
                "removed_attributes": [],
                "user_agent": CHROME_USER_AGENT,
                "kind": "module",
            }
            self.download_records.append(record)
        try:
            removed_sri = self._verify_sri(identity_url, body, integrity)
            if removed_sri and record is not None:
                record["removed_sri"].append(removed_sri)
                record["sri_verified"] = True
            source = body.decode("utf-8")
            edges = find_import_edges(source)
            replacements = []
            dependencies: list[_ModuleResource] = []
            for edge in edges:
                try:
                    resolved = resolve_specifier(edge.specifier, final_url, import_map)
                except ESMGraphError as exc:
                    raise ESMGraphError(
                        f"{source_location}:{edge.line}:{edge.column}: {exc}", url=identity_url
                    ) from exc
                dependency = self._bundle_module_entry(
                    resolved,
                    depth=depth + 1,
                    import_map=import_map,
                    integrity=None,
                    source_location=f"{source_location}:{edge.line}:{edge.column}",
                )
                dependencies.append(dependency)
                self.module_graph[identity_url].append(dependency.requested_url)
                replacements.append(
                    (
                        edge,
                        self._module_local_reference(posixpath.dirname(path), dependency.path),
                    )
                )
            self._register_react_instance(resource, dependencies)
            resource.output_bytes = rewrite_import_specifiers(source, replacements).encode("utf-8")
            self.assets[path] = resource.output_bytes
            return resource
        except UnicodeDecodeError as exc:
            raise ESMGraphError("JavaScript module is not valid UTF-8", url=identity_url) from exc
        except SecurityPolicyError as exc:
            self._unresolved(identity_url, str(exc))
            raise ESMGraphError(str(exc), url=identity_url) from exc
        except BundleFailure as exc:
            self._unresolved(identity_url, str(exc))
            raise

    def _verify_sri(self, url: str, body: bytes, integrity: str | None) -> str | None:
        if not integrity:
            return None
        candidates: list[tuple[str, bytes]] = []
        supported = {"sha256": hashlib.sha256, "sha384": hashlib.sha384, "sha512": hashlib.sha512}
        for token in integrity.split():
            digest_token = token.split("?", 1)[0]
            algorithm, separator, encoded_digest = digest_token.partition("-")
            if not separator or algorithm not in supported:
                continue
            try:
                digest = base64.b64decode(encoded_digest, validate=True)
            except (ValueError, base64.binascii.Error):
                continue
            candidates.append((algorithm, digest))
        if not candidates:
            raise SecurityPolicyError("SRI has no supported sha256/sha384/sha512 digest")
        matched = any(
            hmac.compare_digest(supported[algorithm](body).digest(), expected)
            for algorithm, expected in candidates
        )
        if not matched:
            raise SecurityPolicyError("SRI mismatch: downloaded bytes match no declared supported digest")
        return integrity

    def _font_fallback(self, url: str, reason: str) -> None:
        self._warn(
            "GOOGLE_FONTS_FALLBACK",
            "Google Fonts could not be bundled; the system font will be used when available.",
            url,
        )
        for warning in self.warnings:
            if warning.get("code") == "GOOGLE_FONTS_FALLBACK" and warning.get("url") == url:
                warning["reason"] = reason

    def _resource(
        self,
        url: str,
        *,
        kind: str,
        integrity: str | None = None,
        css_level: int = 0,
    ) -> str | None:
        is_font = _looks_like_google_fonts(url)
        try:
            host, _, _ = validate_url(url)
            if self._is_module_url(url) and host in MODULE_HOSTS:
                raise NetworkPolicyError("ESM/module URL is out of scope")
            existing = self.resources.get(url)
            if existing is None:
                response = self._request(url, resource_bytes=0)
                body = response.body
                if kind == "script" and _looks_like_esm(body):
                    raise NetworkPolicyError("downloaded JavaScript appears to be an ESM module")
                path = self._local_path(url)
                resource = _Resource(
                    url=url,
                    path=path,
                    original_bytes=body,
                    output_bytes=body,
                    content_sha256=hashlib.sha256(body).hexdigest(),
                    headers=response.headers,
                    kind=kind,
                )
                self.resources[url] = resource
                self.assets[path] = body
                record: dict[str, object] = {
                    "url": url,
                    "original_url": url,
                    "host": host,
                    "status": 200,
                    "bytes": len(body),
                    "content_sha256": resource.content_sha256,
                    "local_path": path,
                    "removed_sri": [],
                    "removed_attributes": [],
                    "user_agent": CHROME_USER_AGENT,
                }
                self.download_records.append(record)
                if kind == "css":
                    try:
                        css_text = body.decode("utf-8")
                    except UnicodeDecodeError as exc:
                        raise NetworkPolicyError("stylesheet is not valid UTF-8") from exc
                    transformed = self._rewrite_css(
                        css_text,
                        base_url=url,
                        css_level=css_level,
                        css_path=path,
                    )
                    resource.output_bytes = transformed.encode("utf-8")
                    self.assets[path] = resource.output_bytes
            else:
                resource = existing
            removed_sri = self._verify_sri(url, resource.original_bytes, integrity)
            if removed_sri is not None:
                for record in self.download_records:
                    if record.get("url") == url:
                        values = record.get("removed_sri")
                        assert isinstance(values, list)
                        if removed_sri not in values:
                            values.append(removed_sri)
                        record["sri_verified"] = True
            return resource.path
        except FontBudgetExceeded as exc:
            if is_font and self.font_failure_policy == "warn-fallback":
                self._font_fallback(url, str(exc))
                return None
            self._unresolved(url, str(exc))
            raise
        except ResourceLimitError as exc:
            self._unresolved(url, str(exc))
            raise
        except NetworkPolicyError as exc:
            if is_font and self.font_failure_policy == "warn-fallback" and not isinstance(exc, SecurityPolicyError):
                self._font_fallback(url, str(exc))
                return None
            self._unresolved(url, str(exc))
            return None
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            if is_font and self.font_failure_policy == "warn-fallback":
                self._font_fallback(url, str(exc))
                return None
            self._unresolved(url, str(exc))
            return None

    def _rewrite_css(
        self,
        css_text: str,
        *,
        base_url: str,
        css_level: int,
        css_path: str | None = None,
    ) -> str:
        import_pattern = re.compile(
            r"@import\s+(?:url\(\s*(?:(?P<quote>['\"])(?P<quoted_url>.*?)\1|(?P<unquoted_url>[^)\s]+))\s*\)|(?P<bare_quote>['\"])(?P<bare_url>.*?)\4)\s*(?P<media>[^;]*);?",
            re.IGNORECASE | re.DOTALL,
        )
        import_matches = list(import_pattern.finditer(css_text))
        import_spans = [match.span() for match in import_matches]
        replacements: list[tuple[int, int, str]] = []
        for match in import_matches:
            reference = match.group("quoted_url") or match.group("unquoted_url") or match.group("bare_url")
            absolute = self._absolute_reference(reference, base_url)
            if absolute is None and urlsplit(base_url).scheme == "file":
                absolute = urljoin(base_url, reference)
            absolute = absolute or reference
            if _is_google_fonts_api_url(absolute):
                if css_level >= 2:
                    reason = "CSS traversal exceeds the two-level limit"
                    if self.font_failure_policy == "warn-fallback":
                        self._font_fallback(absolute, reason)
                        replacements.append((match.start(), match.end(), ""))
                    else:
                        self._unresolved(absolute, reason)
                    continue
                path = self._resource(absolute, kind="css", css_level=css_level + 1)
                if path is None:
                    if self.font_failure_policy == "warn-fallback":
                        replacements.append((match.start(), match.end(), ""))
                    continue
                resource = self.resources[absolute]
                try:
                    imported_css = resource.original_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    # _resource already records or reports a font fallback for this resource.
                    if self.font_failure_policy == "warn-fallback":
                        replacements.append((match.start(), match.end(), ""))
                    continue
                imported_css = self._rewrite_css(
                    imported_css,
                    base_url=absolute,
                    css_level=css_level + 1,
                    css_path=css_path,
                )
                media = (match.group("media") or "").strip()
                if media:
                    imported_css = f"@media {media} {{\n{imported_css}\n}}"
                replacements.append((match.start(), match.end(), imported_css))
            elif urlsplit(absolute).scheme == "file" and self.local_files:
                try:
                    local_css = self._local_file_path(absolute)
                    if not local_css.lower().endswith(".css"):
                        raise ESMGraphError("local CSS @import target is not a .css file", url=absolute)
                except ESMGraphError as exc:
                    self._unresolved(absolute, str(exc))
            elif urlsplit(absolute).scheme in {"http", "https"}:
                if css_level >= 2:
                    self._unresolved(absolute, "CSS @import traversal exceeds the two-level limit")
                    continue
                try:
                    host, _, _ = validate_url(absolute)
                    if self._is_module_url(absolute) and host in MODULE_HOSTS:
                        raise NetworkPolicyError("ESM/module URL is not a CSS @import target")
                    local_path = self._resource(
                        absolute, kind="css", css_level=css_level + 1
                    )
                    if local_path is not None:
                        local_reference = (
                            posixpath.relpath(local_path, start=posixpath.dirname(css_path) or ".")
                            if css_path
                            else local_path
                        )
                        media = (match.group("media") or "").strip()
                        suffix = f" {media}" if media else ""
                        replacements.append(
                            (match.start(), match.end(), f'@import url("{local_reference}"){suffix};')
                        )
                except NetworkPolicyError as exc:
                    self._unresolved(absolute, str(exc))
            else:
                self._unresolved(absolute, "CSS @import target is outside the supported local/CSS scope")

        url_pattern = re.compile(r"url\(\s*(?P<quote>['\"]?)(?P<url>.*?)(?P=quote)\s*\)", re.IGNORECASE)
        for match in url_pattern.finditer(css_text):
            if any(start <= match.start() < end for start, end in import_spans):
                continue
            reference = match.group("url").strip()
            absolute = self._absolute_reference(reference, base_url)
            if absolute is None:
                continue
            try:
                host, _, _ = validate_url(absolute)
                if self._is_module_url(absolute) and host in MODULE_HOSTS:
                    raise NetworkPolicyError("ESM/module URL is out of scope")
                looks_css = urlsplit(absolute).path.lower().endswith(".css")
                if looks_css and css_level >= 2:
                    raise NetworkPolicyError("CSS traversal exceeds the two-level limit")
                is_font_file = _is_google_font_file_url(absolute)
                path = self._resource(
                    absolute,
                    kind="css" if looks_css else "font" if is_font_file else "asset",
                    css_level=css_level + 1 if looks_css else 0,
                )
                if path is None:
                    if is_font_file and self.font_failure_policy == "warn-fallback":
                        replacements.append((match.start(), match.end(), 'url("data:font/woff2;base64,")'))
                    continue
                local_reference = (
                    posixpath.relpath(path, start=posixpath.dirname(css_path) or ".")
                    if css_path
                    else path
                )
                replacements.append((match.start(), match.end(), f'url("{local_reference}")'))
            except NetworkPolicyError as exc:
                self._unresolved(absolute, str(exc))
        transformed = css_text
        for start, end, value in sorted(replacements, reverse=True):
            transformed = transformed[:start] + value + transformed[end:]
        return transformed


class _HTMLRewriter(HTMLParser):
    def __init__(self, bundler: Bundler) -> None:
        super().__init__(convert_charrefs=False)
        self.bundler = bundler
        self.parts: list[str] = []
        self.style_depth = 0
        self.in_importmap = False

    def output(self) -> str:
        return "".join(self.parts)

    def _is_bundled_module_reference(self, reference: str) -> bool:
        parts = urlsplit(reference)
        if parts.scheme or parts.netloc or parts.query or parts.fragment:
            return False
        resolved = posixpath.normpath(unquote(parts.path))
        return any(resource.path == resolved for resource in self.bundler.module_resources.values())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw = self.get_starttag_text() or f"<{tag}>"
        normalized = {name.lower(): value for name, value in attrs}
        replacements: dict[str, str] = {}
        removals: set[str] = set()
        if tag.lower() in {"img", "iframe", "video", "audio", "source"}:
            for attr in ("src", "poster"):
                reference = normalized.get(attr)
                if reference and self._is_external(reference):
                    self.bundler._warn(
                        "OFFLINE_SCOPE_MEDIA",
                        f"External <{tag.lower()}> {attr} is outside offline-bundling scope and may not work offline.",
                        reference,
                    )
            srcset = normalized.get("srcset")
            if srcset:
                for candidate in srcset.split(","):
                    reference = candidate.strip().split(None, 1)[0] if candidate.strip() else ""
                    if reference and self._is_external(reference):
                        self.bundler._warn(
                            "OFFLINE_SCOPE_MEDIA",
                            f"External <{tag.lower()}> srcset is outside offline-bundling scope and may not work offline.",
                            reference,
                        )
        if tag.lower() == "script":
            script_type = (normalized.get("type") or "").strip().lower()
            if script_type == "importmap":
                self.in_importmap = True
                self.bundler._unresolved("inline:importmap", "embedded importmap is out of scope")
            src = normalized.get("src")
            if src:
                absolute = self.bundler._absolute_reference(src, self.bundler._html_base_url)
                if absolute is not None:
                    if script_type == "module":
                        if not self._is_bundled_module_reference(src):
                            self.bundler._unresolved(absolute, "HTML module scripts are out of scope")
                    else:
                        local = self.bundler._resource(
                            absolute, kind="script", integrity=normalized.get("integrity")
                        )
                        if local is not None:
                            replacements["src"] = local
                            if normalized.get("integrity"):
                                removals.add("integrity")
                            if normalized.get("integrity") and normalized.get("crossorigin") is not None:
                                removals.add("crossorigin")
                                self.bundler._record_removed_attribute(absolute, "crossorigin")
        elif tag.lower() == "link":
            rel_tokens = set((normalized.get("rel") or "").lower().split())
            href = normalized.get("href")
            if (
                "stylesheet" not in rel_tokens
                and rel_tokens.intersection({"preconnect", "dns-prefetch"})
                and href
                and _is_google_fonts_hint_url(href)
            ):
                return
            if href and "modulepreload" in rel_tokens and not self._is_bundled_module_reference(href):
                absolute = self.bundler._resolve_html_module_reference(
                    href, self.bundler._module_document_url
                )
                resource = self.bundler._bundle_module_entry(
                    absolute,
                    depth=0,
                    import_map=self.bundler._module_import_map,
                    integrity=normalized.get("integrity"),
                    source_location=f"modulepreload {href}",
                )
                replacements["href"] = self.bundler._module_local_reference(
                    ".", resource.path
                )
                if normalized.get("integrity"):
                    removals.add("integrity")
                    if normalized.get("crossorigin") is not None:
                        removals.add("crossorigin")
                        self.bundler._record_removed_attribute(absolute, "crossorigin")
            if href and "stylesheet" in rel_tokens:
                absolute = self.bundler._absolute_reference(href, self.bundler._html_base_url)
                if absolute is not None:
                    local = self.bundler._resource(
                        absolute, kind="css", integrity=normalized.get("integrity"), css_level=1
                    )
                    if local is not None:
                        replacements["href"] = local
                        if normalized.get("integrity"):
                            removals.add("integrity")
                        if normalized.get("integrity") and normalized.get("crossorigin") is not None:
                            removals.add("crossorigin")
                            self.bundler._record_removed_attribute(absolute, "crossorigin")
                    elif _is_google_fonts_api_url(absolute) and self.bundler.font_failure_policy == "warn-fallback":
                        removals.add("href")
        style = normalized.get("style")
        if style and "url(" in style.lower():
            rewritten = self.bundler._rewrite_css(
                style, base_url=self.bundler._inline_css_base_url, css_level=0
            )
            if rewritten != style:
                replacements["style"] = rewritten
        if replacements or removals:
            raw = _edit_tag_attributes(raw, replacements, removals)
        self.parts.append(raw)
        if tag.lower() == "style":
            self.style_depth += 1

    @staticmethod
    def _is_external(reference: str) -> bool:
        value = reference.strip()
        return value.startswith("//") or urlsplit(value).scheme.lower() in {"http", "https"}

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() == "style":
            self.style_depth = max(0, self.style_depth - 1)

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(f"</{tag}>")
        if tag.lower() == "style":
            self.style_depth = max(0, self.style_depth - 1)
        if tag.lower() == "script":
            self.in_importmap = False

    def handle_data(self, data: str) -> None:
        if self.style_depth:
            data = self.bundler._rewrite_css(
                data, base_url=self.bundler._inline_css_base_url, css_level=0
            )
        self.parts.append(data)

    def handle_entityref(self, name: str) -> None:
        self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.parts.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        self.parts.append(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        self.parts.append(f"<!{decl}>")

    def unknown_decl(self, data: str) -> None:
        self.parts.append(f"<![{data}]>")

    def handle_pi(self, data: str) -> None:
        self.parts.append(f"<?{data}>")


def _edit_tag_attributes(
    tag_text: str, replacements: dict[str, str], removals: set[str]
) -> str:
    attr_pattern = re.compile(
        r"(?P<space>\s+)(?P<name>[^\s=/>]+)(?:\s*=\s*(?P<value>\"[^\"]*\"|'[^']*'|[^\s>]+))?"
    )
    patches: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for match in attr_pattern.finditer(tag_text):
        name = match.group("name").lower()
        if name in removals:
            patches.append((match.start(), match.end(), ""))
        elif name in replacements and match.group("value") is not None:
            value = match.group("value")
            quote = value[0] if value.startswith(("\"", "'")) else '"'
            escaped = replacements[name].replace("&", "&amp;").replace(quote, "&#34;" if quote == '"' else "&#39;")
            patches.append((match.start("value"), match.end("value"), f"{quote}{escaped}{quote}"))
            seen.add(name)
    edited = tag_text
    for start, end, value in reversed(patches):
        edited = edited[:start] + value + edited[end:]
    # Attributes in scope are expected to exist because the parser supplied them.
    return edited


def _looks_like_esm(body: bytes) -> bool:
    sample = body[:512 * 1024].decode("utf-8", errors="ignore")
    tokens = _javascript_tokens(sample)
    for index, (kind, value) in enumerate(tokens):
        if kind != "identifier" or value not in {"import", "export"}:
            continue
        previous = tokens[index - 1] if index else None
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if previous in {("punctuation", "."), ("punctuation", "?.")} or following is None:
            continue
        if value == "import":
            if following[0] == "string" or following[1] in {"(", "*", "{", "."}:
                return True
            if following[0] == "identifier":
                return True
        elif following[1] in {"default", "*", "{", "const", "let", "var", "function", "class"} or (
            following[1] == "async"
            and index + 2 < len(tokens)
            and tokens[index + 2][1] == "function"
        ):
            return True
    return False


def _javascript_tokens(source: str) -> list[tuple[str, str]]:
    """Tokenize enough JavaScript syntax to ignore comments and string contents."""
    tokens: list[tuple[str, str]] = []
    index = 0
    while index < len(source):
        char = source[index]
        if char.isspace():
            index += 1
            continue
        if source.startswith("//", index):
            newline = source.find("\n", index + 2)
            index = len(source) if newline < 0 else newline + 1
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            index = len(source) if end < 0 else end + 2
            continue
        if char in "'\"`":
            quote = char
            index += 1
            while index < len(source):
                if source[index] == "\\":
                    index += 2
                elif source[index] == quote:
                    index += 1
                    break
                else:
                    index += 1
            tokens.append(("string", ""))
            continue
        if char.isalpha() or char in "_$":
            end = index + 1
            while end < len(source) and (source[end].isalnum() or source[end] in "_$"):
                end += 1
            tokens.append(("identifier", source[index:end]))
            index = end
            continue
        if source.startswith("?.", index):
            tokens.append(("punctuation", "?."))
            index += 2
            continue
        tokens.append(("punctuation", char))
        index += 1
    return tokens


def _is_google_fonts_hint_url(url: str) -> bool:
    value = url.strip()
    if value.startswith("//"):
        value = "https:" + value
    try:
        host = urlsplit(value).hostname or ""
    except ValueError:
        return False
    return host.lower() in {"fonts.googleapis.com", "fonts.gstatic.com"}


def _looks_like_google_fonts(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in {"fonts.googleapis.com", "fonts.gstatic.com"}


def _is_google_fonts_api_url(url: str) -> bool:
    parts = urlsplit(url)
    return (parts.hostname or "").lower() == "fonts.googleapis.com" and parts.path in {"/css", "/css2"}


def _is_google_font_file_url(url: str) -> bool:
    parts = urlsplit(url)
    return (parts.hostname or "").lower() == "fonts.gstatic.com" and parts.path.lower().endswith(".woff2")


def bundle_html(
    html: str,
    *,
    base_url: str = "https://cdnjs.cloudflare.com/",
    client: RequestClient | None = None,
    limits: Limits | None = None,
    clock: Callable[[], float] = time.monotonic,
    font_failure_policy: str = "strict",
    local_files: Mapping[str, bytes] | None = None,
    entry_path: str | None = None,
) -> BundleResult:
    return Bundler(
        client=client, limits=limits, clock=clock, font_failure_policy=font_failure_policy
    ).bundle(html, base_url=base_url, local_files=local_files, entry_path=entry_path)


def disabled_report() -> dict[str, object]:
    """Describe the default no-network mode without parsing or rewriting HTML."""
    return {
        "enabled": False,
        "user_agent": CHROME_USER_AGENT,
        "unresolved": [],
        "warnings": [],
        "downloads": [],
        "removed_sri": [],
        "removed_attributes": [],
        "total_bytes": 0,
        "requests": 0,
        "base_requests": 0,
        "base_bytes": 0,
        "font_requests": 0,
        "font_bytes": 0,
        "modules": [],
        "module_cycles": [],
        "module_bytes": 0,
        "module_requests": 0,
        "module_limits": {
            "max_depth": 64,
            "max_requests": 150,
            "max_resource_bytes": 5 * MIB,
            "max_total_bytes": 20 * MIB,
        },
        "font_failure_policy": "strict",
        "font_limits": {"max_requests": 512, "max_resource_bytes": 10 * MIB, "max_total_bytes": 100 * MIB},
        "elapsed_seconds": 0.0,
        "tailwind_play_cdn_dev_only": False,
        "cdn_access_notice": "CDN access is disabled unless offline bundling is explicitly enabled.",
    }


def require_complete(result: BundleResult) -> None:
    """Turn any unresolved or limited bundle into a fail-closed build error."""
    if result.successful:
        return
    offline = result.report.get("offline", {})
    offline = offline if isinstance(offline, dict) else {}
    diagnostics: list[str] = []
    unresolved = offline.get("unresolved")
    if isinstance(unresolved, list):
        for entry in unresolved[:5]:
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url") or "(unknown URL)")
            reason = str(entry.get("reason") or "unspecified reason")
            diagnostics.append(f"- {url}: {reason}")
        if len(unresolved) > 5:
            diagnostics.append(f"- ... and {len(unresolved) - 5} more unresolved resource(s)")
    limit_exceeded = offline.get("limit_exceeded")
    if limit_exceeded:
        diagnostics.append(f"- limit_exceeded: {limit_exceeded}")

    message = "Offline CDN bundling did not resolve every supported resource; the build was stopped."
    if diagnostics:
        message += "\nFailure details:\n" + "\n".join(diagnostics)
    error = C2AError(
        "E0201",
        message,
        "Correct the listed unresolved resources and address any reported offline limit before rebuilding.",
    )
    error.offline_report = offline
    raise error


def write_result(result: BundleResult, output_dir: Path) -> None:
    """Write a complete bundle only; unresolved resources never leave partial output."""
    result.write(output_dir)


class MockResponseClient:
    """Deterministic in-process transport for tests; never opens a network socket."""

    def __init__(self, responses: dict[str, ClientResponse]) -> None:
        self.responses = responses
        self.requests: list[tuple[str, dict[str, str]]] = []

    def request_once(
        self,
        url: str,
        *,
        headers: dict[str, str],
        timeout: float,
        max_bytes: int,
        check_deadline: Callable[[], None],
    ) -> ClientResponse:
        check_deadline()
        self.requests.append((url, dict(headers)))
        if url not in self.responses:
            raise OSError(f"no local mock fixture for {url}")
        response = self.responses[url]
        if len(response.body) > max_bytes:
            raise ResourceLimitError("mock response exceeds byte budget")
        return response
