"""Per-package HKDF signing keys and persistent self-signed PKCS#12 certificates."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from .. import state
from ..errors import C2AError

_P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_PACKAGE_RE = re.compile(r"^app\.c2a\.[a-z][a-z0-9]{9}$")
_CERT_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_NOT_BEFORE = datetime(2026, 1, 1)
_NOT_AFTER = datetime(2126, 1, 1)


@dataclass(frozen=True)
class Keystore:
    """Signing inputs consumed by apksigner."""

    path: Path
    password: str
    alias: str
    certificate_sha256: str


def _package_bytes(pkg: str) -> bytes:
    if not isinstance(pkg, str) or not _PACKAGE_RE.fullmatch(pkg):
        raise ValueError("패키지는 app.c2a. + 10자([a-z][a-z0-9]{9})여야 합니다")
    return pkg.encode("ascii")


def validate_package(pkg: str) -> str:
    """Validate and return a package identifier before any key-file mutation."""
    _package_bytes(pkg)
    return pkg


def derive_private_key(master: bytes, pkg: str, generation: int = 0) -> ec.EllipticCurvePrivateKey:
    """Derive a package key; generation 0 retains the exact legacy context."""
    package = _package_bytes(pkg)
    if not isinstance(master, bytes) or len(master) != 32:
        raise ValueError("master key는 정확히 32바이트여야 합니다")
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise ValueError("key generation은 0 이상의 정수여야 합니다")
    info = f"c2a-sign-v{generation + 1}|".encode("ascii") + package
    seed = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=info,
    ).derive(master)
    scalar = int.from_bytes(seed, "big") % _P256_ORDER
    return ec.derive_private_key(scalar or 1, ec.SECP256R1())


def certificate_serial(pkg: str) -> int:
    """Return the fixed unsigned 64-bit serial required by the P1-5 contract."""
    package = _package_bytes(pkg)
    digest = hashlib.sha256(b"c2a-cert-v1|" + package).digest()
    serial = int.from_bytes(digest[:16], "big") % (1 << 64)
    return serial or 1


def create_certificate(private_key: ec.EllipticCurvePrivateKey, pkg: str) -> x509.Certificate:
    """Create the contract certificate; ECDSA DER may vary, so persist its first result."""
    _package_bytes(pkg)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, pkg)])
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(private_key.public_key())
        .serial_number(certificate_serial(pkg))
        .not_valid_before(_NOT_BEFORE)
        .not_valid_after(_NOT_AFTER)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(private_key, hashes.SHA256())
    )


def _expected_saved_hash(pkg: str) -> tuple[dict[str, object], str | None]:
    saved = state.load(pkg)
    raw = saved.get("certSha256")
    if raw is None and "certSha256" not in saved:
        return saved, None
    if not isinstance(raw, str) or not _CERT_SHA_RE.fullmatch(raw):
        raise C2AError(
            "E0504",
            f"state의 certSha256 값이 올바르지 않습니다: {pkg}",
            "상태 파일의 인증서 해시를 확인하세요",
        )
    return saved, raw.lower()


def _validate_loaded_keystore(
    private_key: object,
    certificate: x509.Certificate | None,
    pkg: str,
) -> x509.Certificate:
    if not isinstance(private_key, ec.EllipticCurvePrivateKey) or private_key.curve.name != "secp256r1":
        raise ValueError("PKCS#12에 P-256 개인 키가 없습니다")
    if certificate is None:
        raise ValueError("PKCS#12에 인증서가 없습니다")
    public_key = certificate.public_key()
    if not isinstance(public_key, ec.EllipticCurvePublicKey) or public_key.curve.name != "secp256r1":
        raise ValueError("인증서 공개 키가 P-256이 아닙니다")
    if private_key.public_key().public_numbers() != public_key.public_numbers():
        raise ValueError("PKCS#12 개인 키와 인증서 공개 키가 일치하지 않습니다")
    common_names = certificate.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    if [attribute.value for attribute in common_names] != [pkg]:
        raise ValueError("인증서 CN이 패키지명과 일치하지 않습니다")
    if certificate.serial_number != certificate_serial(pkg):
        raise ValueError("인증서 serial이 패키지명에서 계산한 값과 일치하지 않습니다")
    if certificate.not_valid_before_utc != _NOT_BEFORE.replace(tzinfo=UTC):
        raise ValueError("인증서 notBefore가 계약값과 일치하지 않습니다")
    if certificate.not_valid_after_utc != _NOT_AFTER.replace(tzinfo=UTC):
        raise ValueError("인증서 notAfter가 계약값과 일치하지 않습니다")
    constraints = certificate.extensions.get_extension_for_class(x509.BasicConstraints)
    if not constraints.critical or constraints.value.ca is not False or constraints.value.path_length is not None:
        raise ValueError("인증서 BasicConstraints가 ca=False 계약과 일치하지 않습니다")
    public_key.verify(
        certificate.signature,
        certificate.tbs_certificate_bytes,
        ec.ECDSA(certificate.signature_hash_algorithm),
    )
    return certificate


def _read_keystore(path: Path, password: str, pkg: str) -> x509.Certificate:
    try:
        private_key, certificate, _additional = pkcs12.load_key_and_certificates(
            path.read_bytes(), password.encode("utf-8")
        )
        return _validate_loaded_keystore(private_key, certificate, pkg)
    except C2AError:
        raise
    except (OSError, TypeError, ValueError) as exc:
        raise C2AError(
            "E0504",
            f"PKCS#12 인증서를 읽거나 검증하지 못했습니다: {pkg}: {exc}",
            "키 저장소와 패키지별 상태 파일을 대조하세요",
        ) from exc


def ensure_keystore(pkg: str) -> Keystore:
    """Load a persistent keystore or create it once; never silently replace a lost cert."""
    _package_bytes(pkg)
    state._safe_pkg(pkg)
    path = state.keys_dir() / f"{pkg}.p12"
    password = f"c2a-{pkg}"
    saved, recorded_hash = _expected_saved_hash(pkg)
    generation = saved.get("keyGeneration", 0)
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise C2AError("E0504", f"state의 keyGeneration 값이 올바르지 않습니다: {pkg}", "상태 파일의 키 세대를 확인하세요")

    if path.is_file():
        if not state.protect_private_file(path):
            raise C2AError(
                "E0501",
                f"PKCS#12 파일 권한을 재검증하지 못했습니다: {path}",
                "C2A_HOME/keys 권한을 확인하세요",
            )
        certificate = _read_keystore(path, password, pkg)
        if generation > 0:
            expected = derive_private_key(state.master_key(), pkg, generation).public_key().public_numbers()
            actual = certificate.public_key().public_numbers()
            if actual != expected:
                raise C2AError("E0504", f"PKCS#12 키 세대가 state와 다릅니다: {pkg}", "키 회전을 다시 완료하거나 키 저장소를 복구하세요")
        certificate_hash = certificate.fingerprint(hashes.SHA256()).hex()
        if recorded_hash is not None and recorded_hash != certificate_hash:
            raise C2AError(
                "E0504",
                f"state의 certSha256과 PKCS#12 인증서가 다릅니다: {pkg}",
                "c2a state --forget으로 상태를 정리하거나 키 저장소를 복구하세요",
            )
        if recorded_hash is None:
            saved["certSha256"] = certificate_hash
            state.save(pkg, saved)
        return Keystore(path, password, "c2a", certificate_hash)

    if recorded_hash is not None:
        raise C2AError(
            "E0503",
            f"저장된 인증서가 사라졌습니다: {pkg}",
            "기존 설치본을 업데이트할 수 없습니다. 키를 복구하거나 c2a state --rotate-key로 명시적으로 회전하세요",
        )

    try:
        private_key = derive_private_key(state.master_key(), pkg, generation)
        certificate = create_certificate(private_key, pkg)
        data = pkcs12.serialize_key_and_certificates(
            name=b"c2a",
            key=private_key,
            cert=certificate,
            cas=None,
            encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
        )
        state._atomic_bytes(path, data, mode=0o600)
        if not state.protect_private_file(path):
            path.unlink(missing_ok=True)
            raise C2AError(
                "E0501",
                f"PKCS#12 파일 권한을 제한하지 못했습니다: {path}",
                "C2A_HOME/keys 권한을 확인하세요",
            )
        certificate = _read_keystore(path, password, pkg)
        certificate_hash = certificate.fingerprint(hashes.SHA256()).hex()
        saved["certSha256"] = certificate_hash
        state.save(pkg, saved)
        return Keystore(path, password, "c2a", certificate_hash)
    except C2AError:
        raise
    except (OSError, TypeError, ValueError) as exc:
        path.unlink(missing_ok=True)
        raise C2AError(
            "E0501",
            f"PKCS#12 서명 키를 생성하거나 저장하지 못했습니다: {pkg}: {exc}",
            "$C2A_HOME/keys 디렉터리 권한과 cryptography 설치를 확인하세요",
        ) from exc


def rotate_key_and_ensure_keystore(pkg: str) -> Keystore:
    """Rotate one package and persist its replacement certificate under one lock."""
    _package_bytes(pkg)
    with state.package_lock(pkg):
        state._rotate_key_locked(pkg)
        return ensure_keystore(pkg)
