from __future__ import annotations

import json
from pathlib import Path

import pytest
from c2a import build as build_module
from c2a import cli as cli_module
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


def test_prepare_build_options_keeps_package_and_salt_monkeypatch_seam(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    html = tmp_path / "app.html"
    html.write_text("<title>Monkeypatched identity</title>", encoding="utf-8")
    expected_package = "app.c2a.seamtest01"
    monkeypatch.setattr(build_module, "_package_and_salt", lambda _options: (expected_package, "beef"))

    options, metadata, _, _ = build_module._prepare_build_options(
        build_module.BuildOptions(input_path=str(html))
    )

    assert options.package == expected_package
    assert metadata["packageId"]["value"] == expected_package


def test_cli_name_is_optional() -> None:
    parsed = _parser().parse_args(["build", "app.html"])

    assert parsed.name is None


def test_first_build_truncates_long_title_and_reports_it_without_registry_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    title = "A" * 60
    html = tmp_path / "long-title.html"
    html.write_text(f"<html><head><title>{title}</title></head><body>Hello</body></html>", encoding="utf-8")

    result = build_module.build_apk(
        build_module.BuildOptions(input_path=str(html), dry_run=True, write_sidecar=True, out=str(tmp_path / "out"))
    )

    name = result.report["metadata"]["name"]
    assert result.apk_path is None
    assert name == {"value": title[:40], "source": "HTML title", "truncated": True, "originalLength": 60}
    assert len(name["value"]) == 40
    assert any(warning["code"] == "METADATA_NAME_TRUNCATED" for warning in result.report["warnings"])
    assert any("60 characters" in notice and "truncated to 40" in notice for notice in result.notices)
    assert not profiles.registry_path().exists()
    assert not profiles.sidecar_path(html).exists()


def test_first_build_persists_truncated_title_in_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    title = "B" * 41
    html = tmp_path / "persisted-long-title.html"
    html.write_text(f"<html><head><title>{title}</title></head><body>Hello</body></html>", encoding="utf-8")

    options, metadata, _, _ = build_module._prepare_build_options(
        build_module.BuildOptions(input_path=str(html))
    )
    profile = profiles.get_profile(options.profile_id or "")

    assert profile is not None
    assert profile["display_name"] == title[:40]
    assert metadata["name"] == {
        "value": title[:40],
        "source": "HTML title",
        "truncated": True,
        "originalLength": 41,
    }


def test_cli_does_not_auto_select_a_single_matching_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    html = tmp_path / "existing.html"
    html.write_text("<html><head><title>Existing App</title></head><body>Existing</body></html>", encoding="utf-8")
    profile = profiles.create_profile("app.c2a.abcdefghij", "Existing App")

    exit_code = cli_module.main(
        ["build", str(html), "--dry-run", "--out", str(tmp_path / "out")]
    )

    error = capsys.readouterr().err
    assert exit_code != 0
    assert profile["profile_id"] in error
    assert "--profile PROFILE_ID" in error
    assert "--fresh-package" in error
    assert len(profiles.list_profiles()) == 1


def test_cli_collects_explicit_option_keys_from_supplied_flags() -> None:
    parser = _parser()

    assert cli_module._explicit_profile_option_keys(
        parser,
        ["build", "app.html", "--safe", "pad", "--orientation=auto"],
    ) == frozenset({"safe", "orientation"})

    assert cli_module._explicit_profile_option_keys(
        parser,
        ["build", "app.html", "--no-keep-screen-on", "--media-autoplay"],
    ) == frozenset({"keep_screen_on", "media_autoplay"})


def test_explicit_false_reselects_saved_true_profile_option(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    profile = profiles.create_profile("app.c2a.abcdefghij", "P4 App", {"keep_screen_on": True, "media_autoplay": True})
    options = build_module._apply_profile_options(
        build_module.BuildOptions(
            input_path="app.html",
            profile_id=profile["profile_id"],
            keep_screen_on=False,
            media_autoplay=False,
            explicit_option_keys=frozenset({"keep_screen_on", "media_autoplay"}),
        ),
        profile,
    )
    assert options.keep_screen_on is False
    assert options.media_autoplay is False


def test_explicit_default_option_and_profile_metadata_sources_are_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    html = tmp_path / "profiled.html"
    html.write_text("<title>Profiled App</title>", encoding="utf-8")
    profile = profiles.create_profile(
        "app.c2a.abcdefghij",
        "Profiled App",
        {"safe": "immersive", "bg": "#123456", "orientation": "landscape"},
    )

    options, metadata, _, _ = build_module._prepare_build_options(
        build_module.BuildOptions(
            input_path=str(html),
            profile_id=profile["profile_id"],
            safe="pad",
            explicit_option_keys=frozenset({"safe"}),
        )
    )

    assert options.safe == "pad"
    assert metadata["themeColor"] == {"value": "#123456", "source": "selected profile"}
    assert metadata["orientation"] == {"value": "landscape", "source": "selected profile"}


def test_explicit_package_cannot_override_sidecar_conflicts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    html = tmp_path / "sidecar-only.html"
    html.write_text("<title>Sidecar App</title>", encoding="utf-8")
    sidecar = profiles.sidecar_for(
        {
            "profile_id": "sidecar-profile",
            "package_id": "app.c2a.klmnopqrst",
            "display_name": "Sidecar App",
            "options": {},
        }
    )
    sidecar_path = profiles.sidecar_path(html)
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
    original_sidecar = sidecar_path.read_bytes()

    with pytest.raises(C2AError, match="requested package conflicts"):
        build_module._prepare_build_options(
            build_module.BuildOptions(
                input_path=str(html), package="app.c2a.uvwxyzabcd", dry_run=True
            )
        )
    assert sidecar_path.read_bytes() == original_sidecar
    assert not profiles.registry_path().exists()

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "registry-home"))
    registry_profile = profiles.create_profile("app.c2a.abcdefghij", "Registry App")
    conflicting_html = tmp_path / "registry-conflict.html"
    conflicting_html.write_text("<title>Sidecar App</title>", encoding="utf-8")
    registry_sidecar = profiles.sidecar_for(
        {
            "profile_id": "another-profile",
            "package_id": "app.c2a.klmnopqrst",
            "display_name": "Sidecar App",
            "options": {},
        }
    )
    registry_sidecar_path = profiles.sidecar_path(conflicting_html)
    registry_sidecar_path.write_text(json.dumps(registry_sidecar), encoding="utf-8")
    original_registry = profiles.registry_path().read_bytes()
    original_registry_sidecar = registry_sidecar_path.read_bytes()

    with pytest.raises(C2AError, match="requested package conflicts"):
        build_module._prepare_build_options(
            build_module.BuildOptions(
                input_path=str(conflicting_html), package=registry_profile["package_id"], dry_run=True
            )
        )
    assert profiles.registry_path().read_bytes() == original_registry
    assert registry_sidecar_path.read_bytes() == original_registry_sidecar


def test_dry_run_sidecar_recovery_never_creates_or_imports_registry_on_disk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    html = tmp_path / "recover.html"
    html.write_text("<title>Sidecar App</title>", encoding="utf-8")
    sidecar = profiles.sidecar_for(
        {
            "profile_id": "sidecar-profile-1",
            "package_id": "app.c2a.abcdefghij",
            "display_name": "Sidecar App",
            "options": {"safe": "immersive"},
        }
    )
    sidecar_path = profiles.sidecar_path(html)
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
    original_sidecar = sidecar_path.read_bytes()

    options, _, _, sidecar_target = build_module._prepare_build_options(
        build_module.BuildOptions(input_path=str(html), dry_run=True, write_sidecar=True)
    )

    assert options.profile_id == "sidecar-profile-1"
    assert options.package == "app.c2a.abcdefghij"
    assert options.safe == "immersive"
    assert sidecar_target is None
    assert not profiles.registry_path().exists()
    assert not profiles.profiles_dir().exists()
    assert sidecar_path.read_bytes() == original_sidecar
