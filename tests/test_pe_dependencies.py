from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from tools.verify_pe_dependencies import PEFormatError, read_pe_imports, verify_bundle


def _pe_image(imports: tuple[str, ...], delay_imports: tuple[str, ...] = ()) -> bytes:
    pe_offset = 0x80
    optional_offset = pe_offset + 4 + 20
    optional_size = 0xF0
    section_offset = optional_offset + optional_size
    raw_offset = 0x200
    import_descriptors = len(imports) + 1
    delay_table_delta = import_descriptors * 20
    delay_descriptors = len(delay_imports) + 1
    names_offset = raw_offset + delay_table_delta + delay_descriptors * 32
    image = bytearray(raw_offset + 0x400)
    image[:2] = b"MZ"
    struct.pack_into("<I", image, 0x3C, pe_offset)
    image[pe_offset : pe_offset + 4] = b"PE\0\0"
    coff = pe_offset + 4
    struct.pack_into("<H", image, coff + 2, 1)
    struct.pack_into("<H", image, coff + 16, optional_size)
    struct.pack_into("<H", image, optional_offset, 0x20B)
    struct.pack_into("<Q", image, optional_offset + 24, 0x140000000)
    struct.pack_into("<I", image, optional_offset + 60, raw_offset)
    struct.pack_into("<II", image, optional_offset + 112 + 8, 0x2000, import_descriptors * 20)
    if delay_imports:
        struct.pack_into(
            "<II",
            image,
            optional_offset + 112 + 13 * 8,
            0x2000 + delay_table_delta,
            delay_descriptors * 32,
        )

    image[section_offset : section_offset + 8] = b".rdata\0\0"
    struct.pack_into("<I", image, section_offset + 8, 0x400)
    struct.pack_into("<I", image, section_offset + 12, 0x2000)
    struct.pack_into("<I", image, section_offset + 16, 0x400)
    struct.pack_into("<I", image, section_offset + 20, raw_offset)

    cursor = names_offset
    for index, name in enumerate(imports):
        name_rva = 0x2000 + cursor - raw_offset
        struct.pack_into("<IIIII", image, raw_offset + index * 20, 0, 0, 0, name_rva, 0)
        encoded = name.encode("ascii") + b"\0"
        image[cursor : cursor + len(encoded)] = encoded
        cursor += len(encoded)
    for index, name in enumerate(delay_imports):
        descriptor_offset = raw_offset + delay_table_delta + index * 32
        name_rva = 0x2000 + cursor - raw_offset
        struct.pack_into("<IIIIIIII", image, descriptor_offset, 1, name_rva, 0, 0, 0, 0, 0, 0)
        encoded = name.encode("ascii") + b"\0"
        image[cursor : cursor + len(encoded)] = encoded
        cursor += len(encoded)
    return bytes(image)


def _write_manifest(root: Path, executable: bytes, extra_files: dict[str, bytes] | None = None) -> tuple[Path, Path]:
    extra_files = extra_files or {}
    executable_path = root / "c2a-desktop.exe"
    executable_path.write_bytes(executable)
    files = [
        {
            "path": executable_path.name,
            "sha256": hashlib.sha256(executable).hexdigest(),
            "size": len(executable),
            "executable": True,
        }
    ]
    for name, data in extra_files.items():
        (root / name).write_bytes(data)
        files.append({"path": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
    manifest_path = root / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "platform": "windows",
                "architecture": "x86_64",
                "executable": executable_path.name,
                "files": files,
            }
        ),
        encoding="utf-8",
    )
    return executable_path, manifest_path


def test_pe_import_parser_reads_normal_and_delay_load_tables() -> None:
    image = _pe_image(("KERNEL32.dll", "WebView2Loader.dll"), ("DelayedHelper.dll",))

    assert read_pe_imports(image) == {"KERNEL32.dll", "WebView2Loader.dll", "DelayedHelper.dll"}


def test_pe_import_parser_rejects_non_pe_input() -> None:
    with pytest.raises(PEFormatError, match="DOS/PE header"):
        read_pe_imports(b"not a Windows executable")


def test_unbundled_non_system_import_fails_even_when_manifest_hashes_match(tmp_path: Path) -> None:
    executable, manifest = _write_manifest(
        tmp_path,
        _pe_image(("KERNEL32.dll", "WebView2Loader.dll")),
    )

    with pytest.raises(ValueError, match="WebView2Loader.dll"):
        verify_bundle(executable, manifest)


def test_manifested_dll_dependency_is_verified_and_accepted(tmp_path: Path) -> None:
    loader = b"bundled WebView2 loader stub"
    executable, manifest = _write_manifest(
        tmp_path,
        _pe_image(("KERNEL32.dll", "WebView2Loader.dll")),
        {"WebView2Loader.dll": loader},
    )

    assert verify_bundle(executable, manifest) == {"KERNEL32.dll", "WebView2Loader.dll"}


def test_committed_windows_template_has_no_unbundled_non_system_imports() -> None:
    template = Path(__file__).resolve().parents[1] / "cli" / "c2a" / "desktop_templates" / "windows-x86_64"

    imports = verify_bundle(
        template / "c2a-desktop.exe",
        template / "manifest.json",
    )

    assert "WebView2Loader.dll" not in {name.casefold() for name in imports}
