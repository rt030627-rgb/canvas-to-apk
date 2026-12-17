from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
from pathlib import Path, PurePosixPath
from typing import Any

# Windows inbox libraries commonly used by the Rust/MSVC and WebView2 stacks.
# The CI runner also checks its System32 directory so newly used inbox DLLs do
# not need to be guessed here; API-set DLLs are virtual system contracts.
_SYSTEM_DLLS = frozenset(
    ["advapi32.dll", "bcrypt.dll", "bcryptprimitives.dll", "cfgmgr32.dll", "combase.dll", "comctl32.dll", "comdlg32.dll", "crypt32.dll", "cryptbase.dll", "cryptsp.dll", "d2d1.dll", "d3d11.dll", "d3d12.dll", "d3dcompiler_47.dll", "dcomp.dll", "dwrite.dll", "dwmapi.dll", "dxgi.dll", "gdi32.dll", "gdiplus.dll", "imm32.dll", "iphlpapi.dll", "kernel32.dll", "mpr.dll", "msvcp_win.dll", "msvcrt.dll", "normaliz.dll", "ntdll.dll", "ole32.dll", "oleacc.dll", "oleaut32.dll", "powrprof.dll", "propsys.dll", "psapi.dll", "rpcrt4.dll", "runtimeobject.dll", "sechost.dll", "secur32.dll", "setupapi.dll", "shell32.dll", "shcore.dll", "shlwapi.dll", "user32.dll", "userenv.dll", "usp10.dll", "ucrtbase.dll", "version.dll", "winhttp.dll", "winmm.dll", "winspool.drv", "wintrust.dll", "wldap32.dll", "windowscodecs.dll", "wininet.dll", "wtsapi32.dll", "ws2_32.dll", "uxtheme.dll", "dwmapi.dll", "msimg32.dll", "mswsock.dll", "dnsapi.dll", "ncrypt.dll", "ncryptsslp.dll", "oleacc.dll", "urlmon.dll", "win32u.dll", "windows.storage.dll", "cryptui.dll"]
)
_SYSTEM_PREFIXES = ("api-ms-win-", "ext-ms-win-")


class PEFormatError(ValueError):
    """The input is not a readable PE image with a valid import table."""


def _unpack(data: bytes, fmt: str, offset: int) -> tuple[Any, ...]:
    size = struct.calcsize(fmt)
    if offset < 0 or offset + size > len(data):
        raise PEFormatError("PE structure extends beyond the file")
    try:
        return struct.unpack_from(fmt, data, offset)
    except struct.error as exc:
        raise PEFormatError("PE structure is truncated") from exc


def _rva_to_offset(rva: int, sections: list[tuple[int, int, int, int]], headers_size: int) -> int:
    if rva < headers_size:
        return rva
    for virtual_address, virtual_size, raw_offset, raw_size in sections:
        span = max(virtual_size, raw_size)
        if virtual_address <= rva < virtual_address + span:
            delta = rva - virtual_address
            if delta >= raw_size:
                raise PEFormatError("PE RVA points to unbacked section data")
            return raw_offset + delta
    raise PEFormatError(f"PE RVA 0x{rva:x} is not mapped to a section")


def _read_c_string(data: bytes, offset: int) -> str:
    if offset < 0 or offset >= len(data):
        raise PEFormatError("PE import name points beyond the file")
    end = data.find(b"\0", offset, min(len(data), offset + 512))
    if end < 0:
        raise PEFormatError("PE import name is missing its terminator")
    try:
        value = data[offset:end].decode("ascii")
    except UnicodeDecodeError as exc:
        raise PEFormatError("PE import name is not ASCII") from exc
    if not value or "/" in value or "\\" in value:
        raise PEFormatError("PE import name is invalid")
    return value


