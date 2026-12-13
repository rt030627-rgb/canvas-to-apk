import json
import stat
from types import SimpleNamespace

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
    assert state.load(a) == {"keyGeneration": 1}
    assert (state.state_dir() / f"{b}.json").exists()


def test_rotate_without_state_starts_at_generation_one_and_saves_before_key_delete(
    tmp_path, monkeypatch
):
    import pytest

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    pkg = "app.c2a.genone123456"
    key_path = state.keys_dir() / f"{pkg}.p12"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_bytes(b"existing-key")

    with monkeypatch.context() as patcher:
        patcher.setattr(state, "save", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("state write failed")))
        with pytest.raises(OSError, match="state write failed"):
            state.rotate_key(pkg)
        assert key_path.exists()

    assert state.rotate_key(pkg)
    assert state.load(pkg) == {"keyGeneration": 1}
    assert not key_path.exists()


def test_windows_icacls_verifies_sid_with_non_ascii_account_name(tmp_path, monkeypatch):
    target = tmp_path / "master.key"
    target.write_bytes(b"x" * 32)
    calls = []
    current_sid = "S-1-5-21-100-200-300-1001"

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        if len(calls) == 1:
            return SimpleNamespace(returncode=0, stdout=f'"DOMAIN\\한글 사용자","{current_sid}"\n', stderr="")
        if len(calls) == 2:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout=f"{target} DOMAIN\\한글 사용자:(R,W)\n", stderr="")

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={"USERNAME": "wrong-display-name"}))
    monkeypatch.setattr(state.subprocess, "run", fake_run)
    monkeypatch.setattr(state, "_account_sid", lambda account: current_sid if account == "DOMAIN\\한글 사용자" else None)
    assert state.protect_private_file(target)
    assert calls[0][0] == ["whoami", "/user", "/fo", "csv", "/nh"]
    assert calls[0][1]["encoding"] == "oem"
    assert calls[1][0] == ["icacls", str(target), "/inheritance:r", "/grant:r", f"*{current_sid}:(R,W)"]
    assert calls[1][1]["check"] is False
    assert calls[1][1]["encoding"] == "oem"
    assert calls[1][1]["errors"] == "replace"
    assert calls[2][0] == ["icacls", str(target)]
    assert calls[2][1]["encoding"] == "oem"


def test_windows_icacls_path_prefix_comparison_ignores_case(tmp_path, monkeypatch):
    target = tmp_path / "master.key"
    target.write_bytes(b"x" * 32)
    calls = 0
    current_sid = "S-1-5-21-100-200-300-1001"

    def fake_run(_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return SimpleNamespace(returncode=0, stdout=f'"DOMAIN\\test-user","{current_sid}"\n', stderr="")
        if calls == 2:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=f"{str(target).swapcase()} DOMAIN\\test-user:(R,W)\n",
            stderr="",
        )

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={"USERNAME": "test-user"}))
    monkeypatch.setattr(state.subprocess, "run", fake_run)
    monkeypatch.setattr(state, "_account_sid", lambda account: current_sid if account == "DOMAIN\\test-user" else None)
    assert state.protect_private_file(target)


def test_windows_icacls_rejects_unexpected_acl_entries(tmp_path, monkeypatch):
    from types import SimpleNamespace

    target = tmp_path / "master.key"
    target.write_bytes(b"x" * 32)
    calls = 0
    current_sid = "S-1-5-21-100-200-300-1001"

    def fake_run(args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return SimpleNamespace(returncode=0, stdout=f'"DOMAIN\\test-user","{current_sid}"\n', stderr="")
        if calls == 2:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=f"{target}\n    DOMAIN\\test-user:(R,W)\n    Everyone:(R)\n",
            stderr="",
        )

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={"USERNAME": "test-user"}))
    monkeypatch.setattr(state.subprocess, "run", fake_run)
    monkeypatch.setattr(state, "_account_sid", lambda account: current_sid if account == "DOMAIN\\test-user" else "S-1-1-0")
    assert not state.protect_private_file(target)


def test_windows_icacls_rejects_same_name_with_different_sid(tmp_path, monkeypatch):
    from types import SimpleNamespace

    target = tmp_path / "master.key"
    target.write_bytes(b"x" * 32)
    calls = 0
    current_sid = "S-1-5-21-100-200-300-1001"

    def fake_run(_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return SimpleNamespace(returncode=0, stdout=f'"DOMAIN\\한글 사용자","{current_sid}"\n', stderr="")
        if calls == 2:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout=f"{target}\n    DOMAIN\\한글 사용자:(R,W)\n", stderr="")

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={}))
    monkeypatch.setattr(state.subprocess, "run", fake_run)
    monkeypatch.setattr(state, "_account_sid", lambda _account: "S-1-5-21-999-888-777-1001")
    assert not state.protect_private_file(target)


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


def test_forget_and_rotate_wait_for_the_same_package_lock(tmp_path, monkeypatch):
    import multiprocessing
    import time

    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    pkg = "app.c2a.lock1234567"
    state.save(pkg, {"name": "locked", "versionCode": 1})
    state.keys_dir().mkdir(parents=True, exist_ok=True)
    (state.keys_dir() / f"{pkg}.p12").write_bytes(b"key")
    ctx = multiprocessing.get_context("fork")
    entered = ctx.Event()
    release = ctx.Event()

    def hold_lock():
        with state.package_lock(pkg):
            entered.set()
            release.wait(5)

    holder = ctx.Process(target=hold_lock)
    holder.start()
    assert entered.wait(5)
    operation = ctx.Process(target=state.forget, args=(pkg,))
    operation.start()
    time.sleep(0.15)
    assert operation.is_alive()
    release.set()
    operation.join(5)
    holder.join(5)
    assert operation.exitcode == 0
    assert holder.exitcode == 0
    assert not (state.state_dir() / f"{pkg}.json").exists()

    state.save(pkg, {"name": "locked", "versionCode": 1})
    (state.keys_dir() / f"{pkg}.p12").write_bytes(b"key")
    entered.clear()
    release.clear()
    holder = ctx.Process(target=hold_lock)
    holder.start()
    assert entered.wait(5)
    operation = ctx.Process(target=state.rotate_key, args=(pkg,))
    operation.start()
    time.sleep(0.15)
    assert operation.is_alive()
    release.set()
    operation.join(5)
    holder.join(5)
    assert operation.exitcode == 0
    assert holder.exitcode == 0
    assert not (state.keys_dir() / f"{pkg}.p12").exists()
    assert state.load(pkg)["keyGeneration"] == 1
