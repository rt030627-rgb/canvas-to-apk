from __future__ import annotations

import re
from collections.abc import Callable
from typing import Protocol
from urllib.parse import urlsplit


class _FontResourceLike(Protocol):
    original_bytes: bytes


class _GoogleFontsCSSContext(Protocol):
    font_failure_policy: str
    resources: dict[str, _FontResourceLike]

    def _resource(
        self,
        url: str,
        *,
        kind: str,
        integrity: str | None = None,
        css_level: int = 0,
    ) -> str | None: ...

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


def is_google_fonts_hint_url(url: str) -> bool:
    value = url.strip()
    if value.startswith("//"):
        value = "https:" + value
    try:
        host = urlsplit(value).hostname or ""
    except ValueError:
        return False
    return host.lower() in {"fonts.googleapis.com", "fonts.gstatic.com"}


def looks_like_google_fonts(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in {"fonts.googleapis.com", "fonts.gstatic.com"}


def is_google_fonts_api_url(url: str) -> bool:
    parts = urlsplit(url)
    return (parts.hostname or "").lower() == "fonts.googleapis.com" and parts.path in {
        "/css",
        "/css2",
    }


def is_google_font_file_url(url: str) -> bool:
    parts = urlsplit(url)
    return (parts.hostname or "").lower() == "fonts.gstatic.com" and parts.path.lower().endswith(
        ".woff2"
    )


def font_fallback(
    warn: Callable[[str, str, str], None],
    warnings: list[dict[str, str]],
    url: str,
    reason: str,
) -> None:
    """Record the stable user-facing fallback warning and its diagnostic reason."""
    warn(
        "GOOGLE_FONTS_FALLBACK",
        "Google Fonts could not be bundled; the system font will be used when available.",
        url,
    )
    for warning in warnings:
        if warning.get("code") == "GOOGLE_FONTS_FALLBACK" and warning.get("url") == url:
            warning["reason"] = reason


def rewrite_google_fonts_import(
    context: _GoogleFontsCSSContext,
    match: re.Match[str],
    absolute_url: str,
    *,
    css_level: int,
    css_path: str | None,
) -> tuple[bool, str]:
    """Handle one Google Fonts CSS @import, including recursion and fallback policy.

    The boolean says whether the original @import should be replaced. Returning
    ``(False, "")`` preserves it unchanged, matching strict-mode diagnostics.
    """
    if css_level >= 2:
        reason = "CSS traversal exceeds the two-level limit"
        if context.font_failure_policy == "warn-fallback":
            context._font_fallback(absolute_url, reason)
            return True, ""
        context._unresolved(absolute_url, reason)
        return False, ""

    path = context._resource(absolute_url, kind="css", css_level=css_level + 1)
    if path is None:
        if context.font_failure_policy == "warn-fallback":
            return True, ""
        return False, ""
    resource = context.resources[absolute_url]
    try:
        imported_css = resource.original_bytes.decode("utf-8")
    except UnicodeDecodeError:
        # _resource already records or reports a font fallback for this resource.
        if context.font_failure_policy == "warn-fallback":
            return True, ""
        return False, ""
    imported_css = context._rewrite_css(
        imported_css,
        base_url=absolute_url,
        css_level=css_level + 1,
        css_path=css_path,
    )
    media = (match.group("media") or "").strip()
    if media:
        imported_css = f"@media {media} {{\n{imported_css}\n}}"
    return True, imported_css
