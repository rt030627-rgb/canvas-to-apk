from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from c2a import profiles, state
from c2a.errors import C2AError
from c2a.keys.hkdf import ensure_keystore


def _profile() -> dict[str, object]:
    return {
        "profile_id": "profile-one",
        "package_id": "app.c2a.abcdefghij",
        "display_name": "Example App",
        "options": {"orientation": "portrait", "bg": "#AABBCC", "no_backup": True},
    }


def test_registry_is_versioned_atomic_and_strict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))

    saved = profiles.save_profile(_profile())

    registry = profiles.registry_path()
    parsed = json.loads(registry.read_text(encoding="utf-8"))
    assert parsed == {"schemaVersion": 2, "profiles": [saved]}
    assert not list(registry.parent.glob(".registry.*.tmp"))
    if os.name != "nt":
        assert registry.stat().st_mode & 0o077 == 0

    registry.write_text('{"schemaVersion": 1, "profiles": [', encoding="utf-8")
    with pytest.raises(C2AError, match="damaged or unsupported"):
        profiles.list_profiles()
    with pytest.raises(C2AError, match="damaged or unsupported"):
        profiles.save_profile({**_profile(), "display_name": "Replacement"})
    assert registry.read_text(encoding="utf-8") == '{"schemaVersion": 1, "profiles": ['


def test_profile_directory_and_files_are_private(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    profiles.save_profile(_profile())
    sidecar = profiles.write_sidecar(tmp_path / "page.html", _profile())

    assert (profiles.profiles_dir().stat().st_mode & 0o777) == 0o700
    assert (profiles.registry_path().stat().st_mode & 0o777) == 0o600
    assert (sidecar.stat().st_mode & 0o777) == 0o600


def test_registry_atomic_write_orders_file_fsync_replace_and_directory_fsync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    events: list[str] = []
    original_replace = profiles.os.replace
    original_fsync = profiles.os.fsync

    def record_fsync(fd: int) -> None:
        events.append("directory-fsync" if os.fstat(fd).st_mode & 0o170000 == 0o040000 else "file-fsync")
        original_fsync(fd)

    def record_replace(source: Path, destination: Path) -> None:
        events.append("replace")
        original_replace(source, destination)

    monkeypatch.setattr(profiles.os, "fsync", record_fsync)
    monkeypatch.setattr(profiles.os, "replace", record_replace)
    profiles._write_registry([_profile()])

    assert events == ["file-fsync", "replace", "directory-fsync"]


def test_sidecar_atomic_write_orders_file_fsync_replace_and_directory_fsync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    original_replace = profiles.os.replace
    original_fsync = profiles.os.fsync

    def record_fsync(fd: int) -> None:
        events.append("directory-fsync" if os.fstat(fd).st_mode & 0o170000 == 0o040000 else "file-fsync")
        original_fsync(fd)

    def record_replace(source: Path, destination: Path) -> None:
        events.append("replace")
        original_replace(source, destination)

    monkeypatch.setattr(profiles.os, "fsync", record_fsync)
    monkeypatch.setattr(profiles.os, "replace", record_replace)
    profiles.write_sidecar(tmp_path / "page.html", _profile())

    assert events == ["file-fsync", "replace", "directory-fsync"]


def test_profile_registry_and_sidecar_writes_complete_when_directory_fsync_is_unsupported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    attempts: list[Path] = []
    monkeypatch.setattr(state, "_fsync_directory", lambda path: attempts.append(path) or False)

    profiles._write_registry([_profile()])
    sidecar = profiles.write_sidecar(tmp_path / "page.html", _profile())

    assert profiles.list_profiles() == [_profile()]
    assert profiles.read_sidecar(sidecar) == {"schemaVersion": 2, **_profile()}
    assert attempts == [profiles.profiles_dir(), sidecar.parent]


def test_registry_rejects_unknown_or_invalid_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))

    with pytest.raises(C2AError, match="unsupported or sensitive"):
        profiles.save_profile({**_profile(), "options": {"password": "never"}})
    with pytest.raises(C2AError, match="invalid value for build option orientation"):
        profiles.save_profile({**_profile(), "options": {"orientation": "sideways"}})
    with pytest.raises(C2AError, match="schemaVersion"):
        profiles.read_sidecar_from_value({**profiles.sidecar_for(_profile()), "schemaVersion": True})

    saved = profiles.save_profile({**_profile(), "options": {"keep_screen_on": True, "media_autoplay": False}})
    assert saved["options"] == {"keep_screen_on": True, "media_autoplay": False}
    with pytest.raises(C2AError, match="invalid value for build option keep_screen_on"):
        profiles.save_profile({**_profile(), "options": {"keep_screen_on": "true"}})


