"""P1-2 deterministic HTML patch pipeline.

The sibling ``c2a.patch`` package loads this module as ``c2a._patch_core``.
This keeps the plan's ``patch.py`` orchestrator and its ``patch/`` helper
package available together despite Python preferring packages on normal imports.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .analyze import AnalysisResult, AnalysisWarning, analyze_bytes
from .errors import C2AError
from .patch.assets import DEFAULT_PACKAGE, build_config, config_bytes
from .patch.html import Element, apply_edits, ensure_html_head, scan_html
from .patch.importmap import merge_importmap
from .patch.jsx import JSX_TYPES, transpile_jsx
from .patch.theme import extract_theme

REACT_VERSION_DEFAULT = "18.3.1"
REACT_UMD_URLS = (
    "https://unpkg.com/react@{version}/umd/react.production.min.js",
    "https://unpkg.com/react-dom@{version}/umd/react-dom.production.min.js",
)
REACT_UMD_SRI = {
    "https://unpkg.com/react@18.3.1/umd/react.production.min.js": "sha384-DGyLxAyjq0f9SPpVevD6IgztCFlnMF6oW/XQGmfe+IsZ8TqEiDrcHkMLKI6fiB/Z",
    "https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js": "sha384-gTGxhz21lVGYNMcdJOyq01Edg0jhn/c22nsx0kyqP0TxaV5WVdsSH1fSDUf5YJj1",
}
_REACT_VERSION_RE = re.compile(r"^18\.\d+\.\d+$")
_REACT_SCRIPT_RE = re.compile(r"\breact(?:-dom)?(?:[@./_-]|$)", re.IGNORECASE)
_BABEL_CDN_RE = re.compile(r"babel[^/]*\.js(?:[?#]|$)", re.IGNORECASE)
_C2A_OWNED_IDS = {"c2a-base", "c2a-prelude", "c2a-select", "c2a-react", "c2a-react-dom"}
_PATCH_MARKER = "c2a:patch v1"


@dataclass(frozen=True)
class PatchOptions:
    jsx: str = "auto"
    jsx_transpiler: str = "esbuild"
    strict_jsx: bool = False
    react: str = "auto"
    react_version: str = REACT_VERSION_DEFAULT
    strict: bool = False
    strict_runtime: bool = False
    strict_imports: bool = False
    safe: str = "pad"
    zoom: str = "free"
    selectable: str = "auto"
    select_scope: tuple[str, ...] = field(default_factory=tuple)
    orientation: str = "portrait"
    dark: str = "auto"
    name: str = ""
    package: str = DEFAULT_PACKAGE
    version_code: int = 1
    channel: str = "local"
    bg: str | None = None
    build_id: str | None = None
    built_at: str | None = None
    encoding: str | None = None
    allow_multifile: bool = False


@dataclass(frozen=True)
class PatchResult:
    html: str
    config: dict[str, Any]
    report: dict[str, Any]

    @property
    def html_bytes(self) -> bytes:
        return self.html.encode("utf-8")

    @property
    def config_bytes(self) -> bytes:
        return config_bytes(self.config)

    @property
    def report_json(self) -> str:
        return json.dumps(self.report, ensure_ascii=False, separators=(",", ":"))


def _script_end(node: Element, source_length: int) -> int:
    return node.end if node.end is not None else node.open_end if node.open_end else source_length


def _strip_previous_patch(source: str) -> str:
    """Remove c2a-owned blocks while leaving a prior import map for safe merging."""
    document = scan_html(source)
    ranges: list[tuple[int, int]] = []
    claimed: list[tuple[int, int]] = []
    marker_comments = [comment for comment in document.comments if _PATCH_MARKER in comment.text]
    for comment in marker_comments:
        owned = [
            node for node in document.elements
            if (node.attrs.get("id") or "").lower() in {"c2a-base", "c2a-prelude", "c2a-select"}
            and node.start >= comment.end
        ]
        if owned:
            end = max(_script_end(node, len(source)) for node in owned)
            ranges.append((comment.start, end))
            claimed.append((comment.start, end))
        else:
            ranges.append((comment.start, comment.end))
            claimed.append((comment.start, comment.end))

    for node in document.elements:
        element_id = (node.attrs.get("id") or "").lower()
        if element_id not in _C2A_OWNED_IDS:
            continue
        if any(left <= node.start < right for left, right in claimed):
            continue
        ranges.append((node.start, _script_end(node, len(source))))
    if not ranges:
        return source
    return apply_edits(source, [(start, end, "") for start, end in ranges])


def _remove_viewports(source: str) -> str:
    document = scan_html(source)
    ranges = []
    for node in document.by_tag("meta"):
        if (node.attrs.get("name") or "").strip().lower() == "viewport":
            ranges.append((node.start, _script_end(node, len(source)), ""))
    return apply_edits(source, ranges) if ranges else source


def _remove_babel_cdns(source: str) -> tuple[str, int]:
    document = scan_html(source)
    edits: list[tuple[int, int, str]] = []
    removed = 0
    for node in document.by_tag("script"):
        src = node.attrs.get("src") or ""
        if _BABEL_CDN_RE.search(src):
            end = _script_end(node, len(source))
            removed += len(source[node.start:end].encode("utf-8"))
            edits.append((node.start, end, ""))
    return (apply_edits(source, edits), removed) if edits else (source, 0)


def _has_react_script(source: str) -> bool:
    document = scan_html(source)
    for node in document.by_tag("script"):
        if (node.attrs.get("id") or "").lower() in {"c2a-react", "c2a-react-dom"}:
            continue
        if _REACT_SCRIPT_RE.search(node.attrs.get("src") or ""):
            return True
    return False


def _insert_react_umd(source: str, version: str) -> str:
    document = scan_html(source)
    head = document.head()
    if head is None:
        raise C2AError("E0203", "React 런타임을 넣을 <head>가 없습니다", "HTML 패치를 확인하세요")
    charset = next((node for node in document.by_tag("meta") if node.attrs.get("charset") is not None), None)
    first_script = next(iter(document.by_tag("script")), None)
    if charset is not None:
        position = _script_end(charset, len(source))
    elif first_script is not None:
        position = first_script.start
    else:
        position = head.open_end
    react_url, react_dom_url = (template.format(version=version) for template in REACT_UMD_URLS)
    react_integrity = REACT_UMD_SRI.get(react_url)
    react_dom_integrity = REACT_UMD_SRI.get(react_dom_url)
    react_attrs = f' integrity="{react_integrity}"' if react_integrity else ""
    react_dom_attrs = f' integrity="{react_dom_integrity}"' if react_dom_integrity else ""
    tags = (
        f'<script id="c2a-react" src="{react_url}"{react_attrs} crossorigin="anonymous"></script>'
        f'<script id="c2a-react-dom" src="{react_dom_url}"{react_dom_attrs} crossorigin="anonymous"></script>'
    )
    return apply_edits(source, [(position, position, tags)])


def _insert_react_esm_shim(source: str) -> str:
    document = scan_html(source)
    head = document.head()
    if head is None:
        raise C2AError("E0203", "React ESM 심을 넣을 <head>가 없습니다", "HTML 패치를 확인하세요")
    charset = next((node for node in document.by_tag("meta") if node.attrs.get("charset") is not None), None)
    first_script = next(iter(document.by_tag("script")), None)
    if charset is not None:
        position = _script_end(charset, len(source))
    elif first_script is not None:
        position = first_script.start
    else:
        position = head.open_end
    shim = (
        '<script id="c2a-react" type="module">'
        'import * as React from "react";'
        'import * as ReactDOM from "react-dom/client";'
        'window.React=React;window.ReactDOM=ReactDOM;'
        '</script>'
    )
    return apply_edits(source, [(position, position, shim)])


def _viewport_content(options: PatchOptions) -> str:
    parts = ["width=device-width", "initial-scale=1"]
    if options.safe == "immersive":
        parts.append("viewport-fit=cover")
    if options.zoom == "lock":
        parts.extend(("maximum-scale=1", "user-scalable=no"))
    return ", ".join(parts)


def _select_style(options: PatchOptions) -> str:
    if options.selectable == "auto" and not options.select_scope:
        return ""
    if options.selectable == "all":
        rules = "body,body *{-webkit-user-select:text;user-select:text}"
    elif options.selectable == "none":
        rules = (
            'html,body{-webkit-user-select:none;user-select:none}'
            'input,textarea,select,[contenteditable="true"]{-webkit-user-select:text;user-select:text}'
        )
    else:
        rules = ""
    if options.select_scope:
        selectors = [selector.strip() for selector in options.select_scope if selector.strip()]
        if any("<" in selector or ">" in selector for selector in selectors):
            raise C2AError("E0201", "--select-scope에 잘못된 셀렉터가 있습니다", "CSS selector를 확인하세요")
        if selectors:
            rules += ":is(" + ",".join(selectors) + "){-webkit-user-select:text;user-select:text}"
    return f'<style id="c2a-select">{rules}</style>' if rules else ""


def _base_block(options: PatchOptions) -> str:
    viewport = _viewport_content(options)
    style = """<style id="c2a-base">
  :root{
    --c2a-inset-top: env(safe-area-inset-top, 0px);
    --c2a-inset-right: env(safe-area-inset-right, 0px);
    --c2a-inset-bottom: env(safe-area-inset-bottom, 0px);
    --c2a-inset-left: env(safe-area-inset-left, 0px);
  }
  html{ -webkit-text-size-adjust:100%; text-size-adjust:100%; }
  html,body{ overscroll-behavior:none; }
  body{
    overflow-x: clip;                 /* hidden 대신 clip: 스크롤 컨테이너 생성 안 함 */
    -webkit-tap-highlight-color: transparent;
    -webkit-user-select: none; user-select: none;   /* 터치 드래그로 글자 선택되는 '웹 티' 제거 */
  }
  /* 텍스트를 실제로 읽는 영역은 선택 허용 */
  p, li, pre, code, blockquote, .prose,
  input, textarea, select, [contenteditable="true"]{
    -webkit-user-select: text; user-select: text;
  }
  img, svg, video, canvas{ max-width:100%; }
  video, canvas{ height:auto; }
  ::-webkit-scrollbar{ width:0; height:0; }   /* 스크롤바 흔적 제거 */
  *{ scrollbar-width:none; }
  input, select, textarea{ font-size: max(16px, 1em); }  /* 포커스 시 확대/줌 방지 */
  /* safe=immersive 일 때만 셸이 실제 px로 덮어쓴다 */
  .c2a-safe-top{ padding-top: var(--c2a-inset-top); }
  .c2a-safe-bottom{ padding-bottom: var(--c2a-inset-bottom); }
