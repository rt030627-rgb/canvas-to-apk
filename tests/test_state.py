import json
import stat

from c2a import state


def test_master_key_is_0600_and_stable(tmp_path, monkeypatch):
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    first = state.master_key()
    second = state.master_key()
    key_path = home / "master.key"
    assert len(first) == 32
    assert second == first
    assert stat.S_IMODE(key_path.stat().st_mode) == 0o600
    assert key_path.stat().st_size == 32


def test_corrupt_state_recovers_from_backup(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    pkg = "app.c2a.alpha1234567"
    state.save(pkg, {"name": "before", "versionCode": 3})
    state.save(pkg, {"name": "current", "versionCode": 4})
    path = state.state_dir() / f"{pkg}.json"
    backup = path.with_name(path.name + ".bak")
    assert json.loads(backup.read_text(encoding="utf-8"))["versionCode"] == 3
    path.write_text('{"name":', encoding="utf-8")
    assert state.load(pkg) == {"name": "before", "versionCode": 3}
    assert json.loads(path.read_text(encoding="utf-8"))["versionCode"] == 3


def test_package_states_are_isolated_and_bump_does_not_touch_other_file(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    first = "app.c2a.alpha1234567"
    second = "app.c2a.bravo1234567"
    state.save(first, {"name": "Alpha", "versionCode": 1})
    state.save(second, {"name": "Bravo", "versionCode": 4})
    second_path = state.state_dir() / f"{second}.json"
    before = second_path.stat().st_mtime_ns
    assert state.bump(first, "Alpha updated") == 2
    assert state.load(first)["versionCode"] == 2
    assert second_path.stat().st_mtime_ns == before
    assert state.list_pkgs() == [first, second]


def test_legacy_state_is_split_and_source_preserved_as_migrated(tmp_path, monkeypatch):
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    legacy = {
        "schemaVersion": 0,
        "packages": {
            "app.c2a.alpha1234567": {"name": "Alpha", "versionCode": 7},
            "app.c2a.bravo1234567": {"name": "Bravo", "versionCode": 2},
        },
    }
    legacy_path = home / "state.json"
    legacy_path.parent.mkdir(parents=True)
    legacy_path.write_text(json.dumps(legacy), encoding="utf-8")

    assert state.load("app.c2a.alpha1234567")["versionCode"] == 7
    migrated = home / "state.json.migrated"
    assert migrated.exists()
    assert json.loads(migrated.read_text(encoding="utf-8")) == legacy
    assert state.load("app.c2a.bravo1234567")["versionCode"] == 2


def test_forget_and_rotate_only_affect_requested_package(tmp_path, monkeypatch):
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    a, b = "app.c2a.alpha1234567", "app.c2a.bravo1234567"
    state.save(a, {"name": "A", "versionCode": 1, "certSha256": "abc"})
    state.save(b, {"name": "B", "versionCode": 1})
    state.keys_dir().mkdir(parents=True, exist_ok=True)
    (state.keys_dir() / f"{a}.p12").write_bytes(b"test-key")
    (state.keys_dir() / f"{b}.p12").write_bytes(b"other-key")
    assert state.rotate_key(a)
    assert not (state.keys_dir() / f"{a}.p12").exists()
    assert (state.keys_dir() / f"{b}.p12").exists()
    assert state.cert_sha(a) is None
    assert state.forget(a)
    assert not (state.state_dir() / f"{a}.json").exists()
    assert (state.state_dir() / f"{b}.json").exists()


def test_windows_icacls_grants_read_write_in_one_argument(tmp_path, monkeypatch):
    from types import SimpleNamespace

    target = tmp_path / "master.key"
    target.write_bytes(b"x" * 32)
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={"USERNAME": "test-user"}))
    monkeypatch.setattr(state.subprocess, "run", fake_run)
    assert state.protect_private_file(target)
    assert calls[0][0] == ["icacls", str(target), "/inheritance:r", "/grant:r", "test-user:(R,W)"]
    assert calls[0][1]["check"] is False


def test_forget_removes_only_state_not_signing_key(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    pkg = "app.c2a.keepkey1234"
    state.save(pkg, {"name": "Keep key", "versionCode": 1})
    state.keys_dir().mkdir(parents=True, exist_ok=True)
    key_path = state.keys_dir() / f"{pkg}.p12"
    key_path.write_bytes(b"persistent signing key")
    assert state.forget(pkg)
    assert not (state.state_dir() / f"{pkg}.json").exists()
    assert not (state.state_dir() / f"{pkg}.json.bak").exists()
    assert key_path.read_bytes() == b"persistent signing key"


def test_c2a_home_inside_repository_is_rejected_without_creating_state(tmp_path, monkeypatch):
    import pytest
    from c2a.errors import C2AError
    from c2a.paths import repo_root

    forbidden = repo_root() / ".c2a"
    assert not forbidden.exists()
    monkeypatch.setenv("C2A_HOME", str(forbidden))
    with pytest.raises(C2AError, match="C2A_HOME은 저장소 내부에 둘 수 없습니다"):
        state.home_dir()
    assert not forbidden.exists()
