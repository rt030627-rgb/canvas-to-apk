"""Small lexical helpers used by the HTML analyzer's JavaScript checks."""

from __future__ import annotations


def _strip_js_comments(source: str) -> str:
    chars = list(source)
    quote: str | None = None
    escaped = False
    i = 0
    while i < len(chars):
        char = chars[i]
        next_char = chars[i + 1] if i + 1 < len(chars) else ""
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            i += 1
            continue
        if char in {"'", '\"', "`"}:
            quote = char
            i += 1
            continue
        if char == "/" and next_char == "/":
            end = i + 2
            while end < len(chars) and chars[end] not in "\r\n":
                end += 1
            for index in range(i, end):
                chars[index] = " "
            i = end
            continue
        if char == "/" and next_char == "*":
            end = source.find("*/", i + 2)
            end = len(chars) if end < 0 else end + 2
            for index in range(i, end):
                if chars[index] not in "\r\n":
                    chars[index] = " "
            i = end
            continue
        i += 1
    return "".join(chars)


def _strip_js_strings(source: str) -> str:
    chars = list(source)
    quote: str | None = None
    escaped = False
    i = 0
    while i < len(chars):
        char = chars[i]
        if quote:
            if char not in "\r\n":
                chars[i] = " "
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            i += 1
            continue
        if char in {"'", '\"', "`"}:
            quote = char
            chars[i] = " "
        i += 1
    return "".join(chars)
