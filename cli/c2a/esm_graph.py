"""Fail-closed static ESM graph parsing and HTML module-script rewriting.

This module does not flatten JavaScript modules. It exposes literal dependency
edges so the offline bundler can preserve native ESM identity and cycles.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit


class ESMGraphError(ValueError):
    """A module graph construct cannot be resolved safely and must fail the bundle."""

    def __init__(self, message: str, *, url: str = "") -> None:
        super().__init__(message)
        self.url = url


@dataclass(frozen=True)
class ParsedImportMap:
    base_url: str
    imports: dict[str, str | None]
    scopes: dict[str, dict[str, str | None]]


@dataclass(frozen=True)
class ImportEdge:
    kind: str
    specifier: str
    start: int
    end: int
    quote: str
    line: int
    column: int


@dataclass(frozen=True)
class _Token:
    kind: str
    value: str
    start: int
    end: int
    depth: int
    quote: str = ""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ESMGraphError(f"duplicate JSON key in import map: {key}")
        result[key] = value
    return result


def _is_url_like(value: str) -> bool:
    return value.startswith(("./", "../", "/", "?", "#")) or re.match(
        r"^[A-Za-z][A-Za-z0-9+.-]*:", value
    ) is not None


def _resolve_address(value: str, base_url: str) -> str:
    if not _is_url_like(value):
        raise ESMGraphError(f"import-map address is not URL-like: {value!r}")
    resolved = urljoin(base_url, value)
    if not urlsplit(resolved).scheme:
        raise ESMGraphError(f"import-map address did not resolve to a URL: {value!r}")
    return resolved


def _normalize_map(raw: Any, base_url: str, *, scope_keys: bool = False) -> dict[str, str | None]:
    if not isinstance(raw, dict):
        raise ESMGraphError("import map entries must be JSON objects")
    normalized: dict[str, str | None] = {}
    for key, value in raw.items():
        if not isinstance(key, str):
            raise ESMGraphError("import map keys must be strings")
        if scope_keys and not _is_url_like(key):
            raise ESMGraphError(f"scope key is not URL-like: {key!r}")
        normalized_key = _resolve_address(key, base_url) if _is_url_like(key) else key
        if value is None:
            normalized[normalized_key] = None
            continue
        if not isinstance(value, str):
            raise ESMGraphError(f"import-map address must be string or null: {key!r}")
        address = _resolve_address(value, base_url)
        if key.endswith("/") and not urlsplit(address).path.endswith("/"):
            raise ESMGraphError(f"prefix key and address must both end in '/': {key!r}")
        normalized[normalized_key] = address
    return normalized


def parse_import_map(text: str, base_url: str) -> ParsedImportMap:
    """Parse the supported inline imports/scopes subset and reject unknown fields."""
    try:
        raw = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except ESMGraphError:
        raise
    except json.JSONDecodeError as exc:
        raise ESMGraphError(f"invalid import-map JSON: {exc.msg}") from exc
    if not isinstance(raw, dict):
        raise ESMGraphError("import map root must be a JSON object")
    unknown = set(raw) - {"imports", "scopes"}
    if unknown:
        raise ESMGraphError(f"unsupported import-map field(s): {', '.join(sorted(unknown))}")
    imports = _normalize_map(raw.get("imports", {}), base_url)
    scopes_raw = raw.get("scopes", {})
    if not isinstance(scopes_raw, dict):
        raise ESMGraphError("import map scopes must be a JSON object")
    scopes: dict[str, dict[str, str | None]] = {}
    for scope, entries in scopes_raw.items():
        if not isinstance(scope, str) or not _is_url_like(scope):
            raise ESMGraphError(f"scope key is not URL-like: {scope!r}")
        scopes[_resolve_address(scope, base_url)] = _normalize_map(entries, base_url)
    return ParsedImportMap(base_url=base_url, imports=imports, scopes=scopes)


def _resolve_from_entries(specifier: str, entries: dict[str, str | None]) -> str | None:
    if specifier in entries:
        address = entries[specifier]
        if address is None:
            raise ESMGraphError(f"specifier is blocked by import map: {specifier}")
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
        raise ESMGraphError(f"specifier is blocked by import map: {specifier}")
    suffix = specifier[len(prefix) :]
    decoded_path = unquote(urlsplit(suffix).path)
    if any(segment == ".." for segment in decoded_path.split("/")):
        raise ESMGraphError(f"prefix mapping attempts to escape its target: {specifier}")
    resolved = urljoin(address, suffix)
    target_parts = urlsplit(address)
    resolved_parts = urlsplit(resolved)
    suffix_parts = urlsplit(suffix)
    inherited_query = target_parts.query
    if suffix_parts.query:
        inherited_query = "&".join(part for part in (inherited_query, suffix_parts.query) if part)
    if inherited_query != resolved_parts.query:
        resolved = resolved_parts._replace(query=inherited_query).geturl()
        resolved_parts = urlsplit(resolved)
    if (resolved_parts.scheme, resolved_parts.netloc) != (
        target_parts.scheme,
        target_parts.netloc,
    ) or not resolved_parts.path.startswith(target_parts.path):
        raise ESMGraphError(f"prefix mapping escapes its target: {specifier}")
    return resolved


def resolve_specifier(
    specifier: str,
    referrer_url: str,
    import_map: ParsedImportMap,
) -> str:
    """Resolve URL-like and bare module specifiers using import-map precedence."""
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
    raise ESMGraphError(f"unmapped bare module specifier: {specifier}")


def _scan_regex(source: str, start: int) -> int:
    index = start + 1
    in_class = False
    escaped = False
    while index < len(source):
        char = source[index]
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "/" and not in_class:
            index += 1
            while index < len(source) and (source[index].isalpha() or source[index].isdigit()):
                index += 1
            return index
        elif char in "\r\n":
            return start + 1
        index += 1
    return start + 1


def _can_start_regex(previous: _Token | None) -> bool:
    if previous is None:
        return True
    if previous.kind == "identifier":
        return previous.value in {
            "await",
            "case",
            "delete",
            "do",
            "else",
            "in",
            "instanceof",
            "new",
            "of",
            "return",
            "throw",
            "typeof",
            "void",
            "yield",
        }
    if previous.kind == "punctuation":
        return previous.value in {
            "(",
            "[",
            "{",
            ",",
            ";",
            ":",
            "=",
            "!",
            "?",
            "=>",
            "&&",
            "||",
            "??",
            "+",
            "-",
            "*",
            "%",
            "&",
            "|",
            "^",
            "~",
            "<",
            ">",
        }
    return False


def _scan_template(source: str, start: int, depth: int) -> tuple[list[_Token], int]:
    index = start + 1
    nested: list[_Token] = []
    while index < len(source):
        char = source[index]
        if char == "\\":
            index += 2
            continue
        if char == "`":
            return nested, index + 1
        if source.startswith("${", index):
            inner, index = _scan_code(source, index + 2, base_depth=depth + 1, stop_at_brace=True)
            nested.extend(inner)
            continue
        index += 1
    raise ESMGraphError("unterminated JavaScript template literal")


def _scan_code(
    source: str,
    start: int = 0,
    *,
    base_depth: int = 0,
    stop_at_brace: bool = False,
) -> tuple[list[_Token], int]:
    tokens: list[_Token] = []
    index = start
    brace_depth = 0
    while index < len(source):
        char = source[index]
        if char.isspace():
            index += 1
            continue
        if stop_at_brace and char == "}" and brace_depth == 0:
            return tokens, index + 1
        if source.startswith("//", index):
            newline = source.find("\n", index + 2)
            index = len(source) if newline < 0 else newline + 1
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            if end < 0:
                raise ESMGraphError("unterminated JavaScript block comment")
            index = end + 2
            continue
        if char in "'\"":
            token, index = _scan_js_string(source, index, base_depth + brace_depth)
            tokens.append(token)
            continue
        if char == "`":
            nested, index = _scan_template(source, index, base_depth + brace_depth)
            tokens.extend(nested)
            continue
        previous = tokens[-1] if tokens else None
        if char == "/" and _can_start_regex(previous):
            end = _scan_regex(source, index)
            if end > index + 1:
                tokens.append(_Token("regex", "", index, end, base_depth + brace_depth))
                index = end
                continue
        if char.isalpha() or char in "_$" or ord(char) >= 128:
            end = index + 1
            while end < len(source):
                next_char = source[end]
                if next_char.isalnum() or next_char in "_$" or ord(next_char) >= 128:
                    end += 1
                else:
                    break
            tokens.append(
                _Token("identifier", source[index:end], index, end, base_depth + brace_depth)
            )
            index = end
            continue
        if char.isdigit():
            end = index + 1
            while end < len(source) and (source[end].isalnum() or source[end] in "._"):
                end += 1
            tokens.append(_Token("number", "", index, end, base_depth + brace_depth))
            index = end
            continue
        operator = next(
            (
                candidate
                for candidate in ("...", "=>", "?.", "??", "&&", "||", "**", "==", "!=", "<=", ">=", "++", "--")
                if source.startswith(candidate, index)
            ),
            char,
        )
        token_depth = base_depth + brace_depth
        tokens.append(_Token("punctuation", operator, index, index + len(operator), token_depth))
        index += len(operator)
        if operator == "{":
            brace_depth += 1
        elif operator == "}" and brace_depth:
            brace_depth -= 1
    if stop_at_brace:
        raise ESMGraphError("unterminated JavaScript template expression")
    return tokens, index


def _scan_js_string(source: str, start: int, depth: int) -> tuple[_Token, int]:
    token, end = _scan_js_string_raw(source, start)
    return _Token(token.kind, token.value, token.start, token.end, depth, token.quote), end


def _scan_js_string_raw(source: str, start: int) -> tuple[_Token, int]:
    quote = source[start]
    index = start + 1
    escaped = False
    while index < len(source):
        char = source[index]
        if char == "\\":
            escaped = True
            index += 2
            continue
        if char == quote:
            end = index + 1
            raw = source[start + 1 : index]
            return _Token("string", "" if escaped else raw, start, end, 0, quote), end
        if char in "\r\n":
            raise ESMGraphError("unterminated JavaScript string literal")
        index += 1
    raise ESMGraphError("unterminated JavaScript string literal")


def _matching_paren(tokens: list[_Token], open_index: int) -> int | None:
    depth = 0
    for index in range(open_index, len(tokens)):
        token = tokens[index]
        if token.value == "(":
            depth += 1
        elif token.value == ")":
            depth -= 1
            if depth == 0:
                return index
    return None


def _source_location(source: str, offset: int) -> tuple[int, int]:
    line = source.count("\n", 0, offset) + 1
    last_newline = source.rfind("\n", 0, offset)
    return line, offset - last_newline


def _edge(source: str, kind: str, token: _Token) -> ImportEdge:
    if not token.value:
        raise ESMGraphError("escaped or empty module specifiers are unsupported")
    line, column = _source_location(source, token.start)
    return ImportEdge(kind, token.value, token.start, token.end, token.quote, line, column)


def _find_from_string(tokens: list[_Token], start: int, depth: int) -> _Token | None:
    curly = 0
    for index in range(start, len(tokens) - 1):
        token = tokens[index]
        if token.value == ";" and curly == 0 and token.depth == depth:
            return None
        if token.value == "{" and token.depth == depth:
            curly += 1
        elif token.value == "}" and curly:
            curly -= 1
        elif (
            token.value == "from"
            and token.kind == "identifier"
            and curly == 0
            and token.depth == depth
            and tokens[index + 1].kind == "string"
        ):
            return tokens[index + 1]
    return None


def _reject_unbundled_module_assets(tokens: list[_Token], source: str) -> None:
    for token in tokens:
        if token.kind == "string" and re.search(r"\.wasm(?:[?#]|$)", token.value, re.IGNORECASE):
            line, column = _source_location(source, token.start)
            raise ESMGraphError(
                f"WASM asset references are not bundled; refusing at {line}:{column}"
            )

    for index, token in enumerate(tokens):
        if token.kind == "identifier" and token.value in {"Worker", "SharedWorker"}:
            line, column = _source_location(source, token.start)
            raise ESMGraphError(
                f"Worker assets are not bundled; refusing worker reference at {line}:{column}"
            )
        if token.kind == "string" and token.value in {"Worker", "SharedWorker"}:
            previous = tokens[index - 1] if index else None
            if previous and previous.value == "[":
                line, column = _source_location(source, token.start)
                raise ESMGraphError(
                    f"Worker assets are not bundled; refusing computed worker reference at {line}:{column}"
                )
        if token.value != "new" or index + 1 >= len(tokens):
            continue

        constructor_end = index + 1
        if tokens[constructor_end].value == "(":
            constructor_close = _matching_paren(tokens, constructor_end)
            if constructor_close is None:
                raise ESMGraphError("unterminated parenthesized constructor in module")
            constructor_tokens = tokens[constructor_end + 1 : constructor_close]
            constructor_end = constructor_close + 1
        else:
            constructor_tokens = []
            while constructor_end < len(tokens):
                current = tokens[constructor_end]
                if current.kind == "identifier":
                    constructor_tokens.append(current)
                    constructor_end += 1
                elif (
                    current.value == "."
                    and constructor_end + 1 < len(tokens)
                    and tokens[constructor_end + 1].kind == "identifier"
                ):
                    constructor_tokens.extend(tokens[constructor_end : constructor_end + 2])
                    constructor_end += 2
                elif (
                    current.value == "["
                    and constructor_end + 2 < len(tokens)
                    and tokens[constructor_end + 1].kind == "string"
                    and tokens[constructor_end + 2].value == "]"
                ):
                    constructor_tokens.extend(tokens[constructor_end : constructor_end + 3])
                    constructor_end += 3
                elif current.value == "[":
                    raise ESMGraphError(
                        "computed constructor cannot be verified as a worker or URL in an offline module"
                    )
                else:
                    break

        constructor_names = {item.value for item in constructor_tokens}
        if constructor_names.intersection({"Worker", "SharedWorker"}):
            line, column = _source_location(source, token.start)
            raise ESMGraphError(
                f"Worker assets are not bundled; refusing module worker at {line}:{column}"
            )
        if (
            constructor_names.intersection({"URL"})
            and constructor_end < len(tokens)
            and tokens[constructor_end].value == "("
        ):
            line, column = _source_location(source, token.start)
            raise ESMGraphError(
                "new URL asset/reference construction is not statically tracked "
                f"and is not bundled; refusing at {line}:{column}"
            )


def find_import_edges(source: str) -> list[ImportEdge]:
    """Find static import/export-from and literal dynamic import edges.

    Escaped, computed, or syntactically ambiguous dependency expressions fail
    closed. Comments, quoted strings, template text, and regular expressions
    are not treated as dependency syntax.
    """
    tokens, _ = _scan_code(source)
    _reject_unbundled_module_assets(tokens, source)
    edges: list[ImportEdge] = []
    for index, token in enumerate(tokens):
        if token.kind != "identifier" or token.value not in {"import", "export"}:
            continue
        previous = tokens[index - 1] if index else None
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if previous and previous.value in {".", "?."}:
            continue
        if token.value == "import":
            if following is None:
                raise ESMGraphError("incomplete import expression")
            if following.value == ".":
                if index + 2 < len(tokens) and tokens[index + 2].value == "meta":
                    member_index = index + 3
                    if member_index < len(tokens) and tokens[member_index].value in {".", "?."}:
                        member = tokens[member_index + 1] if member_index + 1 < len(tokens) else None
                        if member is not None and member.value == "resolve":
                            raise ESMGraphError(
                                "import.meta.resolve is unsupported for offline module bundling"
                            )
                    elif (
                        member_index + 2 < len(tokens)
                        and tokens[member_index].value == "["
                        and tokens[member_index + 1].kind == "string"
                        and tokens[member_index + 1].value == "resolve"
                        and tokens[member_index + 2].value == "]"
                    ):
                        raise ESMGraphError(
                            "import.meta.resolve is unsupported for offline module bundling"
                        )
                    # import.meta (including import.meta.url) is metadata, not an edge.
                    continue
                raise ESMGraphError("unsupported import member expression")
            if following.value == "(":
                closing = _matching_paren(tokens, index + 1)
                if closing is None:
                    raise ESMGraphError("unterminated dynamic import")
                specifier_token = tokens[index + 2] if index + 2 < closing else None
                if (
                    specifier_token is None
                    or specifier_token.kind != "string"
                    or index + 3 != closing
                ):
                    line, column = _source_location(source, token.start)
                    raise ESMGraphError(
                        f"computed or non-literal dynamic import is unsupported at {line}:{column}"
                    )
                edges.append(_edge(source, "dynamic-import-literal", specifier_token))
                continue
            if following.kind == "string":
                if token.depth != 0:
                    raise ESMGraphError("static import declaration is not at module top level")
                edges.append(_edge(source, "static-import", following))
                continue
            if following.value in {":", "=", ",", "}"}:
                continue
            if token.depth != 0:
                raise ESMGraphError("static import declaration is not at module top level")
            specifier_token = _find_from_string(tokens, index + 1, token.depth)
            if specifier_token is None:
                line, column = _source_location(source, token.start)
                raise ESMGraphError(f"unresolved or unsupported import declaration at {line}:{column}")
            edges.append(_edge(source, "static-import", specifier_token))
            continue
        if following and following.value in {"*", "{"}:
            if token.depth != 0:
                raise ESMGraphError("static export declaration is not at module top level")
            specifier_token = _find_from_string(tokens, index + 1, token.depth)
            if specifier_token is not None:
                edges.append(_edge(source, "static-export", specifier_token))
    return edges


def _escape_specifier(value: str, quote: str) -> str:
    if quote == '"':
        return json.dumps(value, ensure_ascii=False)[1:-1]
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return escaped.replace("\r", "\\r").replace("\n", "\\n")


def rewrite_import_specifiers(source: str, replacements: list[tuple[ImportEdge, str]]) -> str:
    """Replace only recognized import specifier literals, preserving other source."""
    output = source
    for edge, replacement in sorted(replacements, key=lambda item: item[0].start, reverse=True):
        quote = edge.quote
        encoded = _escape_specifier(replacement, quote)
        output = output[: edge.start] + quote + encoded + quote + output[edge.end :]
    return output


def strongly_connected_components(graph: dict[str, list[str]]) -> list[list[str]]:
    """Return SCCs without flattening or rewriting native ESM module execution."""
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
        indices[node] = lowlinks[node] = index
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


def _edit_opening_tag(
    tag_text: str,
    replacements: dict[str, str],
    removals: set[str],
) -> str:
    pattern = re.compile(
        r"(?P<space>\s+)(?P<name>[^\s=/>]+)(?:\s*=\s*(?P<value>\"[^\"]*\"|'[^']*'|[^\s>]+))?"
    )
    patches: list[tuple[int, int, str]] = []
    for match in pattern.finditer(tag_text):
        name = match.group("name").lower()
        if name in removals:
            patches.append((match.start(), match.end(), ""))
        elif name in replacements and match.group("value") is not None:
            value = match.group("value")
            quote = value[0] if value.startswith(("\"", "'")) else '"'
            escaped = replacements[name].replace("&", "&amp;").replace(
                quote, "&#34;" if quote == '"' else "&#39;"
            )
            patches.append((match.start("value"), match.end("value"), f"{quote}{escaped}{quote}"))
    edited = tag_text
    for start, end, replacement in reversed(patches):
        edited = edited[:start] + replacement + edited[end:]
    return edited


class _ModuleHTMLRewriter(HTMLParser):
    def __init__(self, bundler: Any) -> None:
        super().__init__(convert_charrefs=False)
        self.bundler = bundler
        self.parts: list[str] = []
        self.active: dict[str, Any] | None = None
        self.module_seen = False
        self.importmap_seen = False
        self.module_index = 0
        self.import_map = ParsedImportMap(bundler._module_document_url, {}, {})

    def rewrite(self, html: str) -> str:
        self.feed(html)
        self.close()
        if self.active is not None:
            raise ESMGraphError("unterminated module or importmap script element")
        self.bundler._module_import_map = self.import_map
        return "".join(self.parts)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw = self.get_starttag_text() or f"<{tag}>"
        if tag.lower() != "script":
            self.parts.append(raw)
            return
        if self.active is not None:
            raise ESMGraphError("nested script elements are unsupported")
        names = [name.lower() for name, _ in attrs]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ESMGraphError(f"duplicate script attribute(s): {', '.join(duplicates)}")
        normalized = {name.lower(): value for name, value in attrs}
        script_type = (normalized.get("type") or "").strip().lower()
        if script_type in {"importmap-shim", "module-shim"}:
            raise ESMGraphError(f"unsupported script type: {script_type}")
        if script_type == "importmap":
            if self.module_seen:
                raise ESMGraphError("import map appears after a module script", url="inline:importmap")
            if self.importmap_seen:
                raise ESMGraphError("multiple import maps are unsupported", url="inline:importmap")
            self.importmap_seen = True
            self.active = {"kind": "importmap", "raw": raw, "attrs": normalized, "data": []}
            return
        if script_type == "module":
            self.module_seen = True
            self.module_index += 1
            self.active = {
                "kind": "module",
                "raw": raw,
                "attrs": normalized,
                "data": [],
                "index": self.module_index,
            }
            return
        self.parts.append(raw)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            raise ESMGraphError("self-closing script elements are unsupported")
        self.parts.append(self.get_starttag_text() or f"<{tag}/>")

    def handle_data(self, data: str) -> None:
        if self.active is not None:
            self.active["data"].append(data)
        else:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self.active is not None:
            active = self.active
            self.active = None
            text = "".join(active["data"])
            if active["kind"] == "importmap":
                if active["attrs"].get("src") is not None:
                    raise ESMGraphError("external import maps are unsupported", url="inline:importmap")
                try:
                    self.import_map = parse_import_map(text, self.bundler._module_document_url)
                except ESMGraphError as exc:
                    raise ESMGraphError(str(exc), url="inline:importmap") from exc
                return
            attrs = active["attrs"]
            source_url = self.bundler._module_document_url
            src = attrs.get("src")
            if src is not None:
                if not src.strip():
                    raise ESMGraphError("empty module script src is unsupported", url=source_url)
                if text.strip():
                    raise ESMGraphError("module script cannot combine src with inline source", url=src)
                absolute = self.bundler._resolve_html_module_reference(src, source_url)
                resource = self.bundler._bundle_module_entry(
                    absolute,
                    depth=0,
                    import_map=self.import_map,
                    integrity=attrs.get("integrity"),
                    source_location=f"script[src] {src}",
                )
                local_path = self.bundler._module_local_reference(
                    ".", resource.path
                )
                removals = {"integrity"} if attrs.get("integrity") else set()
                if attrs.get("integrity") and attrs.get("crossorigin") is not None:
                    removals.add("crossorigin")
                opening = _edit_opening_tag(active["raw"], {"src": local_path}, removals)
                self.parts.extend((opening, "</script>"))
                return
            rewritten = self.bundler._bundle_inline_module(
                text,
                source_url=source_url,
                depth=0,
                import_map=self.import_map,
                module_id=f"inline:{active['index']}",
                output_parent=".",
                source_location=f"inline module {active['index']}",
            )
            self.parts.extend((active["raw"], rewritten, "</script>"))
            return
        self.parts.append(f"</{tag}>")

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


def rewrite_module_scripts(html: str, bundler: Any) -> str:
    """Rewrite ESM scripts and remove their now-redundant remote import map."""
    parser = _ModuleHTMLRewriter(bundler)
    return parser.rewrite(html)
