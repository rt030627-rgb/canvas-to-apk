"""APK parsing, surgical rewriting, alignment, signing, and verification."""

from .align import verify_alignment
from .arsc import SplashColorPatch, patch_splash_color
from .axml import BinaryXml, StringPool, patch_manifest, read_manifest_values
from .manifest import patch as patch_manifest_values
from .sign import sign_apk
from .verify import ApkVerification, verify_apk
from .zipops import SurgicalZip, rewrite_zip

__all__ = [
    "ApkVerification",
    "BinaryXml",
    "SplashColorPatch",
    "StringPool",
    "SurgicalZip",
    "patch_manifest",
    "patch_manifest_values",
    "patch_splash_color",
    "read_manifest_values",
    "rewrite_zip",
    "sign_apk",
    "verify_alignment",
    "verify_apk",
]
