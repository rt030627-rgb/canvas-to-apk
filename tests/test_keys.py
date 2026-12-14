from __future__ import annotations

import contextlib
import hashlib
import io
import os
import stat
from datetime import UTC, datetime
from pathlib import Path

import pytest
from c2a import state
from c2a.apk.sign import sign_apk
from c2a.apk.tools import find_tool, run_tool
from c2a.apk.verify import verify_apk
from c2a.cli import main
from c2a.errors import C2AError
from c2a.keys.hkdf import (
    _P256_ORDER,
    certificate_serial,
    derive_private_key,
    ensure_keystore,
    rotate_key_and_ensure_keystore,
)
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

PKG = "app.c2a.a123456789"
TEMPLATE = Path(__file__).resolve().parents[1] / "template" / "template.apk"


def _home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "outside-repo-c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    return home


def _tool_or_skip(name: str) -> str:
    try:
        return find_tool(name)
    except C2AError as exc:
        pytest.skip(f"Android SDK tool unavailable: {name} ({exc.code})")


def test_hkdf_derives_the_specified_p256_scalar_and_is_package_scoped() -> None:
    master = bytes(range(32))
    pkg = PKG
    seed = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=b"c2a-sign-v1|" + pkg.encode("ascii"),
    ).derive(master)
    expected = int.from_bytes(seed, "big") % _P256_ORDER or 1

    first = derive_private_key(master, pkg)
    second = derive_private_key(master, pkg)
    other_package = derive_private_key(master, "app.c2a.b123456789")

    assert first.curve.name == "secp256r1"
    assert first.private_numbers().private_value == expected
    assert second.private_numbers().private_value == expected
    assert other_package.private_numbers().private_value != expected


def test_certificate_fields_match_the_p1_5_contract() -> None:
    from c2a.keys.hkdf import create_certificate

    pkg = PKG
    certificate = create_certificate(derive_private_key(bytes(range(32)), pkg), pkg)
    serial_expected = int.from_bytes(
        hashlib.sha256(b"c2a-cert-v1|" + pkg.encode("ascii")).digest()[:16], "big"
    ) % (1 << 64) or 1
    constraints = certificate.extensions.get_extension_for_class(x509.BasicConstraints)

    assert certificate.serial_number == serial_expected == certificate_serial(pkg)
    assert certificate.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == pkg
    assert certificate.issuer == certificate.subject
    assert certificate.not_valid_before_utc == datetime(2026, 1, 1, tzinfo=UTC)
    assert certificate.not_valid_after_utc == datetime(2126, 1, 1, tzinfo=UTC)
    assert constraints.critical is True
    assert constraints.value.ca is False
    assert constraints.value.path_length is None
    certificate.public_key().verify(
        certificate.signature,
        certificate.tbs_certificate_bytes,
        ec.ECDSA(certificate.signature_hash_algorithm),
    )


def test_pkcs12_is_persisted_with_fixed_alias_password_hash_and_posix_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _home(monkeypatch, tmp_path)
    first = ensure_keystore(PKG)
    first_bytes = first.path.read_bytes()
    second = ensure_keystore(PKG)

    assert first.path == home / "keys" / f"{PKG}.p12"
    assert first.password == f"c2a-{PKG}"
    assert first.alias == "c2a"
    assert len(first.certificate_sha256) == 64
    assert first_bytes == first.path.read_bytes()
    assert second.certificate_sha256 == first.certificate_sha256
    assert state.load(PKG)["certSha256"] == first.certificate_sha256
    if os.name != "nt":
        assert stat.S_IMODE(first.path.stat().st_mode) == 0o600
        assert stat.S_IMODE((home / "master.key").stat().st_mode) == 0o600
    private_key, certificate, _ = pkcs12.load_key_and_certificates(
        first.path.read_bytes(), first.password.encode("utf-8")
    )
    assert private_key is not None
    assert certificate is not None
    assert certificate.fingerprint(hashes.SHA256()).hex() == first.certificate_sha256


def test_deleted_pkcs12_with_recorded_certificate_fails_closed_as_e0503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home(monkeypatch, tmp_path)
    saved = ensure_keystore(PKG)
    saved.path.unlink()

    with pytest.raises(C2AError) as caught:
        ensure_keystore(PKG)

    assert caught.value.code == "E0503"
    assert "The existing installation cannot be updated" in caught.value.hint
    assert state.load(PKG)["certSha256"] == saved.certificate_sha256


