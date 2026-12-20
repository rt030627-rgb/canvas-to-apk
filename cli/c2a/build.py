"""Project-aware build orchestration for c2a's HTML-to-APK pipeline."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import posixpath
import re
import shutil
import sys
import tempfile
import time
import unicodedata
import uuid
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from . import analyze as analyze_module
from . import metadata as metadata_module
from . import offline_bundle as offline_bundle_module
from . import profiles as profiles_module
from . import project as project_module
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
PROFILE_OPTION_NAMES = (
    "orientation", "safe", "zoom", "dark", "selectable", "select_scope", "jsx",
    "transpiler", "react", "react_version", "icon_fit", "bg", "fg", "emoji",
    "glyph", "no_backup", "strict_runtime", "strict_imports", "allow_multifile",
    "keep_screen_on", "media_autoplay", "virtual_dpad",
)
PROFILE_OPTION_KEYS = frozenset(PROFILE_OPTION_NAMES)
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
    name: str | None = None
    profile_id: str | None = None
    write_sidecar: bool = False
    resolved_metadata: dict[str, Any] | None = None
    icon_bytes: bytes | None = None
    slug: str | None = None
    package: str | None = None
    fresh_package: bool = False
    package_salt: str | None = None
    icon: str | None = None
    emoji: str | None = None
    glyph: str | None = None
    bg: str | None = None
    fg: str | None = None
    orientation: str | None = None
    explicit_option_keys: frozenset[str] = frozenset()
    safe: str = "pad"
    zoom: str = "free"
    dark: str = "auto"
    selectable: str = "auto"
    select_scope: tuple[str, ...] = ()
    keep_screen_on: bool = False
    media_autoplay: bool = False
    virtual_dpad: bool = False
    jsx: str = "auto"
    transpiler: str = "esbuild"
    strict_jsx: bool = False
    allow_multifile: bool = False
    version_name: str = "1.0"
    engine: str = "c"
    refactor: str = "none"
    out: str = "./out"
    version_code: int | None = None
    allow_version_downgrade: bool = False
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
    entry: str | None = None
    offline_bundle: bool = False
    font_failure_policy: str = "strict"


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
            raise C2AError("E0109", "The package salt must be a 4-digit hexadecimal number.", "Specify the 4hex value for --package-salt.")
        digest = hashlib.sha256(f"c2a-pkg-v2|{slug_value}|{salt.lower()}".encode()).hexdigest()
        suffix = digest[:_PACKAGE_SUFFIX_SIZE]
    if suffix[0].isdigit():
        suffix = "k" + suffix[1:]
    package = _PACKAGE_PREFIX + suffix
    validate_package(package)
    return package


def _package_and_salt(options: BuildOptions) -> tuple[str, str | None]:
    if options.profile_id is not None:
        if options.dry_run and options.package is not None:
            return validate_package(options.package), None
        profile = profiles_module.get_profile(options.profile_id)
        if profile is None:
            raise C2AError("E0504", f"The selected profile does not exist: {options.profile_id}", "Select an existing profile or create a new app.")
        if options.package is not None and options.package != profile["package_id"]:
            raise C2AError("E0504", "The selected profile and package ID conflict.", "Keep the profile's locked package ID or select another profile.")
        if options.fresh_package:
            raise C2AError("E0109", "A locked profile cannot be combined with --fresh-package.", "Create a new profile with --fresh-package.")
        return profile["package_id"], None
    if options.package is not None:
        if options.fresh_package or options.package_salt is not None:
            raise C2AError(
                "E0109",
                "--package cannot be used with --fresh-package/--package-salt",
                "Specify a package yourself or generate a new one.",
            )
        return validate_package(options.package), None
    if options.package_salt is not None and not options.fresh_package:
        raise C2AError("E0109", "--package-salt must be used with --fresh-package", "Specify --fresh-package")
    if options.fresh_package:
        salt = options.package_salt.lower() if options.package_salt else os.urandom(2).hex()
        return package_for_name(options.name, slug=options.slug, salt=salt), salt
    return package_for_name(options.name, slug=options.slug), None


def _version_code(
    previous_state: dict[str, Any], requested: int | None, *, allow_downgrade: bool = False
) -> int:
    old = previous_state.get("versionCode", 0)
    if isinstance(old, bool) or not isinstance(old, int) or old < 0:
        raise C2AError("E0505", f"The existing versionCode is invalid: {old!r}", "Check the state file")
    if requested is None:
        chosen = old + 1
    elif (
        isinstance(requested, bool)
        or not isinstance(requested, int)
        or requested <= 0
        or (requested <= old and not allow_downgrade)
    ):
        raise C2AError(
            "E0505",
            f"versionCode must be greater than the previous value ({old}): {requested!r}",
            "Specify a larger integer for --version-code.",
        )
    else:
        chosen = requested
    if chosen > 0x7FFFFFFF:
        raise C2AError("E0505", f"versionCode is outside the 32-bit range: {chosen}", "Specify a value from 1 to 2147483647")
    return chosen


def _saved_version_code(previous_state: dict[str, Any], built_version_code: int) -> int:
    """Never let an explicitly confirmed device downgrade roll local state backward."""
    old = previous_state.get("versionCode", 0)
    if isinstance(old, bool) or not isinstance(old, int) or old < 0:
        raise C2AError("E0505", f"The existing versionCode is invalid: {old!r}", "Check the state file")
    return max(old, built_version_code)


def _confirm_name_change(package: str, old_name: str, *, yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        raise C2AError(
            "E0108",
            f"Existing app {old_name!r} will be updated with a different name. Non-interactive execution requires --yes",
            "Specify --yes to confirm updating the existing app",
        )
    try:
        answer = input(f"Existing app {old_name!r} will be updated. To continue, enter package name {package!r}: ").strip()
    except EOFError:
        return False
    return answer == package


def _cli_color(value: str | None, *, name: str) -> str | None:
    if value is None:
        return None
    normalized = normalize_color(value)
    if normalized is None or not _COLOR_RE.fullmatch(normalized):
        raise C2AError("E0110", f"Invalid color for {name}: {value!r}", "Use the #RRGGBB format")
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
            raise C2AError("E0001", f"The working directory already exists: {work}", "Preserve your existing job and rerun it with a different build ID.") from exc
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
            raise C2AError("E0004", "The SHA-256 or size of the template APK differs from that of manifest.json.", "Re-bake with python tools/bake_template.py")
        expected_entries = manifest["entries"]
        expected_names = [entry.get("name") for entry in expected_entries if isinstance(entry, dict)]
        if len(expected_names) != len(expected_entries):
            raise ValueError("The manifest.json entries are incorrect.")
        with zipfile.ZipFile(apk_path) as archive:
            actual_entries = archive.infolist()
            actual_names = [entry.filename for entry in actual_entries]
            if actual_names != expected_names:
                raise C2AError("E0004", "The list of ZIP entries in the template APK differs from manifest.json.", "Re-bake with python tools/bake_template.py")
            for expected, actual in zip(expected_entries, actual_entries, strict=True):
                expected_method = {"stored": zipfile.ZIP_STORED, "deflate": zipfile.ZIP_DEFLATED}.get(expected.get("method"))
                if (
                    expected_method is None
                    or actual.compress_type != expected_method
                    or actual.file_size != expected.get("size")
                    or actual.compress_size != expected.get("csize")
                ):
                    raise C2AError("E0004", f"The template entry contracts are different: {actual.filename}", "Re-bake with python tools/bake_template.py")
            signature_files = [
                name for name in actual_names
                if name.upper().startswith("META-INF/")
                and (Path(name).name.upper() == "MANIFEST.MF" or Path(name).suffix.upper() in {".SF", ".RSA", ".DSA", ".EC"})
            ]
            if signature_files:
                raise C2AError("E0004", f"This is a template with signature marks: {signature_files[0]}", "Re-bake the unsigned template")
            central_directory = archive.start_dir
            if central_directory >= 24:
                with apk_path.open("rb") as stream:
                    stream.seek(central_directory - 24)
                    signature_footer = stream.read(24)
                if len(signature_footer) == 24 and signature_footer[8:] == b"APK Sig Block 42":
                    raise C2AError("E0004", "The template APK contains an APK v2/v3 signature block.", "Re-bake the unsigned template")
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
                raise C2AError("E0004", "The template is missing a P1 required entry or 15 icon paths.", "Re-bake with python tools/bake_template.py")
            arsc = archive.getinfo("resources.arsc")
            if arsc.compress_type != zipfile.ZIP_STORED:
                raise C2AError("E0404", "The template resources.arsc is not STORED.", "Bake the template again.")
    except C2AError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        raise C2AError("E0004", f"Could not read the template manifest contract: {exc}", "Re-bake with python tools/bake_template.py") from exc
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


def _merge_warnings(*collections: list[dict[str, Any]] | tuple[Any, ...]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for collection in collections:
        for value in collection:
            if hasattr(value, "to_dict") and callable(value.to_dict):
                item = value.to_dict()
            elif hasattr(value, "code") and hasattr(value, "severity"):
                item = {"code": value.code, "severity": value.severity, "detail": value.detail}
            else:
                item = dict(value)
            key = (item.get("code", ""), item.get("severity", ""), item.get("detail", ""))
            if key not in seen:
                seen.add(key)
                output.append(item)
    return output


def _validate_final_apk_package(expected: str, actual: Any, *, source: str) -> None:
    if actual == expected:
        return
    if source == "badging":
        raise C2AError(
            "E0506",
            "The package/versionCode/versionName of the APK after signing differs from the request.",
            "Check the AXML patch results and aapt2 dump badging.",
        )
    raise C2AError(
        "E0506",
        "Failed to validate the final APK manifest value",
        "Check the AXML value patch results",
    )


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
    profile_id: str | None = None,
    metadata_info: dict[str, Any] | None = None,
    offline_report: dict[str, Any] | None = None,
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
            "profileId": profile_id,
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
        "metadata": metadata_info or {},
        "analysis": analysis.analysis.to_dict(),
        "transform": transform,
        "patches": _report_patches(patched),
        "offline": offline_report if offline_report is not None else patched.report["offline"],
        "warnings": warnings,
        "theme": patched.report["theme"],
        "icon": icon_info,
        "apk": apk_info,
    }


def _render_icon(options: BuildOptions, background: str, foreground: str | None):
    icon_source = Path(options.icon).expanduser() if options.icon else None
    emoji = options.emoji
    image_source = None
    if icon_source is None and options.icon_bytes is not None and options.glyph is None and emoji is None:
        from PIL import Image

        image_source = Image.open(io.BytesIO(options.icon_bytes))
        image_source.load()
    if icon_source is None and options.glyph is None and emoji is None and image_source is None:
        emoji = "🧪"
    try:
        return render_icon_set(
            icon_source or image_source,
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
        raise C2AError("E0110", f"Icon input or options are invalid: {exc}", "Check for PNG/JPEG or 1–2 grapheme emojis/glyphs") from exc


def _icon_replacements(files: dict[str, bytes] | Any) -> dict[str, tuple[bytes, str]]:
    replacements: dict[str, tuple[bytes, str]] = {}
    for relative, data in files.items():
        folder, filename = relative.split("/", 1)
        target = f"res/{folder}-v4/{filename}"
        if not _ICON_PATH_RE.fullmatch(target):
            raise C2AError("E0406", f"The icon resource path differs from the template contract: {target}", "Check the 15 paths in template/manifest.json")
        replacements[target] = (data, "deflate")
    if len(replacements) != 15:
        raise C2AError("E0406", f"There are not 15 icon resources: {len(replacements)}", "Generate 15 adaptive and legacy icons")
    return replacements


def _run_zipalign(source: Path, target: Path) -> None:
    executable = find_tool("zipalign")
    try:
        result = run_tool([executable, "-p", "-f", "4", str(source), str(target)], timeout=120)
        if result.returncode != 0 or not target.is_file():
            detail = (result.stdout + "\n" + result.stderr).strip()
            raise C2AError("E0407", f"zipalign -p -f 4 failed: {detail[-1600:]}", "Check the path for Android Build Tools 36.0.0")
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def _ensure_valid_warnings(warnings: list[dict[str, Any]], *, strict: bool) -> None:
    for warning in warnings:
        if warning.get("severity") == "error":
            raise C2AError("E0201", warning.get("detail", "There is an error-level warning."), f"Warning {warning.get('code', '')}: resolve this warning.")
        if strict and warning.get("severity") == "warn":
            raise C2AError("E0201", warning.get("detail", "The warning was promoted to an error in strict mode."), f"Warning {warning.get('code', '')}: resolve this warning.")


def _project_bootstrap(entry_path: str) -> bytes:
    """Keep the shell URL stable while redirecting to the selected bundled HTML."""
    encoded = "/".join(quote(component, safe="-._~") for component in entry_path.split("/"))
    target = f"/assets/app/{encoded}"
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        f"<meta http-equiv=\"refresh\" content=\"0;url={target}\">"
        f"<title>Open app</title></head><body><a href=\"{target}\">Open app</a></body></html>"
    ).encode()


def _project_asset_entries(
    project_files: Mapping[str, bytes],
    entry_path: str,
    patched_entry: bytes,
) -> dict[str, tuple[bytes, str]]:
    """Preserve project-relative paths beneath the WebView app-assets root."""
    return {
        f"assets/app/{path}": (patched_entry if path == entry_path else contents, "deflate")
        for path, contents in project_files.items()
    }


def _profile_options(options: BuildOptions) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in PROFILE_OPTION_NAMES:
        value = getattr(options, name)
        if value is not None:
            result[name] = list(value) if name == "select_scope" else value
    return result


def _apply_profile_options(options: BuildOptions, profile: dict[str, Any]) -> BuildOptions:
    changes: dict[str, Any] = {}
    for key, value in profile.get("options", {}).items():
        if key in PROFILE_OPTION_KEYS and key not in options.explicit_option_keys:
            changes[key] = tuple(value) if key == "select_scope" else value
    return replace(options, **changes) if changes else options


def _create_build_profile(
    package_id: str,
    display_name: str,
    options: dict[str, Any],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    if not dry_run:
        return profiles_module.create_profile(package_id, display_name, options)
    normalized = profiles_module.sidecar_for(
        {
            "profile_id": uuid.uuid4().hex,
            "package_id": package_id,
            "display_name": display_name,
            "options": options,
        }
    )
    return {key: normalized[key] for key in ("profile_id", "package_id", "display_name", "options")}


def _save_build_profile(profile: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    if not dry_run:
        return profiles_module.save_profile(profile)
    normalized = profiles_module.sidecar_for(profile)
    return {key: normalized[key] for key in ("profile_id", "package_id", "display_name", "options")}


def _import_build_sidecar(sidecar: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    if not dry_run:
        return profiles_module.import_sidecar(sidecar)
    normalized = profiles_module.read_sidecar_from_value(sidecar)
    return {key: normalized[key] for key in ("profile_id", "package_id", "display_name", "options")}


def _prepare_build_options(options: BuildOptions) -> tuple[BuildOptions, dict[str, Any], list[str], str | None]:
    """Lock app identity first; resolve display metadata without network access."""
    input_path = Path(options.input_path).expanduser()
    project_data = project_module.load_project(input_path, options.entry)
    entry_path = project_data.entry_path
    if entry_path is None:
        raise C2AError("E0104", "An entry HTML file must be selected.", "Specify --entry with a project-relative HTML path.")
    raw = project_data.files[entry_path]
    options = replace(options, entry=entry_path)
    metadata = metadata_module.extract_metadata(raw)
    registry_was_present = profiles_module.registry_path().exists()
    registry_profiles = profiles_module.list_profiles()
    sidecar_path = profiles_module.sidecar_path(input_path) if input_path.is_file() and input_path.suffix.lower() == ".html" else None
    sidecar = profiles_module.read_sidecar(sidecar_path) if sidecar_path is not None else None
    notices: list[str] = []
    selected: dict[str, Any] | None = None
    fresh_salt: str | None = None
    package_source = "selected profile"
    locked_name_source: str | None = None
    name_truncated = False
    original_name_length = 0

    if options.fresh_package and options.package:
        raise C2AError("E0109", "--package cannot be combined with --fresh-package.", "Specify one explicit package identity choice.")
    if options.fresh_package and options.profile_id:
        raise C2AError("E0109", "--profile cannot be combined with --fresh-package.", "Select a profile or create a new app, not both.")

    if options.fresh_package:
        name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=options.name)
        salt = options.package_salt.lower() if options.package_salt else os.urandom(2).hex()
        package = package_for_name(name, slug=options.slug, salt=salt)
        selected = _create_build_profile(package, name, _profile_options(options), dry_run=options.dry_run)
        fresh_salt = salt
        package_source = "Package ID derived from name — profile locked"
        locked_name_source = name_source
        options = replace(options, package=package, profile_id=selected["profile_id"], fresh_package=False, package_salt=None)
    elif options.profile_id:
        selected = profiles_module.get_profile(options.profile_id)
        if selected is None and sidecar and not registry_was_present:
            selected = _import_build_sidecar(sidecar, dry_run=options.dry_run)
            if selected["profile_id"] != options.profile_id:
                raise C2AError("E0504", "The selected profile ID differs from the valid HTML sidecar.", "Select the sidecar profile explicitly or resolve the conflict first.")
        if selected is None:
            raise C2AError("E0504", f"The selected profile is unavailable: {options.profile_id}", "Import a valid sidecar or select an existing profile.")
        if options.package and options.package != selected["package_id"]:
            raise C2AError("E0504", "The selected profile conflicts with the requested package ID.", "Select the matching profile or use --fresh-package for a new app.")
        if sidecar and (sidecar["profile_id"], sidecar["package_id"]) != (selected["profile_id"], selected["package_id"]):
            notices.append("The HTML sidecar points to a different profile; the explicitly selected registry profile was kept and the sidecar was not overwritten.")
    elif sidecar and not registry_was_present:
        if options.package and options.package != sidecar["package_id"]:
            raise C2AError(
                "E0504",
                "The requested package conflicts with the HTML sidecar or local profile registry.",
                "Select a matching profile or use --fresh-package for a separate app; no profile was overwritten.",
            )
        else:
            selected = _import_build_sidecar(sidecar, dry_run=options.dry_run)
            registry_profiles = profiles_module.list_profiles()
    elif sidecar and registry_was_present:
        match = next((item for item in registry_profiles if item["profile_id"] == sidecar["profile_id"]), None)
        if match is None or match["package_id"] != sidecar["package_id"]:
            raise C2AError(
                "E0504",
                "The requested package conflicts with the HTML sidecar or local profile registry.",
                "Select a matching profile or use --fresh-package for a separate app; no profile was overwritten.",
            )
        elif match != {key: sidecar[key] for key in ("profile_id", "package_id", "display_name", "options")}:
            notices.append("The HTML sidecar differs from the local registry; the registry is authoritative.")
        else:
            selected = match

    if selected is None and options.package:
        selected = profiles_module.find_by_package(options.package)
        if selected is None:
            resolved_name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=options.name)
            selected = _create_build_profile(options.package, resolved_name, _profile_options(options), dry_run=options.dry_run)
            locked_name_source = name_source
        package_source = "explicit --package"

    if selected is None and registry_profiles:
        candidates = "; ".join(
            f"{item['display_name']} (--profile {item['profile_id']}, {item['package_id']})"
            for item in registry_profiles
        )
        raise C2AError(
            "E0504",
            f"No profile was selected. Candidate profiles: {candidates}",
            "Specify --profile PROFILE_ID or use --fresh-package.",
        )

    if selected is None:
        if not registry_profiles and not sidecar:
            # A missing registry next to old package state is ambiguous. Do not
            # derive a new identity until the owner names the package to recover.
            existing_state_files = [item for item in state.state_dir().glob("*.json") if item.name != "_meta.json"]
            if existing_state_files:
                raise C2AError("E0504", "The profile registry is missing while package state exists.", "Use --package for an exact package recovery, or restore a valid HTML sidecar.")
        name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=options.name)
        package, fresh_salt = _package_and_salt(replace(options, name=name, profile_id=None))
        selected = _create_build_profile(package, name, _profile_options(options), dry_run=options.dry_run)
        package_source = "Package ID derived from name — profile locked"
        locked_name_source = name_source
        options = replace(options, package=package, profile_id=selected["profile_id"], fresh_package=False, package_salt=None)

    options = _apply_profile_options(options, selected)
    explicit_name = options.name.strip() if isinstance(options.name, str) and options.name.strip() else None
    if explicit_name:
        name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=explicit_name)
    elif locked_name_source:
        name, name_source = selected["display_name"], locked_name_source
    else:
        name, name_source, name_truncated, original_name_length = metadata.name_details(profile_name=selected["display_name"])
    if explicit_name and explicit_name != selected["display_name"]:
        selected = _save_build_profile({**selected, "display_name": explicit_name, "options": _profile_options(options) or selected["options"]}, dry_run=options.dry_run)
    elif not selected["options"] and _profile_options(options):
        selected = _save_build_profile({**selected, "options": _profile_options(options)}, dry_run=options.dry_run)

    if name_truncated:
        notices.append(f"Auto-filled app name was {original_name_length} characters; it was truncated to 40 characters.")

    explicit_icon = bool(options.icon or options.emoji or options.glyph)
    icon_bytes = None if explicit_icon else metadata.icon_bytes
    icon_source = "explicit option" if explicit_icon else metadata.icon_source or "c2a default"
    bg_value = options.bg if options.bg is not None else metadata.theme_color
    bg_source = (
        "explicit option" if "bg" in options.explicit_option_keys
        else "selected profile" if "bg" in selected["options"]
        else metadata.theme_color_source or "c2a default"
    )
    orientation = options.orientation or metadata.orientation or "auto"
    orientation_source = (
        "explicit option" if "orientation" in options.explicit_option_keys
        else "selected profile" if "orientation" in selected["options"]
        else metadata.orientation_source or "c2a default"
    )
    name_info: dict[str, Any] = {"value": name, "source": name_source}
    if name_truncated:
        name_info.update({"truncated": True, "originalLength": original_name_length})
    metadata_info = {
        "name": name_info,
        "icon": {"source": icon_source, "dimensions": list(metadata.icon_dimensions) if icon_bytes is not None and metadata.icon_dimensions else None},
        "themeColor": {"value": bg_value, "source": bg_source},
        "orientation": {"value": orientation, "source": orientation_source},
        "packageId": {"value": selected["package_id"], "source": package_source},
    }
    options = replace(
        options,
        name=name,
        package=selected["package_id"],
        profile_id=selected["profile_id"],
        icon_bytes=icon_bytes,
        bg=bg_value,
        orientation=orientation,
        resolved_metadata={**metadata_info, "packageSalt": fresh_salt},
    )
    sidecar_conflict = bool(
        sidecar
        and sidecar != {
            key: selected[key]
            for key in ("profile_id", "package_id", "display_name", "options")
        }
    )
    sidecar_target = (
        str(sidecar_path)
        if sidecar_path is not None and options.write_sidecar and not options.dry_run and not sidecar_conflict
        else None
    )
    return options, metadata_info, notices, sidecar_target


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
        raise C2AError("E0502", "P1-5 permits only apksigner path C", "Use --engine c until P1-6 is complete")
    if options.refactor != "none":
        raise C2AError("E0108", "The only currently supported --refactor value is none", "Use --refactor none")

    from .apk.manifest import validate_app_name

    app_name = validate_app_name(options.name)
    bg_override = _cli_color(options.bg, name="--bg")
    fg = _cli_color(options.fg, name="--fg")
    package, fresh_salt = _package_and_salt(options)
    if options.resolved_metadata and options.resolved_metadata.get("packageSalt"):
        fresh_salt = str(options.resolved_metadata["packageSalt"])
    input_path = Path(options.input_path).expanduser()
    project_data = project_module.load_project(input_path, options.entry)
    entry_path = project_data.entry_path
    if entry_path is None:
        raise C2AError("E0104", "An entry HTML file must be selected.", "Specify --entry with a project-relative HTML path.")
    raw = project_data.files[entry_path]
    is_project_input = input_path.is_dir() or input_path.suffix.lower() == ".zip"
    digest = hashlib.sha256()
    for project_path, contents in sorted(project_data.files.items()):
        digest.update(project_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(contents)
        digest.update(b"\0")
    build_id = f"b_{started_at_dt.strftime('%Y%m%dT%H%M%S')}_{digest.hexdigest()[:4]}"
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
        project_files=project_data.files if is_project_input else None,
        entry_path=entry_path,
    )
    timings["analyze"] = round((time.perf_counter() - analyze_started) * 1000)
    emit_step(CheckResult("analyze", "ok", f"{len(raw)} bytes, sha256={analysis.analysis.sha256[:12]}"))

    previous_state = state.load(package)
    old_name = previous_state.get("name")
    if isinstance(old_name, str) and old_name and old_name != app_name:
        notice = f"Existing package {package} currently uses app name {old_name!r}."
        if options.strict and not _confirm_name_change(package, old_name, yes=options.yes):
            raise C2AError("E0108", "The check for updates to existing apps has been canceled.", "If you want a new package, use --fresh-package.")
        notices.append(notice)
    version_code = _version_code(
        previous_state,
        options.version_code,
        allow_downgrade=options.allow_version_downgrade,
    )
    slug_warnings: list[dict[str, str]] = []
    if options.slug is not None and _slug(options.slug) != _slug(options.name):
        slug_warnings.append({
            "code": "PACKAGE_SLUG_CHANGED",
            "severity": "info",
            "detail": f"Specified package slug {_slug(options.slug)!r} differs from the app-name slug {_slug(options.name)!r}; package={package} will be used.",
        })
    if isinstance(old_name, str) and old_name and old_name != app_name:
        slug_warnings.append({
            "code": "PACKAGE_SLUG_COLLISION",
            "severity": "info",
            "detail": f"Existing package={package} used app name {old_name!r}; this build uses {app_name!r}.",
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
        project_files=project_data.files if is_project_input else None,
        entry_path=entry_path if is_project_input else None,
    )
    jsx_timing: dict[str, int] = {}
    patch_started = time.perf_counter()
    patched = patch_html(
        raw,
        patch_options,
        input_path=entry_path if is_project_input else str(input_path),
        timing_sink=jsx_timing,
    )
    patch_elapsed = round((time.perf_counter() - patch_started) * 1000)
    timings["jsx"] = jsx_timing.get("jsx", 0)
    timings["patch"] = max(0, patch_elapsed - int(timings["jsx"] or 0))
    emit_step(CheckResult("patch", "ok", f"HTML patch complete; JSX={patched.report['transform']['jsx'].get('mode', 'none')}"))

    offline_report = offline_bundle_module.disabled_report()
    build_html_bytes = patched.html_bytes
    offline_assets: dict[str, bytes] = {}
    if options.offline_bundle:
        bundle_result = offline_bundle_module.bundle_html(
            patched.html,
            # Relative project files are already packaged locally; only absolute
            # allowlisted CDN references should be fetched from the HTML entry.
            base_url="https://c2a.invalid/",
            font_failure_policy=options.font_failure_policy,
            local_files=project_data.files if is_project_input else None,
            entry_path=entry_path if is_project_input else None,
        )
        offline_bundle_module.require_complete(bundle_result)
        offline_report = bundle_result.report["offline"]
        build_html_bytes = bundle_result.html.encode("utf-8")
        offline_assets = bundle_result.assets
        emit_step(
            CheckResult(
                "offline_bundle",
                "ok",
                f"Bundled {len(offline_assets)} CDN resources; {offline_report.get('total_bytes', 0)} bytes downloaded.",
            )
        )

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
    emit_step(CheckResult("icon", "ok", "Generated 10 adaptive and 5 legacy icons"))

    metadata_warnings = list(metadata_module.extract_metadata(raw).warnings)
    name_metadata = (options.resolved_metadata or {}).get("name", {})
    if isinstance(name_metadata, dict) and name_metadata.get("truncated"):
        metadata_warnings.append(
            {
                "code": "METADATA_NAME_TRUNCATED",
                "severity": "warn",
                "detail": (
                    f"Auto-filled app name was {name_metadata.get('originalLength', 41)} characters; "
                    "it was truncated to 40 characters."
                ),
            }
        )
    if options.icon or options.emoji or options.glyph:
        metadata_warnings = [
            warning for warning in metadata_warnings
            if warning.get("code") not in {"METADATA_ICON_LOW_RES", "METADATA_ICON_REJECTED"}
        ]
    warnings = _merge_warnings(
        metadata_warnings,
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
        raise C2AError("E0001", f"Build output file already exists: {apk_path}", "Check the versionCode and the out directory.")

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
            offline_report=offline_report,
            warnings=warnings,
            icon_info=icon_info,
            apk_info=None,
            profile_id=options.profile_id,
            metadata_info=options.resolved_metadata,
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
    emit_step(CheckResult("axml", "ok", "Manifest Value & Splash Color Patch"))

    work_root = Path(options.work_root).expanduser() if options.work_root else None
    with _work_directory(build_id, keep=options.keep_work, root=work_root) as work:
        if options.keep_work:
            (work / "index.html").write_bytes(build_html_bytes)
            (work / "c2a_config.json").write_bytes(patched.config_bytes)
        unsigned_apk = work / "unsigned.apk"
        aligned_apk = work / "aligned.apk"
        signed_apk = work / "signed.apk"
        zip_started = time.perf_counter()
        project_entries: dict[str, tuple[bytes, str]] = {}
        if is_project_input:
            index_html = _project_bootstrap(entry_path)
            project_entries = _project_asset_entries(project_data.files, entry_path, build_html_bytes)
            entry_directory = posixpath.dirname(entry_path)
            for relative, contents in offline_assets.items():
                project_relative = posixpath.join(entry_directory, relative) if entry_directory else relative
                archive_path = f"assets/app/{project_relative}"
                if archive_path in project_entries:
                    raise C2AError("E0201", f"Offline bundle path conflicts with a project file: {project_relative}")
                project_entries[archive_path] = (contents, "deflate")
        else:
            index_html = build_html_bytes
            project_entries = {
                f"assets/{relative}": (contents, "deflate")
                for relative, contents in offline_assets.items()
            }
        replacements: dict[str, tuple[bytes, str]] = {
            "AndroidManifest.xml": (replacements_manifest, "deflate"),
            "assets/index.html": (index_html, "deflate"),
            "assets/c2a_config.json": (patched.config_bytes, "deflate"),
            "resources.arsc": (splash_patch.data, "stored"),
        }
        replacements.update(icon_replacements)
        rewrite_zip(template_path, unsigned_apk, replacements, additions=project_entries, align=4)
        timings["zip"] = round((time.perf_counter() - zip_started) * 1000)
        emit_step(CheckResult(
            "zip",
            "ok",
            f"{len(replacements)} ZIP entries replaced; {len(project_entries)} project assets added; resources.arsc=STORED.",
        ))

        align_started = time.perf_counter()
        try:
            _run_zipalign(unsigned_apk, aligned_apk)
        except BaseException:
            aligned_apk.unlink(missing_ok=True)
            raise
        verify_alignment(aligned_apk, align=4)
        timings["align"] = round((time.perf_counter() - align_started) * 1000)
        emit_step(CheckResult("align", "ok", "zipalign -p -f 4 and -c -v 4 passed"))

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
        _validate_final_apk_package(package, verification.package, source="badging")
        if (
            verification.version_code != str(version_code)
            or verification.version_name != options.version_name
            or badging_metadata["package"] != package
            or badging_metadata["versionCode"] != version_code
            or badging_metadata["versionName"] != options.version_name
        ):
            raise C2AError(
                "E0506",
                "The package/versionCode/versionName of the APK after signing differs from the request.",
                "Check the AXML patch results and aapt2 dump badging.",
            )
        if keystore.certificate_sha256.lower() not in verification.certificate_sha256:
            raise C2AError("E0506", "The signing APK certificate SHA-256 differs from the one in the stored PKCS#12 certificate.", "Check the apksigner output and C2A_HOME/state.")
        with zipfile.ZipFile(signed_apk) as archive:
            signed_names = set(archive.namelist())
            if archive.getinfo("resources.arsc").compress_type != zipfile.ZIP_STORED:
                raise C2AError("E0404", "The final APK resources.arsc is not STORED.", "Check the zipalign/ZIP replacement steps")
            if sum(1 for name in signed_names if _ICON_PATH_RE.fullmatch(name)) != 15:
                raise C2AError("E0506", "The final APK is missing 15 icons.", "Check the template path and icon mapping.")
            patched_manifest_values = read_manifest_values(archive.read("AndroidManifest.xml"))
        allow_backup = patched_manifest_values.get("allowBackup")
        if not isinstance(allow_backup, bool):
            raise C2AError("E0506", "Failed to read the allowBackup value of the final APK.", "Check the binary AndroidManifest.xml.")
        _validate_final_apk_package(package, patched_manifest_values.get("package"), source="manifest")
        if (
            patched_manifest_values.get("label") != app_name
            or patched_manifest_values.get("versionCode") != version_code
            or patched_manifest_values.get("versionName") != options.version_name
        ):
            raise C2AError("E0506", "Failed to validate the final APK manifest value", "Check the AXML value patch results")
        emit_step(CheckResult("sign", "ok", f"apksigner v2/v3 verification; certSha256={keystore.certificate_sha256}"))
        emit_step(CheckResult("verify", "ok", "Passed apksigner verify, aapt2 badging, manifest, and alignment verification"))

        apk_bytes = signed_apk.stat().st_size
        if options.max_apk_bytes is not None and apk_bytes > options.max_apk_bytes:
            raise C2AError(
                "E0506",
                f"The generated APK exceeds the size limit: {apk_bytes} > {options.max_apk_bytes} bytes",
                "Reduce the input and build again at 20MB or less.",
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
            offline_report=offline_report,
            warnings=warnings,
            icon_info=icon_info,
            apk_info=apk_info,
            profile_id=options.profile_id,
            metadata_info=options.resolved_metadata,
        )
        saved_state = state.load(package)
        saved_state.update(
            {
                "versionCode": _saved_version_code(saved_state, version_code),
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
    options, _metadata_info, profile_notices, sidecar_target = _prepare_build_options(options)
    package, _fresh_salt = _package_and_salt(options)
    with state.package_lock(package):
        result = _build_apk_unlocked(options, on_step=on_step)
    notices = [*result.notices, *profile_notices]
    if sidecar_target:
        profile = profiles_module.get_profile(options.profile_id or "")
        if profile is not None:
            try:
                profiles_module.write_sidecar(options.input_path, profile)
            except (C2AError, OSError) as exc:
                notices.append(f"The APK is ready, but the profile sidecar could not be saved: {exc}")
    return replace(result, notices=tuple(notices))
