"""HTML input analysis for the c2a inspect/build pipeline.

The parser records HTML tag boundaries first; regular expressions are then
applied only to script/style bodies and other extracted values, so markup-like
text inside JavaScript is not mistaken for document structure.
"""

from __future__ import annotations

import codecs
import hashlib
import json
import posixpath
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import (
    parse_qsl,
    unquote,
    unquote_plus,
    urlencode,
    urlsplit,
    urlunsplit,
)

from .errors import C2AError
from .i18n import KEYBOARD_ONLY_GUIDANCE_KO_RE, TOUCH_ONLY_GUIDANCE_KO_RE

MAX_INPUT_BYTES = 30 * 1024 * 1024

_CHARSET_RE = re.compile(
    rb"<meta\b[^>]*?charset\s*=\s*[\"']?\s*([a-zA-Z0-9._:-]+)", re.IGNORECASE
)
_CHARSET_CONTENT_RE = re.compile(
    rb"<meta\b[^>]*?content\s*=\s*[\"'][^\"']*?charset\s*=\s*([a-zA-Z0-9._:-]+)",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\"'\s<>]+", re.IGNORECASE)
_CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE | re.DOTALL)
_CSS_WIDTH_RE = re.compile(r"(?<![\w-])(?:min-)?width\s*:\s*(\d{3,})\s*px\b", re.IGNORECASE)
_TAILWIND_WIDTH_RE = re.compile(r"(?:^|\s)(?:w|min-w)-\[(\d{3,})px\](?=\s|$)", re.IGNORECASE)
_CONTAINER_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}", re.DOTALL)
_CONTAINER_MAX_RE = re.compile(r"(?<![\w-])max-width\s*:\s*(\d{3,})\s*px\b", re.IGNORECASE)
_MEDIA_PRELUDE_RE = re.compile(r"@media\b[^{}]*", re.IGNORECASE)
_JS_STRING_CALL_RE = {
    "fetch": re.compile(r"\bfetch\s*\(\s*(['\"])(.*?)\1", re.IGNORECASE | re.DOTALL),
    "worker": re.compile(r"\bnew\s+(?:SharedWorker|Worker)\s*\(\s*(['\"])(.*?)\1", re.IGNORECASE | re.DOTALL),
    "dynamic_import": re.compile(r"\bimport\s*\(\s*(['\"])(.*?)\1", re.IGNORECASE | re.DOTALL),
}
_JS_CALL_HEAD_RE = {
    "fetch": re.compile(r"\bfetch\s*\(", re.IGNORECASE),
    "worker": re.compile(r"\bnew\s+(?:SharedWorker|Worker)\s*\(", re.IGNORECASE),
    "dynamic_import": re.compile(r"\bimport\s*\(", re.IGNORECASE),
}
_STATIC_IMPORT_FROM_RE = re.compile(
    r"(?m)^[ \t]*import\s+(?:[\w*$,{ }\t\r\n]+?)\s+from\s+(['\"])([^'\"]+)\1"
)
_STATIC_IMPORT_SIDE_EFFECT_RE = re.compile(r"(?m)^[ \t]*import\s+(['\"])([^'\"]+)\1")
_REACT_GLOBAL_RE = re.compile(r"\b(?:React\.createElement|ReactDOM\.createRoot)\b")
_REACT_SCRIPT_RE = re.compile(r"\breact(?:-dom)?(?:[@./_-]|$)", re.IGNORECASE)
_REACT_BARE_RE = re.compile(
    r"(?:\bfrom\s*|\bimport\s*\(\s*)['\"](?:react|react-dom)(?:/[^'\"]*)?['\"]",
    re.IGNORECASE,
)
_REACT_19_RE = re.compile(
    r"\breact(?:-dom)?@19(?:\.|/|-|$)|\buseOptimistic\s*\(|\buse\s*\(", re.IGNORECASE
)
_CANVAS_ONLY_RE = re.compile(r"window\.gemini|generativelanguage\.googleapis|ai\.google\.dev", re.IGNORECASE)
_BIG_DATA_URI_RE = re.compile(r"data:[^\"']{100000,}", re.IGNORECASE | re.DOTALL)
_ALERT_RE = re.compile(r"\b(?:alert|confirm|prompt)\s*\(", re.IGNORECASE)
_DYNAMIC_DOWNLOAD_RE = re.compile(r"\.download\s*=|\.setAttribute\s*\(\s*['\"]download['\"]", re.IGNORECASE)
_KEY_ASSIGNMENT_RE = re.compile(
    r"""(?ix)\b(?P<field>api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|token|credential)\b\s*(?:[:=]\s*)?(?P<quote>[\"'`])(?P<value>[^\"'`]{4,})(?P=quote)"""
)
_KEY_FIELD_RE = re.compile(r"\b(?:api[\s_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|token|credential)\b", re.IGNORECASE)
_API_KEY_HEADER_RE = re.compile(r"(?i)\b(?:authorization|proxy-authorization|x-api-key|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|token|credential)\b")
_API_KEY_QUERY_RE = re.compile(r"(?i)[?&](?:api[_-]?key|access[_-]?token|auth[_-]?token|token|secret|credential)=")
_KEY_PLACEHOLDER_RE = re.compile(r"(?i)(?:your|replace|insert|paste|placeholder|example|demo|test|\$\{|<[^>]*api[_-]?key)")
_API_KEY_VALUE_PATTERNS = {
    "openai": re.compile(r"\bsk-(?!ant-)(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    "anthropic": re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b"),
    "google": re.compile(r"\bAIza[0-9A-Za-z_-]{24,}\b"),
}
_KEY_PROMPT_RE = re.compile(r"(?is)\b(?:window\.)?prompt\s*\(\s*([\"'`])([^\"'`\n]{0,240})\1")
_KEYBOARD_LISTENER_RE = re.compile(r"(?i)\baddEventListener\s*\(\s*(['\"])(?:keydown|keyup|keypress)\1")
_KEYBOARD_CODE_RE = re.compile(r"(?i)\bon(?:keydown|keyup|keypress)\s*=|\b(?:event|e)\.key\b|\bkeyCode\b")
_POINTER_LISTENER_RE = re.compile(r"(?i)\baddEventListener\s*\(\s*(['\"])(?:click|pointer(?:down|up|move|cancel)|mouse(?:down|up|move|cancel))\1")
_POINTER_CODE_RE = re.compile(r"(?i)\bon(?:click|pointerdown|pointerup|pointermove|pointercancel|mousedown|mouseup|mousemove|mousecancel)\s*=")
_DOM_INTERACTION_RE = re.compile(
    r"(?i)\bdocument\.(?:getElementById|querySelector(?:All)?)\b|\b(?:innerHTML|innerText|textContent|classList)\b|\.style\s*\."
)
_DOM_GAME_NAME_RE = re.compile(r"(?i)\b(?:game|board|puzzle|play|stage|world|maze|player|tetris|snake|pong)\b")
_KEYBOARD_ONLY_GUIDANCE_RE = re.compile(
    r"(?i)keyboard[\s-]*only|only\s+keyboard|no\s+(?:mouse|touch)|"
    r"(?:use|press)[^.!?]{0,80}\b(?:arrow\s+keys?|WASD|spacebar)\b[^.!?]{0,80}\b(?:move|control|play|jump)\b"
)
_TOUCH_ONLY_GUIDANCE_RE = re.compile(
    r"(?i)touch\s*-?\s*only|tap\s+the\s+screen"
)
_EVENT_LISTENER_HEAD_RE = re.compile(r"(?i)\baddEventListener\s*\(")
_RESPONSIVE_LAYOUT_RE = re.compile(r"(?i)(?:@media\s*\([^)]*(?:max-width|min-width)\s*:\s*\d+px|(?:width|max-width)\s*:\s*(?:100%|100vw)|width\s*:\s*min\([^;{}]*100vw)")
_CDN_HOSTS = frozenset({"cdnjs.cloudflare.com", "cdn.jsdelivr.net", "unpkg.com", "esm.sh", "skypack.dev", "ajax.googleapis.com", "fonts.googleapis.com", "fonts.gstatic.com", "cdn.tailwindcss.com"})
_SENSITIVE_QUERY_KEY_RE = re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|auth|token|secret|password|credential)")


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _redact_fragment(fragment: str) -> str:
    def replace(match: re.Match[str]) -> str:
        key = unquote_plus(match.group(2))
        value = "[redacted]" if _SENSITIVE_QUERY_KEY_RE.search(key) else match.group(3)
        return f"{match.group(1)}{match.group(2)}={value}"

    return re.sub(r"(^|[?&])([^=&]+)=([^&]*)", replace, fragment)


