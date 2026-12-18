import ctypes
import errno
import json
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from c2a import state


def test_private_layout_and_files_have_owner_only_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    state.save("app.c2a.private1234", {"versionCode": 1})
    state.master_key()
    with state.package_lock("private"):
        pass

    for directory in (state.home_dir(), state.state_dir(), state.keys_dir(), state.home_dir() / "locks"):
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    for path in state.home_dir().rglob("*"):
        if path.is_file():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_state_atomic_write_orders_file_fsync_replace_and_directory_fsync(tmp_path, monkeypatch):
    target = tmp_path / "state" / "value.json"
    events = []
    original_replace = state.os.replace
    original_fsync = state.os.fsync

    def record_fsync(fd):
        events.append("directory-fsync" if stat.S_ISDIR(state.os.fstat(fd).st_mode) else "file-fsync")
        return original_fsync(fd)

    def record_replace(source, destination):
        events.append("replace")
        return original_replace(source, destination)

    monkeypatch.setattr(state.os, "fsync", record_fsync)
    monkeypatch.setattr(state.os, "replace", record_replace)
    state._atomic_bytes(target, b"state")

    assert events == ["file-fsync", "replace", "directory-fsync"]


def test_directory_fsync_explicitly_ignores_only_unsupported_platform_error(tmp_path, monkeypatch):
    def unsupported(_fd):
        raise OSError(errno.EINVAL, "directory fsync unsupported")

    monkeypatch.setattr(state.os, "fsync", unsupported)
    assert state._fsync_directory(tmp_path) is False


def test_directory_fsync_ignores_each_explicitly_unsupported_error(tmp_path, monkeypatch):
    for error_number in state._UNSUPPORTED_DIRECTORY_FSYNC_ERRNOS:
        def unsupported(_fd, error_number=error_number):
            raise OSError(error_number, "directory fsync unsupported")

        monkeypatch.setattr(state.os, "fsync", unsupported)
        assert state._fsync_directory(tmp_path) is False


def test_state_atomic_write_completes_when_directory_fsync_is_unsupported(tmp_path, monkeypatch):
    target = tmp_path / "state" / "value.json"
    attempted = []
    monkeypatch.setattr(state, "_fsync_directory", lambda path: attempted.append(path) or False)

    state._atomic_bytes(target, b"saved despite unsupported directory fsync")

    assert target.read_bytes() == b"saved despite unsupported directory fsync"
    assert attempted == [target.parent]


def test_windows_directory_fsync_is_not_claimed_or_attempted(tmp_path, monkeypatch):
    monkeypatch.setattr(state.os, "name", "nt")
    fsync_called = False

    def fail_if_called(_fd):
        nonlocal fsync_called
        fsync_called = True
        raise AssertionError("Windows directory fsync must not be attempted")

    monkeypatch.setattr(state.os, "fsync", fail_if_called)
    assert state._fsync_directory(tmp_path) is False
    assert not fsync_called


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


def test_master_key_first_creation_is_atomic_for_concurrent_callers(tmp_path, monkeypatch):
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    key_path = home / "master.key"
    generation_started = threading.Event()
    release_generation = threading.Event()
    original_urandom = state.os.urandom

    def blocked_urandom(size):
        generation_started.set()
        assert release_generation.wait(5)
        return original_urandom(size)

    monkeypatch.setattr(state.os, "urandom", blocked_urandom)
    caller_count = 8
    ready = threading.Barrier(caller_count)

    def get_key():
        ready.wait(5)
        return state.master_key()

    with ThreadPoolExecutor(max_workers=caller_count) as executor:
        futures = [executor.submit(get_key) for _ in range(caller_count)]
        assert generation_started.wait(5)
        assert not key_path.exists()
        assert list(home.glob(".master.key.*.tmp")) == []
        release_generation.set()
        keys = [future.result(timeout=5) for future in futures]

    assert all(key == keys[0] for key in keys)
    assert len(keys[0]) == 32
    assert key_path.read_bytes() == keys[0]
    assert key_path.stat().st_size == 32
    assert list(home.glob(".master.key.*.tmp")) == []


