from __future__ import annotations

from pathlib import Path

import pytest
from c2a import profiles
from c2a.errors import C2AError
from c2a.web.server import _options_from_payload, create_app
from fastapi.testclient import TestClient

TOKEN = "p2-local-test-token"
BASE = "http://127.0.0.1:9000"


def _headers() -> dict[str, str]:
    return {"Host": "127.0.0.1:9000", "Authorization": f"Bearer {TOKEN}"}


def test_metadata_match_is_a_suggestion_and_ui_keeps_selection_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    profiles.create_profile("app.c2a.abcdefghij", "Manifest App")
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web")
    html = (
        '<html><head><title>Fallback Title</title>'
        '<link rel="manifest" href="data:application/manifest+json,%7B%22name%22%3A%22Manifest%20App%22%7D">'
        '</head><body></body></html>'
    )

    with TestClient(app, base_url=BASE) as client:
        response = client.post("/api/inspect", headers=_headers(), json={"html": html})
        assert response.status_code == 200
        result = response.json()
        assert result["metadata"]["name"] == "Manifest App"
        assert result["metadata"]["nameSource"] == "data URI manifest.name"
        assert result["profileSuggestions"] == [
            {"profile_id": profiles.list_profiles()[0]["profile_id"], "display_name": "Manifest App"}
        ]

        client.get(f"/?t={TOKEN}", follow_redirects=False)
        ui = client.get("/", headers={"Host": "127.0.0.1:9000"}).text
        assert '<select id="profileSelect"><option value="">Choose a profile — no automatic selection</option></select>' in ui
        assert "Suggested match: {name} · not selected" in ui
        assert "profileSelect.value=payload.profile.profile_id" in ui
        assert "selectedProfileId=profileSelect.value" in ui


def test_metadata_and_report_user_strings_use_text_nodes_not_html(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web")
    html = '<html><head><title>&lt;img src=x onerror=alert(1)&gt;</title></head></html>'

    with TestClient(app, base_url=BASE) as client:
        response = client.post("/api/inspect", headers=_headers(), json={"html": html})
        assert response.status_code == 200
        assert response.json()["metadata"]["title"] == "<img src=x onerror=alert(1)>"
        ui = client.get("/", headers={"Host": "127.0.0.1:9000"}).text
        assert "appNameInput.value=metadata.name||''" in ui
        assert "item.textContent=localizeTemplate('Suggested match: {name} · not selected'" in ui
        assert "strong.textContent=localize(label);item.append(strong,document.createTextNode(String(value)))" in ui
        assert "function reportCard(report)" in ui


def test_long_metadata_prefill_and_profile_suggestion_use_the_same_40_character_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    long_title = "A" * 55
    profiles.create_profile("app.c2a.abcdefghij", long_title[:40])
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web")

    with TestClient(app, base_url=BASE) as client:
        response = client.post(
            "/api/inspect",
            headers=_headers(),
            json={"html": f"<html><head><title>{long_title}</title></head><body>Hello</body></html>"},
        )

    assert response.status_code == 200
    metadata = response.json()["metadata"]
    assert metadata["name"] == long_title[:40]
    assert len(metadata["name"]) == 40
    assert metadata["nameSource"] == "HTML title"
    assert metadata["nameTruncated"] is True
    assert metadata["nameOriginalLength"] == 55
    assert any("55 characters" in warning and "truncated to 40" in warning for warning in metadata["warnings"])
    assert response.json()["profileSuggestions"] == [
        {"profile_id": profiles.list_profiles()[0]["profile_id"], "display_name": long_title[:40]}
    ]


def test_explicit_profile_option_keys_are_validated_and_forwarded() -> None:
    result = _options_from_payload({"safe": "pad", "explicit_option_keys": ["safe", "orientation"]})

    assert result["explicit_option_keys"] == frozenset({"safe", "orientation"})
    with pytest.raises(C2AError, match="Unsupported explicit profile options"):
        _options_from_payload({"explicit_option_keys": ["package"]})


def test_recovery_api_requires_confirmed_exact_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from c2a import state
    from c2a.keys.hkdf import ensure_keystore

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    package = "app.c2a.abcdefghij"
    state.save(package, {"name": "Recoverable App"})
    keystore = ensure_keystore(package)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web")

    with TestClient(app, base_url=BASE) as client:
        headers = _headers()
        listing = client.get("/api/profiles", headers=headers)
        assert listing.status_code == 200
        candidate = listing.json()["recoveryCandidates"][0]
        assert candidate["package_id"] == package
        assert candidate["cert_sha256"] == keystore.certificate_sha256

        denied = client.post(
            "/api/profiles/recover",
            headers=headers,
            json={"package_id": package, "display_name": "Recoverable App", "confirm": False},
        )
        assert denied.status_code == 422
        assert not profiles.registry_path().exists()

        recovered = client.post(
            "/api/profiles/recover",
            headers=headers,
            json={"package_id": package, "display_name": "Recoverable App", "confirm": True},
        )
        assert recovered.status_code == 200
        assert recovered.json()["profile"]["package_id"] == package
        assert recovered.json()["certificateSha256"] == keystore.certificate_sha256
