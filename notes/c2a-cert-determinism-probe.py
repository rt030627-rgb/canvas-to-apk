"""Probe that re-creating a self-signed ECDSA certificate changes its DER."""
from __future__ import annotations

from c2a.keys.hkdf import create_certificate, derive_private_key
from cryptography.hazmat.primitives import hashes, serialization

PACKAGE = "app.c2a.probe12345"


def main() -> int:
    key = derive_private_key(bytes(range(32)), PACKAGE)
    first = create_certificate(key, PACKAGE)
    second = create_certificate(key, PACKAGE)
    der_a = first.public_bytes(serialization.Encoding.DER)
    der_b = second.public_bytes(serialization.Encoding.DER)
    equal = der_a == der_b
    print(f"fresh_certificate_der_equal={str(equal).lower()}")
    print(f"fresh_certificate_sha256_a={first.fingerprint(hashes.SHA256()).hex()}")
    print(f"fresh_certificate_sha256_b={second.fingerprint(hashes.SHA256()).hex()}")
    return 1 if equal else 0


if __name__ == "__main__":
    raise SystemExit(main())