def test_language_setting_is_atomic_and_defaults_to_english(tmp_path, monkeypatch):
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    assert state.read_language_setting() == "en"
    state.write_language_setting("ko")
    path = home / "language"
    assert path.read_text(encoding="utf-8") == "ko\n"
    assert state.read_language_setting() == "ko"
    assert list(home.glob(".language.*.tmp")) == []


def test_ui_scale_setting_is_atomic_and_defaults_to_100(tmp_path, monkeypatch):
    import pytest

    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    assert state.read_ui_scale_setting() == 100
    state.write_ui_scale_setting(75)
    path = home / "ui-scale"
    assert path.read_text(encoding="ascii") == "75\n"
    assert state.read_ui_scale_setting() == 75
    assert list(home.glob(".ui-scale.*.tmp")) == []
    path.write_text("60\n", encoding="ascii")
    assert state.read_ui_scale_setting() == 100
    with pytest.raises(ValueError, match="scale must be 50, 75, or 100"):
        state.write_ui_scale_setting(60)


def test_language_setting_rejects_unsupported_value_and_bad_file_falls_back(tmp_path, monkeypatch):
    import pytest

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    with pytest.raises(ValueError, match="language must be 'en' or 'ko'"):
        state.write_language_setting("fr")
    path = tmp_path / "c2a-home" / "language"
    path.parent.mkdir(parents=True)
    path.write_text("fr\n", encoding="utf-8")
    assert state.read_language_setting() == "en"


def test_windows_command_encoding_uses_oem_even_in_python_utf8_mode(monkeypatch):
    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt"))
    monkeypatch.setenv("PYTHONUTF8", "1")
    monkeypatch.setattr(state, "codecs", SimpleNamespace(lookup=lambda _name: object()))
    assert state._command_encoding() == "oem"


def test_windows_command_encoding_falls_back_when_oem_codec_is_unavailable(monkeypatch):
    def lookup(_name):
        raise LookupError("OEM codec is unavailable")

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(state, "codecs", SimpleNamespace(lookup=lookup))
    monkeypatch.setattr(state.locale, "getpreferredencoding", lambda _do_setlocale: "cp949")
    assert state._command_encoding() == "cp949"


