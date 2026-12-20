from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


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
