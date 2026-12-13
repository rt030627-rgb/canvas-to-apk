from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest
from c2a.apk.axml import (
    ANDROID_NS,
    NO_INDEX,
    SORTED_FLAG,
    UTF8_FLAG,
    BinaryXml,
    decode_mutf8_entry,
    encode_mutf8_entry,
    patch_manifest,
    read_manifest_values,
)
from c2a.apk.manifest import patch as patch_manifest_values
from c2a.apk.manifest import validate_app_name, validate_package
from c2a.errors import C2AError

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template" / "template.apk"


def _manifest_bytes() -> bytes:
    with zipfile.ZipFile(TEMPLATE) as archive:
        return archive.read("AndroidManifest.xml")


def _attrs(document: BinaryXml, element: str, name: str):
    return [
        attr
        for attr in document.attributes()
        if attr.element == element and attr.name == name and attr.namespace == ANDROID_NS
    ]


def _rebuild(document: BinaryXml) -> bytes:
    body = b"".join(chunk.data for chunk in document.chunks)
    header = bytearray(document.original_header)
    struct.pack_into("<I", header, 4, len(header) + len(body))
    return bytes(header) + body


def test_template_manifest_patch_updates_values_and_both_provider_authorities() -> None:
    original = _manifest_bytes()
    before = BinaryXml(original)
    old_count = len(before.attributes())

    patched = patch_manifest(
        original,
        package="app.c2a.a123456789",
        name="한국어 앱 😀",
        version_code=23,
        version_name="2.3",
        orientation="portrait",
        allow_backup=False,
    )
    values = read_manifest_values(patched)

    assert values["package"] == "app.c2a.a123456789"
    assert values["label"] == "한국어 앱 😀"
    assert values["versionCode"] == 23
    assert values["versionName"] == "2.3"
    assert values["screenOrientation"] == 1
    assert values["allowBackup"] is False
    assert values["authorities"] == [
        "app.c2a.a123456789.c2a.fileprovider",
        "app.c2a.a123456789.androidx-startup",
    ]
    assert len(BinaryXml(patched).attributes()) == old_count


def test_package_patch_rebases_permission_and_uses_permission_names():
    package = "app.c2a.a123456789"
    patched = patch_manifest_values(_manifest_bytes(), package=package)
    document = BinaryXml(patched)
    permission_nodes = [
        (attr.element, document.get_attribute(attr))
        for attr in document.attributes()
        if attr.element in {"permission", "uses-permission"}
        and attr.name == "name"
        and attr.namespace == ANDROID_NS
    ]
    dynamic_permission = package + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"

    assert ("permission", dynamic_permission) in permission_nodes
    assert ("uses-permission", dynamic_permission) in permission_nodes
    assert all(not value.startswith("app.c2a.k3f9x2m8q1.") for _, value in permission_nodes)
    assert "app.c2a.a123456789.androidx-startup" in read_manifest_values(patched)["authorities"]


def test_no_collateral_string_change() -> None:
    original = _manifest_bytes()
    before = BinaryXml(original)
    package_attr = next(attr for attr in before.attributes() if attr.element == "manifest" and attr.name == "package")
    authority_attrs = _attrs(before, "provider", "authorities")
    permission_attrs = [
        attr
        for attr in before.attributes()
        if attr.element in {"permission", "uses-permission"}
        and attr.name == "name"
        and attr.namespace == ANDROID_NS
    ]
    mutable_indices: set[int] = set()
    for attr in [package_attr, *authority_attrs, *permission_attrs]:
        raw = before.chunks[attr.chunk_index].data
        for offset in (attr.offset + 8, attr.offset + 16):
            index = struct.unpack_from("<I", raw, offset)[0]
            if index != NO_INDEX:
                mutable_indices.add(index)

    patched = BinaryXml(patch_manifest(original, package="app.c2a.b123456789"))
    assert patched.pool.values[patched.pool.values.index("app.c2a.b123456789")] == "app.c2a.b123456789"
    assert "app.c2a.k3f9x2m8q1.MainActivity" in patched.pool.values
    assert "C2A App" in patched.pool.values
    assert "1.0" in patched.pool.values
    for index, old_entry in enumerate(before.pool.entries):
        if index not in mutable_indices:
            assert patched.pool.entries[index] == old_entry


def test_shared_string_reference_isolated_and_sorted_flag_cleared() -> None:
    document = BinaryXml(_manifest_bytes())
    label_attr = _attrs(document, "application", "label")[0]
    version_attr = next(
        attr
        for attr in document.attributes()
        if attr.element == "manifest" and attr.name == "versionName" and attr.namespace == ANDROID_NS
    )
    shared_index = struct.unpack_from("<I", document.chunks[label_attr.chunk_index].data, label_attr.offset + 16)[0]
    raw = bytearray(document.chunks[version_attr.chunk_index].data)
    struct.pack_into("<I", raw, version_attr.offset + 8, shared_index)
    struct.pack_into("<I", raw, version_attr.offset + 16, shared_index)
    document.chunks[version_attr.chunk_index] = type(document.chunks[version_attr.chunk_index])(
        document.chunks[version_attr.chunk_index].kind, bytes(raw)
    )
    pool_raw = bytearray(document.chunks[document.pool_index].data)
    pool_flags = struct.unpack_from("<I", pool_raw, 16)[0] | SORTED_FLAG
    struct.pack_into("<I", pool_raw, 16, pool_flags)
    document.chunks[document.pool_index] = type(document.chunks[document.pool_index])(
        document.chunks[document.pool_index].kind, bytes(pool_raw)
    )
    synthetic = _rebuild(document)
    before_count = len(document.pool.values)
    before_sorted = bool(pool_flags & SORTED_FLAG)

    patched = patch_manifest(synthetic, name="New Label")
    values = read_manifest_values(patched)
    after = BinaryXml(patched)

    assert values["label"] == "New Label"
    assert values["versionName"] == "C2A App"
    assert len(after.pool.values) == before_count + 1
    assert after.pool.flags & UTF8_FLAG == document.pool.flags & UTF8_FLAG
    assert before_sorted is True
    assert not (after.pool.flags & SORTED_FLAG)


