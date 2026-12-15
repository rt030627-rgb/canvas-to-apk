from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _english_default_language(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep legacy English-message assertions independent of the host's saved UI language."""
    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.delenv("C2A_LANG_FROM_HOME", raising=False)
