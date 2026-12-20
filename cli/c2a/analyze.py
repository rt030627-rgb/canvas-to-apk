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
from pathlib import Path
from typing import Any
from urllib.parse import (
    parse_qsl,
    unquote,
    urlencode,
    urlsplit,
    urlunsplit,
)

from . import analyze_document as _analyze_document
from .analyze_interaction import (
    interaction_warnings as _interaction_warnings,
)
from .analyze_javascript import _strip_js_comments, _strip_js_strings
from .analyze_models import (
    Analysis,
    AnalysisResult,
    AnalysisWarning,
    JsxInfo,
    ReactInfo,
)
from .errors import C2AError
from .redaction import redact_fragment as _redact_fragment

_Document = _analyze_document._Document
_Script = _analyze_document._Script
_srcset_urls = _analyze_document._srcset_urls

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
from .analyze_secrets import (
    _API_KEY_HEADER_RE,
    _API_KEY_QUERY_RE,
    _API_KEY_VALUE_PATTERNS,
    _KEY_ASSIGNMENT_RE,
    _KEY_FIELD_RE,
    _KEY_PLACEHOLDER_RE,
    _KEY_PROMPT_RE,
)
from .analyze_secrets import (
    api_key_local_context as _extracted_api_key_local_context,
)
from .analyze_secrets import (
    api_key_warnings as _extracted_api_key_warnings,
)

_RESPONSIVE_LAYOUT_RE = re.compile(r"(?i)(?:@media\s*\([^)]*(?:max-width|min-width)\s*:\s*\d+px|(?:width|max-width)\s*:\s*(?:100%|100vw)|width\s*:\s*min\([^;{}]*100vw)")
_CDN_HOSTS = frozenset({"cdnjs.cloudflare.com", "cdn.jsdelivr.net", "unpkg.com", "esm.sh", "skypack.dev", "ajax.googleapis.com", "fonts.googleapis.com", "fonts.gstatic.com", "cdn.tailwindcss.com"})
_SENSITIVE_QUERY_KEY_RE = re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|auth|token|secret|password|credential)")


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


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


def _api_key_local_context(script_text: str, current_match: re.Match[str]) -> str:
    """Compatibility wrapper preserving the historical monkeypatch seam."""
    return _extracted_api_key_local_context(
        script_text,
        current_match,
        key_assignment_re=_KEY_ASSIGNMENT_RE,
        value_patterns=_API_KEY_VALUE_PATTERNS,
        key_placeholder_re=_KEY_PLACEHOLDER_RE,
    )


def _api_key_warnings(document: _Document) -> list[AnalysisWarning]:
    """Compatibility wrapper with analyzer dependencies explicitly injected."""
    return _extracted_api_key_warnings(
        document,
        analysis_warning=AnalysisWarning,
        strip_js_comments=_strip_js_comments,
        strip_js_strings=_strip_js_strings,
        api_key_local_context=_api_key_local_context,
        key_assignment_re=_KEY_ASSIGNMENT_RE,
        key_field_re=_KEY_FIELD_RE,
        api_key_header_re=_API_KEY_HEADER_RE,
        api_key_query_re=_API_KEY_QUERY_RE,
        key_placeholder_re=_KEY_PLACEHOLDER_RE,
        value_patterns=_API_KEY_VALUE_PATTERNS,
        key_prompt_re=_KEY_PROMPT_RE,
    )


def _is_relative_reference(value: str) -> bool:
    value = value.strip()
    if not value:
        return False
    return re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|#|data:)", value, re.IGNORECASE) is None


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
    warnings.extend(_interaction_warnings(document, full_script_text))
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
