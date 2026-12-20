from __future__ import annotations

import http.client
import socket
import ssl
from collections.abc import Callable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urljoin

from .offline_fonts import looks_like_google_fonts
from .offline_policy import (
    MODULE_HOSTS,
    NetworkPolicyError,
    SecurityPolicyError,
    _header,
    _public_ip,
    resolve_public_ips,
    validate_url,
)
from .offline_report import CHROME_USER_AGENT
from .offline_types import (
    ClientResponse,
    FontBudgetExceeded,
    Limits,
    RequestClient,
    ResourceLimitError,
)


class _BudgetLike(Protocol):
    limits: Limits
    deadline: float
    font_budget: bool
    request_count: int
    downloaded_bytes: int

    def check_time(self) -> None: ...

    def request_slot(self) -> None: ...

    def remaining_bytes(self, resource_bytes: int) -> int: ...

    def _limit_error(self, message: str) -> ResourceLimitError: ...


@dataclass
class FetchContext:
    client: RequestClient
    limits: Limits
    clock: Callable[[], float]
    budget: _BudgetLike
    font_budget: _BudgetLike
    module_request_count: int
    module_downloaded_bytes: int
    is_module_url: Callable[[str], bool]
    validate_url_fn: Callable[[str], tuple[str, int, str]] = validate_url
    header_fn: Callable[[dict[str, str], str], str | None] = _header
    looks_like_google_fonts_fn: Callable[[str], bool] = looks_like_google_fonts
    module_hosts: AbstractSet[str] | frozenset[str] = frozenset(MODULE_HOSTS)
    user_agent: str = CHROME_USER_AGENT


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
        url_validator: Callable[[str], tuple[str, int, str]] = validate_url,
        public_ip: Callable[[str], object] = _public_ip,
        header: Callable[[dict[str, str], str], str | None] = _header,
    ) -> None:
        self.resolver = resolver
        self.socket_factory = socket_factory
        self.tls_context = tls_context or ssl.create_default_context()
        self.url_validator = url_validator
        self.public_ip = public_ip
        self.header = header

    def request_once(
        self,
        url: str,
        *,
        headers: dict[str, str],
        timeout: float,
        max_bytes: int,
        check_deadline: Callable[[], None],
    ) -> ClientResponse:
        host, port, target = self.url_validator(url)
        pinned_ips = self.resolver(host, port)
        if not pinned_ips:
            raise NetworkPolicyError(f"DNS returned no address for {host}")
        pinned_ip = str(self.public_ip(pinned_ips[0]))
        raw_socket: socket.socket | None = None
        tls_socket: socket.socket | None = None
        connection: http.client.HTTPConnection | None = None
        try:
            check_deadline()
            raw_socket = self.socket_factory((pinned_ip, port), timeout=timeout)
            peer_ip = raw_socket.getpeername()[0]
            actual_peer = str(self.public_ip(peer_ip))
            if actual_peer != pinned_ip:
                raise NetworkPolicyError(
                    f"connected peer {actual_peer} differs from pinned IP {pinned_ip}"
                )
            tls_socket = self.tls_context.wrap_socket(raw_socket, server_hostname=host)
            raw_socket = None
            peer_ip = tls_socket.getpeername()[0]
            actual_peer = str(self.public_ip(peer_ip))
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
            content_length = self.header(response_headers, "Content-Length")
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


