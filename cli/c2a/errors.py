"""Stable CLI error codes and process exit status mapping."""

from __future__ import annotations

from .i18n import translate

EXIT_BY_PREFIX = {
    "E00": 2,
    "E01": 1,
    "E02": 1,
    "E03": 1,
    "E04": 3,
    "E05": 3,
    "E06": 3,
    "E07": 1,
}
EXIT_OVERRIDE = {"E0506": 4}


class C2AError(Exception):
    """An expected, user-actionable c2a failure."""

    def __init__(
        self,
        code: str,
        msg: str,
        hint: str = "",
        exit_code: int | None = None,
    ) -> None:
        localized_msg = translate(msg)
        localized_hint = translate(hint)
        super().__init__(localized_msg)
        self.code = code
        self.msg = localized_msg
        self.hint = localized_hint
        base = EXIT_OVERRIDE.get(code, EXIT_BY_PREFIX.get(code[:3], 1))
        self.exit_code = exit_code if exit_code is not None else base

    def __str__(self) -> str:
        return f"{self.code} {self.msg}"
