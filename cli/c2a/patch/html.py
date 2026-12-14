"""Source-preserving HTML tag scanner and deterministic edit helpers."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser

_VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}


@dataclass
class Element:
    tag: str
    attrs: dict[str, str | None]
    start: int
    open_end: int
    close_start: int | None = None
    end: int | None = None

    @property
    def content_start(self) -> int:
        return self.open_end

    def content_end(self, source_length: int) -> int:
        return self.close_start if self.close_start is not None else source_length

    def raw_open(self, source: str) -> str:
        return source[self.start:self.open_end]

    def raw(self, source: str) -> str:
        return source[self.start:(self.end if self.end is not None else self.open_end)]


@dataclass(frozen=True)
class Comment:
    text: str
    start: int
    end: int


@dataclass
class Document:
    source: str
    elements: list[Element] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)

    def by_tag(self, tag: str) -> list[Element]:
        lowered = tag.lower()
        return [element for element in self.elements if element.tag == lowered]

    def head(self) -> Element | None:
        return next((element for element in self.elements if element.tag == "head"), None)

    def body(self) -> Element | None:
        return next((element for element in self.elements if element.tag == "body"), None)

    def html(self) -> Element | None:
        return next((element for element in self.elements if element.tag == "html"), None)

    def head_close(self) -> int:
        head = self.head()
        if head is None:
            return len(self.source)
        if head.close_start is not None:
            return head.close_start
        body = self.body()
        html = self.html()
        if body is not None and body.start > head.open_end:
            return body.start
        if html is not None and html.close_start is not None:
            return html.close_start
        return len(self.source)


def _line_offsets(text: str) -> list[int]:
    offsets = [0]
    offsets.extend(match.end() for match in re.finditer("\\n", text))
    return offsets


class _Scanner(HTMLParser):
    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.offsets = _line_offsets(source)
        self.elements: list[Element] = []
        self.comments: list[Comment] = []
        self.stack: list[Element] = []

    def source_offset(self) -> int:
        line, column = self.getpos()
        if line - 1 >= len(self.offsets):
            return len(self.source)
        return min(len(self.source), self.offsets[line - 1] + column)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        start = self.source_offset()
        raw = self.get_starttag_text() or ""
        open_end = min(len(self.source), start + len(raw))
        node = Element(tag.lower(), {key.lower(): value for key, value in attrs}, start, open_end)
        self.elements.append(node)
        if node.tag in _VOID_TAGS:
            node.close_start = open_end
            node.end = open_end
        else:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        node = self.elements[-1]
        if node.end is None:
            node.close_start = node.open_end
            node.end = node.open_end
            if self.stack and self.stack[-1] is node:
                self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        start = self.source_offset()
        match = re.search(r">", self.source[start:])
        end = start + match.end() if match else len(self.source)
        lowered = tag.lower()
        for index in range(len(self.stack) - 1, -1, -1):
            node = self.stack[index]
            if node.tag == lowered:
                node.close_start = start
                node.end = end
                del self.stack[index:]
                return

    def handle_comment(self, data: str) -> None:
        start = self.source_offset()
        end_marker = self.source.find("-->", start + 4)
        end = len(self.source) if end_marker < 0 else end_marker + 3
        self.comments.append(Comment(data, start, end))


def scan_html(source: str) -> Document:
    scanner = _Scanner(source)
    scanner.feed(source)
    scanner.close()
    for node in scanner.stack:
        if node.end is None:
            node.close_start = len(source)
            node.end = len(source)
    return Document(source, scanner.elements, scanner.comments)


def apply_edits(source: str, edits: Iterable[tuple[int, int, str]]) -> str:
    """Apply non-overlapping source edits from right to left."""
    ordered = sorted(edits, key=lambda item: (item[0], item[1]), reverse=True)
    last_start = len(source) + 1
    result = source
    for start, end, replacement in ordered:
        if start < 0 or end < start or end > len(source):
            raise ValueError(f"Invalid HTML patch range: {start}:{end}")
        if end > last_start:
            raise ValueError("Overlapping HTML patch edits.")
        result = result[:start] + replacement + result[end:]
        last_start = start
    return result


def ensure_html_head(source: str) -> tuple[str, bool]:
    """Ensure a document element and head exist without reserializing source."""
    document = scan_html(source)
    html = document.html()
    body = document.body()
    added_head = False
    if html is None:
        if body is not None:
            source = apply_edits(source, [(body.start, body.start, "<html><head></head>")])
            document = scan_html(source)
            html = document.html()
            if html is not None:
                close_at = html.close_start if html.close_start is not None else len(source)
                source = apply_edits(source, [(close_at, close_at, "</html>")])
        else:
            source = "<html><head></head><body>" + source + "</body></html>"
            added_head = True
        document = scan_html(source)
    if document.head() is None:
        html = document.html()
        body = document.body()
        if html is not None:
            insertion = html.open_end
        elif body is not None:
            insertion = body.start
        else:
            insertion = 0
        source = apply_edits(source, [(insertion, insertion, "<head></head>")])
        added_head = True
        document = scan_html(source)
    head = document.head()
    if head is not None and head.close_start is None:
        boundary = document.head_close()
        source = apply_edits(source, [(boundary, boundary, "</head>")])
    return source, added_head


def insert_at_head_end(source: str, fragment: str) -> str:
    document = scan_html(source)
    position = document.head_close()
    return apply_edits(source, [(position, position, fragment)])


def insert_after_head_open(source: str, fragment: str) -> str:
    document = scan_html(source)
    head = document.head()
    position = head.open_end if head is not None else 0
    return apply_edits(source, [(position, position, fragment)])


def set_opening_attr(opening: str, name: str, value: str | None) -> str:
    """Set or remove one quoted attribute in a raw opening tag."""
    pattern = re.compile(
        rf"\s+{re.escape(name)}\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)",
        re.IGNORECASE,
    )
    opening = pattern.sub("", opening)
    if value is None:
        return opening
    closing = "/>" if opening.rstrip().endswith("/>") else ">"
    index = opening.rfind(closing)
    if index < 0:
        return opening
    return opening[:index] + f' {name}="{value}"' + opening[index:]
