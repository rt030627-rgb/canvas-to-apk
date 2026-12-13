from pathlib import Path

from c2a.desktop_sidecar import default_c2a_home
from c2a.web.guide import guide_payload


def test_desktop_home_uses_local_appdata_on_windows() -> None:
    root = default_c2a_home("win32", {"LOCALAPPDATA": "/users/test/AppData/Local"}, Path("/users/test"))
    assert root == Path("/users/test/AppData/Local/c2a")


def test_desktop_home_uses_xdg_data_home_on_linux() -> None:
    root = default_c2a_home("linux", {"XDG_DATA_HOME": "/tmp/c2a-xdg"}, Path("/home/test"))
    assert root == Path("/tmp/c2a-xdg/c2a")


def test_desktop_home_ignores_relative_xdg_data_home() -> None:
    root = default_c2a_home("linux", {"XDG_DATA_HOME": "relative/path"}, Path("/home/test"))
    assert root == Path("/home/test/.local/share/c2a")


def test_guide_payload_keeps_serve_preview_default_port() -> None:
    payload = guide_payload(
        bind_host="127.0.0.1",
        port=8787,
        token="test-token",
        lan_addresses=set(),
        apk_metadata=None,
    )
    assert payload["connection"]["previewPort"] == 8788


def test_guide_payload_accepts_ephemeral_preview_port() -> None:
    payload = guide_payload(
        bind_host="127.0.0.1",
        port=49152,
        preview_port=49153,
        token="test-token",
        lan_addresses=set(),
        apk_metadata=None,
    )
    assert payload["connection"]["port"] == 49152
    assert payload["connection"]["previewPort"] == 49153