def _redact_url(value: str) -> str:
    """Keep report URLs useful without serializing secret-like query values."""
    try:
        for pattern in _API_KEY_VALUE_PATTERNS.values():
            value = pattern.sub("[redacted]", value)
        parsed = urlsplit(value)
        query = [
            (name, "[redacted]" if _SENSITIVE_QUERY_KEY_RE.search(name) else item)
            for name, item in parse_qsl(parsed.query, keep_blank_values=True)
        ]
        netloc = parsed.netloc
        if "@" in netloc:
            netloc = "[redacted]@" + netloc.rsplit("@", 1)[1]
        fragment = _redact_fragment(parsed.fragment)
        return urlunsplit((parsed.scheme, netloc, parsed.path, urlencode(query, safe="[]"), fragment))
    except ValueError:
        return "[external URL omitted]"


def _provider_name(value: str) -> str:
    lowered = value.casefold()
    if "anthropic" in lowered or "claude" in lowered or "sk-ant-" in lowered:
        return "anthropic"
    if "openai" in lowered or "chatgpt" in lowered or "sk-proj-" in lowered:
        return "openai"
    if "google" in lowered or "gemini" in lowered or "generativelanguage" in lowered or "AIza" in value:
        return "google"
    return "unknown"


def _strip_js_comments(source: str) -> str:
    chars = list(source)
    quote: str | None = None
    escaped = False
    i = 0
    while i < len(chars):
        char = chars[i]
        next_char = chars[i + 1] if i + 1 < len(chars) else ""
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            i += 1
            continue
        if char in {"'", '\"', "`"}:
            quote = char
            i += 1
            continue
        if char == "/" and next_char == "/":
            end = i + 2
            while end < len(chars) and chars[end] not in "\r\n":
                end += 1
            for index in range(i, end):
                chars[index] = " "
            i = end
            continue
        if char == "/" and next_char == "*":
            end = source.find("*/", i + 2)
            end = len(chars) if end < 0 else end + 2
            for index in range(i, end):
                if chars[index] not in "\r\n":
                    chars[index] = " "
            i = end
            continue
        i += 1
    return "".join(chars)


def _strip_js_strings(source: str) -> str:
    chars = list(source)
    quote: str | None = None
    escaped = False
    i = 0
    while i < len(chars):
        char = chars[i]
        if quote:
            if char not in "\r\n":
                chars[i] = " "
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            i += 1
            continue
        if char in {"'", '\"', "`"}:
            quote = char
            chars[i] = " "
        i += 1
    return "".join(chars)


