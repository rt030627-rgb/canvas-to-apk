"""Interaction-mode signals and warnings for HTML analysis."""

from __future__ import annotations

import re
from typing import Any

from .analyze_javascript import _strip_js_comments, _strip_js_strings
from .analyze_models import AnalysisWarning
from .i18n import KEYBOARD_ONLY_GUIDANCE_KO_RE, TOUCH_ONLY_GUIDANCE_KO_RE

_EVENT_LISTENER_HEAD_RE = re.compile(r"(?i)\baddEventListener\s*\(")
_KEYBOARD_LISTENER_RE = re.compile(r"(?i)\baddEventListener\s*\(\s*(['\"])(?:keydown|keyup|keypress)\1")
_KEYBOARD_CODE_RE = re.compile(r"(?i)\bon(?:keydown|keyup|keypress)\s*=|\b(?:event|e)\.key\b|\bkeyCode\b")
_POINTER_LISTENER_RE = re.compile(r"(?i)\baddEventListener\s*\(\s*(['\"])(?:click|pointer(?:down|up|move|cancel)|mouse(?:down|up|move|cancel))\1")
_POINTER_CODE_RE = re.compile(r"(?i)\bon(?:click|pointerdown|pointerup|pointermove|pointercancel|mousedown|mouseup|mousemove|mousecancel)\s*=")
_DOM_INTERACTION_RE = re.compile(
    r"(?i)\bdocument\.(?:getElementById|querySelector(?:All)?)\b|\b(?:innerHTML|innerText|textContent|classList)\b|\.style\s*\."
)
_DOM_GAME_NAME_RE = re.compile(r"(?i)\b(?:game|board|puzzle|play|stage|world|maze|player|tetris|snake|pong)\b")
_KEYBOARD_ONLY_GUIDANCE_RE = re.compile(
    r"(?i)keyboard[\s-]*only|only\s+keyboard|no\s+(?:mouse|touch)|"
    r"(?:use|press)[^.!?]{0,80}\b(?:arrow\s+keys?|WASD|spacebar)\b[^.!?]{0,80}\b(?:move|control|play|jump)\b"
)
_TOUCH_ONLY_GUIDANCE_RE = re.compile(r"(?i)touch\s*-?\s*only|tap\s+the\s+screen")


def _javascript_input_signals(source: str) -> tuple[bool, bool, bool]:
    comment_free = _strip_js_comments(source)
    code_only = _strip_js_strings(comment_free)
    keyboard_listener = any(
        _EVENT_LISTENER_HEAD_RE.match(code_only, match.start())
        for match in _KEYBOARD_LISTENER_RE.finditer(comment_free)
    )
    pointer_listener = any(
        _EVENT_LISTENER_HEAD_RE.match(code_only, match.start())
        for match in _POINTER_LISTENER_RE.finditer(comment_free)
    )
    touch_listener = any(
        _EVENT_LISTENER_HEAD_RE.match(code_only, match.start())
        for match in re.finditer(
            r"(?i)\baddEventListener\s*\(\s*(['\"])(?:touchstart|touchend|touchmove|touchcancel)\1",
            comment_free,
        )
    )
    keyboard = bool(keyboard_listener or _KEYBOARD_CODE_RE.search(code_only))
    pointer = bool(pointer_listener or _POINTER_CODE_RE.search(code_only))
    touch = bool(touch_listener or re.search(
        r"(?i)\bon(?:touchstart|touchend|touchmove|touchcancel)\s*=", code_only
    ))
    return keyboard, pointer, touch


def interaction_warnings(document: Any, full_script_text: str) -> list[AnalysisWarning]:
    """Return the existing keyboard-only and touch-only signals in report order."""
    warnings: list[AnalysisWarning] = []
    keyboard_signal, non_touch_signal, touch_signal = _javascript_input_signals(full_script_text)
    keyboard_signal = keyboard_signal or any(
        name.casefold() in {"onkeydown", "onkeyup", "onkeypress"}
        for _, attrs in document.attributes
        for name in attrs
    )
    pointer_control = any(
        tag in {"button", "select", "textarea"}
        or (tag == "input" and (attrs.get("type") or "").casefold() in {"button", "submit", "reset", "checkbox", "radio", "range"})
        or (attrs.get("role") or "").casefold() == "button"
        for tag, attrs in document.attributes
    )
    non_touch_signal = non_touch_signal or pointer_control or any(
        name.casefold() in {
            "onclick", "onpointerdown", "onpointerup", "onpointermove", "onpointercancel",
            "onmousedown", "onmouseup", "onmousemove", "onmouseenter", "onmouseleave",
        }
        for _, attrs in document.attributes
        for name in attrs
    )
    touch_signal = touch_signal or any(
        name.casefold() in {"ontouchstart", "ontouchend", "ontouchmove", "ontouchcancel"}
        for _, attrs in document.attributes
        for name in attrs
    )
    dom_surface = any(
        (name == "tabindex" and value is not None)
        or (name == "role" and (value or "").casefold() in {"application", "grid", "listbox", "menu", "slider", "tree"})
        or (name == "contenteditable" and (value or "").casefold() != "false")
        or (name in {"id", "class"} and bool(_DOM_GAME_NAME_RE.search(value or "")))
        for _, attrs in document.attributes
        for name, value in attrs.items()
    )
    script_code = _strip_js_strings(_strip_js_comments(full_script_text))
    dom_script_interaction = bool(_DOM_INTERACTION_RE.search(script_code))
    interactive_surface = (
        "canvas" in document.tags
        or bool(re.search(r"(?i)\.getContext\s*\(\s*['\"]2d", full_script_text))
        or dom_surface
        or dom_script_interaction
    )
    guidance_text = " ".join(
        [*document.visible_text, *document.title_chunks]
        + [str(value) for _, attrs in document.attributes for name, value in attrs.items() if value and not name.startswith("on")]
    )
    explicit_keyboard_guidance = bool(
        _KEYBOARD_ONLY_GUIDANCE_RE.search(guidance_text) or KEYBOARD_ONLY_GUIDANCE_KO_RE.search(guidance_text)
    )
    if keyboard_signal and interactive_surface and not non_touch_signal and not touch_signal:
        warnings.append(AnalysisWarning(
            "KEYBOARD_ONLY", "warn",
            "The interactive surface appears keyboard-only; no pointer or touch control was detected.",
            confidence="high" if explicit_keyboard_guidance else "medium",
            params={"input_modes": ["keyboard"], "counter_signals": []},
        ))
    if touch_signal and not keyboard_signal and not non_touch_signal:
        warnings.append(AnalysisWarning(
            "TOUCH_ONLY", "warn",
            "The interactive surface appears touch-only; desktop pointer or keyboard control was not detected.",
            confidence="high"
            if _TOUCH_ONLY_GUIDANCE_RE.search(guidance_text) or TOUCH_ONLY_GUIDANCE_KO_RE.search(guidance_text)
            else "medium",
            params={"source": "touch-events", "counter_signals": []},
        ))
    return warnings
