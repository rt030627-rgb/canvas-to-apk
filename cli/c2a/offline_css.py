from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Mapping
from collections.abc import Set as AbstractSet
from typing import Protocol
from urllib.parse import urljoin, urlsplit

from .esm_graph import ESMGraphError
from .offline_fonts import (
    is_google_font_file_url,
    is_google_fonts_api_url,
    rewrite_google_fonts_import,
)
from .offline_policy import NetworkPolicyError, validate_url


class _CSSResourceLike(Protocol):
    original_bytes: bytes


class _CSSContext(Protocol):
    font_failure_policy: str
    local_files: Mapping[str, bytes]
    resources: dict[str, _CSSResourceLike]

    def _absolute_reference(self, reference: str, base_url: str) -> str | None: ...

    def _is_module_url(self, url: str) -> bool: ...

    def _local_file_path(self, url: str) -> str: ...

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

    def _unresolved(self, url: str, reason: str) -> None: ...


def rewrite_css(
    context: _CSSContext,
    css_text: str,
    *,
    base_url: str,
    css_level: int,
    css_path: str | None = None,
    validate_url_fn: Callable[[str], tuple[str, int, str]] = validate_url,
    module_hosts: AbstractSet[str] | frozenset[str] = frozenset(),
    google_fonts_api_url: Callable[[str], bool] = is_google_fonts_api_url,
    google_font_file_url: Callable[[str], bool] = is_google_font_file_url,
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
        absolute = context._absolute_reference(reference, base_url)
        if absolute is None and urlsplit(base_url).scheme == "file":
            absolute = urljoin(base_url, reference)
        absolute = absolute or reference
        if google_fonts_api_url(absolute):
            handled, imported_css = rewrite_google_fonts_import(
                context,
                match,
                absolute,
                css_level=css_level,
                css_path=css_path,
            )
            if handled:
                replacements.append((match.start(), match.end(), imported_css))
            continue
        if urlsplit(absolute).scheme == "file" and context.local_files:
            try:
                local_css = context._local_file_path(absolute)
                if not local_css.lower().endswith(".css"):
                    raise ESMGraphError("local CSS @import target is not a .css file", url=absolute)
            except ESMGraphError as exc:
                context._unresolved(absolute, str(exc))
        elif urlsplit(absolute).scheme in {"http", "https"}:
            if css_level >= 2:
                context._unresolved(absolute, "CSS @import traversal exceeds the two-level limit")
                continue
            try:
                host, _, _ = validate_url_fn(absolute)
                if context._is_module_url(absolute) and host in module_hosts:
                    raise NetworkPolicyError("ESM/module URL is not a CSS @import target")
                local_path = context._resource(absolute, kind="css", css_level=css_level + 1)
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
                context._unresolved(absolute, str(exc))
        else:
            context._unresolved(absolute, "CSS @import target is outside the supported local/CSS scope")

    url_pattern = re.compile(r"url\(\s*(?P<quote>['\"]?)(?P<url>.*?)(?P=quote)\s*\)", re.IGNORECASE)
    for match in url_pattern.finditer(css_text):
        if any(start <= match.start() < end for start, end in import_spans):
            continue
        reference = match.group("url").strip()
        absolute = context._absolute_reference(reference, base_url)
        if absolute is None:
            continue
        try:
            host, _, _ = validate_url_fn(absolute)
            if context._is_module_url(absolute) and host in module_hosts:
                raise NetworkPolicyError("ESM/module URL is out of scope")
            looks_css = urlsplit(absolute).path.lower().endswith(".css")
            if looks_css and css_level >= 2:
                raise NetworkPolicyError("CSS traversal exceeds the two-level limit")
            is_font_file = google_font_file_url(absolute)
            path = context._resource(
                absolute,
                kind="css" if looks_css else "font" if is_font_file else "asset",
                css_level=css_level + 1 if looks_css else 0,
            )
            if path is None:
                if is_font_file and context.font_failure_policy == "warn-fallback":
                    replacements.append((match.start(), match.end(), 'url("data:font/woff2;base64,")'))
                continue
            local_reference = (
                posixpath.relpath(path, start=posixpath.dirname(css_path) or ".")
                if css_path
                else path
            )
            replacements.append((match.start(), match.end(), f'url("{local_reference}")'))
        except NetworkPolicyError as exc:
            context._unresolved(absolute, str(exc))
    transformed = css_text
    for start, end, value in sorted(replacements, reverse=True):
        transformed = transformed[:start] + value + transformed[end:]
    return transformed
