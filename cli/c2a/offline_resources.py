from __future__ import annotations

import hashlib
import http.client
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .offline_fonts import looks_like_google_fonts
from .offline_policy import (
    MODULE_HOSTS,
    NetworkPolicyError,
    SecurityPolicyError,
    validate_url,
)
from .offline_report import CHROME_USER_AGENT
from .offline_types import FontBudgetExceeded, ResourceLimitError


@dataclass
class _Resource:
    url: str
    path: str
    original_bytes: bytes
    output_bytes: bytes
    content_sha256: str
    headers: dict[str, str]
    kind: str


class _ResourceContext(Protocol):
    font_failure_policy: str
    resources: dict[str, _Resource]
    assets: dict[str, bytes]
    download_records: list[dict[str, object]]

    def _request(self, url: str, *, resource_bytes: int, module: bool = False): ...

    def _is_module_url(self, url: str) -> bool: ...

    def _local_path(self, url: str) -> str: ...

    def _verify_sri(self, url: str, body: bytes, integrity: str | None) -> str | None: ...

    def _rewrite_css(
        self,
        css_text: str,
        *,
        base_url: str,
        css_level: int,
        css_path: str | None = None,
    ) -> str: ...

    def _font_fallback(self, url: str, reason: str) -> None: ...

    def _unresolved(self, url: str, reason: str) -> None: ...


def fetch_resource(
    context: _ResourceContext,
    url: str,
    *,
    kind: str,
    integrity: str | None = None,
    css_level: int = 0,
    validate_url_fn: Callable[[str], tuple[str, int, str]] = validate_url,
    module_hosts=frozenset(MODULE_HOSTS),
    looks_like_google_fonts_fn: Callable[[str], bool] = looks_like_google_fonts,
    looks_like_esm_fn: Callable[[bytes], bool],
    user_agent: str = CHROME_USER_AGENT,
) -> str | None:
    """Fetch/cache one resource while preserving SRI, CSS and font policy semantics."""
    is_font = looks_like_google_fonts_fn(url)
    try:
        host, _, _ = validate_url_fn(url)
        if context._is_module_url(url) and host in module_hosts:
            raise NetworkPolicyError("ESM/module URL is out of scope")
        existing = context.resources.get(url)
        if existing is None:
            response = context._request(url, resource_bytes=0)
            body = response.body
            if kind == "script" and looks_like_esm_fn(body):
                raise NetworkPolicyError("downloaded JavaScript appears to be an ESM module")
            path = context._local_path(url)
            resource = _Resource(
                url=url,
                path=path,
                original_bytes=body,
                output_bytes=body,
                content_sha256=hashlib.sha256(body).hexdigest(),
                headers=response.headers,
                kind=kind,
            )
            context.resources[url] = resource
            context.assets[path] = body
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
                "user_agent": user_agent,
            }
            context.download_records.append(record)
            if kind == "css":
                try:
                    css_text = body.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise NetworkPolicyError("stylesheet is not valid UTF-8") from exc
                transformed = context._rewrite_css(
                    css_text,
                    base_url=url,
                    css_level=css_level,
                    css_path=path,
                )
                resource.output_bytes = transformed.encode("utf-8")
                context.assets[path] = resource.output_bytes
        else:
            resource = existing
        removed_sri = context._verify_sri(url, resource.original_bytes, integrity)
        if removed_sri is not None:
            for record in context.download_records:
                if record.get("url") == url:
                    values = record.get("removed_sri")
                    assert isinstance(values, list)
                    if removed_sri not in values:
                        values.append(removed_sri)
                    record["sri_verified"] = True
        return resource.path
    except FontBudgetExceeded as exc:
        if is_font and context.font_failure_policy == "warn-fallback":
            context._font_fallback(url, str(exc))
            return None
        context._unresolved(url, str(exc))
        raise
    except ResourceLimitError as exc:
        context._unresolved(url, str(exc))
        raise
    except NetworkPolicyError as exc:
        if (
            is_font
            and context.font_failure_policy == "warn-fallback"
            and not isinstance(exc, SecurityPolicyError)
        ):
            context._font_fallback(url, str(exc))
            return None
        context._unresolved(url, str(exc))
        return None
    except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
        if is_font and context.font_failure_policy == "warn-fallback":
            context._font_fallback(url, str(exc))
            return None
        context._unresolved(url, str(exc))
        return None
