from __future__ import annotations

from pathlib import Path

import pytest
from c2a import build as build_module
from c2a import profiles, state
from c2a.cli import _parser
from c2a.errors import C2AError
from c2a.keys.hkdf import ensure_keystore


def test_name_metadata_is_locked_once_and_title_change_preserves_package_and_cert(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    html = tmp_path / "app.html"
    html.write_text("<html><head><title>First App</title></head></html>", encoding="utf-8")

    first, first_metadata, _, _ = build_module._prepare_build_options(
        build_module.BuildOptions(input_path=str(html), fresh_package=True, write_sidecar=False)
    )
    first_profile = profiles.get_profile(first.profile_id or "")
    assert first_profile is not None
    package = first_profile["package_id"]
    first_keystore = ensure_keystore(package)

    html.write_text("<html><head><title>Changed Title</title></head></html>", encoding="utf-8")
    rebuilt, rebuilt_metadata, _, _ = build_module._prepare_build_options(
        build_module.BuildOptions(input_path=str(html), profile_id=first_profile["profile_id"], write_sidecar=False)
    )
    rebuilt_keystore = ensure_keystore(rebuilt.package)

    assert rebuilt.package == package
    assert rebuilt.profile_id == first.profile_id
    assert rebuilt.name == "First App"
    assert rebuilt_metadata["name"] == {"value": "First App", "source": "selected profile"}
    assert first_metadata["packageId"]["source"] == "Package ID derived from name — profile locked"
    assert rebuilt_keystore.certificate_sha256 == first_keystore.certificate_sha256
    assert state.cert_sha(package) == first_keystore.certificate_sha256
    assert len(profiles.list_profiles()) == 1


def test_explicit_rename_keeps_locked_package_and_certificate_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    html = tmp_path / "app.html"
    html.write_text("<title>Initial title</title>", encoding="utf-8")
    profile = profiles.create_profile("app.c2a.abcdefghij", "Initial title")
    initial_keystore = ensure_keystore(profile["package_id"])

    options, metadata, _, _ = build_module._prepare_build_options(
        build_module.BuildOptions(
            input_path=str(html),
            profile_id=profile["profile_id"],
            name="Renamed app",
            write_sidecar=False,
        )
    )

    renamed_profile = profiles.get_profile(profile["profile_id"])
    assert renamed_profile is not None
    renamed_keystore = ensure_keystore(options.package)
    assert options.package == profile["package_id"]
    assert renamed_profile["package_id"] == profile["package_id"]
    assert renamed_profile["display_name"] == "Renamed app"
    assert metadata["name"] == {"value": "Renamed app", "source": "explicit option"}
    assert renamed_keystore.certificate_sha256 == initial_keystore.certificate_sha256
    assert state.cert_sha(profile["package_id"]) == initial_keystore.certificate_sha256


def test_broken_registry_stops_build_before_profile_creation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    html = tmp_path / "app.html"
    html.write_text("<title>Will not create</title>", encoding="utf-8")
    profiles.registry_path().parent.mkdir(parents=True)
    profiles.registry_path().write_text("{", encoding="utf-8")

    with pytest.raises(C2AError, match="damaged or unsupported"):
        build_module._prepare_build_options(build_module.BuildOptions(input_path=str(html)))
    assert profiles.registry_path().read_text(encoding="utf-8") == "{"


def test_cli_name_is_optional() -> None:
    parsed = _parser().parse_args(["build", "app.html"])

    assert parsed.name is None
