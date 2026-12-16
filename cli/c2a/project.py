"""Safe loading of standalone HTML, folder, and ZIP projects."""

from __future__ import annotations

import io
import lzma
import posixpath
import re
import stat
import struct
import tempfile
import unicodedata
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .errors import C2AError

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_FILE_BYTES = 30 * 1024 * 1024
MAX_FILES = 1000
MAX_DEPTH = 10
MAX_PATH_LENGTH = 240
RATIO_LIMIT = 100
RATIO_THRESHOLD = 1024 * 1024
ZIP_READ_CHUNK_BYTES = 64 * 1024
_DRIVE_PATH = re.compile(r"^[A-Za-z]:")


@dataclass(frozen=True)
class ProjectData:
    """The immutable project view returned by :func:`load_project`."""

    files: Mapping[str, bytes]
    html_paths: list[str]
    recommended_entry: str | None
    entry_path: str | None


def _fail(message: str) -> C2AError:
    return C2AError("E02", message)


def _normalize_path(value: str, *, entry: bool = False) -> str:
    """Return a canonical relative POSIX path, or fail closed."""
    if not isinstance(value, str) or not value or "\\" in value:
        raise _fail("Project paths must be non-empty relative POSIX paths")
    if value.startswith("/") or _DRIVE_PATH.match(value):
        raise _fail("Project paths must not be absolute or drive-qualified")
    value = unicodedata.normalize("NFC", value)
    if len(value) > MAX_PATH_LENGTH:
        raise _fail("Project path exceeds the 240 character limit")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise _fail("Project paths must not contain empty, dot, or parent components")
    normalized = posixpath.join(*parts)
    if normalized != value:
        raise _fail("Project path is ambiguous")
    if len(parts) - 1 > MAX_DEPTH:
        raise _fail("Project path exceeds the directory nesting limit")
    return normalized


def _check_duplicate(seen: dict[str, str], path: str) -> None:
    key = unicodedata.normalize("NFC", path).casefold()
    if key in seen:
        raise _fail(f"Duplicate project path after normalization: {path}")
    seen[key] = path


def _check_file_size(size: int, total: int) -> int:
    if size > MAX_FILE_BYTES:
        raise _fail("Project file exceeds the 30 MiB limit")
    total += size
    if total > MAX_TOTAL_BYTES:
        raise _fail("Project exceeds the 100 MiB unpacked limit")
    return total


def _ratio_exceeded(uncompressed: int, compressed: int) -> bool:
    return uncompressed > RATIO_THRESHOLD and uncompressed > compressed * RATIO_LIMIT


def _choose_entry(
    files: Mapping[str, bytes], html_paths: list[str], entry: str | None, allow_unselected: bool
) -> tuple[str | None, str | None]:
    recommended = "index.html" if html_paths == ["index.html"] else None
    if entry is not None:
        selected = _normalize_path(entry, entry=True)
        if not selected.lower().endswith(".html") or selected not in files:
            raise _fail("Entry must name an existing HTML project file")
        return recommended, selected
    if recommended is not None:
        return recommended, recommended
    if allow_unselected:
        return recommended, None
    raise _fail("An explicit entry HTML path is required for this project")


def _finish(files: dict[str, bytes], entry: str | None, allow_unselected: bool) -> ProjectData:
    html_paths = sorted(path for path in files if path.lower().endswith(".html"))
    recommended, selected = _choose_entry(files, html_paths, entry, allow_unselected)
    return ProjectData(files=files, html_paths=html_paths, recommended_entry=recommended, entry_path=selected)


def project_from_files(
    uploaded_files: Mapping[str, bytes],
    entry: str | None = None,
    *,
    allow_unselected: bool = False,
) -> ProjectData:
    """Validate browser-uploaded relative paths with the folder-input limits."""
    files: dict[str, bytes] = {}
    seen: dict[str, str] = {}
    total = 0
    for uploaded_path, payload in uploaded_files.items():
        normalized = _normalize_path(uploaded_path)
        _check_duplicate(seen, normalized)
        if len(files) >= MAX_FILES:
            raise _fail("Project contains more than 1000 files")
        if not isinstance(payload, bytes):
            raise _fail("Uploaded project entries must contain bytes")
        total = _check_file_size(len(payload), total)
        files[normalized] = payload
    return _finish(files, entry, allow_unselected)


