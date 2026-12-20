from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .offline_report import MIB, BundleFailure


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


class ResourceLimitError(BundleFailure):
    """A hard resource or time budget was exceeded."""


class FontBudgetExceeded(ResourceLimitError):
    """The independent Google Fonts request or byte budget was exceeded."""
