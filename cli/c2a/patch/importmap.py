"""Import-map construction, merge, ordering, and bare-specifier diagnostics."""

from __future__ import annotations

import json
import re
from typing import Any

from ..errors import C2AError
from .html import Element, apply_edits, scan_html, set_opening_attr

DEFAULT_IMPORTS: dict[str, str] = {
    "react": "https://esm.sh/react@19.0.0",
    "react-dom": "https://esm.sh/react-dom@19.0.0",
    "react-dom/client": "https://esm.sh/react-dom@19.0.0/client",
    "react/jsx-runtime": "https://esm.sh/react@19.0.0/jsx-runtime",
    "lucide-react": "https://esm.sh/lucide-react@0.544.0?external=react,react-dom",
    "recharts": "https://esm.sh/recharts@3.2.1?external=react,react-dom",
    "clsx": "https://esm.sh/clsx@2.1.1",
    "tailwind-merge": "https://esm.sh/tailwind-merge@3.3.1",
}

# These digests are for the exact, version-pinned esm.sh responses above.
# Import maps cannot carry SRI, so merge_importmap emits modulepreload links
# for the effective default React entries instead.
DEFAULT_REACT_SRI: dict[str, str] = {
    DEFAULT_IMPORTS["react"]: "sha384-KVkvYdXusBE7M2O6SNeQf3c8g/IGbtcfLq7uO6kY/ZU8BTUXmvRQyhSlJKaNkKln",
    DEFAULT_IMPORTS["react-dom"]: "sha384-JAs4y2GErziv393+waHV2t3y17YZpJasCDmTwL5F6yIonwB6y2nh7BYjk+IRtmgA",
    DEFAULT_IMPORTS["react-dom/client"]: "sha384-JBGKysmIgtRzzio/GRBY+vOICMjf5QnPgg8wQAljEKScWF1zAp3YB32BEINY0qIN",
    DEFAULT_IMPORTS["react/jsx-runtime"]: "sha384-o/nwTntLUU6eFq3woDkrm6sNJvAUqRhqUc8RcuRHaa6fs7S/14vzfPvgmQk3BBKQ",
}

_IMPORT_SIDE_EFFECT = re.compile(r"\bimport\s*(?:\(\s*)?['\"]([^'\"]+)['\"]", re.DOTALL)
_IMPORT_FROM = re.compile(r"\b(?:import|export)\b(?:(?!;).)*?\bfrom\s*['\"]([^'\"]+)['\"]", re.DOTALL)


def _script_text(source: str, node: Element) -> str:
    return source[node.content_start:node.content_end(len(source))]


def _is_bare(specifier: str) -> bool:
    return not (
        specifier.startswith((".", "/", "#", "data:", "//"))
        or re.match(r"^[a-z][a-z0-9+.-]*:", specifier, re.IGNORECASE)
    )


def _has_mapping(specifier: str, mapping: dict[str, Any]) -> bool:
    imports = mapping.get("imports", {})
    if isinstance(imports, dict) and (
        specifier in imports or any(key.endswith("/") and specifier.startswith(key) for key in imports)
    ):
        return True
    scopes = mapping.get("scopes", {})
    if isinstance(scopes, dict):
        for entries in scopes.values():
            if isinstance(entries, dict) and (
                specifier in entries
                or any(key.endswith("/") and specifier.startswith(key) for key in entries)
            ):
                return True
    return False


def _parse_map(raw: str) -> dict[str, Any]:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("The top-level import map value must be an object.")  # noqa: TRY004 -- malformed user data is a validation error
    if "imports" in value and not isinstance(value["imports"], dict):
        raise ValueError("import map imports must be an object.")
    if "scopes" in value and not isinstance(value["scopes"], dict):
        raise ValueError("import map scopes must be an object.")
    return value