def _load_directory(root: Path, entry: str | None, allow_unselected: bool) -> ProjectData:
    files: dict[str, bytes] = {}
    seen: dict[str, str] = {}
    total = 0
    for current, dirnames, filenames in __import__("os").walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        for dirname in list(dirnames):
            if current_path.joinpath(dirname).is_symlink():
                raise _fail("Symbolic links are not allowed in projects")
        for filename in filenames:
            source = current_path / filename
            info = source.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                raise _fail("Symbolic links and special files are not allowed in projects")
            relative = source.relative_to(root).as_posix()
            normalized = _normalize_path(relative)
            _check_duplicate(seen, normalized)
            if len(files) >= MAX_FILES:
                raise _fail("Project contains more than 1000 files")
            total = _check_file_size(info.st_size, total)
            try:
                payload = source.read_bytes()
            except OSError as exc:
                raise _fail("Project file could not be read") from exc
            if len(payload) != info.st_size:
                raise _fail("Project file changed while it was being read")
            files[normalized] = payload
    return _finish(files, entry, allow_unselected)


def _zip_is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_IFMT(mode) == stat.S_IFLNK


def _zip_mode(info: zipfile.ZipInfo) -> int:
    return stat.S_IFMT((info.external_attr >> 16) & 0xFFFF)


def _iter_zip_entry_chunks(stream, compression_type: int, output_limit: int, total_before: int):
    """Yield fixed-size uncompressed chunks from a ZIP entry."""
    stream._left = output_limit
    if compression_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        while True:
            try:
                chunk = stream.read(ZIP_READ_CHUNK_BYTES)
            except zipfile.BadZipFile:
                if getattr(stream, "_left", None) == 0:
                    if total_before + output_limit > MAX_TOTAL_BYTES:
                        raise _fail("Project exceeds the 100 MiB unpacked limit")
                    raise _fail("Project file exceeds the 30 MiB limit")
                raise
            if not chunk:
                return
            yield chunk

    decompressor = stream._decompressor
    pending = b""
    if compression_type == zipfile.ZIP_LZMA:
        header = bytearray()
        while len(header) < 4:
            data = stream._read2(4 - len(header))
            if not data:
                raise EOFError("Truncated ZIP LZMA header")
            header.extend(data)
        properties_size = struct.unpack_from("<H", header, 2)[0]
        header_size = 4 + properties_size
        while len(header) < header_size:
            data = stream._read2(header_size - len(header))
            if not data:
                raise EOFError("Truncated ZIP LZMA properties")
            header.extend(data)
        filters = [lzma._decode_filter_properties(lzma.FILTER_LZMA1, bytes(header[4:header_size]))]
        decompressor = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=filters)
        stream._decompressor = decompressor
        pending = bytes(header[header_size:])

    while not decompressor.eof:
        if pending:
            data, pending = pending, b""
        elif decompressor.needs_input:
            data = stream._read2(ZIP_READ_CHUNK_BYTES)
        else:
            data = b""
        if not data and decompressor.needs_input and stream._compress_left <= 0:
            raise EOFError("Truncated compressed ZIP entry")
        chunk = decompressor.decompress(data, max_length=ZIP_READ_CHUNK_BYTES)
        if chunk:
            stream._update_crc(chunk)
            yield chunk
        elif not data and decompressor.needs_input and not decompressor.eof and stream._compress_left <= 0:
            raise EOFError("Truncated compressed ZIP entry")
    stream._eof = True
    stream._update_crc(b"")