def test_command_encoding_falls_back_to_utf8_when_preferred_encoding_is_empty(monkeypatch):
    monkeypatch.setattr(state, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(state.locale, "getpreferredencoding", lambda _do_setlocale: "")
    assert state._command_encoding() == "utf-8"


def test_command_encoding_falls_back_to_utf8_when_preferred_encoding_is_none(monkeypatch):
    monkeypatch.setattr(state, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(state.locale, "getpreferredencoding", lambda _do_setlocale: None)
    assert state._command_encoding() == "utf-8"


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


def _install_fake_win32_acl(
    monkeypatch,
    *,
    ace_type=state._ACCESS_ALLOWED_ACE_TYPE,
    ace_flags=0,
    ace_mask=state._WINDOWS_RW_ACL_MASK,
    ace_count=1,
    actual_sid="S-1-5-21-100-200-300-1001",
    owner_sid="S-1-5-21-100-200-300-1001",
    dacl_pointer=0x1111,
    get_acl_info_result=1,
    get_ace_result=1,
    security_status=0,
    last_error=0,
):
    """Install Win32 API fakes that return one in-memory ACE and capture cleanup calls."""

    class FakeFunction:
        def __init__(self, implementation):
            self.implementation = implementation
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            return self.implementation(*args)

    ace_bytes = (ctypes.c_ubyte * 20)()
    ace = state._ACCESS_ALLOWED_ACE.from_buffer(ace_bytes)
    ace.AceType = ace_type
    ace.AceFlags = ace_flags
    ace.AceSize = 20
    ace.Mask = ace_mask
    free_calls = []
    sid_buffers = []
    converted_addresses = []
    security_information = []
    owner_sid_buffer = ctypes.create_unicode_buffer(owner_sid)
    owner_sid_address = ctypes.addressof(owner_sid_buffer)
    ace_sid_address = ctypes.addressof(ace_bytes) + 8

    def set_pointer(argument, value):
        ctypes.cast(argument, ctypes.POINTER(ctypes.c_void_p)).contents.value = value

    def get_security(_path, _object_type, security_info, owner_pointer, _group, dacl, descriptor):
        security_information.append(security_info)
        set_pointer(owner_pointer, owner_sid_address)
        set_pointer(dacl, dacl_pointer)
        set_pointer(descriptor, 0x2222)
        return security_status

    def get_acl_information(_dacl, information, _size, _info_class):
        ctypes.cast(information, ctypes.POINTER(state._ACL_SIZE_INFORMATION)).contents.AceCount = ace_count
        return get_acl_info_result

    def get_ace(_dacl, _index, ace_pointer):
        set_pointer(ace_pointer, ctypes.addressof(ace_bytes))
        return get_ace_result

    def convert_sid(_sid, sid_string):
        address = ctypes.cast(_sid, ctypes.c_void_p).value
        converted_addresses.append(address)
        if address == owner_sid_address:
            converted_sid = owner_sid
        elif address == ace_sid_address:
            converted_sid = actual_sid
        else:
            return 0
        buffer = ctypes.create_unicode_buffer(converted_sid)
        sid_buffers.append(buffer)
        set_pointer(sid_string, ctypes.addressof(buffer))
        return 1

    def local_free(pointer):
        free_calls.append(ctypes.cast(pointer, ctypes.c_void_p).value)

    advapi32 = SimpleNamespace(
        GetNamedSecurityInfoW=FakeFunction(get_security),
        GetAclInformation=FakeFunction(get_acl_information),
        GetAce=FakeFunction(get_ace),
        ConvertSidToStringSidW=FakeFunction(convert_sid),
    )
    kernel32 = SimpleNamespace(LocalFree=FakeFunction(local_free))
    monkeypatch.setattr(
        state.ctypes,
        "WinDLL",
        lambda name, **_kwargs: advapi32 if name == "advapi32" else kernel32,
        raising=False,
    )
    monkeypatch.setattr(state.ctypes, "get_last_error", lambda: last_error, raising=False)
    return SimpleNamespace(
        advapi32=advapi32,
        kernel32=kernel32,
        free_calls=free_calls,
        sid_buffers=sid_buffers,
        converted_addresses=converted_addresses,
        security_information=security_information,
        owner_sid_address=owner_sid_address,
        ace_sid_address=ace_sid_address,
    )


def test_windows_dacl_accepts_one_allowed_ace_for_current_sid_and_sets_win32_signatures(
    tmp_path, monkeypatch
):
    target = tmp_path / "master.key"
    fake = _install_fake_win32_acl(monkeypatch)

    assert state._verify_windows_file_dacl(target, "S-1-5-21-100-200-300-1001")
    assert fake.advapi32.GetNamedSecurityInfoW.argtypes[0] is ctypes.c_wchar_p
    assert fake.advapi32.GetNamedSecurityInfoW.argtypes[-1] == ctypes.POINTER(ctypes.c_void_p)
    assert fake.advapi32.GetNamedSecurityInfoW.restype is ctypes.c_uint32
    assert fake.security_information == [
        state._DACL_SECURITY_INFORMATION | state._OWNER_SECURITY_INFORMATION
    ]
    assert fake.converted_addresses == [fake.owner_sid_address, fake.ace_sid_address]
    assert fake.advapi32.GetAclInformation.restype is ctypes.c_int
    assert fake.advapi32.GetAce.restype is ctypes.c_int
    assert fake.advapi32.ConvertSidToStringSidW.argtypes[-1] == ctypes.POINTER(ctypes.c_wchar_p)
    assert fake.advapi32.ConvertSidToStringSidW.restype is ctypes.c_int
    assert fake.kernel32.LocalFree.argtypes == [ctypes.c_void_p]
    assert fake.kernel32.LocalFree.restype is ctypes.c_void_p
    assert len(fake.free_calls) == 3


def test_windows_dacl_rejects_access_denied_ace(tmp_path, monkeypatch, capfd):
    fake = _install_fake_win32_acl(monkeypatch, ace_type=1)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    assert "AceType=1" in capfd.readouterr().err
    assert len(fake.free_calls) == 2
    assert fake.free_calls[-1] == 0x2222


def test_windows_dacl_quiet_suppresses_warnings(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, ace_type=1)

    assert not state._verify_windows_file_dacl(
        tmp_path / "master.key", "S-1-5-21-100-200-300-1001", quiet=True
    )
    assert capfd.readouterr().err == ""


def test_windows_dacl_rejects_inherited_ace(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, ace_flags=0x10)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    assert "ACE has an inheritance flag" in capfd.readouterr().err


def test_windows_dacl_rejects_multiple_aces_and_logs_count(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, ace_count=2)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    assert "AceCount=2" in capfd.readouterr().err


def test_windows_dacl_rejects_zero_aces(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, ace_count=0)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    assert "AceCount=0" in capfd.readouterr().err


def test_windows_dacl_rejects_null_dacl(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, dacl_pointer=0)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    assert "No DACL" in capfd.readouterr().err


def test_windows_dacl_rejects_file_owned_by_a_different_sid(tmp_path, monkeypatch, capfd):
    fake = _install_fake_win32_acl(monkeypatch, owner_sid="S-1-5-21-999-888-777-1001")

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    error = capfd.readouterr().err
    assert "file owner SID mismatch" in error
    assert "expected=S-1-5-21-100-200-300-1001" in error
    assert "actual=S-1-5-21-999-888-777-1001" in error
    assert fake.converted_addresses == [fake.owner_sid_address]


def test_windows_dacl_accepts_administrators_owner_and_attempts_repair_once(tmp_path, monkeypatch):
    current_sid = "S-1-5-21-100-200-300-1001"
    _install_fake_win32_acl(monkeypatch, owner_sid=state._BUILTIN_ADMINISTRATORS_SID)
    monkeypatch.setattr(state, "codecs", SimpleNamespace(lookup=lambda _name: object()))
    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt"))
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(state.subprocess, "run", fake_run)

    assert state._verify_windows_file_dacl(tmp_path / "signing.p12", current_sid)
    assert len(calls) == 1
    assert calls[0][0] == ["icacls", str(tmp_path / "signing.p12"), "/setowner", f"*{current_sid}"]
    assert calls[0][1]["encoding"] == "oem"
    assert calls[0][1]["errors"] == "replace"


def test_windows_dacl_falls_back_after_administrators_owner_repair_fails(
    tmp_path, monkeypatch, capfd
):
    current_sid = "S-1-5-21-100-200-300-1001"
    fake = _install_fake_win32_acl(monkeypatch, owner_sid=state._BUILTIN_ADMINISTRATORS_SID)
    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt"))
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=5, stdout="", stderr="Access is denied.")

    monkeypatch.setattr(state.subprocess, "run", fake_run)

    assert state._verify_windows_file_dacl(tmp_path / "signing.p12", current_sid)
    assert len(calls) == 1
    assert "owner repair from BUILTIN\\Administrators failed" in capfd.readouterr().err
    assert len(fake.security_information) == 2


def test_windows_dacl_rejects_excess_write_dac_permission(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, ace_mask=state._WINDOWS_RW_ACL_MASK | state._WRITE_DAC)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    error = capfd.readouterr().err
    assert "ACL mask 0x" in error
    assert "WRITE_DAC" in error


def test_windows_dacl_rejects_excess_write_owner_permission(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, ace_mask=state._WINDOWS_RW_ACL_MASK | state._WRITE_OWNER)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    error = capfd.readouterr().err
    assert "ACL mask 0x" in error
    assert "WRITE_OWNER" in error


def test_windows_dacl_rejects_different_sid_and_logs_both_values(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, actual_sid="S-1-5-21-999-888-777-1001")

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    error = capfd.readouterr().err
    assert "ACE SID mismatch" in error
    assert "expected=S-1-5-21-100-200-300-1001" in error
    assert "actual=S-1-5-21-999-888-777-1001" in error


def test_windows_dacl_logs_get_acl_information_last_error(tmp_path, monkeypatch, capfd):
    _install_fake_win32_acl(monkeypatch, get_acl_info_result=0, last_error=1234)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    error = capfd.readouterr().err
    assert "GetAclInformation failed" in error
    assert "GetLastError=1234" in error


def test_windows_dacl_logs_security_api_return_code_without_stale_last_error(
    tmp_path, monkeypatch, capfd
):
    _install_fake_win32_acl(monkeypatch, security_status=5, last_error=1234)

    assert not state._verify_windows_file_dacl(tmp_path / "master.key", "S-1-5-21-100-200-300-1001")
    error = capfd.readouterr().err
    assert "GetNamedSecurityInfoW failed: Return code=5" in error
    assert "GetLastError=1234" not in error


def test_windows_protect_private_file_skips_icacls_for_already_restricted_file(
    tmp_path, monkeypatch
):
    target = tmp_path / "existing.p12"
    current_sid = "S-1-5-21-100-200-300-1001"
    verification_calls = []
    icacls_calls = []

    def verify(path, sid, *, quiet=False):
        verification_calls.append((path, sid, quiet))
        return path == target and sid == current_sid and quiet

    def fake_run(args, **kwargs):
        icacls_calls.append((args, kwargs))
        return SimpleNamespace(returncode=5, stdout="", stderr="Access denied")

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={}))
    monkeypatch.setattr(state, "_current_windows_sid", lambda: current_sid)
    monkeypatch.setattr(state.subprocess, "run", fake_run)
    monkeypatch.setattr(state, "_verify_windows_file_dacl", verify)

    assert state.protect_private_file(target)
    assert verification_calls == [(target, current_sid, True)]
    assert icacls_calls == []


