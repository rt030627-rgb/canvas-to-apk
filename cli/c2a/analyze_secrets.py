"""Secret/key detectors used by :mod:`c2a.analyze`.

The detector accepts its analyzer dependencies explicitly so the legacy
``c2a.analyze`` names can remain stable and monkeypatchable.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

_KEY_ASSIGNMENT_RE = re.compile(
    r"""(?ix)\b(?P<field>api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|token|credential)\b\s*(?:[:=]\s*)?(?P<quote>[\"'`])(?P<value>[^\"'`]{4,})(?P=quote)"""
)
_KEY_FIELD_RE = re.compile(r"\b(?:api[\s_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|token|credential)\b", re.IGNORECASE)
_API_KEY_HEADER_RE = re.compile(r"(?i)\b(?:authorization|proxy-authorization|x-api-key|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|token|credential)\b")
_API_KEY_QUERY_RE = re.compile(r"(?i)[?&](?:api[_-]?key|access[_-]?token|auth[_-]?token|token|secret|credential)=")
_KEY_PLACEHOLDER_RE = re.compile(r"(?i)(?:your|replace|insert|paste|placeholder|example|demo|test|\$\{|<[^>]*api[_-]?key)")
_API_KEY_VALUE_PATTERNS = {
    "openai": re.compile(r"\bsk-(?!ant-)(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    "anthropic": re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b"),
    "google": re.compile(r"\bAIza[0-9A-Za-z_-]{24,}\b"),
}
_KEY_PROMPT_RE = re.compile(r"(?is)\b(?:window\.)?prompt\s*\(\s*([\"'`])([^\"'`\n]{0,240})\1")


def _provider_name(value: str) -> str:
    lowered = value.casefold()
    if "anthropic" in lowered or "claude" in lowered or "sk-ant-" in lowered:
        return "anthropic"
    if "openai" in lowered or "chatgpt" in lowered or "sk-proj-" in lowered:
        return "openai"
    if "google" in lowered or "gemini" in lowered or "generativelanguage" in lowered or "AIza" in value:
        return "google"
    return "unknown"


def _javascript_string_literals(source: str) -> list[tuple[int, int, str]]:
    literals: list[tuple[int, int, str]] = []
    quote: str | None = None
    escaped = False
    start = -1
    for index, char in enumerate(source):
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                literals.append((start, index + 1, source[start + 1:index]))
                quote = None
            continue
        if char in {"'", '"', "`"}:
            quote = char
            start = index
    return literals


def api_key_local_context(
    script_text: str,
    current_match: re.Match[str],
    *,
    key_assignment_re: re.Pattern[str] = _KEY_ASSIGNMENT_RE,
    value_patterns: Mapping[str, re.Pattern[str]] = _API_KEY_VALUE_PATTERNS,
    key_placeholder_re: re.Pattern[str] = _KEY_PLACEHOLDER_RE,
    javascript_string_literals: Callable[[str], list[tuple[int, int, str]]] = _javascript_string_literals,
) -> str:
    chars = list(script_text)
    spans: list[tuple[int, int]] = []
    for match in key_assignment_re.finditer(script_text):
        if match.start() == current_match.start():
            spans.append(match.span("value"))
        else:
            spans.append(match.span())
    for pattern in value_patterns.values():
        spans.extend(match.span() for match in pattern.finditer(script_text))
    for start, end, literal in javascript_string_literals(script_text):
        if key_placeholder_re.search(literal):
            spans.append((start, end))

    for start, end in spans:
        for index in range(start, end):
            if chars[index] not in "\r\n":
                chars[index] = " "
    return "".join(chars)


def api_key_warnings(
    document: Any,
    *,
    analysis_warning: Callable[..., Any],
    strip_js_comments: Callable[[str], str],
    strip_js_strings: Callable[[str], str],
    api_key_local_context: Callable[[str, re.Match[str]], str],
    key_assignment_re: re.Pattern[str] = _KEY_ASSIGNMENT_RE,
    key_field_re: re.Pattern[str] = _KEY_FIELD_RE,
    api_key_header_re: re.Pattern[str] = _API_KEY_HEADER_RE,
    api_key_query_re: re.Pattern[str] = _API_KEY_QUERY_RE,
    key_placeholder_re: re.Pattern[str] = _KEY_PLACEHOLDER_RE,
    value_patterns: Mapping[str, re.Pattern[str]] = _API_KEY_VALUE_PATTERNS,
    key_prompt_re: re.Pattern[str] = _KEY_PROMPT_RE,
) -> list[Any]:
    script_contexts = [strip_js_comments(script.text) for script in document.scripts]
    assignments: list[tuple[str, str, str]] = []
    embedded_warn_providers: set[str] = set()
    embedded_info_providers: set[str] = set()
    placeholder_providers: set[str] = set()

    for script_text in script_contexts:
        code_only = strip_js_strings(script_text)
        for match in key_assignment_re.finditer(script_text):
            if not key_field_re.match(code_only, match.start("field")):
                continue
            value = match.group("value")
            local_context = api_key_local_context(script_text, match)
            assignments.append((match.group("field"), value, local_context))

    for tag, attrs in document.attributes:
        for name, value in attrs.items():
            if not value:
                continue
            matched_provider = next((provider for provider, pattern in value_patterns.items() if pattern.search(value)), None)
            if matched_provider and api_key_query_re.search(value):
                embedded_warn_providers.add(matched_provider)
            if key_field_re.search(name):
                local_context = " ".join(f"{attr_name}={attr_value or ''}" for attr_name, attr_value in attrs.items() if attr_name != name)
                assignments.append((name, str(value), f"{tag} {name} {local_context}"))

        if tag == "input":
            field_name = " ".join(str(attrs.get(name) or "") for name in ("id", "name", "aria-label", "placeholder"))
            value = attrs.get("value")
            if key_field_re.search(field_name) and value:
                local_context = " ".join(f"{name}={item or ''}" for name, item in attrs.items() if name != "value")
                assignments.append((field_name, str(value), f"input {local_context}"))

    for field_name, value, local_context in assignments:
        matched_provider = next((name for name, pattern in value_patterns.items() if pattern.search(value)), None)
        provider_context = _provider_name(field_name + " " + local_context)
        if matched_provider:
            if provider_context == matched_provider or api_key_query_re.search(value):
                embedded_warn_providers.add(matched_provider)
            else:
                embedded_info_providers.add(matched_provider)
        elif key_placeholder_re.search(value):
            provider = provider_context if provider_context != "unknown" else _provider_name(value)
            if provider != "unknown":
                placeholder_providers.add(provider)

    for script_text in script_contexts:
        code_only = strip_js_strings(script_text)
        literals = _javascript_string_literals(script_text)
        for literal_index, (start, _, literal) in enumerate(literals):
            matched_provider = next((name for name, pattern in value_patterns.items() if pattern.search(literal)), None)
            if not matched_provider:
                continue
            has_query_key = bool(api_key_query_re.search(literal))
            has_header = False
            for _, previous_end, previous_literal in reversed(literals[:literal_index]):
                if start - previous_end > 160:
                    break
                if api_key_header_re.search(previous_literal) and re.search(r"[:,]\s*$", code_only[previous_end:start]):
                    has_header = True
                    break
            if has_query_key or has_header:
                embedded_warn_providers.add(matched_provider)

    embedded_providers = embedded_warn_providers | embedded_info_providers
    warnings: list[Any] = []
    for provider in sorted(embedded_providers):
        has_provider_context = provider in embedded_warn_providers
        warnings.append(analysis_warning(
            "API_KEY_EMBEDDED", "warn" if has_provider_context else "info",
            "A key-shaped value was detected in page content; the value is omitted from this report.",
            confidence="high" if has_provider_context else "medium",
            params={"provider": provider, "source": "page-content", "value_redacted": True, "counter_signals": []},
        ))
    for provider in sorted(placeholder_providers - embedded_providers):
        warnings.append(analysis_warning(
            "API_KEY_PLACEHOLDER", "warn",
            "An API-key placeholder was detected; configure secrets outside the HTML.",
            confidence="high", params={"provider": provider, "counter_signals": []},
        ))

    prompt_providers: set[str] = set()
    for script_text in script_contexts:
        code_only = strip_js_strings(script_text)
        for match in key_prompt_re.finditer(script_text):
            if not re.match(r"(?is)\b(?:window\.)?prompt\s*\(", code_only[match.start():]):
                continue
            local_context = script_text[:match.start(2)] + " " + script_text[match.end(2):]
            if key_field_re.search(match.group(2)):
                provider = _provider_name(match.group(2) + " " + local_context)
                if provider != "unknown":
                    prompt_providers.add(provider)

    for tag, attrs in document.attributes:
        if tag != "input" or (attrs.get("type") or "").casefold() not in {"password", "text"}:
            continue
        label_context = " ".join(str(value or "") for name, value in attrs.items() if name != "value")
        if key_field_re.search(label_context):
            provider = _provider_name(label_context)
            if provider != "unknown":
                prompt_providers.add(provider)

    for provider in sorted(prompt_providers - embedded_providers):
        warnings.append(analysis_warning(
            "API_KEY_PROMPT", "info",
            "The page requests an API key; user-entered secrets may be exposed to page scripts.",
            confidence="medium", params={"provider": provider, "source": "page-prompt", "counter_signals": []},
        ))
    return warnings