def test_mutf8_roundtrip_handles_korean_emoji_nul_and_long_string() -> None:
    for text in ("한글", "이모지😀", "가" * 40, "NUL\0값"):
        encoded = encode_mutf8_entry(text)
        decoded, end = decode_mutf8_entry(encoded)
        assert decoded == text
        assert end == len(encoded)
    assert b"\xc0\x80" in encode_mutf8_entry("NUL\0값")


def test_version_code_raw_value_is_cleared_and_unspecified_is_signed() -> None:
    patched = patch_manifest(_manifest_bytes(), version_code=29, orientation="unspecified")
    document = BinaryXml(patched)
    values = read_manifest_values(patched)
    version = next(attr for attr in document.attributes() if attr.element == "manifest" and attr.name == "versionCode")
    assert version.raw_index == NO_INDEX
    assert values["versionCode"] == 29
    assert values["screenOrientation"] == -1


def test_direct_binary_xml_patch_preserves_extended_file_header() -> None:
    original = _manifest_bytes()
    extended = bytearray(original[:8] + b"EXT!" + original[8:])
    struct.pack_into("<H", extended, 2, 12)
    struct.pack_into("<I", extended, 4, len(extended))

    patched = BinaryXml(bytes(extended)).patch(name="X")

    assert struct.unpack_from("<H", patched, 2)[0] == 12
    assert patched[8:12] == b"EXT!"
    assert struct.unpack_from("<I", patched, 4)[0] == len(patched)
    assert read_manifest_values(patched)["label"] == "X"


def test_missing_version_name_attribute_fails_closed() -> None:
    document = BinaryXml(_manifest_bytes())
    version = next(attr for attr in document.attributes() if attr.element == "manifest" and attr.name == "versionName")
    replacement_name = document.pool.values.index("package")
    raw = bytearray(document.chunks[version.chunk_index].data)
    struct.pack_into("<I", raw, version.offset + 4, replacement_name)
    document.chunks[version.chunk_index] = type(document.chunks[version.chunk_index])(
        document.chunks[version.chunk_index].kind, bytes(raw)
    )
    with pytest.raises(C2AError) as error:
        patch_manifest(_rebuild(document), version_name="3.0")
    assert error.value.code == "E0402"


@pytest.mark.parametrize("suffix", ["a123456789", "b000000001", "z9a8b7c6d5", "q1w2e3r4t5"])
def test_valid_fixed_length_packages(suffix: str) -> None:
    package = "app.c2a." + suffix
    assert len(package) == 18
    assert validate_package(package) == package
    assert read_manifest_values(patch_manifest(_manifest_bytes(), package=package))["package"] == package


@pytest.mark.parametrize("package", ["app.c2a.a12345678", "app.c2a.a1234567890", "app.c2a.1123456789", "com.example.app"])
def test_invalid_package_uses_e0109(package: str) -> None:
    with pytest.raises(C2AError) as error:
        validate_package(package)
    assert error.value.code == "E0109"


@pytest.mark.parametrize("name", ["", "a" * 41, "line\nbreak", "nul\0name"])
def test_invalid_app_name_rejected(name: str) -> None:
    with pytest.raises(C2AError) as error:
        validate_app_name(name)
    assert error.value.code == "E0108"


def test_documented_screen_orientation_values_only() -> None:
    with pytest.raises(C2AError) as error:
        patch_manifest(_manifest_bytes(), orientation=42)
    assert error.value.code == "E0108"


def test_patching_shared_attribute_value_does_not_overwrite_attr_name_or_namespace() -> None:
    document = BinaryXml(_manifest_bytes())
    label = _attrs(document, "application", "label")[0]
    raw = bytearray(document.chunks[label.chunk_index].data)
    name_index = struct.unpack_from("<I", raw, label.offset + 4)[0]
    struct.pack_into("<I", raw, label.offset + 16, name_index)
    document.chunks[label.chunk_index] = type(document.chunks[label.chunk_index])(
        document.chunks[label.chunk_index].kind, bytes(raw)
    )
    patched = patch_manifest(_rebuild(document), name="Shared-safe label")
    after = BinaryXml(patched)
    label_after = _attrs(after, "application", "label")[0]
    assert label_after.name == "label"
    assert label_after.namespace == ANDROID_NS
    assert after.get_attribute(label_after) == "Shared-safe label"