def test_certificate_hash_drift_fails_as_e0504(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(monkeypatch, tmp_path)
    ensure_keystore(PKG)
    current = state.load(PKG)
    current["certSha256"] = "0" * 64
    state.save(PKG, current)

    with pytest.raises(C2AError) as caught:
        ensure_keystore(PKG)

    assert caught.value.code == "E0504"


def test_corrupt_pkcs12_fails_as_e0504_without_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home(monkeypatch, tmp_path)
    saved = ensure_keystore(PKG)
    saved.path.write_bytes(b"not a PKCS12 container")

    with pytest.raises(C2AError) as caught:
        ensure_keystore(PKG)

    assert caught.value.code == "E0504"
    assert saved.path.read_bytes() == b"not a PKCS12 container"


def test_pkcs12_protection_failure_removes_the_new_keystore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _home(monkeypatch, tmp_path)
    original_protect = state.protect_private_file

    def deny_keystore(path: str | Path) -> bool:
        if Path(path).suffix == ".p12":
            return False
        return original_protect(path)

    monkeypatch.setattr(state, "protect_private_file", deny_keystore)

    with pytest.raises(C2AError) as caught:
        ensure_keystore(PKG)

    assert caught.value.code == "E0501"
    assert not (home / "keys" / f"{PKG}.p12").exists()


def test_rotate_key_cli_warns_twice_and_records_a_new_certificate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home(monkeypatch, tmp_path)
    original = ensure_keystore(PKG)
    state.save(PKG, {**state.load(PKG), "versionCode": 7, "lastBuild": "b_previous"})
    answers = iter((PKG, PKG))
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    stderr = io.StringIO()
    stdout = io.StringIO()

    with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
        exit_code = main(["state", "--rotate-key", PKG])

    rotated = ensure_keystore(PKG)
    recorded = state.load(PKG)
    warnings = stderr.getvalue()
    assert exit_code == 0
    assert warnings.count("Warning 1/2") == 1
    assert warnings.count("Warning 2/2") == 1
    assert warnings.count("Existing installations cannot be updated") == 2
    assert rotated.certificate_sha256 != original.certificate_sha256
    assert recorded["certSha256"] == rotated.certificate_sha256
    assert recorded["versionCode"] == 7
    assert recorded["lastBuild"] == "b_previous"
    assert rotated.path.is_file()
    assert "New certSha256" in stdout.getvalue()


def test_rotation_and_replacement_keystore_share_one_package_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home(monkeypatch, tmp_path)
    ensure_keystore(PKG)
    real_lock = state.package_lock
    real_rotate = state._rotate_key_locked
    held = False

    @contextlib.contextmanager
    def observed_lock(pkg: str):
        nonlocal held
        with real_lock(pkg):
            held = True
            try:
                yield
            finally:
                held = False

    def checked_rotate(pkg: str) -> bool:
        assert held
        return real_rotate(pkg)

    def checked_ensure(pkg: str):
        assert held
        return ensure_keystore(pkg)

    monkeypatch.setattr(state, "package_lock", observed_lock)
    monkeypatch.setattr(state, "_rotate_key_locked", checked_rotate)
    monkeypatch.setattr("c2a.keys.hkdf.ensure_keystore", checked_ensure)

    rotated = rotate_key_and_ensure_keystore(PKG)

    assert rotated.path.is_file()
    assert state.load(PKG)["keyGeneration"] == 1


def test_version_code_progression_and_non_increment_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home(monkeypatch, tmp_path)
    assert state.bump(PKG, "테스트 앱") == 1
    assert state.bump(PKG, "테스트 앱") == 2
    assert state.bump(PKG, "테스트 앱") == 3
    assert state.bump(PKG, "테스트 앱", version_code=5) == 5

    with pytest.raises(C2AError) as caught:
        state.bump(PKG, "테스트 앱", version_code=5)

    assert caught.value.code == "E0505"
    assert state.load(PKG)["versionCode"] == 5


def test_state_list_includes_last_build_and_certificate_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home(monkeypatch, tmp_path)
    state.save(
        PKG,
        {
            "name": "테스트 앱",
            "versionCode": 2,
            "certSha256": "a" * 64,
            "lastBuild": "b_20261212T120000_ab12",
        },
    )
    stdout = io.StringIO()

    with contextlib.redirect_stdout(stdout):
        exit_code = main(["state", "--list"])

    output = stdout.getvalue()
    assert exit_code == 0
    assert "package" in output and "versionCode" in output
    assert "certSha256" in output and "lastBuild" in output
    assert "b_20261212T120000_ab12" in output


def test_persistent_certificate_survives_two_real_zipalign_and_apksigner_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home(monkeypatch, tmp_path)
    zipalign = _tool_or_skip("zipalign")
    apksigner = _tool_or_skip("apksigner")
    aapt2 = _tool_or_skip("aapt2")
    keystore = ensure_keystore(PKG)
    fingerprints: list[str] = []

    for number in (1, 2):
        aligned = tmp_path / f"aligned-{number}.apk"
        signed = tmp_path / f"signed-{number}.apk"
        aligned_result = run_tool([zipalign, "-p", "4", str(TEMPLATE), str(aligned)])
        assert aligned_result.returncode == 0, aligned_result.stdout + aligned_result.stderr
        sign_apk(aligned, signed, keystore.path, keystore.password, alias=keystore.alias, apksigner=apksigner)
        verification = verify_apk(signed, apksigner=apksigner, aapt2=aapt2)
        assert verification.v2 is True
        assert verification.v3 is True
        assert verification.certificate_sha256 == (keystore.certificate_sha256,)
        fingerprints.extend(verification.certificate_sha256)

    assert fingerprints == [keystore.certificate_sha256, keystore.certificate_sha256]


def test_generation_zero_signing_scalar_is_the_legacy_contract_and_rotation_differs() -> None:
    master = bytes(range(32))
    generation_zero = derive_private_key(master, PKG, generation=0)
    generation_one = derive_private_key(master, PKG, generation=1)
    assert generation_zero.private_numbers().private_value == int(
        "d47291306ecd14f46c2b5ef19f48663f19615a4a32f990ae5b98befe967fc35c", 16
    )
    assert generation_one.private_numbers().private_value != generation_zero.private_numbers().private_value