def test_windows_protect_private_file_runs_icacls_then_rechecks_native_dacl(
    tmp_path, monkeypatch
):
    target = tmp_path / "master.key"
    calls = []
    verification_calls = []
    current_sid = "S-1-5-21-100-200-300-1001"

    monkeypatch.setattr(state, "codecs", SimpleNamespace(lookup=lambda _name: object()))
    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def verify(path, sid, *, quiet=False):
        verification_calls.append((path, sid, quiet))
        return path == target and sid == current_sid and not quiet

    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={}))
    monkeypatch.setattr(state, "_current_windows_sid", lambda: current_sid)
    monkeypatch.setattr(state.subprocess, "run", fake_run)
    monkeypatch.setattr(state, "_verify_windows_file_dacl", verify)

    assert state.protect_private_file(target)
    assert verification_calls == [(target, current_sid, True), (target, current_sid, False)]
    assert len(calls) == 1
    assert calls[0][0] == ["icacls", str(target), "/inheritance:r", "/grant:r", f"*{current_sid}:(R,W)"]
    assert calls[0][1]["encoding"] == "oem"
    assert calls[0][1]["errors"] == "replace"


def test_windows_protect_private_file_fails_when_native_dacl_verification_fails(
    tmp_path, monkeypatch
):
    target = tmp_path / "master.key"
    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={}))
    monkeypatch.setattr(state, "_current_windows_sid", lambda: "S-1-5-21-100-200-300-1001")
    monkeypatch.setattr(
        state.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    monkeypatch.setattr(state, "_verify_windows_file_dacl", lambda *_args, **_kwargs: False)

    assert not state.protect_private_file(target)


def test_windows_protect_private_file_logs_icacls_exit_and_stderr(tmp_path, monkeypatch, capfd):
    target = tmp_path / "master.key"
    monkeypatch.setattr(state, "os", SimpleNamespace(name="nt", environ={}))
    monkeypatch.setattr(state, "_current_windows_sid", lambda: "S-1-5-21-1-2-3-1001")
    monkeypatch.setattr(state, "_verify_windows_file_dacl", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(
        state.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=5, stdout="", stderr="Access denied\n"),
    )

    assert not state.protect_private_file(target)
    error = capfd.readouterr().err
    assert "returncode=5" in error
    assert "stderr=Access denied" in error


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
    with pytest.raises(C2AError, match="C2A_HOME cannot be placed inside the repository"):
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
