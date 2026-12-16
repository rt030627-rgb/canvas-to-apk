from __future__ import annotations

import os
import random
import stat
import struct
import zipfile
from pathlib import Path

import pytest

import cli.c2a.project as project_module
from cli.c2a.errors import C2AError
from cli.c2a.project import (
    MAX_FILE_BYTES,
    MAX_PATH_LENGTH,
    MAX_TOTAL_BYTES,
    MAX_ZIP_BYTES,
    load_project,
    project_from_zip_bytes,
)


def zmake(path: Path, entries: list[tuple[str, bytes, int | None]]):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data, external_attr in entries:
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            if external_attr is not None:
                info.external_attr = external_attr
            zf.writestr(info, data)


def zmake_spoofed_sizes(path: Path, entries: list[tuple[str, int]], pattern: bytes) -> None:
    """Write real streamed payloads, then under-report their ZIP file sizes."""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        unit = pattern * max(1, (64 * 1024 + len(pattern) - 1) // len(pattern))
        for name, size in entries:
            remaining = size
            with zf.open(name, "w") as target:
                while remaining:
                    amount = min(remaining, len(unit))
                    target.write(unit[:amount])
                    remaining -= amount

    raw = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        cursor = zf.start_dir
        for info in infos:
            assert raw[info.header_offset : info.header_offset + 4] == b"PK\x03\x04"
            raw[info.header_offset + 22 : info.header_offset + 26] = struct.pack("<I", 1)
            while raw[cursor : cursor + 4] == b"PK\x01\x02":
                name_length, extra_length, comment_length = struct.unpack_from("<HHH", raw, cursor + 28)
                name_start = cursor + 46
                name = raw[name_start : name_start + name_length].decode("utf-8")
                if name == info.filename:
                    raw[cursor + 24 : cursor + 28] = struct.pack("<I", 1)
                    cursor += 46 + name_length + extra_length + comment_length
                    break
                cursor += 46 + name_length + extra_length + comment_length
            else:
                raise AssertionError(f"central directory entry not found: {info.filename}")
    path.write_bytes(raw)


def fails(path: Path, match: str | None = None):
    with pytest.raises(C2AError) as error:
        load_project(path)
    if match is not None:
        assert match in str(error.value)


def test_standalone_and_directory_entry_selection(tmp_path: Path):
    html = tmp_path / "index.html"
    html.write_bytes(b"<h1>ok</h1>")
    single = load_project(html)
    assert single.files == {"index.html": b"<h1>ok</h1>"}
    assert single.entry_path == "index.html"
    root = tmp_path / "app"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_bytes(b"index")
    (root / "assets" / "main.JS").write_bytes(b"js")
    result = load_project(root)
    assert result.html_paths == ["index.html"]
    assert result.recommended_entry == result.entry_path == "index.html"
    (root / "other.html").write_bytes(b"other")
    with pytest.raises(C2AError, match="explicit"):
        load_project(root)
    chosen = load_project(root, entry="other.html")
    assert chosen.entry_path == "other.html"
    assert load_project(root, allow_unselected=True).entry_path is None


def test_zip_matches_folder_and_rejects_bad_paths(tmp_path: Path):
    archive = tmp_path / "app.zip"
    zmake(archive, [("index.html", b"x", None), ("js/app.js", b"y", None)])
    result = load_project(archive)
    assert result.files == {"index.html": b"x", "js/app.js": b"y"}
    assert result.entry_path == "index.html"
    for bad in ("/index.html", "../index.html", "a/../index.html", "a\\b.html"):
        badzip = tmp_path / (str(abs(hash(bad))) + ".zip")
        zmake(badzip, [(bad, b"x", None)])
        fails(badzip)


def test_duplicate_unicode_and_case_paths_are_rejected(tmp_path: Path):
    archive = tmp_path / "dupe.zip"
    zmake(archive, [("café.html", b"a", None), ("cafe\u0301.html", b"b", None)])
    fails(archive, "Duplicate")
    archive = tmp_path / "case.zip"
    zmake(archive, [("A.html", b"a", None), ("a.HTML", b"b", None)])
    fails(archive, "Duplicate")


def test_symlinks_and_special_zip_entries_are_rejected(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.html"
    outside.write_bytes(b"outside")
    os.symlink(outside, root / "link.html")
    fails(root, "Symbolic")
    root_link = tmp_path / "root-link"
    os.symlink(root, root_link)
    fails(root_link, "Symbolic")
    archive = tmp_path / "link.zip"
    zmake(archive, [("link.html", b"target", (stat.S_IFLNK | 0o777) << 16)])
    fails(archive, "Symbolic")
    special = tmp_path / "special.zip"
    zmake(special, [("device", b"x", (stat.S_IFIFO | 0o644) << 16)])
    fails(special, "regular")


def test_zip_directory_names_are_validated(tmp_path: Path):
    archive = tmp_path / "bad-dir.zip"
    zmake(archive, [("../", b"", None)])
    fails(archive)


def test_file_count_depth_and_path_limits(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    for i in range(1001):
        (root / f"f{i}.txt").write_bytes(b"x")
    fails(root, "1000")
    exact_count = tmp_path / "exact-count"
    exact_count.mkdir()
    (exact_count / "index.html").write_bytes(b"<html></html>")
    for i in range(999):
        (exact_count / f"f{i}.txt").write_bytes(b"x")
    assert len(load_project(exact_count).files) == 1000
    exact_count_zip = tmp_path / "exact-count.zip"
    zmake(exact_count_zip, [("index.html", b"x", None)] + [(f"f{i}.txt", b"x", None) for i in range(999)])
    assert len(load_project(exact_count_zip).files) == 1000
    over_count_zip = tmp_path / "over-count.zip"
    zmake(over_count_zip, [("index.html", b"x", None)] + [(f"f{i}.txt", b"x", None) for i in range(1000)])
    fails(over_count_zip, "1000")
    exact_depth = tmp_path / "exact-depth"
    exact_path = exact_depth
    for i in range(10):
        exact_path /= f"d{i}"
    exact_path.mkdir(parents=True)
    (exact_depth / "index.html").write_bytes(b"<html></html>")
    (exact_path / "x.txt").write_bytes(b"x")
    assert "/".join(f"d{i}" for i in range(10)) + "/x.txt" in load_project(exact_depth).files
    exact_depth_zip = tmp_path / "exact-depth.zip"
    zmake(exact_depth_zip, [("index.html", b"x", None), ("/".join(f"d{i}" for i in range(10)) + "/x.txt", b"x", None)])
    assert len(load_project(exact_depth_zip).files) == 2
    deep = tmp_path / "deep"
    path = deep
    for i in range(11):
        path /= f"d{i}"
    path.mkdir(parents=True)
    (path / "x.txt").write_bytes(b"x")
    fails(deep, "nesting")
    over_depth_zip = tmp_path / "over-depth.zip"
    zmake(over_depth_zip, [("index.html", b"x", None), ("/".join(f"d{i}" for i in range(11)) + "/x.txt", b"x", None)])
    fails(over_depth_zip, "nesting")
    exact_longzip = tmp_path / "exact-long.zip"
    zmake(exact_longzip, [("index.html", b"x", None), (("a" * (MAX_PATH_LENGTH - len("/x.txt"))) + "/x.txt", b"x", None)])
    assert len(load_project(exact_longzip).files) == 2
    longzip = tmp_path / "long.zip"
    zmake(longzip, [("a" * (MAX_PATH_LENGTH + 1), b"x", None)])
    fails(longzip, "240")


def test_size_boundaries_for_files_and_archive(tmp_path: Path):
    okay = tmp_path / "okay.bin"
    okay.write_bytes(b"x" * MAX_FILE_BYTES)
    # A non-HTML standalone file is intentionally not a project input.
    fails(okay)
    root = tmp_path / "root"
    root.mkdir()
    (root / "index.html").write_bytes(b"x" * MAX_FILE_BYTES)
    assert len(load_project(root).files["index.html"]) == MAX_FILE_BYTES
    (root / "too.bin").write_bytes(b"x")
    # Total is now just over the per-file boundary only if a second file is added;
    # make a direct over-sized sparse file to avoid allocating another 30 MiB.
    too = tmp_path / "too"
    too.mkdir()
    with (too / "large.bin").open("wb") as fh:
        fh.truncate(MAX_FILE_BYTES + 1)
    fails(too, "30 MiB")


def test_total_size_and_zip_archive_boundaries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(project_module, "MAX_TOTAL_BYTES", 1024)
    folder = tmp_path / "total"
    folder.mkdir()
    (folder / "index.html").write_bytes(b"")
    (folder / "data.bin").write_bytes(b"x" * 1024)
    assert sum(map(len, load_project(folder).files.values())) == 1024
    (folder / "extra.bin").write_bytes(b"x")
    with pytest.raises(C2AError, match="100 MiB"):
        load_project(folder)

    archive = tmp_path / "small-at-limit.zip"
    zmake(archive, [("index.html", b"", None), ("data.bin", b"x" * 1024, None)])
    archive_bytes = archive.read_bytes()
    assert len(project_from_zip_bytes(archive_bytes).files["data.bin"]) == 1024
    over_archive = tmp_path / "over-total.zip"
    zmake(over_archive, [("index.html", b"", None), ("data.bin", b"x" * 1025, None)])
    with pytest.raises(C2AError, match="100 MiB"):
        project_from_zip_bytes(over_archive.read_bytes())
    assert MAX_ZIP_BYTES == 50 * 1024 * 1024
    monkeypatch.setattr(project_module, "MAX_TOTAL_BYTES", MAX_TOTAL_BYTES)
    monkeypatch.setattr(project_module, "MAX_ZIP_BYTES", len(archive_bytes))
    assert load_project(archive).entry_path == "index.html"
    monkeypatch.setattr(project_module, "MAX_ZIP_BYTES", len(archive_bytes) - 1)
    with pytest.raises(C2AError, match="50 MiB"):
        load_project(archive)


def test_zip_file_size_boundary_matches_the_shared_30_mib_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(project_module, "MAX_FILE_BYTES", 4)
    exact = tmp_path / "exact-file.zip"
    zmake(exact, [("index.html", b"1234", None)])
    assert load_project(exact).files["index.html"] == b"1234"
    over = tmp_path / "over-file.zip"
    zmake(over, [("index.html", b"12345", None)])
    fails(over, "30 MiB")


def test_zip_ratio_thresholds_and_small_exemption(tmp_path: Path):
    small = tmp_path / "small.zip"
    zmake(small, [("index.html", b"a" * (1024 * 1024), None)])
    assert load_project(small).entry_path == "index.html"
    over = tmp_path / "over-ratio.zip"
    zmake(over, [("index.html", b"a" * (1024 * 1024 + 1), None)])
    fails(over, "ratio")


def test_spoofed_zip_file_size_is_checked_against_streamed_bytes(tmp_path: Path):
    archive = tmp_path / "spoofed-file-size.zip"
    pattern = random.Random(7).randbytes(16 * 1024) + b"\0" * (48 * 1024)
    zmake_spoofed_sizes(archive, [("index.html", MAX_FILE_BYTES + 1)], pattern)
    fails(archive, "30 MiB")


def test_spoofed_zip_file_sizes_cannot_hide_total_unpacked_limit(tmp_path: Path):
    archive = tmp_path / "spoofed-total-size.zip"
    pattern = random.Random(7).randbytes(16 * 1024) + b"\0" * (48 * 1024)
    size = 26 * 1024 * 1024
    zmake_spoofed_sizes(
        archive,
        [("index.html", size), ("part-1.bin", size), ("part-2.bin", size), ("part-3.bin", size)],
        pattern,
    )
    fails(archive, "100 MiB")


def test_spoofed_zip_file_size_cannot_hide_actual_compression_ratio(tmp_path: Path):
    archive = tmp_path / "spoofed-ratio.zip"
    zmake_spoofed_sizes(archive, [("index.html", 1024 * 1024 + 1)], b"a")
    fails(archive, "ratio")


def test_compression_ratio_is_strict_at_the_100_to_1_boundary():
    exactly_100_to_1 = 100 * 1024 * 1024
    compressed = 1024 * 1024
    assert not project_module._ratio_exceeded(exactly_100_to_1, compressed)
    assert project_module._ratio_exceeded(exactly_100_to_1 + 1, compressed)
    assert not project_module._ratio_exceeded(1024 * 1024, 1)


def test_corrupt_and_encrypted_zip_rejected(tmp_path: Path):
    corrupt = tmp_path / "bad.zip"
    corrupt.write_bytes(b"not a zip")
    fails(corrupt, "ZIP")
    encrypted = tmp_path / "encrypted.zip"
    info = zipfile.ZipInfo("index.html")
    info.flag_bits |= 1
    with zipfile.ZipFile(encrypted, "w") as zf:
        zf.writestr(info, b"x")
    # zipfile may clear the flag when writing; force the central-directory flag.
    raw = bytearray(encrypted.read_bytes())
    for marker, flag_offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        offset = raw.find(marker)
        assert offset >= 0
        raw[offset + flag_offset] |= 1
    encrypted.write_bytes(raw)
    fails(encrypted)