def test_v1_registry_and_sidecar_are_readable_and_migrate_losslessly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    profile = {
        **_profile(),
        "options": {
            "orientation": "landscape",
            "keep_screen_on": True,
            "media_autoplay": False,
        },
    }
    registry = profiles.registry_path()
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"schemaVersion": 1, "profiles": [profile]}), encoding="utf-8")

    assert profiles.list_profiles() == [profile]
    profiles.save_profile({**profile, "display_name": "Migrated App"})
    assert json.loads(registry.read_text(encoding="utf-8")) == {
        "schemaVersion": 2,
        "profiles": [{**profile, "display_name": "Migrated App"}],
    }

    html = tmp_path / "page.html"
    sidecar = profiles.sidecar_path(html)
    sidecar.write_text(json.dumps({"schemaVersion": 1, **profile}), encoding="utf-8")
    assert profiles.read_sidecar(sidecar) == {"schemaVersion": 2, **profile}
    profiles.write_sidecar(html, profile)
    assert json.loads(sidecar.read_text(encoding="utf-8")) == {"schemaVersion": 2, **profile}


def test_future_registry_schema_version_is_a_distinct_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    registry = profiles.registry_path()
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"schemaVersion": 3, "profiles": []}), encoding="utf-8")

    with pytest.raises(C2AError, match="unsupported future schema version 3"):
        profiles.list_profiles()


def test_future_sidecar_schema_version_is_a_distinct_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    sidecar = profiles.sidecar_path(tmp_path / "page.html")
    sidecar.write_text(json.dumps({**profiles.sidecar_for(_profile()), "schemaVersion": 3}), encoding="utf-8")

    with pytest.raises(C2AError, match="unsupported future schema version 3"):
        profiles.read_sidecar(sidecar)
    with pytest.raises(C2AError, match="unsupported future schema version 3"):
        profiles.read_sidecar_from_value(json.loads(sidecar.read_text(encoding="utf-8")))


def test_sidecar_contains_only_allowlisted_fields_and_never_overwrites_conflicts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    html = tmp_path / "page.html"
    original_html = "<html><title>Do not modify</title></html>"
    html.write_text(original_html, encoding="utf-8")
    profile = profiles.save_profile(_profile())

    sidecar = profiles.write_sidecar(html, profile)
    first_bytes = sidecar.read_bytes()
    payload = json.loads(first_bytes)
    assert sidecar == Path(f"{html}.c2a.json")
    assert set(payload) == {"schemaVersion", "profile_id", "package_id", "display_name", "options"}
    assert "password" not in sidecar.read_text(encoding="utf-8").casefold()
    assert "token" not in sidecar.read_text(encoding="utf-8").casefold()
    assert "private_key" not in sidecar.read_text(encoding="utf-8").casefold()
    assert html.read_text(encoding="utf-8") == original_html

    conflicting = {**profile, "display_name": "Different Name"}
    with pytest.raises(C2AError, match="was not overwritten"):
        profiles.write_sidecar(html, conflicting)
    assert sidecar.read_bytes() == first_bytes


def test_sidecar_import_is_seed_only_and_conflict_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    sidecar = profiles.sidecar_for(_profile())

    imported = profiles.import_sidecar(sidecar)
    assert imported["profile_id"] == "profile-one"
    assert profiles.list_profiles() == [imported]

    conflicting = {**sidecar, "options": {"orientation": "landscape"}}
    with pytest.raises(C2AError, match="conflicts with the local registry"):
        profiles.import_sidecar(conflicting)
    assert profiles.list_profiles() == [imported]


def test_recovery_candidate_requires_exact_state_certificate_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    package = "app.c2a.abcdefghij"
    state.save(package, {"name": "Recoverable App"})
    keystore = ensure_keystore(package)

    candidates = profiles.recovery_candidates()
    assert candidates == [
        {
            "package_id": package,
            "display_name": "Recoverable App",
            "cert_sha256": keystore.certificate_sha256,
        }
    ]

    state.save(package, {"name": "Recoverable App", "certSha256": "0" * 64})
    assert profiles.recovery_candidates() == []