def _script_tag(mapping: dict[str, Any], opening: str | None = None) -> str:
    payload = json.dumps(mapping, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c")
    if opening is None:
        opening = '<script type="importmap" id="c2a-importmap">'
    else:
        opening = set_opening_attr(opening, "type", "importmap")
        opening = set_opening_attr(opening, "id", "c2a-importmap")
    return opening + payload + "</script>"


def _react_preload_tags(source: str, mapping: dict[str, Any]) -> str:
    imports = mapping.get("imports", {})
    if not isinstance(imports, dict):
        return ""
    document = scan_html(source)
    existing = {
        node.attrs.get("href")
        for node in document.by_tag("link")
        if (node.attrs.get("rel") or "").lower() == "modulepreload"
    }
    tags: list[str] = []
    for specifier in ("react", "react-dom", "react-dom/client", "react/jsx-runtime"):
        url = imports.get(specifier)
        integrity = DEFAULT_REACT_SRI.get(url)
        if not isinstance(url, str) or integrity is None or url in existing:
            continue
        tags.append(
            f'<link rel="modulepreload" href="{url}" integrity="{integrity}" crossorigin="anonymous">'
        )
        existing.add(url)
    return "".join(tags)


def merge_importmap(
    source: str,
    *,
    prior_c2a_maps: list[str] | None = None,
    force: bool = False,
    strict: bool = False,
) -> tuple[str, dict[str, Any], list[dict[str, str]]]:
    """Merge defaults into existing maps, preserving user precedence and ordering."""
    prior_c2a_maps = prior_c2a_maps or []
    document = scan_html(source)
    maps = [node for node in document.by_tag("script") if (node.attrs.get("type") or "").strip().lower() == "importmap"]
    modules = [node for node in document.by_tag("script") if (node.attrs.get("type") or "").strip().lower() == "module"]
    specifiers: list[str] = []
    for node in modules:
        body = _script_text(source, node)
        specifiers.extend(_IMPORT_SIDE_EFFECT.findall(body))
        specifiers.extend(_IMPORT_FROM.findall(body))
    specifiers = list(dict.fromkeys(specifiers))
    bare = [item for item in specifiers if _is_bare(item)]
    needs_map = force or bool(maps) or bool(prior_c2a_maps) or bool(bare)
    if not needs_map:
        return source, {"mode": "none", "sources": []}, []

    warnings: list[dict[str, str]] = []
    parsed_maps: list[dict[str, Any]] = []
    invalid_error: str | None = None
    raw_maps = [*prior_c2a_maps, *(_script_text(source, node) for node in maps)]
    for raw in raw_maps:
        try:
            parsed_maps.append(_parse_map(raw))
        except (json.JSONDecodeError, ValueError) as exc:
            invalid_error = str(exc)
            break
    if invalid_error is not None:
        detail = f"Existing import map JSON could not be parsed: {invalid_error}"
        if strict:
            raise C2AError("E0206", detail, "Fix the import map JSON.")
        warnings.append({"code": "IMPORTMAP_INVALID", "severity": "warn", "detail": detail[:500]})
        return source, {"mode": "skipped_invalid", "sources": []}, warnings

    merged: dict[str, Any] = {"imports": dict(DEFAULT_IMPORTS)}
    # Reverse application means the earliest map wins when the same user key repeats.
    for user_map in reversed(parsed_maps):
        for key, value in user_map.items():
            if key == "imports":
                continue
            if key == "scopes" and isinstance(value, dict):
                scopes = merged.setdefault("scopes", {})
                for scope, entries in value.items():
                    if isinstance(entries, dict):
                        scopes.setdefault(scope, {}).update(entries)
            else:
                merged[key] = value
    for user_map in reversed(parsed_maps):
        user_imports = user_map.get("imports", {})
        if isinstance(user_imports, dict):
            merged["imports"].update(user_imports)

    unknown = [item for item in bare if not _has_mapping(item, merged)]
    if unknown:
        detail = "Unmapped bare import: " + ", ".join(unknown)
        if strict:
            raise C2AError("E0206", detail, "Map it explicitly in the import map.")
        warnings.append({"code": "BARE_IMPORT_UNMAPPED", "severity": "warn", "detail": detail})

    existing_first = maps[0] if maps else None
    opening = existing_first.raw_open(source) if existing_first else None
    rebuilt = _script_tag(merged, opening)
    modules_before_map = bool(modules and any(node.start > modules[0].start for node in maps))
    if modules_before_map:
        warnings.append({
            "code": "E0204",
            "severity": "info",
            "detail": "Moved the existing import map before the first type=module script.",
        })

    edits: list[tuple[int, int, str]] = []
    first_end = None
    if maps:
        first_end = existing_first.end if existing_first and existing_first.end is not None else (
            existing_first.open_end if existing_first else None
        )
        for node in maps[1:]:
            end = node.end if node.end is not None else node.open_end
            edits.append((node.start, end, ""))
    if modules:
        target = modules[0].start
    elif document.head() is not None:
        target = document.head_close()
    else:
        target = 0
    if existing_first is not None and (not modules or existing_first.start < modules[0].start):
        target = existing_first.start

    if existing_first is not None and target == existing_first.start:
        edits.append((existing_first.start, first_end or existing_first.open_end, rebuilt))
    else:
        if existing_first is not None:
            edits.append((existing_first.start, first_end or existing_first.open_end, ""))
        edits.append((target, target, rebuilt))
    preload_tags = _react_preload_tags(source, merged)
    if preload_tags:
        head = document.head()
        if head is not None:
            edits.append((head.open_end, head.open_end, preload_tags))
    output = apply_edits(source, edits)
    mode = "merged" if maps or prior_c2a_maps else "created"
    return output, {"mode": mode, "sources": ["esm.sh"]}, warnings
