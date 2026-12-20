from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Mapping
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import unquote, urlsplit

from .offline_fonts import is_google_fonts_api_url, is_google_fonts_hint_url


class _ModuleResourceLike(Protocol):
    path: str


class _RewriterBundler(Protocol):
    _html_base_url: str
    _inline_css_base_url: str
    _module_document_url: str
    _module_import_map: object
    font_failure_policy: str
    local_files: Mapping[str, bytes]
    module_resources: dict[str, _ModuleResourceLike]

    def _warn(self, code: str, detail: str, url: str = "") -> None: ...

    def _unresolved(self, url: str, reason: str) -> None: ...

    def _absolute_reference(self, reference: str, base_url: str) -> str | None: ...

    def _resource(
        self,
        url: str,
        *,
        kind: str,
        integrity: str | None = None,
        css_level: int = 0,
    ) -> str | None: ...

    def _record_removed_attribute(self, url: str, attribute: str) -> None: ...

    def _resolve_html_module_reference(self, reference: str, document_url: str) -> str: ...

    def _bundle_module_entry(
        self,
        url: str,
        *,
        depth: int,
        import_map: object,
        integrity: str | None = None,
        source_location: str = "",
    ) -> _ModuleResourceLike: ...

    def _module_local_reference(self, parent: str, target_path: str) -> str: ...

    def _rewrite_css(
        self,
        css_text: str,
        *,
        base_url: str,
        css_level: int,
        css_path: str | None = None,
    ) -> str: ...


def _edit_tag_attributes(
    tag_text: str, replacements: dict[str, str], removals: set[str]
) -> str:
    attr_pattern = re.compile(
        r"(?P<space>\s+)(?P<name>[^\s=/>]+)(?:\s*=\s*(?P<value>\"[^\"]*\"|'[^']*'|[^\s>]+))?"
    )
    patches: list[tuple[int, int, str]] = []
    for match in attr_pattern.finditer(tag_text):
        name = match.group("name").lower()
        if name in removals:
            patches.append((match.start(), match.end(), ""))
        elif name in replacements and match.group("value") is not None:
            value = match.group("value")
            quote = value[0] if value.startswith(("\"", "'")) else '"'
            escaped = replacements[name].replace("&", "&amp;").replace(quote, "&#34;" if quote == '"' else "&#39;")
            patches.append((match.start("value"), match.end("value"), f"{quote}{escaped}{quote}"))
    edited = tag_text
    for start, end, value in reversed(patches):
        edited = edited[:start] + value + edited[end:]
    # Attributes in scope are expected to exist because the parser supplied them.
    return edited


class _HTMLRewriter(HTMLParser):
    def __init__(
        self,
        bundler: _RewriterBundler,
        *,
        edit_tag_attributes: Callable[[str, dict[str, str], set[str]], str] = _edit_tag_attributes,
        google_fonts_hint_url: Callable[[str], bool] = is_google_fonts_hint_url,
        google_fonts_api_url: Callable[[str], bool] = is_google_fonts_api_url,
    ) -> None:
        super().__init__(convert_charrefs=False)
        self.bundler = bundler
        self._edit_tag_attributes = edit_tag_attributes
        self._google_fonts_hint_url = google_fonts_hint_url
        self._google_fonts_api_url = google_fonts_api_url
        self.parts: list[str] = []
        self.style_depth = 0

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
                and self._google_fonts_hint_url(href)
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
                replacements["href"] = self.bundler._module_local_reference(".", resource.path)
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
                    elif self._google_fonts_api_url(absolute) and self.bundler.font_failure_policy == "warn-fallback":
                        removals.add("href")
        style = normalized.get("style")
        if style and "url(" in style.lower():
            rewritten = self.bundler._rewrite_css(
                style, base_url=self.bundler._inline_css_base_url, css_level=0
            )
            if rewritten != style:
                replacements["style"] = rewritten
        if replacements or removals:
            raw = self._edit_tag_attributes(raw, replacements, removals)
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
