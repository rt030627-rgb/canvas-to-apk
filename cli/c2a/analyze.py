"""HTML input analysis for the c2a inspect/build pipeline.

The parser records HTML tag boundaries first; regular expressions are then
applied only to script/style bodies and other extracted values, so markup-like
text inside JavaScript is not mistaken for document structure.
"""

from __future__ import annotations

import codecs
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .errors import C2AError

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


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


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

    def to_dict(self) -> dict[str, str]:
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
        self.downloads = False
        self.file_input = False
        self.title_chunks: list[str] = []
        self._script: _Script | None = None
        self._in_style = False
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag.lower())
        values = {name.lower(): value for name, value in attrs}
        if tag.lower() == "script":
            self._script = _Script(values, [])
            self.scripts.append(self._script)
        elif tag.lower() == "style":
            self._in_style = True
        elif tag.lower() == "title":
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


def _analyze_document(text: str, raw: bytes) -> tuple[Analysis, list[AnalysisWarning], list[str]]:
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
            cleartext.append(url)
    hosts = _unique(hosts)
    cleartext = _unique(cleartext)

    relative_refs: list[str] = []
    hard_refs: list[str] = []
    module_refs: list[str] = []

    def add_ref(value: str, *, module_static: bool = False) -> None:
        value = value.strip()
        if not _is_relative_reference(value):
            return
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
        for call_re in _JS_STRING_CALL_RE.values():
            for match in call_re.finditer(body):
                add_ref(match.group(2))
        if script.type == "module":
            static_matches = list(_STATIC_IMPORT_FROM_RE.finditer(body))
            static_matches.extend(_STATIC_IMPORT_SIDE_EFFECT_RE.finditer(body))
            for match in static_matches:
                add_ref(match.group(2), module_static=True)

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
        warnings.append(AnalysisWarning("CLEARTEXT_CDN", "warn", f"Plain HTTP external resource: {url}"))
    for ref in relative_refs:
        severity = "warn" if ref in module_refs else "error"
        warnings.append(AnalysisWarning("MULTI_FILE", severity, f"Relative-path external file reference: {ref}"))
    for api in canvas_only:
        warnings.append(AnalysisWarning("CANVAS_ONLY_API", "warn", f"Canvas-only API detected: {api}"))
    if fixed_width:
        warnings.append(AnalysisWarning("WIDE_LAYOUT", "warn", f"Fixed-width candidate: {', '.join(fixed_width)}"))
    if media:
        warnings.append(AnalysisWarning("MEDIA_NO_SEEK", "info", "Bundled asset seeking may be limited because <video>/<audio> is present"))
    if service_worker:
        warnings.append(AnalysisWarning("SERVICE_WORKER", "warn", "Check for Service Worker/Worker usage"))
    if big_data_uri:
        warnings.append(AnalysisWarning("BIG_DATA_URI", "warn", "A data URI exceeds 100 KB"))
    if react_19:
        warnings.append(AnalysisWarning("REACT_19_API_ON_18", "warn", "React 19 or a React 19-specific API was detected"))

    return analysis, warnings, hard_refs


def analyze_bytes(
    raw: bytes,
    *,
    input_path: str = "<memory>",
    encoding: str | None = None,
    allow_multifile: bool = False,
) -> AnalysisResult:
    text = _decode_input(raw, encoding)
    analysis, warnings, hard_refs = _analyze_document(text, raw)
    if not analysis.has_html and not analysis.has_body:
        raise C2AError("E0104", "Missing <html> or <body> tag", "Enter the complete HTML from the Canvas Code view")
    if hard_refs and not allow_multifile:
        ref = hard_refs[0]
        raise C2AError("E0106", f"Relative-path external file reference {ref}", "Include external files in the HTML or use --allow-multifile")
    if allow_multifile:
        warnings = [
            AnalysisWarning(warning.code, "warn" if warning.code == "MULTI_FILE" else warning.severity, warning.detail)
            for warning in warnings
        ]
    return AnalysisResult(input_path=input_path, analysis=analysis, warnings=warnings)


def analyze_file(
    source: str | Path,
    *,
    encoding: str | None = None,
    allow_multifile: bool = False,
) -> AnalysisResult:
    path = Path(source)
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise C2AError("E0101", f"Input file not found: {source}", "Check the path and filename") from exc
    except OSError as exc:
        raise C2AError("E0101", f"Cannot read input file: {source}", "Check file access permissions and the path") from exc
    return analyze_bytes(raw, input_path=str(source), encoding=encoding, allow_multifile=allow_multifile)


def format_report(result: AnalysisResult) -> str:
    report = result.to_dict()
    from .patch import patch_block_hash

    report["transform"] = {"blockHash": patch_block_hash()}
    return json.dumps(report, ensure_ascii=False, indent=2)