def read_pe_imports(data: bytes) -> set[str]:
    """Return regular and delay-loaded DLL names from a PE32/PE32+ image."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise PEFormatError("file has no DOS/PE header")
    pe_offset = _unpack(data, "<I", 0x3C)[0]
    if _unpack(data, "<4s", pe_offset)[0] != b"PE\0\0":
        raise PEFormatError("file has an invalid PE signature")

    coff = pe_offset + 4
    section_count = _unpack(data, "<H", coff + 2)[0]
    optional_size = _unpack(data, "<H", coff + 16)[0]
    optional = coff + 20
    magic = _unpack(data, "<H", optional)[0]
    if magic == 0x20B:
        directory_offset = 112
        image_base = _unpack(data, "<Q", optional + 24)[0]
    elif magic == 0x10B:
        directory_offset = 96
        image_base = _unpack(data, "<I", optional + 28)[0]
    else:
        raise PEFormatError(f"unsupported PE optional-header magic 0x{magic:x}")
    if optional_size < directory_offset + 14 * 8:
        raise PEFormatError("PE optional header does not contain import directories")
    headers_size = _unpack(data, "<I", optional + 60)[0]

    section_table = optional + optional_size
    sections: list[tuple[int, int, int, int]] = []
    for index in range(section_count):
        entry = section_table + index * 40
        virtual_size = _unpack(data, "<I", entry + 8)[0]
        virtual_address = _unpack(data, "<I", entry + 12)[0]
        raw_size = _unpack(data, "<I", entry + 16)[0]
        raw_offset = _unpack(data, "<I", entry + 20)[0]
        sections.append((virtual_address, virtual_size, raw_offset, raw_size))

    def directory(index: int) -> tuple[int, int]:
        entry = optional + directory_offset + index * 8
        return _unpack(data, "<II", entry)

    imports: set[str] = set()
    import_rva, import_size = directory(1)
    if import_rva:
        table_offset = _rva_to_offset(import_rva, sections, headers_size)
        descriptor_count = import_size // 20 if import_size else 4096
        terminated = False
        for index in range(min(descriptor_count, 4096)):
            values = _unpack(data, "<IIIII", table_offset + index * 20)
            if not any(values):
                terminated = True
                break
            name_rva = values[3]
            name_offset = _rva_to_offset(name_rva, sections, headers_size)
            imports.add(_read_c_string(data, name_offset))
        if not terminated:
            raise PEFormatError("PE import descriptor table has no terminator")

    delay_rva, delay_size = directory(13)
    if delay_rva:
        table_offset = _rva_to_offset(delay_rva, sections, headers_size)
        descriptor_count = delay_size // 32 if delay_size else 4096
        terminated = False
        for index in range(min(descriptor_count, 4096)):
            attributes, name_value, *remaining = _unpack(data, "<IIIIIIII", table_offset + index * 32)
            if not any((attributes, name_value, *remaining)):
                terminated = True
                break
            name_rva = name_value if attributes & 1 else name_value - image_base
            if name_rva < 0:
                raise PEFormatError("PE delay-import name has an invalid VA")
            name_offset = _rva_to_offset(name_rva, sections, headers_size)
            imports.add(_read_c_string(data, name_offset))
        if not terminated:
            raise PEFormatError("PE delay-import descriptor table has no terminator")
    return imports


def _is_system_dll(name: str, system_directory: Path | None) -> bool:
    normalized = name.casefold()
    if normalized.startswith(_SYSTEM_PREFIXES) or normalized in _SYSTEM_DLLS:
        return True
    return system_directory is not None and (system_directory / name).is_file()


def _manifest_bundle(manifest_path: Path) -> tuple[Path, Path, set[str]]:
    root = manifest_path.parent.resolve(strict=True)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read manifest: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise TypeError("manifest must contain a files array")

    executable_name = manifest.get("executable")
    if not isinstance(executable_name, str):
        raise TypeError("manifest must declare its executable")
    executable_relative = PurePosixPath(executable_name)
    if executable_relative.is_absolute() or ".." in executable_relative.parts or not executable_relative.parts:
        raise ValueError("manifest executable path is unsafe")
    executable = root.joinpath(*executable_relative.parts)
    listed: set[str] = set()
    executable_listed = False
    for entry in manifest["files"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise TypeError("manifest contains an invalid file entry")
        relative = PurePosixPath(entry["path"])
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError(f"manifest file path is unsafe: {entry['path']}")
        candidate = root.joinpath(*relative.parts)
        if candidate.is_symlink() or not candidate.is_file():
            raise ValueError(f"manifest file is missing or is a symlink: {entry['path']}")
        raw = candidate.read_bytes()
        expected_hash = entry.get("sha256")
        if not isinstance(expected_hash, str) or hashlib.sha256(raw).hexdigest() != expected_hash.casefold():
            raise ValueError(f"manifest SHA-256 mismatch: {entry['path']}")
        expected_size = entry.get("size")
        if expected_size is not None and (not isinstance(expected_size, int) or isinstance(expected_size, bool) or len(raw) != expected_size):
            raise ValueError(f"manifest size mismatch: {entry['path']}")
        listed.add(relative.name.casefold())
        if relative == executable_relative:
            executable_listed = True
    if not executable_listed:
        raise ValueError("manifest executable is not listed in files")
    return root, executable, listed


def verify_bundle(executable_path: Path, manifest_path: Path, system_directory: Path | None = None) -> set[str]:
    """Verify manifest hashes/sizes and reject unbundled non-system imports."""
    _, manifest_executable, listed_names = _manifest_bundle(manifest_path)
    executable_path = executable_path.resolve(strict=True)
    if executable_path != manifest_executable.resolve(strict=True):
        raise ValueError("requested executable differs from the manifest executable")
    imports = read_pe_imports(executable_path.read_bytes())
    missing = sorted(
        name for name in imports if not _is_system_dll(name, system_directory) and name.casefold() not in listed_names
    )
    if missing:
        raise ValueError("unbundled non-system PE imports: " + ", ".join(missing))
    return imports


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PE DLL imports against a desktop template manifest.")
    parser.add_argument("--executable", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--system-directory", type=Path, default=None)
    args = parser.parse_args()
    system_directory = args.system_directory
    if system_directory is None and os.name == "nt" and os.environ.get("WINDIR"):
        system_directory = Path(os.environ["WINDIR"]) / "System32"
    try:
        imports = verify_bundle(args.executable, args.manifest, system_directory)
    except (OSError, TypeError, ValueError) as exc:
        print(f"PE dependency verification failed: {exc}", file=sys.stderr)
        return 1
    print(f"PE dependency verification passed: {args.executable}")
    print("Imports: " + ", ".join(sorted(imports, key=str.casefold)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