def _javascript_input_signals(source: str) -> tuple[bool, bool, bool]:
    comment_free = _strip_js_comments(source)
    code_only = _strip_js_strings(comment_free)
    keyboard_listener = any(
        _EVENT_LISTENER_HEAD_RE.match(code_only, match.start())
        for match in _KEYBOARD_LISTENER_RE.finditer(comment_free)
    )
    pointer_listener = any(
        _EVENT_LISTENER_HEAD_RE.match(code_only, match.start())
        for match in _POINTER_LISTENER_RE.finditer(comment_free)
    )
    touch_listener = any(
        _EVENT_LISTENER_HEAD_RE.match(code_only, match.start())
        for match in re.finditer(
            r"(?i)\baddEventListener\s*\(\s*(['\"])(?:touchstart|touchend|touchmove|touchcancel)\1",
            comment_free,
        )
    )
    keyboard = bool(keyboard_listener or _KEYBOARD_CODE_RE.search(code_only))
    pointer = bool(pointer_listener or _POINTER_CODE_RE.search(code_only))
    touch = bool(touch_listener or re.search(
        r"(?i)\bon(?:touchstart|touchend|touchmove|touchcancel)\s*=", code_only
    ))
    return keyboard, pointer, touch


def _javascript_string_literals(source: str) -> list[tuple[int, int, str]]:
    literals: list[tuple[int, int, str]] = []
    quote: str | None = None
    escaped = False
    start = -1
    for index, char in enumerate(source):
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                literals.append((start, index + 1, source[start + 1:index]))
                quote = None
            continue
        if char in {"'", '"', "`"}:
            quote = char
            start = index
    return literals


def _api_key_local_context(script_text: str, current_match: re.Match[str]) -> str:
    chars = list(script_text)
    spans: list[tuple[int, int]] = []
    for match in _KEY_ASSIGNMENT_RE.finditer(script_text):
        if match.start() == current_match.start():
            spans.append(match.span("value"))
        else:
            spans.append(match.span())
    for pattern in _API_KEY_VALUE_PATTERNS.values():
        spans.extend(match.span() for match in pattern.finditer(script_text))
    for start, end, literal in _javascript_string_literals(script_text):
        if _KEY_PLACEHOLDER_RE.search(literal):
            spans.append((start, end))

    for start, end in spans:
        for index in range(start, end):
            if chars[index] not in "\r\n":
                chars[index] = " "
    return "".join(chars)


def _api_key_warnings(document: _Document) -> list[AnalysisWarning]:
    script_contexts = [_strip_js_comments(script.text) for script in document.scripts]
    assignments: list[tuple[str, str, str]] = []
    embedded_warn_providers: set[str] = set()
    embedded_info_providers: set[str] = set()
    placeholder_providers: set[str] = set()

    for script_text in script_contexts:
        code_only = _strip_js_strings(script_text)
        for match in _KEY_ASSIGNMENT_RE.finditer(script_text):
            if not _KEY_FIELD_RE.match(code_only, match.start("field")):
                continue
            value = match.group("value")
            local_context = _api_key_local_context(script_text, match)
            assignments.append((match.group("field"), value, local_context))

    for tag, attrs in document.attributes:
        for name, value in attrs.items():
            if not value:
                continue
            matched_provider = next(
                (provider for provider, pattern in _API_KEY_VALUE_PATTERNS.items() if pattern.search(value)),
                None,
            )
            if matched_provider and _API_KEY_QUERY_RE.search(value):
                embedded_warn_providers.add(matched_provider)
            if _KEY_FIELD_RE.search(name):
                local_context = " ".join(
                    f"{attr_name}={attr_value or ''}"
                    for attr_name, attr_value in attrs.items()
                    if attr_name != name
                )
                assignments.append((name, str(value), f"{tag} {name} {local_context}"))

        if tag == "input":
            field_name = " ".join(
                str(attrs.get(name) or "") for name in ("id", "name", "aria-label", "placeholder")
            )
            value = attrs.get("value")
            if _KEY_FIELD_RE.search(field_name) and value:
                local_context = " ".join(
                    f"{name}={item or ''}" for name, item in attrs.items() if name != "value"
                )
                assignments.append((field_name, str(value), f"input {local_context}"))

    for field_name, value, local_context in assignments:
        matched_provider = next(
            (name for name, pattern in _API_KEY_VALUE_PATTERNS.items() if pattern.search(value)),
            None,
        )
        provider_context = _provider_name(field_name + " " + local_context)
        if matched_provider:
            if provider_context == matched_provider or _API_KEY_QUERY_RE.search(value):
                embedded_warn_providers.add(matched_provider)
            else:
                embedded_info_providers.add(matched_provider)
        elif _KEY_PLACEHOLDER_RE.search(value):
            provider = provider_context if provider_context != "unknown" else _provider_name(value)
            if provider != "unknown":
                placeholder_providers.add(provider)

    for script_text in script_contexts:
        code_only = _strip_js_strings(script_text)
        literals = _javascript_string_literals(script_text)
        for literal_index, (start, _, literal) in enumerate(literals):
            matched_provider = next(
                (name for name, pattern in _API_KEY_VALUE_PATTERNS.items() if pattern.search(literal)),
                None,
            )
            if not matched_provider:
                continue
            has_query_key = bool(_API_KEY_QUERY_RE.search(literal))
            has_header = False
            for _, previous_end, previous_literal in reversed(literals[:literal_index]):
                if start - previous_end > 160:
                    break
                if _API_KEY_HEADER_RE.search(previous_literal) and re.search(
                    r"[:,]\s*$", code_only[previous_end:start]
                ):
                    has_header = True
                    break
            if has_query_key or has_header:
                embedded_warn_providers.add(matched_provider)

    embedded_providers = embedded_warn_providers | embedded_info_providers
    warnings: list[AnalysisWarning] = []
    for provider in sorted(embedded_providers):
        has_provider_context = provider in embedded_warn_providers
        warnings.append(AnalysisWarning(
            "API_KEY_EMBEDDED", "warn" if has_provider_context else "info",
            "A key-shaped value was detected in page content; the value is omitted from this report.",
            confidence="high" if has_provider_context else "medium",
            params={"provider": provider, "source": "page-content", "value_redacted": True, "counter_signals": []},
        ))
    for provider in sorted(placeholder_providers - embedded_providers):
        warnings.append(AnalysisWarning(
            "API_KEY_PLACEHOLDER", "warn",
            "An API-key placeholder was detected; configure secrets outside the HTML.",
            confidence="high", params={"provider": provider, "counter_signals": []},
        ))

    prompt_providers: set[str] = set()
    for script_text in script_contexts:
        code_only = _strip_js_strings(script_text)
        for match in _KEY_PROMPT_RE.finditer(script_text):
            if not re.match(r"(?is)\b(?:window\.)?prompt\s*\(", code_only[match.start():]):
                continue
            local_context = script_text[:match.start(2)] + " " + script_text[match.end(2):]
            if _KEY_FIELD_RE.search(match.group(2)):
                provider = _provider_name(match.group(2) + " " + local_context)
                if provider != "unknown":
                    prompt_providers.add(provider)

    for tag, attrs in document.attributes:
        if tag != "input" or (attrs.get("type") or "").casefold() not in {"password", "text"}:
            continue
        label_context = " ".join(
            str(value or "") for name, value in attrs.items() if name != "value"
        )
        if _KEY_FIELD_RE.search(label_context):
            provider = _provider_name(label_context)
            if provider != "unknown":
                prompt_providers.add(provider)

    for provider in sorted(prompt_providers - embedded_providers):
        warnings.append(AnalysisWarning(
            "API_KEY_PROMPT", "info",
            "The page requests an API key; user-entered secrets may be exposed to page scripts.",
            confidence="medium", params={"provider": provider, "source": "page-prompt", "counter_signals": []},
        ))
    return warnings


