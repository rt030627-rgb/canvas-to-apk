"""Public API for the c2a HTML patcher.

Python resolves a package directory before a sibling ``patch.py`` module.
The P1-2 plan intentionally names both paths, so this package loads the
sibling orchestrator under a private module name and re-exports its API.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_CORE_NAME = "c2a._patch_core"
_CORE_PATH = Path(__file__).resolve().parent.parent / "patch.py"
_spec = importlib.util.spec_from_file_location(_CORE_NAME, _CORE_PATH)
if _spec is None or _spec.loader is None:
    raise ImportError(f"The P1-2 patch orchestrator could not be found: {_CORE_PATH}")
_core = importlib.util.module_from_spec(_spec)
sys.modules[_CORE_NAME] = _core
_spec.loader.exec_module(_core)

PatchOptions = _core.PatchOptions
PatchResult = _core.PatchResult
patch_html = _core.patch_html
patch_block_hash = _core.patch_block_hash

__all__ = ["PatchOptions", "PatchResult", "patch_block_hash", "patch_html"]
