"""HTML document parser models used by :mod:`c2a.analyze`."""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser


def _srcset_urls(value: str) -> list[str]:
    """Return candidate URLs while preserving commas inside data: URLs."""
    urls: list[str] = []
    i = 0
    n = len(value)
    while i < n:
        while i < n and (value[i].isspace() or value[i] == ","):
            i += 1
        if i >= n:
            break
        start = i
        is_data = value[i : i + 5].lower() == "data:"
        if is_data:
            while i < n and not value[i].isspace():
                i += 1
            urls.append(value[start:i].rstrip(","))
            while i < n and value[i] != ",":
                i += 1
            continue
        while i < n and not value[i].isspace() and value[i] != ",":
            i += 1
        if i > start:
            urls.append(value[start:i])
        while i < n and value[i] != ",":
            i += 1
    return [url for url in urls if url]


@dataclass
class _Script:
    attrs: dict[str, str | None]
    chunks: list[str]

    @property
    def text(self) -> str:
        return "".join(self.chunks)

    @property
    def type(self) -> str:
        return (self.attrs.get("type") or "").strip().lower()


class _Document(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: set[str] = set()
        self.scripts: list[_Script] = []
        self.styles: list[str] = []
        self.style_attributes: list[str] = []
        self.classes: list[str] = []
        self.attribute_refs: list[str] = []
        self.srcset_refs: list[str] = []
        self.attributes: list[tuple[str, dict[str, str | None]]] = []
        self.external_resources: list[tuple[str, str, dict[str, str | None]]] = []
        self.visible_text: list[str] = []
        self.has_viewport = False
        self.media_autoplay = False
        self.downloads = False
        self.file_input = False
        self.title_chunks: list[str] = []
        self._script: _Script | None = None
        self._in_style = False
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        self.tags.add(lowered)
        values = {name.lower(): value for name, value in attrs}
        self.attributes.append((lowered, values))
        if lowered == "meta" and (values.get("name") or "").casefold() == "viewport":
            self.has_viewport = True
        if lowered in {"audio", "video"} and "autoplay" in values:
            self.media_autoplay = True
        if lowered == "script":
            self._script = _Script(values, [])
            self.scripts.append(self._script)
            if values.get("src"):
                self.external_resources.append(("script", values["src"] or "", values))
        elif lowered == "link":
            rel = set((values.get("rel") or "").casefold().split())
            resource_kind = None
            if "stylesheet" in rel:
                resource_kind = "stylesheet"
            elif "modulepreload" in rel:
                resource_kind = "module"
            elif "preload" in rel and (values.get("as") or "").casefold() in {"script", "style"}:
                resource_kind = "script" if (values.get("as") or "").casefold() == "script" else "stylesheet"
            if resource_kind and values.get("href"):
                self.external_resources.append((resource_kind, values["href"] or "", values))
        elif lowered == "style":
            self._in_style = True
        elif lowered == "title":
            self._in_title = True

        if values.get("style"):
            self.style_attributes.append(values["style"] or "")
        if values.get("class"):
            self.classes.append(values["class"] or "")
        if tag.lower() == "a" and "download" in values:
            self.downloads = True
        if tag.lower() == "input" and (values.get("type") or "").lower() == "file":
            self.file_input = True

        for name in ("src", "href", "data"):
            value = values.get(name)
            if value:
                self.attribute_refs.append(value.strip())
        if values.get("srcset"):
            self.srcset_refs.extend(_srcset_urls(values["srcset"] or ""))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered == "script":
            self._script = None
        elif lowered == "style":
            self._in_style = False
        elif lowered == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._script is not None:
            self._script.chunks.append(data)
        if self._in_style:
            self.styles.append(data)
        if self._in_title:
            self.title_chunks.append(data)
        if self._script is None and not self._in_style and not self._in_title:
            self.visible_text.append(data)