def _is_relative_reference(value: str) -> bool:
    value = value.strip()
    if not value:
        return False
    return re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|#|data:)", value, re.IGNORECASE) is None


def _srcset_urls(value: str) -> list[str]:
    """Return candidate URLs while preserving commas inside data: URLs."""
    urls: list[str] = []
    i = 0
    n = len(value)
    while i < n:
        while i < n and (value[i].isspace() or value[i] == ","):
            i += 1
        if i >= n:
            break
        start = i
        is_data = value[i : i + 5].lower() == "data:"
        if is_data:
            while i < n and not value[i].isspace():
                i += 1
            urls.append(value[start:i].rstrip(","))
            while i < n and value[i] != ",":
                i += 1
            continue
        while i < n and not value[i].isspace() and value[i] != ",":
            i += 1
        if i > start:
            urls.append(value[start:i])
        while i < n and value[i] != ",":
            i += 1
    return [url for url in urls if url]


def _project_reference_status(
    value: str, project_files: set[str], entry_path: str
) -> str | None:
    """Classify a reference for project mode without ever accessing the filesystem."""
    value = value.strip()
    if not value or value.startswith("#"):
        return None
    if "\\" in value:
        return "unsafe"
    if re.match(r"^[A-Za-z]:", value):
        return "unsafe"
    try:
        parsed = urlsplit(value)
    except ValueError:
        return "unsafe"
    if parsed.scheme or parsed.netloc or value.startswith("//"):
        return None
    path = unquote(parsed.path)
    if not path or "\\" in path or path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        return "unsafe"
    entry_dir = posixpath.dirname(entry_path)
    resolved = posixpath.normpath(posixpath.join(entry_dir, path))
    if resolved == ".." or resolved.startswith("../"):
        return "outside"
    return None if resolved in project_files else "missing"


@dataclass(frozen=True)
class JsxInfo:
    found: bool
    confidence: str
    blocks: int
    babel_cdn: bool


@dataclass(frozen=True)
class ReactInfo:
    global_used: bool
    script_present: bool
    bare_import: bool
    version_declared: bool


@dataclass(frozen=True)
class Analysis:
    bytes: int
    sha256: str
    title: str | None
    has_html: bool
    has_body: bool
    jsx: JsxInfo
    react: ReactInfo
    hosts: list[str]
    cleartext: list[str]
    relative_refs: list[str]
    canvas_only: list[str]
    fixed_width: list[str]
    media: bool
    file_input: bool
    service_worker: bool
    storage: bool
    downloads: bool
    alerts: bool
    big_data_uri: bool
    module_script: bool
    importmap: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "jsx": {
                "found": self.jsx.found,
                "confidence": self.jsx.confidence,
                "blocks": self.jsx.blocks,
                "babelCdn": self.jsx.babel_cdn,
            },
            "react": {
                "global": self.react.global_used,
                "scriptPresent": self.react.script_present,
                "bareImport": self.react.bare_import,
                "versionDeclared": self.react.version_declared,
            },
            "canvasOnlyApi": self.canvas_only,
            "hosts": self.hosts,
            "cleartext": self.cleartext,
            "relative_refs": self.relative_refs,
            "fixed_width": self.fixed_width,
            "media": self.media,
            "fileInput": self.file_input,
            "serviceWorker": self.service_worker,
            "storage": self.storage,
            "downloads": self.downloads,
            "alerts": self.alerts,
            "big_data_uri": self.big_data_uri,
            "moduleScript": self.module_script,
            "importmap": self.importmap,
        }


