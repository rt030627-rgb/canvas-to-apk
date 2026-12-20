"""Cross-platform desktop package exporter.

The exporter deliberately treats the native template as an opaque, signed-ish
input: it is validated and copied, never edited or rebuilt.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import tarfile
import tempfile
import unicodedata
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any

from PIL import Image, ImageDraw

from . import offline_bundle as offline_bundle_module
from .errors import C2AError
from .metadata import extract_metadata


def patch_html(*args: Any, **kwargs: Any) -> Any:
    """Load the patch implementation only when exporting an entry file."""
    from .patch import patch_html as implementation

    return implementation(*args, **kwargs)


class PatchOptions:
    """Lazy proxy allowing tests/integrators to replace the patch options."""

    def __new__(cls, **kwargs: Any) -> Any:
        from .patch import PatchOptions as implementation

        return implementation(**kwargs)

_ALLOWED_PLATFORMS = {"windows", "linux"}
_ALLOWED_FORMATS = {"windows": {"folder", "zip"}, "linux": {"tar.gz"}}
_DESKTOP_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_DRIVE_PATH = re.compile(r"^[A-Za-z]:")
_DESKTOP_PATCH_OPTIONS = {"jsx", "jsx_transpiler", "strict_jsx", "react", "react_version", "encoding"}
_RESERVED_WINDOWS_NAMES = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{number}" for prefix in ("com", "lpt") for number in range(1, 10)
}


@dataclass(frozen=True)
class DesktopExportResult:
    output_path: Path
    platform: str
    format: str
    executable_sha256: str
    files: tuple[str, ...]
    offline_report: dict[str, Any]

    @property
    def path(self) -> Path:
        return self.output_path


def _fail(message: str, hint: str = "") -> None:
    raise C2AError("E0601", message, hint)


def _safe_relative(value: str, *, allow_root: bool = False) -> str:
    if not isinstance(value, str) or not value or "\\" in value or value.startswith("/") or _DRIVE_PATH.match(value):
        _fail("A desktop path is invalid.", "Use relative POSIX paths without backslashes.")
    value = unicodedata.normalize("NFC", value)
    parts = value.split("/")
    if len(value) > 240 or len(parts) - 1 > 10 or any(part in {"", ".", ".."} for part in parts):
        _fail("A desktop path is unsafe.", "Do not use absolute paths or parent-directory segments.")
    if not allow_root and value == ".":
        _fail("A desktop path is empty.")
    return "/".join(parts)


def _validate_id(value: str, label: str) -> str:
    reserved_name = value.split(".", 1)[0] if isinstance(value, str) else ""
    if (
        not isinstance(value, str)
        or not _DESKTOP_ID.fullmatch(value)
        or ".." in value
        or reserved_name in _RESERVED_WINDOWS_NAMES
    ):
        _fail(f"The desktop {label} is invalid.", "Use 1–64 lowercase ASCII letters, digits, dots, underscores, or hyphens; avoid '..' and reserved Windows names.")
    return value


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _manifest_files(manifest: dict[str, Any]) -> tuple[str, dict[str, str], dict[str, int]]:
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        _fail("The desktop template manifest must list hashed files.", "Add a files array with path and sha256 entries.")
    hashes: dict[str, str] = {}
    sizes: dict[str, int] = {}
    executable = manifest.get("executable")
    for item in entries:
        if not isinstance(item, dict):
            _fail("A desktop template file entry is invalid.")
        raw_path = item.get("path", item.get("file"))
        digest = item.get("sha256")
        if not isinstance(raw_path, str) or not isinstance(digest, str):
            _fail("A desktop template file entry is missing path or sha256.")
        relative = _safe_relative(raw_path)
        if relative.casefold() in {path.casefold() for path in hashes} or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            _fail("The desktop template manifest contains a duplicate path or invalid SHA-256.")
        hashes[relative] = digest.lower()
        size = item.get("size")
        if size is not None:
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                _fail("The desktop template manifest contains an invalid file size.")
            sizes[relative] = size
        if item.get("executable") is True:
            if executable is not None and executable != relative:
                _fail("The desktop template manifest lists more than one executable.")
            executable = relative
    if not isinstance(executable, str):
        _fail("The desktop template manifest is missing its executable path.")
    executable = _safe_relative(executable)
    if executable not in hashes:
        _fail("The desktop executable is not listed in the template manifest.")
    top_hash = manifest.get("sha256")
    if top_hash is not None and top_hash != hashes[executable]:
        _fail("The desktop executable SHA-256 conflicts with the files list.")
    return executable, hashes, sizes


def _validate_template(root: Path, platform: str) -> tuple[Path, str, dict[str, str]]:
    if platform not in _ALLOWED_PLATFORMS:
        _fail("The desktop platform is unsupported.", "Choose windows or linux.")
    manifest_path = root / "manifest.json"
    if root.is_symlink() or manifest_path.is_symlink():
        _fail("The desktop template path contains a symbolic link.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        _fail(f"Could not read the desktop template manifest: {exc}")
    if not isinstance(manifest, dict):
        _fail("The desktop template manifest must be an object.")
    manifest_platform = manifest.get("platform")
    manifest_arch = manifest.get("arch", manifest.get("architecture"))
    if manifest_platform != platform or manifest_arch != "x86_64":
        _fail("The desktop template platform or architecture is unsupported.", "Use the matching x86_64 template.")
    executable, expected_files, expected_sizes = _manifest_files(manifest)
    actual_files: set[str] = set()
    for candidate in root.rglob("*"):
        if candidate.is_symlink():
            _fail("The desktop template contains a symbolic link.")
        if candidate.is_file() and candidate != manifest_path:
            actual_files.add(candidate.relative_to(root).as_posix())
    if actual_files != set(expected_files):
        _fail("The desktop template files do not match the manifest.", "Restore the complete template package.")
    for relative, expected_hash in expected_files.items():
        candidate = root.joinpath(*PurePosixPath(relative).parts)
        try:
            data = candidate.read_bytes()
        except OSError:
            _fail("A desktop template file is missing.", "Install a complete desktop template.")
        if _sha256(data) != expected_hash:
            _fail(f"The desktop template hash does not match: {relative}", "Restore the unmodified template files.")
        if relative in expected_sizes and len(data) != expected_sizes[relative]:
            _fail(f"The desktop template size does not match: {relative}", "Restore the unmodified template files.")
    return root.joinpath(*PurePosixPath(executable).parts), expected_files[executable], expected_files


def _png_icon(raw: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image = image.convert("RGBA")
            image.thumbnail((256, 256), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
            canvas.alpha_composite(image, ((256 - image.width) // 2, (256 - image.height) // 2))
    except (OSError, ValueError) as exc:
        _fail(f"The supplied icon could not be decoded: {exc}")
    out = io.BytesIO()
    canvas.save(out, format="PNG", optimize=False)
    return out.getvalue()


def _default_icon() -> bytes:
    image = Image.new("RGBA", (256, 256), (32, 75, 110, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, 232, 232), radius=36, fill=(49, 139, 150, 255))
    draw.rectangle((76, 76, 180, 180), fill=(255, 255, 255, 255))
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=False)
    return out.getvalue()


def _icon(project_files: Mapping[str, bytes], entry_path: str, supplied: bytes | None) -> bytes:
    if supplied is not None:
        return _png_icon(supplied)
    try:
        metadata = extract_metadata(project_files[entry_path])
    except (OSError, ValueError, UnicodeError):
        metadata = None
    if metadata and metadata.icon_bytes:
        return _png_icon(metadata.icon_bytes)
    return _default_icon()


def _patch_entry(
    project_files: Mapping[str, bytes],
    entry_path: str,
    patch_options: Mapping[str, Any] | None = None,
) -> bytes:
    raw = project_files[entry_path]
    options = dict(patch_options or {})
    if not set(options).issubset(_DESKTOP_PATCH_OPTIONS):
        _fail("The desktop patch options contain an unsupported key.")
    options.update(
        platform="desktop",
        project_files=project_files,
        entry_path=entry_path,
        allow_multifile=True,
        virtual_dpad=False,
    )
    options = PatchOptions(
        **options,
    )
    try:
        result = patch_html(raw, options, input_path=entry_path)
    except TypeError:
        result = patch_html(raw, options)
    return result.html_bytes if hasattr(result, "html_bytes") else result.html.encode("utf-8")


_FRAMELESS_CONTROLS = (
    '<div data-c2a-window-controls style="position:fixed;inset:0 0 auto 0;height:34px;z-index:2147483647;pointer-events:none;user-select:none;">'
    '<div data-tauri-drag-region title="Drag to move window" '
    'style="position:absolute;inset:0 42px 0 0;pointer-events:auto;cursor:move;"></div>'
    '<form method="post" action="/__close-window" style="position:absolute;top:5px;right:8px;margin:0;pointer-events:auto;">'
    '<button type="submit" aria-label="Close window" title="Close window" '
    'style="width:25px;height:25px;border:0;border-radius:13px;background:rgba(0,0,0,.58);color:#fff;font:18px/1 sans-serif;cursor:pointer;">×</button>'
    '</form></div>'
)


def _inject_frameless_controls(html_bytes: bytes) -> bytes:
    try:
        html = html_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise C2AError("E0201", "The patched desktop HTML must be UTF-8 to add frameless controls.") from exc
    line_starts = [0]
    line_starts.extend(index + 1 for index, character in enumerate(html) if character == "\n")

    class StartTagFinder(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=False)
            self.body_end: int | None = None
            self.html_end: int | None = None

        def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
            if tag.casefold() not in {"body", "html"}:
                return
            line, column = self.getpos()
            start = line_starts[line - 1] + column
            end = start + len(self.get_starttag_text() or "")
            if tag.casefold() == "body" and self.body_end is None:
                self.body_end = end
            elif tag.casefold() == "html" and self.html_end is None:
                self.html_end = end

    finder = StartTagFinder()
    finder.feed(html)
    finder.close()
    insertion = finder.body_end if finder.body_end is not None else finder.html_end or 0
    return (html[:insertion] + _FRAMELESS_CONTROLS + html[insertion:]).encode("utf-8")


def _copy_tree(template: Path, destination: Path, file_hashes: Mapping[str, str]) -> None:
    for relative_text in sorted(file_hashes):
        relative = PurePosixPath(relative_text)
        source = template.joinpath(*relative.parts)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        shutil.copystat(source, target, follow_symlinks=False)


def _write_common(
    stage: Path,
    project_files: Mapping[str, bytes],
    entry_path: str,
    desktop_id: str,
    name: str,
    icon: bytes,
    patch_options: Mapping[str, Any] | None = None,
    offline_bundle: bool = False,
    font_failure_policy: str = "strict",
    window_options: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    app = stage / "app"
    (app / "www").mkdir(parents=True, exist_ok=True)
    options = dict(window_options or {})
    options = {key: bool(options.get(key, False)) for key in ("transparent", "always_on_top", "frameless")}
    (app / "desktop.json").write_text(json.dumps({"id": desktop_id, "name": name, "entry": entry_path, "window": options}, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    (app / "icon.png").write_bytes(icon)
    for raw_path, data in sorted(project_files.items()):
        rel = _safe_relative(raw_path)
        if not isinstance(data, (bytes, bytearray)):
            _fail(f"The desktop project file is not bytes: {rel}")
        target = app / "www" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(bytes(data))
    patched = _patch_entry(project_files, entry_path, patch_options)
    offline_report = offline_bundle_module.disabled_report()
    if offline_bundle:
        try:
            patched_html = patched.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise C2AError("E0201", "The patched desktop HTML is not valid UTF-8 for offline bundling.") from exc
        bundle_result = offline_bundle_module.bundle_html(
            patched_html,
            base_url="https://c2a.invalid/",
            font_failure_policy=font_failure_policy,
            local_files=project_files,
            entry_path=entry_path,
        )
        offline_bundle_module.require_complete(bundle_result)
        offline_report = bundle_result.report["offline"]
        patched = bundle_result.html.encode("utf-8")
        entry_directory = PurePosixPath(entry_path).parent.as_posix()
        for relative, contents in bundle_result.assets.items():
            project_relative = f"{entry_directory}/{relative}" if entry_directory != "." else relative
            if project_relative in project_files:
                raise C2AError("E0201", f"Offline bundle path conflicts with a project file: {project_relative}")
            target = app / "www" / _safe_relative(project_relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
    if options["frameless"]:
        patched = _inject_frameless_controls(patched)
    (app / "www" / _safe_relative(entry_path)).write_bytes(patched)
    common = Path(__file__).parent / "desktop_templates" / "common"
    notices = common / "THIRD_PARTY_NOTICES"
    if not notices.is_file():
        _fail("The desktop THIRD_PARTY_NOTICES file is missing.", "Restore the packaged common desktop resources.")
    shutil.copyfile(notices, stage / "THIRD_PARTY_NOTICES")
    return offline_report


def _archive_zip(stage: Path, output: Path) -> None:
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(stage).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (path.stat().st_mode & 0o777) << 16
                archive.writestr(info, path.read_bytes())


def _archive_tar(stage: Path, output: Path) -> None:
    with tarfile.open(output, "w:gz") as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                info = archive.gettarinfo(str(path), arcname=path.relative_to(stage).as_posix())
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                info.mtime = 0
                with path.open("rb") as stream:
                    archive.addfile(info, stream)


def export_desktop(
    project_files: Mapping[str, bytes],
    entry_path: str,
    output_path: Path,
    *,
    platform: str,
    format: str,
    desktop_id: str,
    name: str,
    icon_bytes: bytes | None = None,
    template_root: Path | None = None,
    patch_options: Mapping[str, Any] | None = None,
    offline_bundle: bool = False,
    font_failure_policy: str = "strict",
    transparent: bool = False,
    always_on_top: bool = False,
    frameless: bool = False,
) -> DesktopExportResult:
    """Validate a native template, patch the web entry, and package a desktop app."""
    if platform not in _ALLOWED_PLATFORMS or format not in _ALLOWED_FORMATS.get(platform, set()):
        _fail("The desktop platform and format combination is unsupported.")
    _validate_id(desktop_id, "id")
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        _fail("The desktop name is invalid.")
    window_options = {
        "transparent": transparent,
        "always_on_top": always_on_top,
        "frameless": frameless,
    }
    if any(type(value) is not bool for value in window_options.values()):
        _fail("Desktop window options must be booleans.")
    if not isinstance(project_files, Mapping) or not isinstance(entry_path, str) or entry_path not in project_files:
        _fail("The desktop entry file is missing.", "Select an existing project entry path.")
    safe_entry = _safe_relative(entry_path)
    if Path(output_path).exists():
        _fail("The desktop output already exists.", "Choose a new output path.")
    root = Path(template_root) if template_root is not None else Path(__file__).parent / "desktop_templates" / f"{platform}-x86_64"
    executable, executable_hash, file_hashes = _validate_template(root, platform)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c2a-desktop-") as temporary:
        stage = Path(temporary) / "package"
        stage.mkdir()
        _copy_tree(root, stage, file_hashes)
        # Keep the native executable byte-for-byte identical; no patching occurs before this point.
        copied = stage / executable.relative_to(root)
        if _sha256(copied.read_bytes()) != executable_hash:
            _fail("The copied desktop executable changed unexpectedly.")
        offline_report = _write_common(
            stage,
            project_files,
            safe_entry,
            desktop_id,
            name,
            _icon(project_files, safe_entry, icon_bytes),
            patch_options,
            offline_bundle,
            font_failure_policy,
            window_options,
        )
        if platform == "linux":
            launcher = stage / "run-linux.sh"
            launcher_source = Path(__file__).parent / "desktop_templates" / "common" / "run-linux.sh"
            if not launcher_source.is_file():
                _fail("The Linux dependency-checking launcher is missing.", "Restore desktop_templates/common/run-linux.sh.")
            shutil.copyfile(launcher_source, launcher)
            launcher.chmod(0o755)
        if format == "folder":
            output.mkdir()
            shutil.copytree(stage, output, dirs_exist_ok=True)
        elif format == "zip":
            _archive_zip(stage, output)
        else:
            _archive_tar(stage, output)
    return DesktopExportResult(output, platform, format, executable_hash, tuple(sorted(p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file())) if output.is_dir() else (), offline_report)
