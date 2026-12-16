from __future__ import annotations

import re
import subprocess
import tarfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_third_party_notices_are_in_wheel_and_sdist(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    expected_notice = (ROOT / "THIRD_PARTY_NOTICES.md").read_bytes()
    subprocess.run(
        ["uv", "build", "--wheel", "--sdist", "--out-dir", str(out)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    wheel = next(out.glob("*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        notice_name = next(name for name in names if name.endswith(".dist-info/licenses/THIRD_PARTY_NOTICES.md"))
        metadata_name = next(name for name in names if name.endswith(".dist-info/METADATA"))
        assert archive.read(notice_name) == expected_notice
        assert "License-File: THIRD_PARTY_NOTICES.md" in archive.read(metadata_name).decode("utf-8")

    sdist = next(out.glob("*.tar.gz"))
    with tarfile.open(sdist, "r:gz") as archive:
        notice_member = next(member for member in archive.getmembers() if member.name.endswith("/THIRD_PARTY_NOTICES.md"))
        extracted_notice = archive.extractfile(notice_member)
        assert extracted_notice is not None
        with extracted_notice:
            assert extracted_notice.read() == expected_notice


def test_android_template_apks_contain_the_canonical_third_party_notice() -> None:
    expected_notice = (ROOT / "shell" / "app" / "src" / "main" / "assets" / "THIRD_PARTY_NOTICES.txt").read_bytes()
    assert expected_notice.strip()
    for apk in (ROOT / "template" / "template.apk", ROOT / "cli" / "c2a" / "templates" / "template.apk"):
        with zipfile.ZipFile(apk) as archive:
            assert archive.read("assets/THIRD_PARTY_NOTICES.txt") == expected_notice


def test_python_runtime_and_web_lock_closure_is_in_third_party_notices() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    packages = {package["name"]: package for package in lock["package"]}
    root_package = packages["c2a"]
    pending = {
        dependency["name"]
        for dependency in root_package.get("dependencies", [])
    }
    pending.update(
        dependency["name"]
        for dependency in root_package.get("optional-dependencies", {}).get("web", [])
    )
    closure: set[str] = set()
    while pending:
        name = pending.pop()
        if name == "c2a" or name in closure:
            continue
        closure.add(name)
        package = packages[name]
        pending.update(dependency["name"] for dependency in package.get("dependencies", []))

    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    python_section = notices.split("## Python dependencies", 1)[1].split("## Node desktop distribution", 1)[0]
    listed = {
        re.sub(r"[-_.]+", "-", name).lower()
        for name in re.findall(r"^\| `([^`]+)` \|", python_section, flags=re.MULTILINE)
    }
    expected = {re.sub(r"[-_.]+", "-", name).lower() for name in closure}
    assert expected <= listed