@dataclass(frozen=True)
class AnalysisWarning:
    code: str
    severity: str
    detail: str
    confidence: str = "medium"
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AnalysisResult:
    input_path: str
    analysis: Analysis
    warnings: list[AnalysisWarning]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": 2,
            "input": {
                "path": self.input_path,
                "bytes": self.analysis.bytes,
                "sha256": self.analysis.sha256,
                "title": self.analysis.title,
            },
            "analysis": self.analysis.to_dict(),
            "warnings": [warning.to_dict() for warning in self.warnings],
        }


@dataclass
class _Script:
    attrs: dict[str, str | None]
    chunks: list[str]

    @property
    def text(self) -> str:
        return "".join(self.chunks)

    @property
    def type(self) -> str:
        return (self.attrs.get("type") or "").strip().lower()


class _Document(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: set[str] = set()
        self.scripts: list[_Script] = []
        self.styles: list[str] = []
        self.style_attributes: list[str] = []
        self.classes: list[str] = []
        self.attribute_refs: list[str] = []
        self.srcset_refs: list[str] = []
        self.attributes: list[tuple[str, dict[str, str | None]]] = []
        self.external_resources: list[tuple[str, str, dict[str, str | None]]] = []
        self.visible_text: list[str] = []
        self.has_viewport = False
        self.media_autoplay = False
        self.downloads = False
        self.file_input = False
        self.title_chunks: list[str] = []
        self._script: _Script | None = None
        self._in_style = False
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        self.tags.add(lowered)
        values = {name.lower(): value for name, value in attrs}
        self.attributes.append((lowered, values))
        if lowered == "meta" and (values.get("name") or "").casefold() == "viewport":
            self.has_viewport = True
        if lowered in {"audio", "video"} and "autoplay" in values:
            self.media_autoplay = True
        if lowered == "script":
            self._script = _Script(values, [])
            self.scripts.append(self._script)
            if values.get("src"):
                self.external_resources.append(("script", values["src"] or "", values))
        elif lowered == "link":
            rel = set((values.get("rel") or "").casefold().split())
            resource_kind = None
            if "stylesheet" in rel:
                resource_kind = "stylesheet"
            elif "modulepreload" in rel:
                resource_kind = "module"
            elif "preload" in rel and (values.get("as") or "").casefold() in {"script", "style"}:
                resource_kind = "script" if (values.get("as") or "").casefold() == "script" else "stylesheet"
            if resource_kind and values.get("href"):
                self.external_resources.append((resource_kind, values["href"] or "", values))
        elif lowered == "style":
            self._in_style = True
        elif lowered == "title":
            self._in_title = True

        if values.get("style"):
            self.style_attributes.append(values["style"] or "")
        if values.get("class"):
            self.classes.append(values["class"] or "")
        if tag.lower() == "a" and "download" in values:
            self.downloads = True
        if tag.lower() == "input" and (values.get("type") or "").lower() == "file":
            self.file_input = True

        for name in ("src", "href", "data"):
            value = values.get(name)
            if value:
                self.attribute_refs.append(value.strip())
        if values.get("srcset"):
            self.srcset_refs.extend(_srcset_urls(values["srcset"] or ""))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered == "script":
            self._script = None
        elif lowered == "style":
            self._in_style = False
        elif lowered == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._script is not None:
            self._script.chunks.append(data)
        if self._in_style:
            self.styles.append(data)
        if self._in_title:
            self.title_chunks.append(data)
        if self._script is None and not self._in_style and not self._in_title:
            self.visible_text.append(data)


def _decode_input(raw: bytes, encoding: str | None) -> str:
    if not raw:
        raise C2AError("E0103", "Input is empty", "Specify an HTML file")
    if len(raw) > MAX_INPUT_BYTES:
        mb = len(raw) / (1024 * 1024)
        raise C2AError("E0105", f"Input exceeds 30 MB ({mb:.2f} MB)", "Reduce the HTML input to 30 MB or less")
    if b"\x00" in raw:
        raise C2AError("E0107", "Binary input contains NUL bytes", "Check the HTML text file")

    if encoding:
        try:
            codecs.lookup(encoding)
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError) as exc:
            raise C2AError(
                "E0102",
                f"Cannot read input using encoding {encoding!r}.",
                "Check the supported encoding names",
            ) from exc

    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        declared = _CHARSET_RE.search(raw[:8192]) or _CHARSET_CONTENT_RE.search(raw[:8192])
        detected = declared.group(1).decode("ascii", errors="replace") if declared else "UTF-8"
        hint = f"--encoding {detected}" if declared else "Specify the source character encoding with --encoding"
        raise C2AError("E0102", f"Cannot read as UTF-8 (document declares: {detected})", hint) from exc


