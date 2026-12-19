"""Non-production ESM graph semantics spike for c2a v0.5 Phase 3.

This module is deliberately not imported by the product package. It consumes
pre-lexed JavaScript edge records; it does not parse JavaScript or fetch modules.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit


class SpikeError(ValueError):
    """A deliberately fail-closed error in this research-only prototype."""


@dataclass(frozen=True)
class ScriptRecord:
    script_type: str
    src: str | None
    text: str


@dataclass(frozen=True)
class ParsedImportMap:
    base_url: str
    imports: dict[str, str | None]
    scopes: dict[str, dict[str, str | None]]


class _ScriptCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.records: list[ScriptRecord] = []
        self._active: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "script":
            return
        if self._active is not None:
            raise SpikeError("nested script elements are unsupported")
        attr_map = dict(attrs)
        script_type = (attr_map.get("type") or "").strip().lower()
        if script_type not in {"module", "importmap"}:
            return
        self._active = {
            "script_type": script_type,
            "src": attr_map.get("src"),
            "text": [],
        }

    def handle_data(self, data: str) -> None:
        if self._active is not None:
            self._active["text"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "script" or self._active is None:
            return
        self.records.append(
            ScriptRecord(
                script_type=self._active["script_type"],
                src=self._active["src"],
                text="".join(self._active["text"]),
            )
        )
        self._active = None


def extract_module_scripts(html: str) -> list[ScriptRecord]:
    """Collect only importmap/module scripts and enforce a safe narrow subset."""
    collector = _ScriptCollector()
    collector.feed(html)
    collector.close()
    if collector._active is not None:
        raise SpikeError("unterminated script element")

    maps = [r for r in collector.records if r.script_type == "importmap"]
    if len(maps) > 1:
        raise SpikeError("multiple import maps are outside this spike subset")
    if maps and maps[0].src is not None:
        raise SpikeError("external import maps are unsupported; import maps must be inline")
    modules = [r for r in collector.records if r.script_type == "module"]
    if maps and modules and collector.records.index(maps[0]) > collector.records.index(modules[0]):
        raise SpikeError("import map appears after the first module script")
    return collector.records


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise SpikeError(f"duplicate JSON key in import map: {key}")
        result[key] = value
    return result


def _is_url_like(value: str) -> bool:
    return (
        value.startswith(("./", "../", "/", "?", "#"))
        or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value) is not None
    )


def _resolve_address(value: str, base_url: str) -> str:
    if not _is_url_like(value):
        raise SpikeError(f"import-map address is not URL-like: {value!r}")
    resolved = urljoin(base_url, value)
    if not urlsplit(resolved).scheme:
        raise SpikeError(f"import-map address did not resolve to a URL: {value!r}")
    return resolved


def _normalize_map(
    raw: Any, base_url: str, *, scope_keys: bool = False
) -> dict[str, str | None]:
    if not isinstance(raw, dict):
        raise SpikeError("import map entries must be JSON objects")
    normalized: dict[str, str | None] = {}
    for key, value in raw.items():
        if not isinstance(key, str):
            raise SpikeError("import map keys must be strings")
        if scope_keys and not _is_url_like(key):
            raise SpikeError(f"scope key is not URL-like: {key!r}")
        normalized_key = _resolve_address(key, base_url) if _is_url_like(key) else key
        if value is None:
            normalized[normalized_key] = None
            continue
        if not isinstance(value, str):
            raise SpikeError(f"import map address must be string or null: {key!r}")
        address = _resolve_address(value, base_url)
        if key.endswith("/") and not urlsplit(address).path.endswith("/"):
            raise SpikeError(f"prefix key and address must both end in '/': {key!r}")
        normalized[normalized_key] = address
    return normalized


def parse_import_map(text: str, base_url: str) -> ParsedImportMap:
    """Parse importmap JSON and normalize the supported imports/scopes subset."""
    try:
        raw = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise SpikeError(f"invalid import-map JSON: {exc.msg}") from exc
    if not isinstance(raw, dict):
        raise SpikeError("import map root must be a JSON object")
    unknown = set(raw) - {"imports", "scopes"}
    if unknown:
        raise SpikeError(f"unsupported import-map field(s): {', '.join(sorted(unknown))}")

    imports = _normalize_map(raw.get("imports", {}), base_url)
    scopes_raw = raw.get("scopes", {})
    if not isinstance(scopes_raw, dict):
        raise SpikeError("import map scopes must be a JSON object")
    scopes: dict[str, dict[str, str | None]] = {}
    for scope, entries in scopes_raw.items():
        if not isinstance(scope, str) or not _is_url_like(scope):
            raise SpikeError(f"scope key is not URL-like: {scope!r}")
        scopes[_resolve_address(scope, base_url)] = _normalize_map(entries, base_url)
    return ParsedImportMap(base_url=base_url, imports=imports, scopes=scopes)


def _resolve_from_entries(specifier: str, entries: dict[str, str | None]) -> str | None:
    if specifier in entries:
        address = entries[specifier]
        if address is None:
            raise SpikeError(f"specifier is blocked by import map: {specifier}")
        return address

    prefixes = sorted(
        (key for key in entries if key.endswith("/") and specifier.startswith(key)),
        key=len,
        reverse=True,
    )
    if not prefixes:
        return None
    prefix = prefixes[0]
    address = entries[prefix]
    if address is None:
        raise SpikeError(f"specifier is blocked by import map: {specifier}")
    suffix = specifier[len(prefix) :]
    decoded_path = unquote(urlsplit(suffix).path)
    if any(segment == ".." for segment in decoded_path.split("/")):
        raise SpikeError(f"prefix mapping attempts to escape its target: {specifier}")
    resolved = urljoin(address, suffix)
    target_parts = urlsplit(address)
    resolved_parts = urlsplit(resolved)
    if (resolved_parts.scheme, resolved_parts.netloc) != (
        target_parts.scheme,
        target_parts.netloc,
    ) or not resolved_parts.path.startswith(target_parts.path):
        raise SpikeError(f"prefix mapping escapes its target: {specifier}")
    return resolved


def resolve_specifier(
    specifier: str, referrer_url: str, import_map: ParsedImportMap
) -> str:
    """Resolve a URL-like or bare specifier using the supported map subset."""
    if _is_url_like(specifier):
        return urljoin(referrer_url, specifier)

    matching_scopes = sorted(
        (scope for scope in import_map.scopes if referrer_url.startswith(scope)),
        key=len,
        reverse=True,
    )
    for scope in matching_scopes:
        resolved = _resolve_from_entries(specifier, import_map.scopes[scope])
        if resolved is not None:
            return resolved
    resolved = _resolve_from_entries(specifier, import_map.imports)
    if resolved is not None:
        return resolved
    raise SpikeError(f"unmapped bare module specifier: {specifier}")


def resolve_relative_specifier(specifier: str, response_url: str) -> str:
    """Resolve a relative/root-relative import against the final response URL."""
    if not specifier.startswith(("./", "../", "/")):
        raise SpikeError(f"expected a relative or root-relative URL: {specifier!r}")
    return urljoin(response_url, specifier)


def module_identity_key(request_url: str, module_type: str = "javascript") -> tuple[str, str]:
    """Keep request URL and module type distinct; do not key by package name."""
    if not request_url or not module_type:
        raise SpikeError("module identity requires request URL and module type")
    return request_url, module_type


def assert_singleton(package: str, resolved_urls: list[str]) -> str:
    """Require all references to a singleton package to resolve to one URL."""
    distinct = sorted(set(resolved_urls))
    if not distinct:
        raise SpikeError(f"no resolved URL supplied for singleton {package}")
    if len(distinct) != 1:
        raise SpikeError(
            f"singleton {package} resolves to multiple module URLs: {', '.join(distinct)}"
        )
    return distinct[0]


def audit_lexed_edges(edges: list[dict[str, Any]]) -> None:
    """Accept only known literal graph edges from an external lexer/parser."""
    allowed = {
        "static-import",
        "static-export",
        "dynamic-import-literal",
        "asset-url-literal",
        "worker-url-literal",
    }
    for edge in edges:
        kind = edge.get("kind")
        source = edge.get("source", "<unknown>")
        if kind not in allowed:
            raise SpikeError(f"unsupported runtime dependency in {source}: {kind}")
        if not isinstance(edge.get("specifier"), str) or not edge["specifier"]:
            raise SpikeError(f"missing literal specifier in {source}: {kind}")


def strongly_connected_components(graph: dict[str, list[str]]) -> list[list[str]]:
    """Identify SCCs without rewriting or topologically flattening module code."""
    nodes = set(graph)
    for dependencies in graph.values():
        nodes.update(dependencies)
    index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def visit(node: str) -> None:
        nonlocal index
        indices[node] = index
        lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)

        for dependency in sorted(graph.get(node, [])):
            if dependency not in indices:
                visit(dependency)
                lowlinks[node] = min(lowlinks[node], lowlinks[dependency])
            elif dependency in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[dependency])

        if lowlinks[node] == indices[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            components.append(sorted(component))

    for node in sorted(nodes):
        if node not in indices:
            visit(node)
    return components