</style>"""
    prelude = """<script id="c2a-prelude">
(function(){
  var d = document.documentElement;
  d.classList.add('c2a');
  window.__c2a = {
    version: 1,
    /* 앱이 모달/드로어를 닫는 훅을 등록하면 뒤로가기가 그걸 먼저 부른다 */
    backHandlers: [],
    onBack: function(fn){ this.backHandlers.push(fn); },
    _back: function(){ for (var i=this.backHandlers.length-1;i>=0;i--){ try{ if(this.backHandlers[i]()===true) return true; }catch(e){} } return false; }
  };
  window.__c2a.platform = 'android';
  /* blob:/data: 다운로드 + download 속성 앵커 가로채기 (DownloadListener가 못 잡는 경로) */
  document.addEventListener('click', function(ev){
    var a = ev.target && ev.target.closest ? ev.target.closest('a[download],a[href^="blob:"],a[href^="data:"]') : null;
    if (!a) return;
    if (a.hasAttribute('download') && /^https?:/i.test(a.href)) return;
    ev.preventDefault();
    window.__c2a.saveUrl(a.href, a.getAttribute('download') || 'download');
  }, true);
  /* A detached anchor's click event does not bubble to document. */
  var c2aNativeAnchorClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function(){
    if (this.hasAttribute('download') && /^https?:/i.test(this.href))
      return c2aNativeAnchorClick.call(this);
    if (this.hasAttribute('download') || /^(blob:|data:)/i.test(this.href)) {
      window.__c2a.saveUrl(this.href, this.getAttribute('download') || 'download');
      return;
    }
    return c2aNativeAnchorClick.call(this);
  };

  /* blob → base64 조각 → 네이티브 MediaStore (바인더 크기 제한 회피)
     M2: transferId로 같은 파일명 동시 저장을 분리하고, 크기 상한·중단을 명시한다. */
  window.__c2a.MAX_SAVE_BYTES = 100 * 1024 * 1024;      // 네이티브 쪽 상한과 반드시 같다
  window.__c2a._seq = 0;
  window.__c2a.saveUrl = async function(url, name){
    var B = window.C2A;
    if (!B) return;
    try{
      var res = await fetch(url);
      var blob = await res.blob();
      if (blob.size > window.__c2a.MAX_SAVE_BYTES) {
        if (B.toast) B.toast('저장 실패: 파일이 너무 큽니다(' + Math.round(blob.size/1048576) + 'MB)');
        return;
      }
      var buf = new Uint8Array(await blob.arrayBuffer());
      var CH = 48 * 1024, mime = blob.type || 'application/octet-stream';
      var tid = 't' + (++window.__c2a._seq) + '_' + Date.now().toString(36);
      var b64 = function(arr){
        var s = '';
        for (var i = 0; i < arr.length; i += 8192) s += String.fromCharCode.apply(null, arr.subarray(i, i + 8192));
        return btoa(s);
      };
      if (buf.length === 0) { B.saveChunk(name, mime, '', true, tid); return; }
      for (var off = 0; off < buf.length; off += CH){
        B.saveChunk(name, mime, b64(buf.subarray(off, off + CH)), off + CH >= buf.length, tid);
      }
    }catch(e){ if (window.C2A && C2A.toast) C2A.toast('저장 실패: ' + e.message); }
  };
})();
</script>"""
    select_style = _select_style(options)
    return (
        "<!-- c2a:patch v1 — 이 블록은 c2a가 자동 생성/교체합니다 -->\n"
        f'<meta name="viewport" content="{viewport}">\n'
        '<meta name="color-scheme" content="light dark">\n'
        f"{style}\n{select_style + chr(10) if select_style else ''}{prelude}"
    )


def patch_block_hash(options: PatchOptions | None = None) -> str:
    """Return the hash of the normalized base patch block for these options."""
    selected = options or PatchOptions()
    return "sha256:" + hashlib.sha256(_base_block(selected).encode("utf-8")).hexdigest()


def _warning_dict(warning: AnalysisWarning | dict[str, str]) -> dict[str, str]:
    if isinstance(warning, AnalysisWarning):
        return warning.to_dict()
    return warning


def _dedupe_warnings(warnings: list[AnalysisWarning | dict[str, str]]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in warnings:
        warning = _warning_dict(item)
        key = (warning.get("code", ""), warning.get("severity", ""), warning.get("detail", ""))
        if key not in seen:
            seen.add(key)
            result.append(warning)
    return result


def _raise_for_strict(warnings: list[dict[str, str]], options: PatchOptions) -> None:
    for warning in warnings:
        code = warning.get("code", "")
        severity = warning.get("severity", "")
        if options.strict_runtime and code in {"NEEDS_RUNTIME", "REACT_19_API_ON_18"}:
            raise C2AError("E0205", warning.get("detail", "React 런타임이 필요합니다"), "--react inject 또는 --react esm을 사용하세요")
        if options.strict_imports and code in {"BARE_IMPORT_UNMAPPED", "IMPORTMAP_INVALID"}:
            raise C2AError("E0206", warning.get("detail", "import map을 해결할 수 없습니다"), "import map을 수정하세요")
        if options.strict and severity == "warn":
            if code in {"NEEDS_RUNTIME", "REACT_19_API_ON_18"}:
                raise C2AError("E0205", warning.get("detail", "React 런타임이 필요합니다"), "--react inject 또는 --react esm을 사용하세요")
            if code in {"BARE_IMPORT_UNMAPPED", "IMPORTMAP_INVALID"}:
                raise C2AError("E0206", warning.get("detail", "import map을 해결할 수 없습니다"), "import map을 수정하세요")
            if code.startswith("JSX_") or code == "E0202":
                raise C2AError("E0201", warning.get("detail", "JSX 런타임이 필요합니다"), "JSX를 수정하거나 esbuild를 설치하세요")
            raise C2AError("E0201", warning.get("detail", "strict 모드에서 경고가 오류로 승격됐습니다"), f"경고 {code}를 수정하세요")


def _analysis_or_raise(raw: bytes, options: PatchOptions, input_path: str) -> AnalysisResult:
    return analyze_bytes(
        raw,
        input_path=input_path,
        encoding=options.encoding,
        allow_multifile=options.allow_multifile,
    )


def patch_html(
    source: str | bytes,
    options: PatchOptions | None = None,
    *,
    input_path: str = "<memory>",
    timing_sink: dict[str, int] | None = None,
) -> PatchResult:
    """Patch one UTF-8 HTML document and return HTML, shell config, and report."""
    options = options or PatchOptions()
    if options.react not in {"auto", "inject", "off", "esm"}:
        raise ValueError(f"지원하지 않는 React 모드: {options.react}")
    if options.safe not in {"pad", "immersive"}:
        raise ValueError(f"지원하지 않는 safe 모드: {options.safe}")
    if options.zoom not in {"free", "lock"}:
        raise ValueError(f"지원하지 않는 zoom 모드: {options.zoom}")
    if options.selectable not in {"auto", "all", "none"}:
        raise ValueError(f"지원하지 않는 selectable 모드: {options.selectable}")
    if not _REACT_VERSION_RE.fullmatch(options.react_version):
        raise C2AError("E0207", f"지원하지 않는 React UMD 버전: {options.react_version}", "--react-version 18.3.1을 사용하세요")

    raw = source if isinstance(source, bytes) else source.encode("utf-8")
    original_analysis = _analysis_or_raise(raw, options, input_path)
    codec = options.encoding or "utf-8-sig"
    text = raw.decode(codec).lstrip("\ufeff")
    had_head = scan_html(text).head() is not None
    text, head_added = ensure_html_head(text)
    warnings: list[AnalysisWarning | dict[str, str]] = list(original_analysis.warnings)
    if head_added or not had_head:
        warnings.append({"code": "E0203", "severity": "info", "detail": "<head>가 없어 자동으로 합성했습니다"})

    text = _strip_previous_patch(text)
    document = scan_html(text)
    jsx_blocks = [node for node in document.by_tag("script") if (node.attrs.get("type") or "").strip().lower() in JSX_TYPES]
    if options.strict_jsx and jsx_blocks and options.jsx != "auto":
        raise C2AError("E0201", "--strict-jsx에서는 JSX 런타임 폴백을 허용하지 않습니다", "esbuild 변환을 사용하거나 JSX를 수정하세요")
    jsx_started = time.perf_counter()
    transformed, jsx_info, jsx_warnings = transpile_jsx(
        text,
        mode=options.jsx,
        strict=options.strict_jsx or options.strict,
        transpiler=options.jsx_transpiler,
    )
    if timing_sink is not None:
        timing_sink["jsx"] = round((time.perf_counter() - jsx_started) * 1000)
    text = transformed
    warnings.extend(jsx_warnings)
    if jsx_info.get("mode") == "pre":
        text, removed_babel_bytes = _remove_babel_cdns(text)
        jsx_info["removedBabelBytes"] = removed_babel_bytes

    after_jsx = analyze_bytes(text.encode("utf-8"), input_path=input_path, allow_multifile=True)
    react_global = after_jsx.analysis.react.global_used
    react_script_present = _has_react_script(text)
    react_mode = "none"
    react_urls: list[str] = []
    force_importmap = False
    if react_script_present:
        react_mode = "present"
    elif react_global and options.react == "off":
        react_mode = "off"
        warnings.append({"code": "NEEDS_RUNTIME", "severity": "warn", "detail": "React 전역을 사용하지만 런타임 주입을 껐습니다"})
    elif react_global and options.react in {"auto", "inject"}:
        text = _insert_react_umd(text, options.react_version)
        react_mode = "inject"
        react_urls = [url.format(version=options.react_version) for url in REACT_UMD_URLS]
        warnings.append({"code": "REACT_RUNTIME_INJECTED", "severity": "info", "detail": f"React {options.react_version} UMD 런타임을 주입했습니다"})
    elif react_global and options.react == "esm":
        text = _insert_react_esm_shim(text)
        react_mode = "esm"
        force_importmap = True
    elif react_script_present:
        react_mode = "present"

    if options.react == "esm":
        warnings = [warning for warning in warnings if _warning_dict(warning).get("code") != "REACT_19_API_ON_18"]

    text = _remove_viewports(text)
    text, importmap_info, importmap_warnings = merge_importmap(
        text,
        force=force_importmap,
        strict=options.strict_imports or options.strict,
    )
    warnings.extend(importmap_warnings)
    if react_mode == "esm" and importmap_info.get("mode") == "skipped_invalid":
        raise C2AError("E0206", "React ESM을 위한 기존 import map을 해석할 수 없습니다", "import map JSON을 수정하세요")

    block = _base_block(options)
    text = apply_edits(text, [(scan_html(text).head_close(), scan_html(text).head_close(), block)])
    theme = extract_theme(raw.decode(codec).lstrip("\ufeff"), override=options.bg)
    now = datetime.now().astimezone()
    build_id = options.build_id or f"b_{now.strftime('%Y%m%dT%H%M%S')}_{hashlib.sha256(raw).hexdigest()[:4]}"
    built_at = options.built_at or now.isoformat(timespec="seconds")
    app_name = options.name or original_analysis.analysis.title or "c2a-app"
    config = build_config(
        name=app_name,
        package=options.package,
        version_code=options.version_code,
        orientation=options.orientation,
        safe=options.safe,
        zoom=options.zoom,
        dark=options.dark,
        selectable=options.selectable,
        theme=theme,
        build_id=build_id,
        built_at=built_at,
        channel=options.channel,
    )

    final_analysis = analyze_bytes(text.encode("utf-8"), input_path=input_path, allow_multifile=True)
    final_warnings = _dedupe_warnings(warnings)
    _raise_for_strict(final_warnings, options)
    block_hash = patch_block_hash(options)
    report = {
        "schema": 1,
        "input": {
            "path": input_path,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "title": original_analysis.analysis.title,
        },
        "transform": {
            "jsx": jsx_info,
            "react": {
                "mode": react_mode,
                "version": options.react_version if react_mode in {"inject", "esm"} else None,
                "urls": react_urls,
            },
            "viewport": {
                "content": _viewport_content(options),
                "safe": options.safe,
                "zoom": options.zoom,
            },
            "importmap": importmap_info,
            "selectable": {"mode": options.selectable, "scope": list(options.select_scope)},
            "blockHash": block_hash,
        },
        "theme": theme,
        "offline": {
            "needed": bool(final_analysis.analysis.hosts),
            "hosts": final_analysis.analysis.hosts,
        },
        "warnings": final_warnings,
    }
    return PatchResult(html=text, config=config, report=report)
