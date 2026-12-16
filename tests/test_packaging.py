from __future__ import annotations

import subprocess
import tarfile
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