def _analyze_document(
    text: str,
    raw: bytes,
    *,
    project_files: set[str] | None = None,
    entry_path: str = "index.html",
) -> tuple[Analysis, list[AnalysisWarning], list[str]]:
    document = _Document()
    document.feed(text)
    document.close()

    script_texts = [script.text for script in document.scripts]
    script_sources = [script.attrs.get("src") or "" for script in document.scripts]
    full_script_text = "\n".join(script_texts)
    all_script_source_text = "\n".join(script_sources)
    jsx_blocks: list[tuple[str, str]] = []
    babel_cdn = any(re.search(r"babel(?:\.min)?\.js", src, re.IGNORECASE) for src in script_sources)
    for script in document.scripts:
        if script.type in {"text/babel", "text/jsx"}:
            jsx_blocks.append((script.text, "high"))
        elif script.text and re.search(r"<[A-Z][\w.]*[\s/>]", script.text) and re.search(
            r"\bReact\b|\breturn\s*\(", script.text
        ):
            jsx_blocks.append((script.text, "medium"))
    jsx_found = bool(jsx_blocks) or babel_cdn
    jsx_confidence = "high" if babel_cdn or any(level == "high" for _, level in jsx_blocks) else (
        "medium" if jsx_blocks else "none"
    )

    react_global = bool(_REACT_GLOBAL_RE.search(full_script_text))
    react_script_present = any(_REACT_SCRIPT_RE.search(src) for src in script_sources)
    react_bare = bool(_REACT_BARE_RE.search(full_script_text))
    react_19 = bool(_REACT_19_RE.search(full_script_text + "\n" + all_script_source_text))

    hosts: list[str] = []
    cleartext: list[str] = []
    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;:!?)]}>")
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        if host:
            hosts.append(host)
        if url.lower().startswith("http://"):
            cleartext.append(_redact_url(url))
    hosts = _unique(hosts)
    cleartext = _unique(cleartext)

    relative_refs: list[str] = []
    hard_refs: list[str] = []
    module_refs: list[str] = []
    project_missing_refs: dict[str, str] = {}
    importmap_mappings: list[dict[str, Any]] = []
    for script in document.scripts:
        if script.type != "importmap":
            continue
        try:
            importmap_data = json.loads(script.text)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(importmap_data, dict):
            continue
        imports = importmap_data.get("imports")
        if isinstance(imports, dict):
            importmap_mappings.append(imports)
        scopes = importmap_data.get("scopes")
        if isinstance(scopes, dict):
            importmap_mappings.extend(mapping for mapping in scopes.values() if isinstance(mapping, dict))

    def importmap_maps_bare_specifier(specifier: str) -> bool:
        if (
            not specifier
            or specifier.startswith(("./", "../", "/", "#"))
            or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", specifier)
        ):
            return False
        for mappings in importmap_mappings:
            for key, target in mappings.items():
                if not isinstance(key, str):
                    continue
                if specifier == key:
                    return True
                if (
                    key.endswith("/")
                    and specifier.startswith(key)
                    and isinstance(target, str)
                    and target.endswith("/")
                ):
                    return True
        return False

    def add_ref(value: str, *, module_static: bool = False) -> None:
        value = value.strip()
        if project_files is not None:
            status = _project_reference_status(value, project_files, entry_path)
            if status is not None:
                project_missing_refs.setdefault(value, status)
        if not _is_relative_reference(value):
            return
        value = _redact_url(value)
        if value not in relative_refs:
            relative_refs.append(value)
        if module_static:
            if value not in module_refs:
                module_refs.append(value)
        elif value not in hard_refs:
            hard_refs.append(value)

    for value in document.attribute_refs:
        add_ref(value)
    for value in document.srcset_refs:
        add_ref(value)

    style_texts = [*document.styles, *document.style_attributes]
    for style_text in style_texts:
        for match in _CSS_URL_RE.finditer(style_text):
            add_ref(match.group(2))

    module_script = any(script.type == "module" for script in document.scripts)
    for script in document.scripts:
        body = script.text
        comment_free = _strip_js_comments(body)
        code_only = _strip_js_strings(comment_free)
        for call_name, call_re in _JS_STRING_CALL_RE.items():
            for match in call_re.finditer(comment_free):
                if _JS_CALL_HEAD_RE[call_name].match(code_only, match.start()):
                    add_ref(match.group(2))
        if script.type == "module":
            static_matches = list(_STATIC_IMPORT_FROM_RE.finditer(comment_free))
            static_matches.extend(_STATIC_IMPORT_SIDE_EFFECT_RE.finditer(comment_free))
            for match in static_matches:
                if re.match(r"[ \t]*import\b", code_only[match.start():]):
                    specifier = match.group(2)
                    if not importmap_maps_bare_specifier(specifier):
                        add_ref(specifier, module_static=True)

    css_for_width = _MEDIA_PRELUDE_RE.sub(" ", "\n".join(style_texts))
    fixed_width_values = [f"{match.group(1)}px" for match in _CSS_WIDTH_RE.finditer(css_for_width)]
    for class_value in document.classes:
        fixed_width_values.extend(f"{match.group(1)}px" for match in _TAILWIND_WIDTH_RE.finditer(class_value))
    for match in _CONTAINER_RULE_RE.finditer(css_for_width):
        selector, declarations = match.groups()
        if re.search(r"(?:^|[,\s])\.container(?:[\s:#.]|$)", selector.strip(), re.IGNORECASE):
            for width in _CONTAINER_MAX_RE.finditer(declarations):
                if int(width.group(1)) >= 1024:
                    fixed_width_values.append(f"{width.group(1)}px")
    fixed_width = sorted(set(fixed_width_values), key=lambda value: (-int(value[:-2]), value))[:5]

    canvas_only = _unique(match.group(0) for match in _CANVAS_ONLY_RE.finditer(full_script_text))
    media = bool({"video", "audio"} & document.tags)
    service_worker = bool(re.search(r"serviceWorker|new\s+(?:SharedWorker|Worker)\s*\(", full_script_text, re.IGNORECASE))
    storage = bool(re.search(r"\b(?:localStorage|sessionStorage|indexedDB)\b", full_script_text, re.IGNORECASE))
    alerts = bool(_ALERT_RE.search(full_script_text))
    big_data_uri = bool(_BIG_DATA_URI_RE.search(text))
    importmap = any(script.type == "importmap" for script in document.scripts)

    analysis = Analysis(
        bytes=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
        title="".join(document.title_chunks).strip() or None,
        has_html="html" in document.tags,
        has_body="body" in document.tags,
        jsx=JsxInfo(jsx_found, jsx_confidence, len(jsx_blocks), babel_cdn),
        react=ReactInfo(react_global, react_script_present, react_bare, react_19),
        hosts=hosts,
        cleartext=cleartext,
        relative_refs=relative_refs,
        canvas_only=canvas_only,
        fixed_width=fixed_width,
        media=media,
        file_input=document.file_input,
        service_worker=service_worker,
        storage=storage,
        downloads=document.downloads or bool(_DYNAMIC_DOWNLOAD_RE.search(full_script_text)),
        alerts=alerts,
        big_data_uri=big_data_uri,
        module_script=module_script,
        importmap=importmap,
    )

    warnings: list[AnalysisWarning] = []
    for url in cleartext:
        warnings.append(AnalysisWarning(
            "CLEARTEXT_CDN", "warn", f"Plain HTTP external resource: {url}",
            confidence="high", params={"counter_signals": []},
        ))
    emitted_project_refs: set[str] = set()
    for ref in relative_refs:
        if project_files is not None:
            if ref not in project_missing_refs:
                continue
            status = project_missing_refs[ref]
            warnings.append(AnalysisWarning(
                "MULTI_FILE", "warn",
                "The page references a project resource that is missing or outside the project root.",
                confidence="high",
                params={"kind": "module-import" if ref in module_refs else "local-resource", "reason": status, "counter_signals": []},
            ))
            emitted_project_refs.add(ref)
            continue
        severity = "warn" if ref in module_refs else "error"
        warnings.append(AnalysisWarning(
            "MULTI_FILE", severity,
            "The page references a local file that is not embedded in the HTML.",
            confidence="high", params={"kind": "module-import" if ref in module_refs else "local-resource", "counter_signals": []},
        ))
    if project_files is not None:
        for ref, status in project_missing_refs.items():
            if ref in emitted_project_refs:
                continue
            warnings.append(AnalysisWarning(
                "MULTI_FILE", "warn",
                "The page references a project resource that is missing or outside the project root.",
                confidence="high", params={"kind": "local-resource", "reason": status, "counter_signals": []},
            ))
    for api in canvas_only:
        warnings.append(AnalysisWarning("CANVAS_ONLY_API", "warn", f"Canvas-only API detected: {api}", confidence="high", params={"counter_signals": []}))
    cdn_resources: list[tuple[str, str, dict[str, str | None]]] = []
    for kind, resource_url, attrs in document.external_resources:
        try:
            parsed_resource = urlsplit(resource_url)
        except ValueError:
            continue
        resource_host = (parsed_resource.hostname or "").casefold()
        if parsed_resource.scheme.casefold() in {"http", "https"} and any(
            resource_host == cdn_host or resource_host.endswith("." + cdn_host)
            for cdn_host in _CDN_HOSTS
        ):
            cdn_resources.append((kind, resource_host, attrs))
    if cdn_resources:
        executable_resource = any(kind in {"script", "module"} for kind, _, _ in cdn_resources)
        warnings.append(AnalysisWarning(
            "CDN_DEPENDENCE", "warn",
            "The page loads executable or style resources from a recognized CDN.",
            confidence="high" if executable_resource else "medium",
            params={
                "hosts": _unique([host for _, host, _ in cdn_resources]),
                "resource_types": _unique([kind for kind, _, _ in cdn_resources]),
                "counter_signals": [],
            },
        ))
    keyboard_signal, non_touch_signal, touch_signal = _javascript_input_signals(full_script_text)
    keyboard_signal = keyboard_signal or any(
        name.casefold() in {"onkeydown", "onkeyup", "onkeypress"}
        for _, attrs in document.attributes
        for name in attrs
    )
    pointer_control = any(
        tag in {"button", "select", "textarea"}
        or (tag == "input" and (attrs.get("type") or "").casefold() in {"button", "submit", "reset", "checkbox", "radio", "range"})
        or (attrs.get("role") or "").casefold() == "button"
        for tag, attrs in document.attributes
    )
    non_touch_signal = non_touch_signal or pointer_control or any(
        name.casefold() in {
            "onclick", "onpointerdown", "onpointerup", "onpointermove", "onpointercancel",
            "onmousedown", "onmouseup", "onmousemove", "onmouseenter", "onmouseleave",
        }
        for _, attrs in document.attributes
        for name in attrs
    )
    touch_signal = touch_signal or any(
        name.casefold() in {"ontouchstart", "ontouchend", "ontouchmove", "ontouchcancel"}
        for _, attrs in document.attributes
        for name in attrs
    )
    dom_surface = any(
        (name == "tabindex" and value is not None)
        or (name == "role" and (value or "").casefold() in {"application", "grid", "listbox", "menu", "slider", "tree"})
        or (name == "contenteditable" and (value or "").casefold() != "false")
        or (name in {"id", "class"} and bool(_DOM_GAME_NAME_RE.search(value or "")))
        for _, attrs in document.attributes
        for name, value in attrs.items()
    )
    script_code = _strip_js_strings(_strip_js_comments(full_script_text))
    dom_script_interaction = bool(_DOM_INTERACTION_RE.search(script_code))
    interactive_surface = (
        "canvas" in document.tags
        or bool(re.search(r"(?i)\.getContext\s*\(\s*['\"]2d", full_script_text))
        or dom_surface
        or dom_script_interaction
    )
    guidance_text = " ".join(
        [*document.visible_text, *document.title_chunks]
        + [str(value) for _, attrs in document.attributes for name, value in attrs.items() if value and not name.startswith("on")]
    )
    explicit_keyboard_guidance = bool(
        _KEYBOARD_ONLY_GUIDANCE_RE.search(guidance_text) or KEYBOARD_ONLY_GUIDANCE_KO_RE.search(guidance_text)
    )
    if keyboard_signal and interactive_surface and not non_touch_signal and not touch_signal:
        warnings.append(AnalysisWarning(
            "KEYBOARD_ONLY", "warn",
            "The interactive surface appears keyboard-only; no pointer or touch control was detected.",
            confidence="high" if explicit_keyboard_guidance else "medium",
            params={"input_modes": ["keyboard"], "counter_signals": []},
        ))
    if touch_signal and not keyboard_signal and not non_touch_signal:
        warnings.append(AnalysisWarning(
            "TOUCH_ONLY", "warn",
            "The interactive surface appears touch-only; desktop pointer or keyboard control was not detected.",
            confidence="high"
            if _TOUCH_ONLY_GUIDANCE_RE.search(guidance_text) or TOUCH_ONLY_GUIDANCE_KO_RE.search(guidance_text)
            else "medium",
            params={"source": "touch-events", "counter_signals": []},
        ))
    warnings.extend(_api_key_warnings(document))
    if fixed_width:
        has_responsive_counter = document.has_viewport and bool(_RESPONSIVE_LAYOUT_RE.search("\n".join(style_texts)))
        warnings.append(AnalysisWarning(
            "WIDE_LAYOUT", "info" if has_responsive_counter else "warn",
            "Fixed-width layout detected.",
            confidence="medium" if has_responsive_counter else "high", params={
                "widths": fixed_width,
                "counter_signals": ["viewport-and-responsive-css"] if has_responsive_counter else [],
            },
        ))
    if media:
        warnings.append(AnalysisWarning("MEDIA_NO_SEEK", "info", "Bundled asset seeking may be limited because <video>/<audio> is present", confidence="high", params={"counter_signals": []}))
    if document.media_autoplay:
        warnings.append(AnalysisWarning(
            "MEDIA_AUTOPLAY", "info",
            "Autoplay media was detected; enable media autoplay support if the app requires it.",
            confidence="high", params={"suggestion": "media_autoplay", "counter_signals": []},
        ))
    if service_worker:
        warnings.append(AnalysisWarning("SERVICE_WORKER", "warn", "Check for Service Worker/Worker usage", confidence="high", params={"counter_signals": []}))
    if big_data_uri:
        warnings.append(AnalysisWarning("BIG_DATA_URI", "warn", "A data URI exceeds 100 KB", confidence="high", params={"counter_signals": []}))
    if react_19:
        warnings.append(AnalysisWarning("REACT_19_API_ON_18", "warn", "React 19 or a React 19-specific API was detected", confidence="high", params={"counter_signals": []}))

    return analysis, warnings, hard_refs


