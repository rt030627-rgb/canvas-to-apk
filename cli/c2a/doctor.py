"""Environment and baked-template checks for ``c2a doctor``."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from PIL import ImageFont

from .apk.tools import find_java, find_tool, run_tool
from .errors import C2AError
from .paths import resource, template_apk, template_manifest
from .report import CheckResult


def _result(name: str, status: str, detail: str, code: str | None = None) -> CheckResult:
    return CheckResult(name=name, status=status, detail=detail, code=code)


def _version_text(command: Sequence[str]) -> tuple[int, str, str]:
    try:
        completed = run_tool(list(command), timeout=10)
        text = (completed.stdout + "\n" + completed.stderr).strip()
        return completed.returncode, text, ""
    except C2AError as exc:
        return 127, "", str(exc)


def _java_major(text: str) -> int | None:
    match = re.search(r'(?:version\s+)?["\']?(\d+)(?:\.(\d+))?', text, re.IGNORECASE)
    if not match:
        return None
    first = int(match.group(1))
    second = int(match.group(2) or 0)
    return second if first == 1 else first


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_templates(results: list[CheckResult]) -> None:
    try:
        apk = template_apk()
    except C2AError as exc:
        results.append(_result("template.apk", "error", exc.msg, exc.code))
        return
    results.append(_result("template.apk", "ok", str(apk)))
    try:
        manifest_path = template_manifest()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or "schema" not in manifest or "contract" not in manifest:
            raise ValueError("manifest.json에 schema 또는 contract 키가 없습니다")
        expected = manifest.get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
            raise ValueError("manifest.json의 sha256 값이 올바르지 않습니다")
        actual = _sha256(apk)
        if actual.lower() != expected.lower():
            results.append(
                _result(
                    "template.sha256",
                    "error",
                    f"SHA-256 불일치: manifest={expected.lower()}, actual={actual}",
                    "E0004",
                )
            )
        else:
            results.append(_result("template.sha256", "ok", actual))
        results.append(_result("template.manifest", "ok", str(manifest_path)))
    except C2AError as exc:
        results.append(_result("template.manifest", "error", exc.msg, exc.code))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        results.append(_result("template.manifest", "error", str(exc), "E0004"))


def collect_checks(*, fonts: bool = False) -> list[CheckResult]:
    results: list[CheckResult] = []

    py_version = sys.version_info
    if py_version >= (3, 11):
        results.append(_result("Python", "ok", f"{py_version.major}.{py_version.minor}.{py_version.micro}"))
    else:
        results.append(_result("Python", "error", "Python 3.11 이상이 필요합니다", "E0002"))

    for module_name, display in (("PIL", "Pillow"), ("cryptography", "cryptography")):
        try:
            module = importlib.import_module(module_name)
            version = getattr(module, "__version__", "설치됨")
            results.append(_result(display, "ok", str(version)))
        except ImportError:
            results.append(_result(display, "error", f"{display} 패키지가 설치되지 않았습니다", "E0005"))

    try:
        java_path = find_java()
    except C2AError:
        java_path = None
    java_code, java_output, java_error = (
        _version_text([java_path, "-version"]) if java_path else (127, "", "java 미설치")
    )
    if java_code != 127:
        major = _java_major(java_output)
        if major is not None and major >= 17:
            first_line = next((line.strip() for line in java_output.splitlines() if line.strip()), f"Java {major}")
            results.append(_result("Java", "ok", first_line))
        elif major is None:
            results.append(_result("Java", "error", f"버전을 해석할 수 없습니다: {java_output or java_error}", "E0002"))
        else:
            results.append(_result("Java", "error", f"Java {major}; Java 17 이상이 필요합니다", "E0002"))
    else:
        results.append(_result("Java", "error", "java 실행 파일을 찾을 수 없습니다", "E0001"))

    for tool, args in (("apksigner", ["--version"]), ("zipalign", ["-h"])):
        try:
            tool_path = find_tool(tool)
        except C2AError:
            results.append(_result(tool, "error", f"{tool}을(를) 찾을 수 없습니다", "E0001"))
            continue
        code, output, error = _version_text([tool_path, *args])
        if code == 127 or (code != 0 and tool != "zipalign"):
            results.append(_result(tool, "error", f"{tool} 실행 실패: {output or error}", "E0001"))
        elif tool == "zipalign" and code != 0:
            results.append(_result(tool, "ok", "실행 파일 확인됨 (-h 옵션은 이 Build Tools 버전에서 지원되지 않음)"))
        else:
            detail = next((line.strip() for line in output.splitlines() if line.strip()), "실행 확인")
            results.append(_result(tool, "ok", detail))

    for tool, args in (("aapt2", ["version"]), ("adb", ["version"]), ("esbuild", ["--version"])):
        try:
            tool_path = find_tool(tool) if tool == "aapt2" else shutil.which(tool)
        except C2AError:
            tool_path = None
        if not tool_path:
            results.append(_result(tool, "warn", f"선택 도구 {tool}을(를) 찾을 수 없습니다"))
            continue
        code, output, error = _version_text([tool_path, *args])
        if code == 127 or code != 0:
            results.append(_result(tool, "warn", f"{tool} 실행 불가: {output or error}"))
        else:
            detail = next((line.strip() for line in output.splitlines() if line.strip()), "실행 확인")
            results.append(_result(tool, "ok", detail))

    _check_templates(results)

    fonts_dir = resource("icon", "fonts")
    required_fonts = {
        "NotoColorEmoji.ttf": 109,
        "NotoSansKR-Bold.ttf": 32,
        "DejaVuSans-Bold.ttf": 32,
    }
    required_licenses = (
        "LICENSE-NotoColorEmoji.txt",
        "LICENSE-NotoSansKR.txt",
        "LICENSE-DejaVu.txt",
    )
    missing: list[str] = []
    unusable: list[str] = []
    for filename, size in required_fonts.items():
        path = fonts_dir / filename
        if not path.is_file():
            missing.append(filename)
            continue
        try:
            ImageFont.truetype(str(path), size)
        except (OSError, ValueError) as exc:
            unusable.append(f"{filename} ({exc})")
    missing.extend(name for name in required_licenses if not (fonts_dir / name).is_file())
    if missing or unusable:
        details = []
        if missing:
            details.append("누락: " + ", ".join(missing))
        if unusable:
            details.append("읽기 실패: " + ", ".join(unusable))
        results.append(
            _result(
                "글꼴",
                "error",
                f"번들 글꼴을 사용할 수 없습니다 ({'; '.join(details)})",
                "E0302",
            )
        )
    else:
        names = ", ".join(required_fonts)
        results.append(
            _result(
                "글꼴",
                "ok",
                f"{names}; 라이선스 {len(required_licenses)}개 확인" if fonts else "3개 글꼴·라이선스 사용 가능 (--fonts로 상세)",
            )
        )

    android_home = os.environ.get("ANDROID_HOME")
    if android_home and Path(android_home).expanduser().is_dir():
        results.append(_result("ANDROID_HOME", "ok", str(Path(android_home).expanduser().resolve())))
    else:
        results.append(_result("ANDROID_HOME", "warn", "ANDROID_HOME이 설정되지 않았거나 경로가 없습니다"))
    return results


def exit_code_for(results: Sequence[CheckResult]) -> int:
    failures = [item for item in results if item.status == "error"]
    if not failures:
        return 0
    return max(C2AError(item.code or "E0001", item.detail).exit_code for item in failures)
