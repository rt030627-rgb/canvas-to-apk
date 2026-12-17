"""Surgical, ZIP64-free APK rewriting with STORED-entry alignment."""

from __future__ import annotations

import binascii
import posixpath
import re
import struct
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ..errors import C2AError

_LOCAL_SIG = 0x04034B50
_CENTRAL_SIG = 0x02014B50
_EOCD_SIG = 0x06054B50
_ALIGN_EXTRA_ID = 0xD935
_FLAG_DATA_DESCRIPTOR = 0x0008
_FLAG_ENCRYPTED = 0x0001
_STORED = 0
_DEFLATED = 8
_MAX_U32 = 0xFFFFFFFF
_FIXED_REPLACEMENTS = {"AndroidManifest.xml", "assets/index.html", "assets/c2a_config.json", "resources.arsc"}
_ICON_REPLACEMENT = re.compile(r"^res/mipmap-(?:mdpi|hdpi|xhdpi|xxhdpi|xxxhdpi)-v4/ic_launcher(?:_background|_foreground)?\.png$")


def _zip_error(message: str, *, missing: bool = False) -> C2AError:
    code = "E0405" if missing else "E0406"
    return C2AError(code, message, "Check the template APK and ZIP entry layout.")


def _extra_fields(extra: bytes, *, tolerate_zero_padding: bool = False) -> list[tuple[int, bytes]]:
    """Parse TLVs; accept old zipalign's trailing all-zero local padding only."""
    fields: list[tuple[int, bytes]] = []
    cursor = 0
    while cursor < len(extra):
        remaining = extra[cursor:]
        if len(remaining) < 4:
            if tolerate_zero_padding and not any(remaining):
                break
            raise _zip_error("The ZIP extra field header is truncated.")
        kind, length = struct.unpack_from("<HH", extra, cursor)
        end = cursor + 4 + length
        if end > len(extra):
            if tolerate_zero_padding and not any(remaining):
                break
            raise _zip_error("The ZIP extra field data is truncated.")
        fields.append((kind, extra[cursor + 4 : end]))
        cursor = end
    return fields


def _pack_extra(fields: list[tuple[int, bytes]]) -> bytes:
    out = bytearray()
    for kind, value in fields:
        if len(value) > 0xFFFF:
            raise _zip_error("The ZIP extra field is too large.")
        out.extend(struct.pack("<HH", kind, len(value)))
        out.extend(value)
    if len(out) > 0xFFFF:
        raise _zip_error("The total ZIP extra field length exceeds 65535 bytes.")
    return bytes(out)


def _deflate(data: bytes, level: int = 6) -> bytes:
    compressor = zlib.compressobj(level, zlib.DEFLATED, -15)
    return compressor.compress(data) + compressor.flush()


@dataclass
class _Entry:
    name: str
    name_bytes: bytes
    flags: int
    method: int
    crc: int
    compressed_size: int
    size: int
    central: bytes
    local: bytes
    local_extra: bytes
    central_extra: bytes
    compressed_data: bytes

    def data(self) -> bytes:
        if self.method == _STORED:
            return self.compressed_data
        if self.method == _DEFLATED:
            try:
                return zlib.decompress(self.compressed_data, -15)
            except zlib.error as exc:
                raise _zip_error(f"{self.name}: Malformed deflate payload: {exc}") from exc
        raise _zip_error(f"Unsupported ZIP compression method {self.method}: {self.name}")