def analyze_bytes(
    raw: bytes,
    *,
    input_path: str = "<memory>",
    encoding: str | None = None,
    allow_multifile: bool = False,
    project_files: Any = None,
    entry_path: str | None = None,
) -> AnalysisResult:
    text = _decode_input(raw, encoding)
    normalized_project_files: set[str] | None = None
    if project_files is not None:
        normalized_project_files = set(project_files.keys()) if hasattr(project_files, "keys") else set(project_files)
        selected_entry = entry_path or input_path
        entry_path = selected_entry.replace("\\", "/").lstrip("/")
        entry_path = posixpath.normpath(entry_path)
    analysis, warnings, hard_refs = _analyze_document(
        text,
        raw,
        project_files=normalized_project_files,
        entry_path=entry_path or "index.html",
    )
    if not analysis.has_html and not analysis.has_body:
        raise C2AError("E0104", "Missing <html> or <body> tag", "Enter the complete HTML from the Canvas Code view")
    if hard_refs and normalized_project_files is None and not allow_multifile:
        ref = hard_refs[0]
        raise C2AError("E0106", f"Relative-path external file reference {ref}", "Include external files in the HTML or use --allow-multifile")
    if allow_multifile:
        warnings = [
            AnalysisWarning(
                warning.code,
                "warn" if warning.code == "MULTI_FILE" else warning.severity,
                warning.detail,
                warning.confidence,
                warning.params,
            )
            for warning in warnings
        ]
    return AnalysisResult(input_path=input_path, analysis=analysis, warnings=warnings)


def analyze_file(
    source: str | Path,
    *,
    encoding: str | None = None,
    allow_multifile: bool = False,
    project_files: Any = None,
    entry_path: str | None = None,
) -> AnalysisResult:
    path = Path(source)
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise C2AError("E0101", f"Input file not found: {source}", "Check the path and filename") from exc
    except OSError as exc:
        raise C2AError("E0101", f"Cannot read input file: {source}", "Check file access permissions and the path") from exc
    return analyze_bytes(
        raw,
        input_path=str(source),
        encoding=encoding,
        allow_multifile=allow_multifile,
        project_files=project_files,
        entry_path=entry_path,
    )


def format_report(result: AnalysisResult) -> str:
    report = result.to_dict()
    from .patch import patch_block_hash

    report["transform"] = {"blockHash": patch_block_hash()}
    return json.dumps(report, ensure_ascii=False, indent=2)
