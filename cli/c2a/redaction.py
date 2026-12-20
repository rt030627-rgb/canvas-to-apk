"""Pure helpers for redacting secret-like URL query and fragment values."""

from __future__ import annotations

import re
from urllib.parse import unquote_plus

_SENSITIVE_QUERY_KEY_RE = re.compile(
    r"(?i)(?:api[_-]?key|access[_-]?token|auth|token|secret|password|credential)"
)


def redact_fragment(fragment: str) -> str:
    def replace(match: re.Match[str]) -> str:
        key = unquote_plus(match.group(2))
        value = "[redacted]" if _SENSITIVE_QUERY_KEY_RE.search(key) else match.group(3)
        return f"{match.group(1)}{match.group(2)}={value}"

    return re.sub(r"(^|[?&])([^=&]+)=([^&]*)", replace, fragment)