def _load_zip(source: Path, entry: str | None, allow_unselected: bool) -> ProjectData:
    try:
        if source.stat().st_size > MAX_ZIP_BYTES:
            raise _fail("ZIP file exceeds the 50 MiB compressed limit")
        archive = zipfile.ZipFile(source)
    except C2AError:
        raise
    except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise _fail("Invalid or unreadable ZIP project") from exc

    files: dict[str, bytes] = {}
    seen: dict[str, str] = {}
    total = 0
    compressed_total = 0
    size_metadata_mismatch = False
    try:
        infos = archive.infolist()
        for info in infos:
            is_dir = info.is_dir() or info.filename.endswith("/") or _zip_mode(info) == stat.S_IFDIR
            if is_dir:
                if _zip_is_symlink(info):
                    raise _fail("Symbolic links are not allowed in ZIP projects")
                directory_name = info.filename.rstrip("/")
                normalized_dir = _normalize_path(directory_name)
                _check_duplicate(seen, normalized_dir)
                continue
            if info.flag_bits & 0x1 or _zip_is_symlink(info):
                raise _fail("Encrypted ZIP entries and Symbolic links are not allowed")
            if _zip_mode(info) not in (0, stat.S_IFREG):
                raise _fail("ZIP entries must be regular files")
            if info.compress_type not in (
                zipfile.ZIP_STORED,
                zipfile.ZIP_DEFLATED,
                zipfile.ZIP_BZIP2,
                zipfile.ZIP_LZMA,
            ):
                raise _fail("ZIP entry compression method is not supported")
            normalized = _normalize_path(info.filename)
            _check_duplicate(seen, normalized)
            if len(files) >= MAX_FILES:
                raise _fail("Project contains more than 1000 files")
            # Metadata limits are useful early rejection hints, but are not
            # trusted for accounting: ZIP headers can under-report file_size.
            _check_file_size(info.file_size, total)
            if _ratio_exceeded(info.file_size, info.compress_size):
                raise _fail("ZIP entry compression ratio exceeds 100:1")
            try:
                with archive.open(info) as stream:
                    if not hasattr(stream, "_left") or not hasattr(stream, "_compress_left"):
                        raise _fail("ZIP entry cannot be safely streamed")
                    stream_limit = min(MAX_FILE_BYTES, MAX_TOTAL_BYTES - total) + 1
                    payload = io.BytesIO()
                    actual_file_size = 0
                    for chunk in _iter_zip_entry_chunks(
                        stream, info.compress_type, stream_limit, total
                    ):
                        actual_file_size += len(chunk)
                        total += len(chunk)
                        if actual_file_size > MAX_FILE_BYTES:
                            raise _fail("Project file exceeds the 30 MiB limit")
                        if total > MAX_TOTAL_BYTES:
                            raise _fail("Project exceeds the 100 MiB unpacked limit")
                        compressed_read = info.compress_size - stream._compress_left
                        unused_data = getattr(stream._decompressor, "unused_data", b"")
                        actual_compressed = max(0, compressed_read - len(unused_data))
                        if _ratio_exceeded(actual_file_size, actual_compressed):
                            raise _fail("ZIP entry compression ratio exceeds 100:1")
                        if _ratio_exceeded(total, compressed_total + actual_compressed):
                            raise _fail("ZIP archive compression ratio exceeds 100:1")
                        payload.write(chunk)
                    if actual_file_size != info.file_size:
                        size_metadata_mismatch = True
                    compressed_read = info.compress_size - stream._compress_left
                    unused_data = getattr(stream._decompressor, "unused_data", b"")
                    actual_compressed = max(0, compressed_read - len(unused_data))
                    if actual_compressed != info.compress_size:
                        raise _fail("ZIP entry compressed size does not match its metadata")
                    compressed_total += actual_compressed
            except (OSError, RuntimeError, ValueError, EOFError, zipfile.BadZipFile) as exc:
                raise _fail("Corrupt or unreadable ZIP project") from exc
            files[normalized] = payload.getvalue()
        if size_metadata_mismatch:
            raise _fail("ZIP entry size does not match its metadata")
        if _ratio_exceeded(total, compressed_total):
            raise _fail("ZIP archive compression ratio exceeds 100:1")
    except C2AError:
        raise
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError) as exc:
        raise _fail("Corrupt or unreadable ZIP project") from exc
    finally:
        archive.close()
    return _finish(files, entry, allow_unselected)


def load_project(input_path: str | Path, entry: str | None = None, *, allow_unselected: bool = False) -> ProjectData:
    """Load a standalone HTML file, directory, or ZIP without mutating it."""
    source = Path(input_path)
    if source.is_symlink():
        raise _fail("Symbolic links are not allowed as project inputs")
    try:
        kind = source.stat()
    except FileNotFoundError as exc:
        raise C2AError("E0101", f"Input file not found: {input_path}", "Check the path and filename") from exc
    except OSError as exc:
        raise _fail("Project input does not exist or cannot be accessed") from exc
    if source.is_dir():
        return _load_directory(source, entry, allow_unselected)
    if not source.is_file():
        raise _fail("Project input must be an HTML file, directory, or ZIP")
    if source.suffix.lower() == ".html":
        size = kind.st_size
        _check_file_size(size, 0)
        try:
            payload = source.read_bytes()
        except OSError as exc:
            raise _fail("Project file could not be read") from exc
        name = _normalize_path(source.name)
        if entry is not None and _normalize_path(entry, entry=True) != name:
            raise _fail("Entry must match the standalone HTML file")
        return ProjectData({name: payload}, [name], None, name)
    if source.suffix.lower() == ".zip":
        return _load_zip(source, entry, allow_unselected)
    raise _fail("Project input must be an HTML file, directory, or ZIP")


def project_from_zip_bytes(
    contents: bytes,
    entry: str | None = None,
    *,
    allow_unselected: bool = False,
) -> ProjectData:
    """Validate an uploaded ZIP through the same archive loader as CLI input."""
    if len(contents) > MAX_ZIP_BYTES:
        raise _fail("ZIP file exceeds the 50 MiB compressed limit")
    with tempfile.TemporaryDirectory(prefix="c2a-project-") as temporary:
        archive_path = Path(temporary) / "project.zip"
        archive_path.write_bytes(contents)
        return _load_zip(archive_path, entry, allow_unselected)
