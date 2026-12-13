"""P1 build orchestration for c2a's single-file HTML to APK pipeline."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from . import analyze as analyze_module
from . import state
from .apk import (
    read_manifest_values,
    rewrite_zip,
    sign_apk,
    verify_alignment,
    verify_apk,
)
from .apk.axml import ANDROID_NS, BinaryXml
from .apk.manifest import patch as patch_manifest_values
from .apk.metadata import parse_badging
from .apk.tools import find_tool, run_tool
from .errors import C2AError
from .icon import render_icon_set
from .keys.hkdf import ensure_keystore, validate_package
from .patch import PatchOptions, PatchResult, patch_html
from .patch.theme import normalize_color
from .paths import template_apk, template_manifest
from .report import CheckResult

_PACKAGE_PREFIX = "app.c2a."
_PACKAGE_SUFFIX_SIZE = 10
_PACKAGE_SALT_RE = re.compile(r"^[0-9a-fA-F]{4}$")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_ICON_PATH_RE = re.compile(
    r"^res/mipmap-(?:mdpi|hdpi|xhdpi|xxhdpi|xxxhdpi)-v4/"
    r"ic_launcher(?:_background|_foreground)?\.png$"
)
_PERMISSION_ELEMENTS = {
    "uses-permission",
    "uses-permission-sdk-23",
    "uses-permission-sdk-m",
}


@dataclass(frozen=True)
class BuildOptions:
    input_path: str
    name: str
    slug: str | None = None
    package: str | None = None
    fresh_package: bool = False
    package_salt: str | None = None
    icon: str | None = None
    emoji: str | None = None
    glyph: str | None = None
    bg: str | None = None
    fg: str | None = None
    orientation: str = "auto"
    safe: str = "pad"
    zoom: str = "free"
    dark: str = "auto"
    selectable: str = "auto"
    select_scope: tuple[str, ...] = ()
    jsx: str = "auto"
    transpiler: str = "esbuild"
    strict_jsx: bool = False
    allow_multifile: bool = False
    version_name: str = "1.0"
    engine: str = "c"
    refactor: str = "none"
    out: str = "./out"
    version_code: int | None = None
    dry_run: bool = False
    keep_work: bool = False
    yes: bool = False
    encoding: str | None = None
    react: str = "auto"
    react_version: str = "18.3.1"
    icon_fit: str | None = None
    icon_preview: str | None = None
    no_backup: bool = False
    strict: bool = False
    strict_runtime: bool = False
    strict_imports: bool = False
    work_root: str | None = None
    max_apk_bytes: int | None = None


@dataclass(frozen=True)
class BuildResult:
    report: dict[str, Any]
    report_path: Path
    apk_path: Path | None
    package: str
    version_code: int
    build_id: str
    duration_ms: int
    fresh_salt: str | None = None
    notices: tuple[str, ...] = ()
    steps: tuple[CheckResult, ...] = ()
    work_path: Path | None = None


def _slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    accepted: list[str] = []
    for char in normalized:
        codepoint = ord(char)
        is_hangul = (
            0x1100 <= codepoint <= 0x11FF
            or 0x3130 <= codepoint <= 0x318F
            or 0xA960 <= codepoint <= 0xA97F
            or 0xAC00 <= codepoint <= 0xD7AF
            or 0xD7B0 <= codepoint <= 0xD7FF
        )
        if is_hangul or "A" <= char <= "Z" or "a" <= char <= "z" or "0" <= char <= "9":
            accepted.append(char.lower())
    return "".join(accepted)[:40] or "app"


def package_for_name(name: str, *, slug: str | None = None, salt: str | None = None) -> str:
    """Derive the fixed-width package name from the canonical normalized slug."""
    slug_value = _slug(slug if slug is not None else name)
    if salt is None:
        digest = hashlib.sha256(f"c2a-pkg-v1|{slug_value}".encode()).digest()
        suffix = base64.b32encode(digest).decode("ascii").rstrip("=").lower()[:10]
    else:
        if not _PACKAGE_SALT_RE.fullmatch(salt):
            raise C2AError("E0109", "패키지 salt는 4자리 16진수여야 합니다", "--package-salt에 4hex 값을 지정하세요")
        digest = hashlib.sha256(f"c2a-pkg-v2|{slug_value}|{salt.lower()}".encode()).hexdigest()
        suffix = digest[:_PACKAGE_SUFFIX_SIZE]
    if suffix[0].isdigit():
        suffix = "k" + suffix[1:]
    package = _PACKAGE_PREFIX + suffix
    validate_package(package)
    return package


def _package_and_salt(options: BuildOptions) -> tuple[str, str | None]:
    if options.package is not None:
        if options.fresh_package or options.package_salt is not None:
            raise C2AError(
                "E0109",
                "--package는 --fresh-package/--package-salt와 함께 사용할 수 없습니다",
                "직접 패키지를 지정하거나 새 패키지를 유도하세요",
            )
        return validate_package(options.package), None
    if options.package_salt is not None and not options.fresh_package:
        raise C2AError("E0109", "--package-salt는 --fresh-package와 함께 사용해야 합니다", "--fresh-package를 지정하세요")
    if options.fresh_package:
        salt = options.package_salt.lower() if options.package_salt else os.urandom(2).hex()
        return package_for_name(options.name, slug=options.slug, salt=salt), salt
    return package_for_name(options.name, slug=options.slug), None


def _version_code(previous_state: dict[str, Any], requested: int | None) -> int:
    old = previous_state.get("versionCode", 0)
    if isinstance(old, bool) or not isinstance(old, int) or old < 0:
        raise C2AError("E0505", f"기존 versionCode 값이 올바르지 않습니다: {old!r}", "state 파일을 확인하세요")
    if requested is None:
        chosen = old + 1
    elif isinstance(requested, bool) or not isinstance(requested, int) or requested <= old:
        raise C2AError(
            "E0505",
            f"versionCode는 이전 값({old})보다 커야 합니다: {requested!r}",
            "--version-code에 더 큰 정수를 지정하세요",
        )
    else:
        chosen = requested
    if chosen > 0x7FFFFFFF:
        raise C2AError("E0505", f"versionCode가 32-bit 범위를 벗어났습니다: {chosen}", "1~2147483647 범위에서 지정하세요")
    return chosen


def _confirm_name_change(package: str, old_name: str, *, yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        raise C2AError(
            "E0108",
            f"기존 앱 {old_name!r}을 다른 이름으로 덮어씁니다. 비대화형 실행에는 --yes가 필요합니다",
            "기존 앱 업데이트를 확인하려면 --yes를 지정하세요",
        )
    try:
        answer = input(f"기존 앱 {old_name!r}을 업데이트합니다. 계속하려면 패키지명 {package!r}을 입력하세요: ").strip()
    except EOFError:
        return False
    return answer == package


def _cli_color(value: str | None, *, name: str) -> str | None:
    if value is None:
        return None
    normalized = normalize_color(value)
    if normalized is None or not _COLOR_RE.fullmatch(normalized):
        raise C2AError("E0110", f"{name} 색상 형식이 올바르지 않습니다: {value!r}", "#RRGGBB 형식을 사용하세요")
    return normalized


def _atomic_write(path: Path, contents: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        temp_path.unlink(missing_ok=True)
        raise


def _atomic_copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        shutil.copyfile(source, temp_path)
        os.replace(temp_path, target)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


@contextmanager
def _work_directory(build_id: str, *, keep: bool, root: Path | None = None) -> Iterator[Path]:
    root = root or (state.home_dir() / "work")
    root.mkdir(parents=True, exist_ok=True)
    if keep:
        work = root / build_id
        try:
            work.mkdir()
        except FileExistsError as exc:
            raise C2AError("E0001", f"작업 디렉터리가 이미 있습니다: {work}", "기존 작업을 보존하고 다른 빌드 ID로 다시 실행하세요") from exc
        yield work
        return
    with tempfile.TemporaryDirectory(prefix=f"{build_id}-", dir=root) as temporary:
        yield Path(temporary)


def _validate_template() -> tuple[Path, dict[str, Any]]:
    apk_path = template_apk()
    manifest_path = template_manifest()
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise TypeError("manifest.json root must be an object")
        if not isinstance(manifest.get("entries"), list):
            raise TypeError("manifest.json entries must be an array")
        expected_hash = manifest.get("sha256")
        expected_bytes = manifest.get("bytes")
        actual_hash = hashlib.sha256(apk_path.read_bytes()).hexdigest()
        if actual_hash.lower() != str(expected_hash).lower() or apk_path.stat().st_size != expected_bytes:
            raise C2AError("E0004", "템플릿 APK의 SHA-256 또는 크기가 manifest.json과 다릅니다", "python tools/bake_template.py로 재베이킹하세요")
        expected_entries = manifest["entries"]
        expected_names = [entry.get("name") for entry in expected_entries if isinstance(entry, dict)]
        if len(expected_names) != len(expected_entries):
            raise ValueError("manifest.json entries 항목이 올바르지 않습니다")
        with zipfile.ZipFile(apk_path) as archive:
            actual_entries = archive.infolist()
            actual_names = [entry.filename for entry in actual_entries]
            if actual_names != expected_names:
                raise C2AError("E0004", "템플릿 APK의 ZIP 엔트리 목록이 manifest.json과 다릅니다", "python tools/bake_template.py로 재베이킹하세요")
            for expected, actual in zip(expected_entries, actual_entries, strict=True):
                expected_method = {"stored": zipfile.ZIP_STORED, "deflate": zipfile.ZIP_DEFLATED}.get(expected.get("method"))
                if (
                    expected_method is None
                    or actual.compress_type != expected_method
                    or actual.file_size != expected.get("size")
                    or actual.compress_size != expected.get("csize")
                ):
                    raise C2AError("E0004", f"템플릿 엔트리 계약이 다릅니다: {actual.filename}", "python tools/bake_template.py로 재베이킹하세요")
            signature_files = [
                name for name in actual_names
                if name.upper().startswith("META-INF/")
                and (Path(name).name.upper() == "MANIFEST.MF" or Path(name).suffix.upper() in {".SF", ".RSA", ".DSA", ".EC"})
            ]
            if signature_files:
                raise C2AError("E0004", f"서명 흔적이 있는 템플릿입니다: {signature_files[0]}", "서명되지 않은 템플릿을 다시 베이킹하세요")
            central_directory = archive.start_dir
            if central_directory >= 24:
                with apk_path.open("rb") as stream:
                    stream.seek(central_directory - 24)
                    signature_footer = stream.read(24)
                if len(signature_footer) == 24 and signature_footer[8:] == b"APK Sig Block 42":
                    raise C2AError("E0004", "템플릿 APK에 APK v2/v3 서명 블록이 있습니다", "서명되지 않은 템플릿을 다시 베이킹하세요")
            names = set(actual_names)
            required = {
                "AndroidManifest.xml",
                "assets/index.html",
                "assets/c2a_config.json",
                "resources.arsc",
            }
            required.update(name for name in names if _ICON_PATH_RE.fullmatch(name))
            expected_icon_count = sum(1 for name in names if _ICON_PATH_RE.fullmatch(name))
            if expected_icon_count != 15 or not required.issubset(names):
                raise C2AError("E0004", "템플릿에 P1 필수 엔트리 또는 15개 아이콘 경로가 없습니다", "python tools/bake_template.py로 재베이킹하세요")
            arsc = archive.getinfo("resources.arsc")
            if arsc.compress_type != zipfile.ZIP_STORED:
                raise C2AError("E0404", "템플릿 resources.arsc가 STORED가 아닙니다", "템플릿을 다시 베이킹하세요")
    except C2AError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        raise C2AError("E0004", f"템플릿 manifest 계약을 읽지 못했습니다: {exc}", "python tools/bake_template.py로 재베이킹하세요") from exc
    return apk_path, manifest


def _manifest_metadata(data: bytes) -> tuple[list[dict[str, Any]], int | None, int | None]:
    document = BinaryXml(data)
    groups: dict[int, dict[str, Any]] = defaultdict(dict)
    min_sdk: int | None = None
    target_sdk: int | None = None
    for attribute in document.attributes():
        if attribute.namespace != ANDROID_NS:
            continue
        if attribute.element in _PERMISSION_ELEMENTS:
            groups[attribute.chunk_index][attribute.name] = attribute
        elif attribute.element == "uses-sdk":
            value: int | None = None
            if attribute.data_type == 0x03:
                try:
                    value = int(document.get_attribute(attribute))
                except ValueError:
                    value = None
            else:
                value = attribute.data
            if attribute.name == "minSdkVersion":
                min_sdk = value
            elif attribute.name == "targetSdkVersion":
                target_sdk = value

    permissions: list[dict[str, Any]] = []
    for attributes in groups.values():
        name_attribute = attributes.get("name")
        if name_attribute is None:
            continue
        permission_name = document.get_attribute(name_attribute)
        max_attribute = attributes.get("maxSdkVersion")
        max_sdk: int | None = None
        if max_attribute is not None:
            if max_attribute.data_type == 0x03:
                try:
                    max_sdk = int(document.get_attribute(max_attribute))
                except ValueError:
                    max_sdk = None
            else:
                max_sdk = max_attribute.data
        permissions.append({"name": permission_name, "maxSdkVersion": max_sdk})
    return permissions, min_sdk, target_sdk


def _merge_warnings(*collections: list[dict[str, str]] | tuple[Any, ...]) -> list[dict[str, str]]:
    output: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for collection in collections:
        for value in collection:
            if hasattr(value, "code") and hasattr(value, "severity"):
                item = {"code": value.code, "severity": value.severity, "detail": value.detail}
            else:
                item = dict(value)
            key = (item.get("code", ""), item.get("severity", ""), item.get("detail", ""))
            if key not in seen:
                seen.add(key)
                output.append(item)
    return output


def _icon_foreground(background: str, foreground: str | None) -> str:
    if foreground:
        return foreground.upper()
    rgb = tuple(int(background[index:index + 2], 16) for index in (1, 3, 5))
    brightness = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255
    return "#000000" if brightness >= 0.55 else "#FFFFFF"


def _report_patches(result: PatchResult) -> list[str]:
    transform = result.report["transform"]
    patches = ["viewport upserted", "c2a-base injected", "c2a-prelude injected"]
    if transform["react"].get("mode") == "inject":
        patches.append("react umd injected")
    mode = transform["importmap"].get("mode")
    if mode in {"created", "merged"}:
        patches.append(f"importmap {mode}")
    return patches


def _build_report(
    *,
    build_id: str,
    engine: str | None,
    package: str,
    package_salt: str | None,
    started_at: str,
    timings: dict[str, int | None],
    raw: bytes,
    input_path: str,
    analysis: analyze_module.AnalysisResult,
    patched: PatchResult,
    warnings: list[dict[str, str]],
    icon_info: dict[str, Any],
    apk_info: dict[str, Any] | None,
) -> dict[str, Any]:
    transform_source = patched.report["transform"]
    transform = {
        "jsx": transform_source["jsx"],
        "react": transform_source["react"],
        "importmap": transform_source["importmap"],
        "selectable": transform_source["selectable"]["mode"],
        "viewport": transform_source["viewport"]["content"],
        "blockHash": transform_source["blockHash"],
    }
    return {
        "schema": 2,
        "build": {
            "id": build_id,
            "engine": engine,
            "package": package,
            "packageSalt": package_salt,
            "startedAt": started_at,
            "durMs": timings,
        },
        "input": {
            "path": input_path,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "title": analysis.analysis.title,
        },
        "analysis": analysis.analysis.to_dict(),
        "transform": transform,
        "patches": _report_patches(patched),
        "offline": patched.report["offline"],
        "warnings": warnings,
        "theme": patched.report["theme"],
        "icon": icon_info,
        "apk": apk_info,
    }


def _render_icon(options: BuildOptions, background: str, foreground: str | None):
    icon_source = Path(options.icon).expanduser() if options.icon else None
    emoji = options.emoji
    if icon_source is None and options.glyph is None and emoji is None:
        emoji = "🧪"
    try:
        return render_icon_set(
            icon_source,
            emoji=emoji,
            glyph=options.glyph,
            bg=background,
            fg=foreground,
            fit=options.icon_fit,
            preview_path=options.icon_preview,
        )
    except C2AError:
        raise
    except (OSError, ValueError) as exc:
        raise C2AError("E0110", f"아이콘 입력 또는 옵션이 올바르지 않습니다: {exc}", "PNG/JPEG 또는 1~2 grapheme 이모지/글리프를 확인하세요") from exc


def _icon_replacements(files: dict[str, bytes] | Any) -> dict[str, tuple[bytes, str]]:
    replacements: dict[str, tuple[bytes, str]] = {}
    for relative, data in files.items():
        folder, filename = relative.split("/", 1)
        target = f"res/{folder}-v4/{filename}"
        if not _ICON_PATH_RE.fullmatch(target):
            raise C2AError("E0406", f"아이콘 리소스 경로가 템플릿 계약과 다릅니다: {target}", "template/manifest.json의 15개 경로를 확인하세요")
        replacements[target] = (data, "deflate")
    if len(replacements) != 15:
        raise C2AError("E0406", f"아이콘 리소스가 15개가 아닙니다: {len(replacements)}", "적응형·레거시 아이콘 15개를 생성하세요")
    return replacements


def _run_zipalign(source: Path, target: Path) -> None:
    executable = find_tool("zipalign")
    try:
        result = run_tool([executable, "-p", "-f", "4", str(source), str(target)], timeout=120)
        if result.returncode != 0 or not target.is_file():
            detail = (result.stdout + "\n" + result.stderr).strip()
            raise C2AError("E0407", f"zipalign -p -f 4 실패: {detail[-1600:]}", "Android Build Tools 36.0.0 경로를 확인하세요")
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def _ensure_valid_warnings(warnings: list[dict[str, str]], *, strict: bool) -> None:
    for warning in warnings:
        if warning.get("severity") == "error":
            raise C2AError("E0201", warning.get("detail", "오류 수준 경고가 있습니다"), f"경고 {warning.get('code', '')}를 해결하세요")
        if strict and warning.get("severity") == "warn":
            raise C2AError("E0201", warning.get("detail", "strict 모드에서 경고가 오류로 승격됐습니다"), f"경고 {warning.get('code', '')}를 해결하세요")


def _write_report(path: Path, report: dict[str, Any]) -> None:
    encoded = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _atomic_write(path, encoded)


def _restore_file(path: Path, snapshot: bytes | None) -> None:
    if snapshot is None:
        path.unlink(missing_ok=True)
    else:
        _atomic_write(path, snapshot)


def _publish_transaction(
    *,
    package: str,
    saved_state: dict[str, Any],
    signed_apk: Path,
    apk_path: Path,
    latest_path: Path,
    report_path: Path,
    report: dict[str, Any],
) -> None:
    state_path = state.state_dir() / f"{package}.json"
    state_backup_path = state_path.with_name(state_path.name + ".bak")
    paths = (state_path, state_backup_path, apk_path, latest_path, report_path)
    snapshots = {path: path.read_bytes() if path.is_file() else None for path in paths}
    try:
        state.save(package, saved_state)
        _atomic_copy(signed_apk, apk_path)
        _atomic_copy(signed_apk, latest_path)
        _write_report(report_path, report)
    except BaseException:
        for path in paths:
            try:
                _restore_file(path, snapshots[path])
            except OSError:
                pass
        raise


def _build_apk_unlocked(
    options: BuildOptions,
    *,
    on_step: Callable[[CheckResult], None] | None = None,
) -> BuildResult:
    """Build and verify one APK while the caller owns its package lock."""
    started = time.perf_counter()
    started_at_dt = datetime.now().astimezone()
    started_at = started_at_dt.isoformat(timespec="seconds")
    if options.engine != "c":
        raise C2AError("E0502", "P1-5에서는 apksigner 경로 C만 사용할 수 있습니다", "P1-6이 끝날 때까지 --engine c를 사용하세요")
    if options.refactor != "none":
        raise C2AError("E0108", "현재 지원하는 --refactor 값은 none뿐입니다", "--refactor none을 사용하세요")

    from .apk.manifest import validate_app_name

    app_name = validate_app_name(options.name)
    bg_override = _cli_color(options.bg, name="--bg")
    fg = _cli_color(options.fg, name="--fg")
    package, fresh_salt = _package_and_salt(options)
    input_path = Path(options.input_path).expanduser()
    try:
        raw = input_path.read_bytes()
    except FileNotFoundError as exc:
        raise C2AError("E0101", f"입력 파일을 찾을 수 없습니다: {options.input_path}", "경로와 파일명을 확인하세요") from exc
    except OSError as exc:
        raise C2AError("E0101", f"입력 파일을 읽을 수 없습니다: {options.input_path}: {exc}", "파일 접근 권한과 경로를 확인하세요") from exc

    build_id = f"b_{started_at_dt.strftime('%Y%m%dT%H%M%S')}_{hashlib.sha256(raw).hexdigest()[:4]}"
    timings: dict[str, int | None] = {
        "analyze": 0,
        "patch": 0,
        "jsx": 0,
        "icon": 0,
        "axml": 0,
        "zip": 0,
        "align": 0,
        "sign": None,
        "total": 0,
    }
    steps: list[CheckResult] = []

    def emit_step(step: CheckResult) -> None:
        steps.append(step)
        if on_step is not None:
            on_step(step)

    notices: list[str] = []
    analyze_started = time.perf_counter()
    analysis = analyze_module.analyze_bytes(
        raw,
        input_path=str(input_path),
        encoding=options.encoding,
        allow_multifile=options.allow_multifile,
    )
    timings["analyze"] = round((time.perf_counter() - analyze_started) * 1000)
    emit_step(CheckResult("analyze", "ok", f"{len(raw)} bytes, sha256={analysis.analysis.sha256[:12]}"))

    previous_state = state.load(package)
    old_name = previous_state.get("name")
    if isinstance(old_name, str) and old_name and old_name != app_name:
        notice = f"기존 앱 {old_name!r}을 업데이트합니다 (package={package})"
        if options.strict and not _confirm_name_change(package, old_name, yes=options.yes):
            raise C2AError("E0108", "기존 앱 업데이트 확인이 취소됐습니다", "새 패키지를 원하면 --fresh-package를 사용하세요")
        notices.append(notice)
    version_code = _version_code(previous_state, options.version_code)
    slug_warnings: list[dict[str, str]] = []
    if options.slug is not None and _slug(options.slug) != _slug(options.name):
        slug_warnings.append({
            "code": "PACKAGE_SLUG_CHANGED",
            "severity": "info",
            "detail": f"명시한 package slug {_slug(options.slug)!r}이 앱 이름 {_slug(options.name)!r}과 달라 package={package}를 사용합니다",
        })
    if isinstance(old_name, str) and old_name and old_name != app_name:
        slug_warnings.append({
            "code": "PACKAGE_SLUG_COLLISION",
            "severity": "info",
            "detail": f"package={package}가 기존 앱 {old_name!r}에 사용 중이며 {app_name!r}으로 덮어씁니다",
        })

    patch_options = PatchOptions(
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
    )
    jsx_timing: dict[str, int] = {}
    patch_started = time.perf_counter()
    patched = patch_html(raw, patch_options, input_path=str(input_path), timing_sink=jsx_timing)
    patch_elapsed = round((time.perf_counter() - patch_started) * 1000)
    timings["jsx"] = jsx_timing.get("jsx", 0)
    timings["patch"] = max(0, patch_elapsed - int(timings["jsx"] or 0))
    emit_step(CheckResult("patch", "ok", f"HTML 패치 완료; JSX={patched.report['transform']['jsx'].get('mode', 'none')}"))

    theme = patched.report["theme"]
    icon_background = bg_override or theme["color"]
    icon_started = time.perf_counter()
    icon_set = _render_icon(options, icon_background, fg)
    timings["icon"] = round((time.perf_counter() - icon_started) * 1000)
    icon_info: dict[str, Any] = {
        "source": icon_set.source,
        "bg": icon_background,
        "fg": _icon_foreground(icon_background, fg),
        "fit": icon_set.fit,
        "files": {"adaptive": 10, "legacy": 5},
    }
    if options.glyph:
        icon_info["glyph"] = options.glyph
    elif options.emoji or (options.icon is None and options.glyph is None):
        icon_info["glyph"] = options.emoji or "🧪"
    emit_step(CheckResult("icon", "ok", "적응형 10장 + 레거시 5장 생성"))

    warnings = _merge_warnings(
        slug_warnings,
        patched.report.get("warnings", []),
        tuple(icon_set.warnings),
    )
    _ensure_valid_warnings(warnings, strict=options.strict)

    out_dir = Path(options.out).expanduser().resolve()
    apk_name = f"{package}-v{version_code}.apk"
    apk_path = out_dir / apk_name
    report_path = out_dir / f"{package}-v{version_code}.report.json"
    if not options.dry_run and apk_path.exists():
        raise C2AError("E0001", f"빌드 출력 파일이 이미 있습니다: {apk_path}", "상태 versionCode와 out 디렉터리를 확인하세요")

    if options.dry_run:
        timings["total"] = round((time.perf_counter() - started) * 1000)
        report = _build_report(
            build_id=build_id,
            engine=options.engine,
            package=package,
            package_salt=fresh_salt,
            started_at=started_at,
            timings=timings,
            raw=raw,
            input_path=str(input_path),
            analysis=analysis,
            patched=patched,
            warnings=warnings,
            icon_info=icon_info,
            apk_info=None,
        )
        _write_report(report_path, report)
        emit_step(CheckResult("report", "ok", str(report_path)))
        return BuildResult(
            report=report,
            report_path=report_path,
            apk_path=None,
            package=package,
            version_code=version_code,
            build_id=build_id,
            duration_ms=int(timings["total"] or 0),
            fresh_salt=fresh_salt,
            notices=tuple(notices),
            steps=tuple(steps),
        )

    template_path, _template_info = _validate_template()
    min_sdk: int | None = None
    icon_replacements = _icon_replacements(icon_set.files)
    axml_started = time.perf_counter()
    orientation = {"auto": "unspecified", "portrait": "portrait", "landscape": "landscape"}[options.orientation]
    with zipfile.ZipFile(template_path) as archive:
        template_manifest_bytes = archive.read("AndroidManifest.xml")
        splash_data = archive.read("resources.arsc")
    replacements_manifest = patch_manifest_values(
        template_manifest_bytes,
        package=package,
        name=app_name,
        version_code=version_code,
        version_name=options.version_name,
        orientation=orientation,
        allow_backup=False if options.no_backup else None,
    )
    _template_permissions, min_sdk, _target_sdk = _manifest_metadata(template_manifest_bytes)
    from .apk import patch_splash_color

    splash_patch = patch_splash_color(splash_data, theme["color"])
    warnings = _merge_warnings(warnings, splash_patch.warnings)
    _ensure_valid_warnings(warnings, strict=options.strict)
    timings["axml"] = round((time.perf_counter() - axml_started) * 1000)
    emit_step(CheckResult("axml", "ok", "매니페스트 값·스플래시 색상 패치"))

    work_root = Path(options.work_root).expanduser() if options.work_root else None
    with _work_directory(build_id, keep=options.keep_work, root=work_root) as work:
        if options.keep_work:
            (work / "index.html").write_bytes(patched.html_bytes)
            (work / "c2a_config.json").write_bytes(patched.config_bytes)
        unsigned_apk = work / "unsigned.apk"
        aligned_apk = work / "aligned.apk"
        signed_apk = work / "signed.apk"
        zip_started = time.perf_counter()
        replacements: dict[str, tuple[bytes, str]] = {
            "AndroidManifest.xml": (replacements_manifest, "deflate"),
            "assets/index.html": (patched.html_bytes, "deflate"),
            "assets/c2a_config.json": (patched.config_bytes, "deflate"),
            "resources.arsc": (splash_patch.data, "stored"),
        }
        replacements.update(icon_replacements)
        rewrite_zip(template_path, unsigned_apk, replacements, align=4)
        timings["zip"] = round((time.perf_counter() - zip_started) * 1000)
        emit_step(CheckResult("zip", "ok", f"{len(replacements)}개 ZIP 엔트리 교체; resources.arsc=STORED"))

        align_started = time.perf_counter()
        try:
            _run_zipalign(unsigned_apk, aligned_apk)
        except BaseException:
            aligned_apk.unlink(missing_ok=True)
            raise
        verify_alignment(aligned_apk, align=4)
        timings["align"] = round((time.perf_counter() - align_started) * 1000)
        emit_step(CheckResult("align", "ok", "zipalign -p -f 4 및 -c -v 4 통과"))

        keystore = ensure_keystore(package)
        sign_started = time.perf_counter()
        try:
            sign_apk(
                aligned_apk,
                signed_apk,
                keystore.path,
                keystore.password,
                alias=keystore.alias,
                min_sdk=min_sdk or 24,
            )
        except BaseException:
            signed_apk.unlink(missing_ok=True)
            raise
        verification = verify_apk(signed_apk)
        badging_metadata = parse_badging(verification.badging_output)
        final_alignment = verify_alignment(signed_apk, align=4)
        del final_alignment
        timings["sign"] = round((time.perf_counter() - sign_started) * 1000)
        if (
            verification.package != package
            or verification.version_code != str(version_code)
            or verification.version_name != options.version_name
            or badging_metadata["package"] != package
            or badging_metadata["versionCode"] != version_code
            or badging_metadata["versionName"] != options.version_name
        ):
            raise C2AError(
                "E0506",
                "서명 후 APK의 package/versionCode/versionName이 요청과 다릅니다",
                "AXML 패치 결과와 aapt2 dump badging을 확인하세요",
            )
        if keystore.certificate_sha256.lower() not in verification.certificate_sha256:
            raise C2AError("E0506", "서명 APK 인증서 SHA-256이 저장된 PKCS#12 인증서와 다릅니다", "apksigner 출력과 C2A_HOME/state를 확인하세요")
        with zipfile.ZipFile(signed_apk) as archive:
            signed_names = set(archive.namelist())
            if archive.getinfo("resources.arsc").compress_type != zipfile.ZIP_STORED:
                raise C2AError("E0404", "최종 APK resources.arsc가 STORED가 아닙니다", "zipalign/ZIP 교체 단계를 확인하세요")
            if sum(1 for name in signed_names if _ICON_PATH_RE.fullmatch(name)) != 15:
                raise C2AError("E0506", "최종 APK에 아이콘 15개가 모두 없습니다", "템플릿 경로와 icon mapping을 확인하세요")
            patched_manifest_values = read_manifest_values(archive.read("AndroidManifest.xml"))
        allow_backup = patched_manifest_values.get("allowBackup")
        if not isinstance(allow_backup, bool):
            raise C2AError("E0506", "최종 APK의 allowBackup 값을 읽지 못했습니다", "바이너리 AndroidManifest.xml을 확인하세요")
        if (
            patched_manifest_values.get("package") != package
            or patched_manifest_values.get("label") != app_name
            or patched_manifest_values.get("versionCode") != version_code
            or patched_manifest_values.get("versionName") != options.version_name
        ):
            raise C2AError("E0506", "최종 APK 매니페스트 값 검증에 실패했습니다", "AXML 값 패치 결과를 확인하세요")
        emit_step(CheckResult("sign", "ok", f"apksigner v2/v3 확인; certSha256={keystore.certificate_sha256}"))
        emit_step(CheckResult("verify", "ok", "apksigner verify, aapt2 badging, 매니페스트 및 정렬 검증 통과"))

        apk_bytes = signed_apk.stat().st_size
        if options.max_apk_bytes is not None and apk_bytes > options.max_apk_bytes:
            raise C2AError(
                "E0506",
                f"산출 APK가 크기 제한을 초과했습니다: {apk_bytes} > {options.max_apk_bytes} bytes",
                "입력을 줄여 20MB 이하로 다시 빌드하세요",
            )
        apk_sha256 = hashlib.sha256(signed_apk.read_bytes()).hexdigest()
        apk_info = {
            "file": apk_name,
            "bytes": apk_bytes,
            "sha256": apk_sha256,
            "package": badging_metadata["package"],
            "versionCode": badging_metadata["versionCode"],
            "versionName": badging_metadata["versionName"],
            "certSha256": verification.certificate_sha256[0],
            "minSdk": badging_metadata["minSdk"],
            "targetSdk": badging_metadata["targetSdk"],
            "permissions": badging_metadata["permissions"],
            "permissionsSource": "aapt2 dump badging",
            "allowBackup": allow_backup,
            "entries": {"manifest": True, "arsc": "stored", "icons": 15, "aligned": True},
        }
        timings["total"] = round((time.perf_counter() - started) * 1000)
        report = _build_report(
            build_id=build_id,
            engine=options.engine,
            package=package,
            package_salt=fresh_salt,
            started_at=started_at,
            timings=timings,
            raw=raw,
            input_path=str(input_path),
            analysis=analysis,
            patched=patched,
            warnings=warnings,
            icon_info=icon_info,
            apk_info=apk_info,
        )
        saved_state = state.load(package)
        saved_state.update(
            {
                "versionCode": version_code,
                "name": app_name,
                "certSha256": keystore.certificate_sha256,
                "lastBuild": build_id,
            }
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        _publish_transaction(
            package=package,
            saved_state=saved_state,
            signed_apk=signed_apk,
            apk_path=apk_path,
            latest_path=out_dir / "latest.apk",
            report_path=report_path,
            report=report,
        )

        emit_step(CheckResult("report", "ok", str(report_path)))
        return BuildResult(
            report=report,
            report_path=report_path,
            apk_path=apk_path,
            package=package,
            version_code=version_code,
            build_id=build_id,
            duration_ms=int(timings["total"] or 0),
            fresh_salt=fresh_salt,
            notices=tuple(notices),
            steps=tuple(steps),
            work_path=work if options.keep_work else None,
        )


def build_apk(
    options: BuildOptions,
    *,
    on_step: Callable[[CheckResult], None] | None = None,
) -> BuildResult:
    """Serialize each package's version, keystore, and state transaction (B12)."""
    package, fresh_salt = _package_and_salt(options)
    if options.fresh_package and options.package_salt is None:
        options = replace(options, package_salt=fresh_salt)
    with state.package_lock(package):
        return _build_apk_unlocked(options, on_step=on_step)
