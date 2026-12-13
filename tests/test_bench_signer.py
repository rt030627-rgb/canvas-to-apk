from __future__ import annotations

import zipfile

from tools.bench_signer import _replacement_map


def test_replacement_map_deflates_launcher_icons_even_when_template_stores_them(tmp_path):
    template = tmp_path / "template.apk"
    unsigned = tmp_path / "unsigned.apk"
    icon_path = "res/mipmap-xxxhdpi-v4/ic_launcher.png"

    with zipfile.ZipFile(template, "w") as archive:
        archive.writestr(icon_path, b"old-icon", compress_type=zipfile.ZIP_STORED)
        archive.writestr("assets/index.html", b"old-html", compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(unsigned, "w") as archive:
        archive.writestr(icon_path, b"new-icon", compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("assets/index.html", b"new-html", compress_type=zipfile.ZIP_DEFLATED)

    replacements = _replacement_map(template, unsigned)

    assert replacements[icon_path] == (b"new-icon", "deflate")
    assert replacements["assets/index.html"] == (b"new-html", "deflate")
