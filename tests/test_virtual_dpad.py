from __future__ import annotations

from pathlib import Path

import pytest
from c2a import build as build_module
from c2a import profiles
from c2a.cli import _parser
from c2a.errors import C2AError
from c2a.patch import PatchOptions, patch_html
from c2a.web.server import _options_from_payload, create_app
from fastapi.testclient import TestClient

KEYBOARD_ONLY_HTML = (
    '<html><body><div id="game" tabindex="0"></div><script>'
    'document.getElementById("game");'
    'addEventListener("keydown",e=>{game.textContent=e.key})'
    '</script></body></html>'
)


def test_virtual_dpad_config_defaults_off_and_preserves_schema_two() -> None:
    html = "<!doctype html><html><head></head><body>App</body></html>"

    default = patch_html(html, PatchOptions(build_id="b_default", built_at="2026-12-16T00:00:00Z"))
    enabled = patch_html(
        html,
        PatchOptions(virtual_dpad=True, build_id="b_enabled", built_at="2026-12-16T00:00:00Z"),
    )

    assert default.config["schema"] == enabled.config["schema"] == 2
    assert default.config["virtualDpad"] is False
    assert enabled.config["virtualDpad"] is True


def test_virtual_dpad_cli_switches_are_boolean_and_default_off() -> None:
    parser = _parser()

    assert parser.parse_args(["build", "index.html"]).virtual_dpad is False
    assert parser.parse_args(["build", "index.html", "--virtual-dpad"]).virtual_dpad is True
    assert parser.parse_args(["build", "index.html", "--no-virtual-dpad"]).virtual_dpad is False


def test_virtual_dpad_profile_round_trip_and_explicit_cli_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    profile = profiles.create_profile(
        "app.c2a.vdpdprof01",
        "D-pad App",
        {"virtual_dpad": True},
    )
    assert profiles.sidecar_for(profile)["options"]["virtual_dpad"] is True

    restored = build_module._apply_profile_options(
        build_module.BuildOptions(input_path="index.html"), profile
    )
    explicit_off = build_module._apply_profile_options(
        build_module.BuildOptions(
            input_path="index.html",
            virtual_dpad=False,
            explicit_option_keys=frozenset({"virtual_dpad"}),
        ),
        profile,
    )

    assert restored.virtual_dpad is True
    assert explicit_off.virtual_dpad is False


def test_virtual_dpad_web_option_requires_a_boolean() -> None:
    assert _options_from_payload({"virtual_dpad": True}) == {"virtual_dpad": True}
    assert _options_from_payload({"virtual_dpad": False}) == {"virtual_dpad": False}
    with pytest.raises(C2AError, match="virtual_dpad must be a boolean"):
        _options_from_payload({"virtual_dpad": "true"})


def test_preflight_suggests_virtual_dpad_only_for_keyboard_only_html(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    app = create_app(
        host="127.0.0.1",
        port=9000,
        token="vdpd-api-test-token",
        storage_root=tmp_path / "web",
    )
    headers = {
        "Host": "127.0.0.1:9000",
        "Authorization": "Bearer vdpd-api-test-token",
    }

    with TestClient(app, base_url="http://127.0.0.1:9000") as client:
        detected = client.post("/api/inspect", headers=headers, json={"html": KEYBOARD_ONLY_HTML})
        ordinary = client.post(
            "/api/inspect",
            headers=headers,
            json={"html": "<html><body>Touch or read this page</body></html>"},
        )

    assert detected.status_code == ordinary.status_code == 200
    assert any(item["code"] == "KEYBOARD_ONLY" for item in detected.json()["warnings"])
    assert detected.json()["virtualDpadSuggestion"] is True
    assert ordinary.json()["virtualDpadSuggestion"] is False