def request_with_redirects(
    context: FetchContext,
    url: str,
    *,
    resource_bytes: int,
    module: bool = False,
) -> ClientResponse:
    """Perform one resource fetch, validating every redirect and charging budgets."""
    visited: set[str] = set()
    current = url
    redirect_count = 0
    if module and context.looks_like_google_fonts_fn(url):
        raise SecurityPolicyError("Google Fonts resources are not JavaScript modules")
    budget = context.font_budget if context.looks_like_google_fonts_fn(url) else context.budget
    while True:
        context.budget.check_time()
        host, _, _ = context.validate_url_fn(current)
        if module and host in {"fonts.googleapis.com", "fonts.gstatic.com"}:
            raise SecurityPolicyError("Google Fonts resources are not JavaScript modules")
        if context.is_module_url(current) and host in context.module_hosts and not module:
            raise NetworkPolicyError("ESM/module URL is out of scope")
        if current in visited:
            raise SecurityPolicyError("redirect loop detected")
        visited.add(current)
        if module and context.module_request_count >= context.limits.max_module_requests:
            raise ResourceLimitError(
                f"ESM module request limit exceeded ({context.limits.max_module_requests}-request budget)"
            )
        budget.request_slot()
        remaining = budget.remaining_bytes(resource_bytes)
        module_byte_limit: str | None = None
        if module:
            module_resource_remaining = context.limits.max_module_resource_bytes - resource_bytes
            module_total_remaining = (
                context.limits.max_module_total_bytes - context.module_downloaded_bytes
            )
            if module_resource_remaining < 0:
                raise ResourceLimitError(
                    f"ESM module single-resource byte limit exceeded ({context.limits.max_module_resource_bytes} bytes)"
                )
            if module_total_remaining < 0:
                raise ResourceLimitError(
                    f"ESM module total byte limit exceeded ({context.limits.max_module_total_bytes} bytes)"
                )
            if module_resource_remaining <= min(remaining, module_total_remaining):
                module_byte_limit = (
                    "ESM module single-resource byte limit exceeded "
                    f"({context.limits.max_module_resource_bytes} bytes)"
                )
            elif module_total_remaining <= remaining:
                module_byte_limit = (
                    "ESM module total byte limit exceeded "
                    f"({context.limits.max_module_total_bytes} bytes)"
                )
            remaining = min(remaining, module_resource_remaining, module_total_remaining)
            context.module_request_count += 1
        headers = {
            "User-Agent": context.user_agent,
            "Accept-Encoding": "identity",
            "Accept": "*/*",
            "Connection": "close",
        }
        try:
            response = context.client.request_once(
                current,
                headers=headers,
                timeout=max(0.05, min(10.0, budget.deadline - context.clock())),
                max_bytes=remaining,
                check_deadline=context.budget.check_time,
            )
        except ResourceLimitError as exc:
            context.budget.check_time()
            if budget.font_budget:
                raise FontBudgetExceeded(str(exc)) from exc
            if module and module_byte_limit:
                raise ResourceLimitError(module_byte_limit) from exc
            raise
        context.budget.check_time()
        body_size = len(response.body)
        resource_bytes += body_size
        budget.downloaded_bytes += body_size
        if module:
            context.module_downloaded_bytes += body_size
        if body_size > budget.limits.max_resource_bytes:
            label = "Google Fonts " if budget.font_budget else ""
            raise budget._limit_error(
                f"{label}single-resource byte limit exceeded ({budget.limits.max_resource_bytes} bytes)"
            )
        if budget.downloaded_bytes > budget.limits.max_total_bytes:
            label = "Google Fonts " if budget.font_budget else ""
            raise budget._limit_error(
                f"{label}total download byte limit exceeded ({budget.limits.max_total_bytes} bytes)"
            )
        if module and resource_bytes > context.limits.max_module_resource_bytes:
            raise ResourceLimitError(
                f"ESM module single-resource byte limit exceeded ({context.limits.max_module_resource_bytes} bytes)"
            )
        if module and context.module_downloaded_bytes > context.limits.max_module_total_bytes:
            raise ResourceLimitError(
                f"ESM module total byte limit exceeded ({context.limits.max_module_total_bytes} bytes)"
            )
        response_headers = dict(response.headers)
        if response.status in {301, 302, 303, 307, 308}:
            location = context.header_fn(response_headers, "Location")
            if not location:
                raise SecurityPolicyError("redirect response is missing Location")
            redirect_count += 1
            if redirect_count > context.limits.max_redirects:
                raise SecurityPolicyError("redirect hop limit exceeded")
            current = urljoin(current, location)
            context.validate_url_fn(current)
            continue
        if response.status != 200:
            raise NetworkPolicyError(f"CDN returned HTTP {response.status}")
        encoding = context.header_fn(response_headers, "Content-Encoding")
        if encoding and encoding.lower() not in {"identity"}:
            raise NetworkPolicyError("compressed Content-Encoding is unsupported")
        return ClientResponse(
            response.status, response_headers, response.body, response.peer_ip, current
        )