class SurgicalZip:
    """Rebuild ZIP headers and offsets while preserving untouched payload bytes."""

    def __init__(self, src: str | Path | bytes | bytearray):
        try:
            self.source_path = Path(src) if isinstance(src, (str, Path)) else None
            data = Path(src).read_bytes() if isinstance(src, (str, Path)) else bytes(src)
            self._source = data
            self.entries: list[_Entry] = []
            self._by_name: dict[str, _Entry] = {}
            self._replacements: dict[str, tuple[bytes, int]] = {}
            self._archive_comment = b""
            self._parse(data)
        except C2AError:
            raise
        except (OSError, ValueError, struct.error, OverflowError) as exc:
            raise _zip_error(f"Could not read APK ZIP: {exc}") from exc

    def _parse(self, data: bytes) -> None:
        search_start = max(0, len(data) - (0xFFFF + 22))
        eocd_pos = data.rfind(b"PK\x05\x06", search_start)
        if eocd_pos < 0 or eocd_pos + 22 > len(data):
            raise _zip_error("The ZIP EOCD record is missing.")
        sig, disk, cd_disk, on_disk, total, cd_size, cd_offset, comment_len = struct.unpack_from("<IHHHHIIH", data, eocd_pos)
        if sig != _EOCD_SIG or eocd_pos + 22 + comment_len != len(data):
            raise _zip_error("The ZIP EOCD length or archive comment is invalid.")
        if disk or cd_disk or on_disk != total:
            raise _zip_error("Multi-disk ZIPs are not supported.")
        if total == 0xFFFF or cd_size == _MAX_U32 or cd_offset == _MAX_U32:
            raise _zip_error("ZIP64 archives are not supported.")
        if cd_offset + cd_size > eocd_pos:
            raise _zip_error("The central directory extends beyond the EOCD.")
        self._archive_comment = data[eocd_pos + 22 :]
        cursor = cd_offset
        seen: set[str] = set()
        for _ in range(total):
            if cursor + 46 > cd_offset + cd_size:
                raise _zip_error("The central directory record is truncated.")
            fields = struct.unpack_from("<IHHHHHHIIIHHHHHII", data, cursor)
            (signature, _made, _needed, flags, method, _time, _date, crc, csize, usize,
             name_len, extra_len, comment_len, disk_start, _int_attr, _ext_attr, local_off) = fields
            if signature != _CENTRAL_SIG:
                raise _zip_error("The central directory signature is invalid.")
            if disk_start or csize == _MAX_U32 or usize == _MAX_U32 or local_off == _MAX_U32:
                raise _zip_error("ZIP64 or split ZIP entries are not supported.")
            if flags & (_FLAG_DATA_DESCRIPTOR | _FLAG_ENCRYPTED):
                raise _zip_error("Data-descriptor/encrypted ZIP entries are not supported.")
            record_end = cursor + 46 + name_len + extra_len + comment_len
            if record_end > cd_offset + cd_size:
                raise _zip_error("The central directory name/extra/comment is truncated.")
            name_bytes = data[cursor + 46 : cursor + 46 + name_len]
            central_extra = data[cursor + 46 + name_len : cursor + 46 + name_len + extra_len]
            try:
                name = name_bytes.decode("utf-8" if flags & 0x800 else "cp437")
            except UnicodeDecodeError as exc:
                raise _zip_error(f"Invalid ZIP filename: {exc}") from exc
            if name in seen:
                raise _zip_error(f"Duplicate ZIP entry name: {name}")
            seen.add(name)
            if method not in (_STORED, _DEFLATED):
                raise _zip_error(f"Unsupported ZIP compression method {method}: {name}")
            if local_off + 30 > cd_offset:
                raise _zip_error(f"Invalid local file header offset: {name}")
            local_fields = struct.unpack_from("<IHHHHHIIIHH", data, local_off)
            (local_sig, _local_needed, local_flags, local_method, _ltime, _ldate,
             local_crc, local_csize, local_usize, local_name_len, local_extra_len) = local_fields
            if local_sig != _LOCAL_SIG:
                raise _zip_error(f"Invalid local file header signature: {name}")
            if local_flags != flags or local_method != method:
                raise _zip_error(f"Central and local header attributes differ: {name}")
            local_end = local_off + 30 + local_name_len + local_extra_len
            if local_end + csize > cd_offset:
                raise _zip_error(f"Local payload overlaps the central directory: {name}")
            local_name = data[local_off + 30 : local_off + 30 + local_name_len]
            if local_name != name_bytes:
                raise _zip_error(f"Central and local filenames differ: {name}")
            local_extra = data[local_off + 30 + local_name_len : local_end]
            if (local_crc, local_csize, local_usize) != (crc, csize, usize):
                raise _zip_error(f"Local/central sizes or CRC differ without a data descriptor: {name}")
            _extra_fields(local_extra, tolerate_zero_padding=True)
            _extra_fields(central_extra)
            compressed_data = data[local_end : local_end + csize]
            entry = _Entry(
                name=name,
                name_bytes=name_bytes,
                flags=flags,
                method=method,
                crc=crc,
                compressed_size=csize,
                size=usize,
                central=data[cursor:record_end],
                local=data[local_off : local_off + 30],
                local_extra=local_extra,
                central_extra=central_extra,
                compressed_data=compressed_data,
            )
            self.entries.append(entry)
            self._by_name[name] = entry
            cursor = record_end
        if cursor != cd_offset + cd_size:
            raise _zip_error("The central directory size differs from the entry total.")

    def names(self) -> tuple[str, ...]:
        return tuple(entry.name for entry in self.entries)

    def has(self, name: str) -> bool:
        return name in self._by_name

    def read(self, name: str) -> bytes:
        entry = self._by_name.get(name)
        if entry is None:
            raise _zip_error(f"Template ZIP entry is missing: {name}", missing=True)
        return self._replacements.get(name, (entry.data(), entry.method))[0]

    def raw_payload(self, name: str) -> bytes:
        entry = self._by_name.get(name)
        if entry is None:
            raise _zip_error(f"Template ZIP entry is missing: {name}", missing=True)
        if name in self._replacements:
            data, method = self._replacements[name]
            return data if method == _STORED else _deflate(data, 6)
        return entry.compressed_data

    def method(self, name: str) -> int:
        entry = self._by_name.get(name)
        if entry is None:
            raise _zip_error(f"Template ZIP entry is missing: {name}", missing=True)
        return self._replacements.get(name, (b"", entry.method))[1]

    def replace(self, name: str, data: bytes, method: str = "deflate") -> None:
        if name not in self._by_name:
            raise _zip_error(f"Template ZIP entry to replace is missing: {name}", missing=True)
        if name not in _FIXED_REPLACEMENTS and not _ICON_REPLACEMENT.fullmatch(name):
            raise C2AError("E0406", f"ZIP entry is not in the P1-4 fixed replacement list: {name}", "Replace only the manifest, web assets, 15 launcher PNGs, and patched resources.arsc.")
        if not isinstance(data, bytes):
            raise TypeError("ZIP entry replacement data must be bytes.")
        if method == "deflate":
            method_id = _DEFLATED
        elif method == "stored":
            method_id = _STORED
        else:
            raise ValueError(f"Unsupported ZIP replacement compression method: {method}")
        if name == "resources.arsc":
            method_id = _STORED
        self._replacements[name] = (data, method_id)

    def add(self, name: str, data: bytes, method: str = "deflate") -> None:
        """Add a regular file below an allowlisted project or offline-assets prefix."""
        prefixes = ("assets/app/", "assets/c2a-offline-assets/")
        prefix = next((candidate for candidate in prefixes if name.startswith(candidate)), None)
        relative = name[len(prefix) :] if prefix is not None else ""
        parts = relative.split("/")
        if (
            not relative
            or "\\" in name
            or name.startswith("/")
            or any(part in {"", ".", ".."} for part in parts)
            or posixpath.normpath(name) != name
        ):
            raise _zip_error(f"Unsafe project ZIP entry path: {name}")
        if name in self._by_name or name.casefold() in {entry.casefold() for entry in self._by_name}:
            raise _zip_error(f"Duplicate project ZIP entry: {name}")
        if not isinstance(data, bytes):
            raise TypeError("ZIP entry data must be bytes.")
        if method == "deflate":
            method_id = _DEFLATED
        elif method == "stored":
            method_id = _STORED
        else:
            raise ValueError(f"Unsupported ZIP addition compression method: {method}")
        name_bytes = name.encode("utf-8")
        if len(name_bytes) > 0xFFFF:
            raise _zip_error("Project ZIP entry name exceeds the ZIP format limit.")
        local = struct.pack(
            "<IHHHHHIIIHH",
            _LOCAL_SIG,
            20,
            0x0800,
            method_id,
            0,
            0,
            0,
            0,
            0,
            len(name_bytes),
            0,
        )
        central = struct.pack(
            "<IHHHHHHIIIHHHHHII",
            _CENTRAL_SIG,
            0x0314,
            20,
            0x0800,
            method_id,
            0,
            0,
            0,
            0,
            0,
            len(name_bytes),
            0,
            0,
            0,
            0,
            0o100644 << 16,
            0,
        )
        added = _Entry(
            name=name,
            name_bytes=name_bytes,
            flags=0x0800,
            method=method_id,
            crc=0,
            compressed_size=0,
            size=0,
            central=central,
            local=local,
            local_extra=b"",
            central_extra=b"",
            compressed_data=b"",
        )
        self.entries.append(added)
        self._by_name[name] = added
        self._replacements[name] = (data, method_id)

    def _entry_replacement(self, entry: _Entry) -> tuple[bytes, int, int, int]:
        selected = self._replacements.get(entry.name)
        if selected is None:
            method = entry.method
            compressed = entry.compressed_data
            crc = entry.crc
            size = entry.size
        else:
            data, method = selected
            compressed = data if method == _STORED else _deflate(data, 6)
            crc = binascii.crc32(data) & _MAX_U32
            size = len(data)
        if entry.name == "resources.arsc" and method != _STORED:
            raise C2AError("E0404", "resources.arsc must be STORED.", "Bake the template again.")
        if any(value > _MAX_U32 for value in (len(compressed), size)):
            raise _zip_error("APK entries requiring ZIP64-sized fields are not supported.")
        return method, crc, size, len(compressed)

    @staticmethod
    def _aligned_local_extra(extra: bytes, data_offset: int, alignment: int) -> bytes:
        fields = [
            (kind, value)
            for kind, value in _extra_fields(extra, tolerate_zero_padding=True)
            if kind not in (_ALIGN_EXTRA_ID, 0)
        ]
        base = _pack_extra(fields)
        padding = (-data_offset - len(base) - 4) % alignment
        if padding:
            fields.append((_ALIGN_EXTRA_ID, b"\0" * padding))
        return _pack_extra(fields)

    @staticmethod
    def _central_extra_with_alignment(local_extra: bytes, central_extra: bytes) -> bytes:
        central_fields = [(kind, value) for kind, value in _extra_fields(central_extra) if kind != _ALIGN_EXTRA_ID]
        local_fields = _extra_fields(local_extra, tolerate_zero_padding=True)
        alignment_fields = [(kind, value) for kind, value in local_fields if kind == _ALIGN_EXTRA_ID]
        return _pack_extra(central_fields + alignment_fields)

    def write(self, dst: str | Path, align: int = 4) -> Path:
        if align <= 0 or align & (align - 1):
            raise ValueError("align must be a power of 2.")
        target = Path(dst)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            output = bytearray()
            central_records: list[bytes] = []
            for entry in self.entries:
                method, crc, size, csize = self._entry_replacement(entry)
                replacement = self._replacements.get(entry.name)
                if replacement is None:
                    compressed = entry.compressed_data
                else:
                    payload, _ = replacement
                    compressed = payload if method == _STORED else _deflate(payload, 6)
                if method == _STORED:
                    local_extra_bytes = self._aligned_local_extra(
                        entry.local_extra,
                        len(output) + 30 + len(entry.name_bytes),
                        align,
                    )
                else:
                    # Deflated entries need no data alignment; retain their local extra bytes.
                    local_extra_bytes = entry.local_extra
                if len(local_extra_bytes) > 0xFFFF:
                    raise _zip_error(f"Local extra field is too large: {entry.name}")
                local_header = bytearray(entry.local)
                struct.pack_into("<H", local_header, 8, method)
                struct.pack_into("<I", local_header, 14, crc)
                struct.pack_into("<I", local_header, 18, csize)
                struct.pack_into("<I", local_header, 22, size)
                struct.pack_into("<H", local_header, 28, len(local_extra_bytes))
                local_offset = len(output)
                output.extend(local_header)
                output.extend(entry.name_bytes)
                output.extend(local_extra_bytes)
                output.extend(compressed)

                if method == _STORED:
                    central_extra_bytes = self._central_extra_with_alignment(local_extra_bytes, entry.central_extra)
                else:
                    central_extra_bytes = entry.central_extra
                central = bytearray(entry.central)
                struct.pack_into("<H", central, 10, method)
                struct.pack_into("<I", central, 16, crc)
                struct.pack_into("<I", central, 20, csize)
                struct.pack_into("<I", central, 24, size)
                struct.pack_into("<H", central, 30, len(central_extra_bytes))
                struct.pack_into("<I", central, 42, local_offset)
                fixed_end = 46 + len(entry.name_bytes)
                old_extra_len = struct.unpack_from("<H", entry.central, 30)[0]
                comment_len = struct.unpack_from("<H", entry.central, 32)[0]
                comment_start = fixed_end + old_extra_len
                comment = entry.central[comment_start : comment_start + comment_len]
                central_records.append(bytes(central[:46]) + entry.name_bytes + central_extra_bytes + comment)

            cd_offset = len(output)
            for record in central_records:
                output.extend(record)
            cd_size = len(output) - cd_offset
            if len(self.entries) >= 0xFFFF or cd_offset > _MAX_U32 or cd_size > _MAX_U32:
                raise _zip_error("APKs requiring ZIP64 are not supported.")
            output.extend(
                struct.pack(
                    "<IHHHHIIH",
                    _EOCD_SIG,
                    0,
                    0,
                    len(self.entries),
                    len(self.entries),
                    cd_size,
                    cd_offset,
                    len(self._archive_comment),
                )
            )
            output.extend(self._archive_comment)
            target.write_bytes(output)
            return target
        except C2AError:
            raise
        except (OSError, ValueError, struct.error, OverflowError, zlib.error) as exc:
            raise _zip_error(f"Could not rewrite APK ZIP: {exc}") from exc


def rewrite_zip(
    src: str | Path,
    dst: str | Path,
    replacements: Mapping[str, tuple[bytes, str]],
    *,
    additions: Mapping[str, tuple[bytes, str]] | None = None,
    align: int = 4,
) -> Path:
    """Replace named APK entries and optionally append bundled app files."""
    archive = SurgicalZip(src)
    for name, (data, method) in replacements.items():
        archive.replace(name, data, method)
    for name, (data, method) in (additions or {}).items():
        archive.add(name, data, method)
    return archive.write(dst, align=align)
