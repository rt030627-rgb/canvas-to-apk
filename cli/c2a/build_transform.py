"""Input analysis, HTML patching, and optional offline bundle build stages."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class AnalysisStageResult:
    analysis: Any
    elapsed_ms: int


@dataclass(frozen=True)
class ContentTransformResult:
    patched: Any
    offline_report: dict[str, Any]
    build_html_bytes: bytes
    offline_assets: dict[str, bytes]
    timings: dict[str, int]


def analyze_input(
    *,
    raw: bytes,
    input_path: Path,
    project_files: dict[str, bytes],
    is_project_input: bool,
    entry_path: str,
    options: Any,
    analyze_bytes_fn: Callable[..., Any],
    check_result_type: type,
    emit_step: Callable[[Any], None],
    clock: Callable[[], float],
) -> AnalysisStageResult:
    """Analyze the source before package-state checks, preserving build step order."""
    started = clock()
    analysis = analyze_bytes_fn(
        raw,
        input_path=str(input_path),
        encoding=options.encoding,
        allow_multifile=options.allow_multifile,
        project_files=project_files if is_project_input else None,
        entry_path=entry_path,
    )
    elapsed_ms = round((clock() - started) * 1000)
    emit_step(check_result_type("analyze", "ok", f"{len(raw)} bytes, sha256={analysis.analysis.sha256[:12]}"))
    return AnalysisStageResult(analysis=analysis, elapsed_ms=elapsed_ms)


def transform_content(
    *,
    options: Any,
    raw: bytes,
    input_path: Path,
    project_files: dict[str, bytes],
    is_project_input: bool,
    entry_path: str,
    app_name: str,
    package: str,
    version_code: int,
    bg_override: str | None,
    build_id: str,
    started_at: str,
    patch_options_type: type,
    patch_html_fn: Callable[..., Any],
    offline_bundle_module: Any,
    check_result_type: type,
    emit_step: Callable[[Any], None],
    clock: Callable[[], float],
) -> ContentTransformResult:
    """Patch HTML and optionally produce its local offline resource set."""
    patch_options = patch_options_type(
        jsx=options.jsx,
        jsx_transpiler=options.transpiler,
        strict_jsx=options.strict_jsx,
        react=options.react,
        react_version=options.react_version,
        strict=options.strict,
        strict_runtime=options.strict_runtime,
        strict_imports=options.strict_imports,
        safe=options.safe,
        zoom=options.zoom,
        selectable=options.selectable,
        select_scope=options.select_scope,
        keep_screen_on=options.keep_screen_on,
        media_autoplay=options.media_autoplay,
        virtual_dpad=options.virtual_dpad,
        orientation=options.orientation,
        dark=options.dark,
        name=app_name,
        package=package,
        version_code=version_code,
        bg=bg_override,
        build_id=build_id,
        built_at=started_at,
        encoding=options.encoding,
        allow_multifile=options.allow_multifile,
        project_files=project_files if is_project_input else None,
        entry_path=entry_path if is_project_input else None,
    )
    jsx_timing: dict[str, int] = {}
    patch_started = clock()
    patched = patch_html_fn(
        raw,
        patch_options,
        input_path=entry_path if is_project_input else str(input_path),
        timing_sink=jsx_timing,
    )
    patch_elapsed = round((clock() - patch_started) * 1000)
    jsx_ms = jsx_timing.get("jsx", 0)
    patch_ms = max(0, patch_elapsed - int(jsx_ms or 0))
    emit_step(
        check_result_type(
            "patch",
            "ok",
            f"HTML patch complete; JSX={patched.report['transform']['jsx'].get('mode', 'none')}",
        )
    )

    offline_report = offline_bundle_module.disabled_report()
    build_html_bytes = patched.html_bytes
    offline_assets: dict[str, bytes] = {}
    if options.offline_bundle:
        bundle_result = offline_bundle_module.bundle_html(
            patched.html,
            # Project files already ship locally; only approved CDN references are fetched here.
            base_url="https://c2a.invalid/",
            font_failure_policy=options.font_failure_policy,
            local_files=project_files if is_project_input else None,
            entry_path=entry_path if is_project_input else None,
        )
        offline_bundle_module.require_complete(bundle_result)
        offline_report = bundle_result.report["offline"]
        build_html_bytes = bundle_result.html.encode("utf-8")
        offline_assets = bundle_result.assets
        emit_step(
            check_result_type(
                "offline_bundle",
                "ok",
                f"Bundled {len(offline_assets)} CDN resources; {offline_report.get('total_bytes', 0)} bytes downloaded.",
            )
        )

    return ContentTransformResult(
        patched=patched,
        offline_report=offline_report,
        build_html_bytes=build_html_bytes,
        offline_assets=offline_assets,
        timings={"patch": patch_ms, "jsx": int(jsx_ms or 0)},
    )
