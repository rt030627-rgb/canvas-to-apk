from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path

import pytest
from c2a.apk.align import verify_alignment
from c2a.apk.arsc import patch_splash_color
from c2a.apk.zipops import SurgicalZip
from c2a.errors import C2AError

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template" / "template.apk"
MANIFEST = ROOT / "template" / "manifest.json"
ALIGN_ID = 0xD935


def _icon_paths() -> list[str]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    contract = manifest["contract"]
    return contract["iconForeground"] + contract["iconBackground"] + contract["iconLegacy"]


def _extra_fields(extra: bytes) -> list[tuple[int, bytes]]:
    fields = []
    cursor = 0
    while cursor < len(extra):
        kind, length = struct.unpack_from("<HH", extra, cursor)
        end = cursor + 4 + length
        assert end <= len(extra)
        fields.append((kind, extra[cursor + 4 : end]))
        cursor = end
    return fields


def test_template_declares_all_fifteen_v4_icons_and_zip_contains_them() -> None:
    icons = _icon_paths()
    archive = SurgicalZip(TEMPLATE)
    assert len(icons) == 15
    assert len(set(icons)) == 15
    assert all("-v4/" in name for name in icons)
    assert all(archive.has(name) for name in icons)
    assert archive.has("assets/THIRD_PARTY_NOTICES.txt")
    assert archive.method("resources.arsc") == zipfile.ZIP_STORED
    assert len(archive.names()) == 920


def test_surgical_rewrite_preserves_order_payloads_and_stored_alignment(tmp_path: Path) -> None:
    source = SurgicalZip(TEMPLATE)
    original_order = source.names()
    untouched_name = "res/anim/abc_fade_in.xml"
    untouched_payload = source.raw_payload(untouched_name)
    dex_payload = source.raw_payload("classes.dex")
    old_index_html = source.read("assets/index.html")
    old_config = source.read("assets/c2a_config.json")
    arsc_patch = patch_splash_color(source.read("resources.arsc"), "#123456")
    assert arsc_patch.changed == 1
    assert not arsc_patch.warnings

    source.replace("assets/index.html", old_index_html + b"\n<!-- p1-4 -->", "deflate")
    source.replace("assets/c2a_config.json", old_config + b" ", "deflate")
    for icon in _icon_paths():
        source.replace(icon, source.read(icon), "stored")
    # The public replace API must force resources.arsc to STORED even when method is omitted.
    source.replace("resources.arsc", arsc_patch.data)
    output = source.write(tmp_path / "rewritten.apk")

    rewritten = SurgicalZip(output)
    assert rewritten.names() == original_order
    assert rewritten.method("resources.arsc") == zipfile.ZIP_STORED
    assert rewritten.raw_payload(untouched_name) == untouched_payload
    assert rewritten.raw_payload("classes.dex") == dex_payload
    assert rewritten.read("assets/index.html").endswith(b"<!-- p1-4 -->")
    assert rewritten.read("assets/c2a_config.json") == old_config + b" "
    assert rewritten.read("resources.arsc") == arsc_patch.data

    apk_bytes = output.read_bytes()
    with zipfile.ZipFile(TEMPLATE) as original_archive, zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
        assert archive.namelist() == list(original_order)
        original_info = original_archive.getinfo(untouched_name)
        rewritten_info = archive.getinfo(untouched_name)
        assert rewritten_info.header_offset != original_info.header_offset

        def raw_local_record(apk_path: Path, info: zipfile.ZipInfo) -> bytes:
            raw = apk_path.read_bytes()
            header = raw[info.header_offset : info.header_offset + 30]
            name_len, extra_len = struct.unpack_from("<HH", header, 26)
            data_end = info.header_offset + 30 + name_len + extra_len + info.compress_size
            return raw[info.header_offset:data_end]

        assert raw_local_record(TEMPLATE, original_info) == raw_local_record(output, rewritten_info)
        for info in archive.infolist():
            if info.compress_type != zipfile.ZIP_STORED:
                continue
            header = apk_bytes[info.header_offset : info.header_offset + 30]
            name_len, extra_len = struct.unpack_from("<HH", header, 26)
            data_offset = info.header_offset + 30 + name_len + extra_len
            assert data_offset % 4 == 0, info.filename
            local_extra = apk_bytes[info.header_offset + 30 + name_len : data_offset]
            local_align = [value for kind, value in _extra_fields(local_extra) if kind == ALIGN_ID]
            central_align = [value for kind, value in _extra_fields(info.extra) if kind == ALIGN_ID]
            assert local_align == central_align, info.filename
            assert len(local_align) <= 1


def test_external_zipalign_check_passes_for_rewritten_template(tmp_path: Path) -> None:
    source = SurgicalZip(TEMPLATE)
    # A preceding compressed payload changes length; all later STORED data must stay aligned.
    source.replace("assets/index.html", b"<html>alignment regression</html>", "deflate")
    output = source.write(tmp_path / "alignment.apk")
    try:
        detail = verify_alignment(output, align=4)
    except C2AError as exc:
        if exc.code == "E0001":
            pytest.skip("Android Build Tools zipalign을 찾지 못했습니다")
        raise
    assert "Verification successful" in detail


def test_missing_entry_fails_with_template_error() -> None:
    archive = SurgicalZip(TEMPLATE)
    with pytest.raises(C2AError) as error:
        archive.replace("assets/not-in-template.txt", b"data")
    assert error.value.code == "E0405"


def test_non_allowlisted_entry_cannot_be_replaced() -> None:
    archive = SurgicalZip(TEMPLATE)
    with pytest.raises(C2AError) as error:
        archive.replace("classes.dex", b"modified dex", "stored")
    assert error.value.code == "E0406"


@pytest.mark.parametrize(
    "entry",
    [
        "assets/app/index.html",
        "assets/c2a-offline-assets/resource.bin",
    ],
)
def test_add_accepts_only_allowlisted_regular_asset_files(entry: str, tmp_path: Path) -> None:
    archive = SurgicalZip(TEMPLATE)

    archive.add(entry, b"asset payload")

    output = archive.write(tmp_path / "added-asset.apk")
    with zipfile.ZipFile(output) as rewritten:
        assert rewritten.read(entry) == b"asset payload"


@pytest.mark.parametrize(
    "entry",
    [
        "assets/other/resource.bin",
        "assets/c2a-offline-assets/../app/escaped.bin",
        "assets/app/..\\escaped.bin",
        "assets/app//empty-segment.bin",
        "assets/app/./dot-segment.bin",
    ],
)
def test_add_rejects_unsafe_or_unlisted_asset_paths(entry: str) -> None:
    archive = SurgicalZip(TEMPLATE)

    with pytest.raises(C2AError, match="Unsafe project ZIP entry path") as error:
        archive.add(entry, b"asset payload")

    assert error.value.code == "E0406"


def test_add_rejects_case_insensitive_duplicate_offline_asset_paths() -> None:
    archive = SurgicalZip(TEMPLATE)
    archive.add("assets/c2a-offline-assets/Resource.bin", b"first")

    with pytest.raises(C2AError, match="Duplicate project ZIP entry") as error:
        archive.add("assets/c2a-offline-assets/resource.bin", b"second")

    assert error.value.code == "E0406"
