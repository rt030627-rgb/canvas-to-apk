"""Value-only Android binary XML (AXML) parsing and patching for P1-4."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

from ..errors import C2AError

NO_INDEX = 0xFFFFFFFF
TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11
TYPE_INT_BOOLEAN = 0x12
TYPE_INT_COLOR_MIN = 0x1C
TYPE_INT_COLOR_MAX = 0x1F
UTF8_FLAG = 0x100
SORTED_FLAG = 0x1
ANDROID_NS = "http://schemas.android.com/apk/res/android"
_PACKAGE_PERMISSION_ELEMENTS = {
    "permission",
    "permission-tree",
    "permission-group",
    "uses-permission",
    "uses-permission-sdk-23",
    "uses-permission-sdk-m",
}
RES_STRING_POOL_TYPE = 0x0001
RES_XML_TYPE = 0x0003
RES_XML_START_NAMESPACE = 0x0100
RES_XML_END_NAMESPACE = 0x0101
RES_XML_START_ELEMENT = 0x0102
RES_XML_END_ELEMENT = 0x0103
RES_XML_CDATA = 0x0104


def _fail(message: str) -> C2AError:
    return C2AError("E0401", f"The binary manifest could not be parsed: {message}", "Check the template APK again.")


def _u16(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _put_u32(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into("<I", data, offset, value & 0xFFFFFFFF)


def _read_length8(data: bytes, offset: int) -> tuple[int, int]:
    if offset >= len(data):
        raise _fail("The string length is truncated.")
    first = data[offset]
    if first & 0x80:
        if offset + 1 >= len(data):
            raise _fail("The UTF-8 length field is truncated.")
        return ((first & 0x7F) << 8) | data[offset + 1], offset + 2
    return first, offset + 1


def _write_length8(length: int) -> bytes:
    if length < 0 or length > 0x7FFF:
        raise _fail("The UTF-8 string length is out of range.")
    if length <= 0x7F:
        return bytes((length,))
    return bytes((0x80 | (length >> 8), length & 0xFF))


def _read_length16(data: bytes, offset: int) -> tuple[int, int]:
    if offset + 2 > len(data):
        raise _fail("The UTF-16 length field is truncated.")
    first = _u16(data, offset)
    if first & 0x8000:
        if offset + 4 > len(data):
            raise _fail("The extended UTF-16 length field is truncated.")
        return ((first & 0x7FFF) << 16) | _u16(data, offset + 2), offset + 4
    return first, offset + 2


def _write_length16(length: int) -> bytes:
    if length < 0 or length > 0x7FFFFFFF:
        raise _fail("The UTF-16 string length is out of range.")
    if length <= 0x7FFF:
        return struct.pack("<H", length)
    return struct.pack("<HH", 0x8000 | (length >> 16), length & 0xFFFF)


def encode_mutf8_entry(text: str) -> bytes:
    """Encode an Android UTF-8 string-pool entry (UTF-16 and byte lengths)."""
    utf16 = text.encode("utf-16-le", "surrogatepass")
    units = [utf16[i] | (utf16[i + 1] << 8) for i in range(0, len(utf16), 2)]
    encoded = bytearray()
    for unit in units:
        if unit == 0:
            encoded.extend(b"\xc0\x80")
        elif unit <= 0x7F:
            encoded.append(unit)
        elif unit <= 0x7FF:
            encoded.extend((0xC0 | (unit >> 6), 0x80 | (unit & 0x3F)))
        else:
            encoded.extend((0xE0 | (unit >> 12), 0x80 | ((unit >> 6) & 0x3F), 0x80 | (unit & 0x3F)))
    return _write_length8(len(units)) + _write_length8(len(encoded)) + bytes(encoded) + b"\0"


def decode_mutf8_entry(data: bytes, offset: int = 0) -> tuple[str, int]:
    units_len, cursor = _read_length8(data, offset)
    byte_len, cursor = _read_length8(data, cursor)
    end = cursor + byte_len
    if end >= len(data) or data[end] != 0:
        raise _fail("The UTF-8 string has no terminator byte.")
    payload = data[cursor:end]
    units: list[int] = []
    i = 0
    while i < len(payload):
        b0 = payload[i]
        if b0 < 0x80:
            unit, step = b0, 1
        elif (b0 & 0xE0) == 0xC0 and i + 1 < len(payload):
            unit, step = ((b0 & 0x1F) << 6) | (payload[i + 1] & 0x3F), 2
        elif (b0 & 0xF0) == 0xE0 and i + 2 < len(payload):
            unit = ((b0 & 0x0F) << 12) | ((payload[i + 1] & 0x3F) << 6) | (payload[i + 2] & 0x3F)
            step = 3
        else:
            raise _fail("Invalid Modified UTF-8 bytes.")
        units.append(unit)
        i += step
    if len(units) != units_len:
        raise _fail("The UTF-16 length of the UTF-8 string does not match.")
    raw = b"".join(struct.pack("<H", unit) for unit in units)
    try:
        return raw.decode("utf-16-le", "surrogatepass"), end + 1
    except UnicodeDecodeError as exc:
        raise _fail(f"UTF-16 surrogate error: {exc}") from exc


def encode_utf16_entry(text: str) -> bytes:
    raw = text.encode("utf-16-le", "surrogatepass")
    units = len(raw) // 2
    return _write_length16(units) + raw + b"\0\0"


def decode_utf16_entry(data: bytes, offset: int = 0) -> tuple[str, int]:
    length, cursor = _read_length16(data, offset)
    end = cursor + length * 2
    if end + 2 > len(data) or data[end : end + 2] != b"\0\0":
        raise _fail("The UTF-16 string has no terminator word.")
    try:
        return data[cursor:end].decode("utf-16-le", "surrogatepass"), end + 2
    except UnicodeDecodeError as exc:
        raise _fail(f"UTF-16 string decoding error: {exc}") from exc


class StringPool:
    """Parsed string pool preserving each unchanged entry's original bytes."""

    def __init__(self, chunk: bytes):
        if len(chunk) < 28 or _u16(chunk, 0) != RES_STRING_POOL_TYPE:
            raise _fail("The string-pool chunk header is invalid.")
        self.original = chunk
        self.header_size = _u16(chunk, 2)
        self.chunk_size = _u32(chunk, 4)
        self.string_count = _u32(chunk, 8)
        self.style_count = _u32(chunk, 12)
        self.flags = _u32(chunk, 16)
        self.strings_start = _u32(chunk, 20)
        self.styles_start = _u32(chunk, 24)
        if self.header_size < 28 or self.chunk_size != len(chunk):
            raise _fail("The string-pool size/header length is invalid.")
        offsets_end = self.header_size + 4 * (self.string_count + self.style_count)
        if offsets_end > len(chunk) or self.strings_start < offsets_end or self.strings_start > len(chunk):
            raise _fail("The string-pool offset array is out of range.")
        self.string_offsets = [_u32(chunk, self.header_size + 4 * i) for i in range(self.string_count)]
        style_offset_start = self.header_size + 4 * self.string_count
        self.style_offsets = [
            _u32(chunk, style_offset_start + 4 * i) for i in range(self.style_count)
        ]
        self.string_data_end = self.styles_start if self.styles_start else self.chunk_size
        if self.string_data_end < self.strings_start or self.string_data_end > self.chunk_size:
            raise _fail("The string-data boundary is invalid.")
        data = chunk[self.strings_start : self.string_data_end]
        self.entries: list[bytes] = []
        self.values: list[str] = []
        for rel in self.string_offsets:
            if rel >= len(data):
                raise _fail("The string offset is outside the data area.")
            if self.flags & UTF8_FLAG:
                value, end = decode_mutf8_entry(data, rel)
            else:
                value, end = decode_utf16_entry(data, rel)
            self.entries.append(data[rel:end])
            self.values.append(value)
        self._dirty = False

    def get(self, index: int) -> str:
        if index == NO_INDEX or index < 0 or index >= len(self.values):
            raise _fail(f"Invalid string index: {index}")
        return self.values[index]

    def encoded_entry(self, text: str) -> bytes:
        return encode_mutf8_entry(text) if self.flags & UTF8_FLAG else encode_utf16_entry(text)

    def set(self, index: int, text: str) -> None:
        if index < 0 or index >= len(self.values):
            raise _fail(f"Invalid string index: {index}")
        self.values[index] = text
        self.entries[index] = self.encoded_entry(text)
        self.flags &= ~SORTED_FLAG
        self._dirty = True

    def append(self, text: str) -> int:
        self.values.append(text)
        self.entries.append(self.encoded_entry(text))
        self.string_count += 1
        self.flags &= ~SORTED_FLAG
        self._dirty = True
        return len(self.values) - 1

    def to_bytes(self) -> bytes:
        if not self._dirty:
            return self.original
        offsets: list[int] = []
        string_data = bytearray()
        for entry in self.entries:
            offsets.append(len(string_data))
            string_data.extend(entry)
        # String pools keep the style data on a 4-byte boundary.
        string_data.extend(b"\0" * ((-len(string_data)) % 4))
        header = bytearray(self.original[: self.header_size])
        struct.pack_into("<I", header, 8, self.string_count)
        struct.pack_into("<I", header, 12, self.style_count)
        struct.pack_into("<I", header, 16, self.flags)
        strings_start = self.header_size + 4 * (self.string_count + self.style_count)
        styles_start = strings_start + len(string_data) if self.styles_start else 0
        struct.pack_into("<I", header, 20, strings_start)
        struct.pack_into("<I", header, 24, styles_start)
        out = bytearray(header)
        for offset in offsets:
            out.extend(struct.pack("<I", offset))
        for offset in self.style_offsets:
            out.extend(struct.pack("<I", offset))
        out.extend(string_data)
        if self.styles_start:
            out.extend(self.original[self.styles_start :])
        struct.pack_into("<I", out, 4, len(out))
        return bytes(out)


@dataclass
class Chunk:
    kind: int
    data: bytes


@dataclass
class Attribute:
    chunk_index: int
    element: str
    name: str
    namespace: str | None
    index: int
    offset: int
    raw_index: int
    data_type: int
    data: int


class BinaryXml:
    """AXML document with safe access to existing attributes only."""

    def __init__(self, data: bytes):
        try:
            if len(data) < 8 or _u16(data, 0) != RES_XML_TYPE:
                raise _fail("The file chunk type is not RES_XML_TYPE.")
            self.header_size = _u16(data, 2)
            self.size = _u32(data, 4)
            if self.header_size < 8 or self.size != len(data):
                raise _fail("The file header size differs from the actual length.")
            self._original_header = data[: self.header_size]
            self.chunks: list[Chunk] = []
            cursor = self.header_size
            while cursor < len(data):
                if cursor + 8 > len(data):
                    raise _fail("The chunk header is truncated.")
                kind, header_size, size = struct.unpack_from("<HHI", data, cursor)
                if header_size < 8 or size < header_size or cursor + size > len(data):
                    raise _fail(f"Invalid chunk boundary: 0x{kind:04x}")
                self.chunks.append(Chunk(kind, data[cursor : cursor + size]))
                cursor += size
            if cursor != len(data):
                raise _fail("The chunk end does not match the document length.")
            pool_indexes = [i for i, item in enumerate(self.chunks) if item.kind == RES_STRING_POOL_TYPE]
            if len(pool_indexes) != 1:
                raise _fail(f"Expected exactly one string pool, found {len(pool_indexes)}")
            self.pool_index = pool_indexes[0]
            self.pool = StringPool(self.chunks[self.pool_index].data)
        except (IndexError, struct.error) as exc:
            raise _fail(f"Truncated binary structure: {exc}") from exc

    def _string(self, index: int) -> str | None:
        return None if index == NO_INDEX else self.pool.get(index)

    def attributes(self) -> list[Attribute]:
        result: list[Attribute] = []
        current_element: str | None = None
        for chunk_index, chunk in enumerate(self.chunks):
            if chunk.kind == RES_XML_START_ELEMENT:
                raw = chunk.data
                if len(raw) < 36:
                    raise _fail("The START_ELEMENT header is truncated.")
                name_index = _u32(raw, 20)
                current_element = self.pool.get(name_index)
                attr_start = _u16(raw, 24)
                attr_size = _u16(raw, 26)
                attr_count = _u16(raw, 28)
                start = 16 + attr_start
                if attr_size < 20 or start + attr_size * attr_count > len(raw):
                    raise _fail("The attribute array exceeds the START_ELEMENT chunk boundary.")
                for number in range(attr_count):
                    offset = start + number * attr_size
                    ns_index = _u32(raw, offset)
                    attr_name_index = _u32(raw, offset + 4)
                    raw_index = _u32(raw, offset + 8)
                    value_size = _u16(raw, offset + 12)
                    if value_size < 8:
                        raise _fail("The typedValue size is less than 8.")
                    data_type = raw[offset + 15]
                    value_data = _u32(raw, offset + 16)
                    result.append(
                        Attribute(
                            chunk_index=chunk_index,
                            element=current_element,
                            name=self.pool.get(attr_name_index),
                            namespace=self._string(ns_index),
                            index=number,
                            offset=offset,
                            raw_index=raw_index,
                            data_type=data_type,
                            data=value_data,
                        )
                    )
            elif chunk.kind == RES_XML_END_ELEMENT:
                current_element = None
        return result

    def _attribute_values(self, attr: Attribute) -> tuple[int, ...]:
        raw = self.chunks[attr.chunk_index].data
        offset = attr.offset
        refs = []
        raw_index = _u32(raw, offset + 8)
        if raw_index != NO_INDEX:
            refs.append(raw_index)
        data_type = raw[offset + 15]
        data_index = _u32(raw, offset + 16)
        if data_type == TYPE_STRING and data_index != NO_INDEX:
            refs.append(data_index)
        return tuple(dict.fromkeys(refs))

    def get_attribute(self, attr: Attribute) -> str:
        raw = self.chunks[attr.chunk_index].data
        data_type = raw[attr.offset + 15]
        if data_type != TYPE_STRING:
            raise _fail(f"Attribute {attr.element}.{attr.name} is not a string")
        index = _u32(raw, attr.offset + 16)
        return self.pool.get(index)

    def _referrers(self, wanted: int) -> set[tuple[Any, ...]]:
        owners: set[tuple[Any, ...]] = set()
        for ci, chunk in enumerate(self.chunks):
            raw = chunk.data
            if chunk.kind in (RES_XML_START_NAMESPACE, RES_XML_END_NAMESPACE):
                if len(raw) >= 24:
                    for pos, label in ((16, "prefix"), (20, "uri")):
                        if _u32(raw, pos) == wanted:
                            owners.add((ci, label))
            elif chunk.kind in (RES_XML_START_ELEMENT, RES_XML_END_ELEMENT):
                if len(raw) >= 24:
                    for pos, label in ((16, "ns"), (20, "name")):
                        if _u32(raw, pos) == wanted:
                            owners.add((ci, label))
                if chunk.kind == RES_XML_START_ELEMENT and len(raw) >= 36:
                    start = 16 + _u16(raw, 24)
                    stride = _u16(raw, 26)
                    count = _u16(raw, 28)
                    for ai in range(count):
                        off = start + ai * stride
                        refs = [(off, "attr_ns"), (off + 4, "attr_name"), (off + 8, "attr_raw")]
                        if raw[off + 15] == TYPE_STRING:
                            refs.append((off + 16, "attr_value"))
                        for pos, label in refs:
                            if _u32(raw, pos) == wanted:
                                owners.add((ci, label, ai))
            elif chunk.kind == RES_XML_CDATA and len(raw) >= 28:
                refs = {_u32(raw, 16)}
                if raw[23] == TYPE_STRING:
                    refs.add(_u32(raw, 24))
                if wanted in refs:
                    owners.add((ci, "cdata"))
        return owners

    def _write_string(self, attr: Attribute, value: str, *, fixed_bytes: int | None = None) -> None:
        chunk = self.chunks[attr.chunk_index]
        raw = bytearray(chunk.data)
        off = attr.offset
        if raw[off + 15] != TYPE_STRING:
            raise _fail(f"Attribute {attr.element}.{attr.name} typedValue is not a string")
        indexes = self._attribute_values(attr)
        if not indexes:
            raise _fail(f"Attribute {attr.element}.{attr.name} has no string index")
        chosen: dict[int, int] = {}
        for old_index in indexes:
            encoded = self.pool.encoded_entry(value)
            if fixed_bytes is not None and len(encoded) != fixed_bytes:
                raise C2AError("E0403", f"Fixed-length string byte length mismatch: {len(encoded)} != {fixed_bytes}", "Check the 18-character package rule.")
            if len(self._referrers(old_index)) > 1:
                new_index = self.pool.append(value)
            else:
                self.pool.set(old_index, value)
                new_index = old_index
            chosen[old_index] = new_index
        old_raw = _u32(raw, off + 8)
        if old_raw != NO_INDEX:
            _put_u32(raw, off + 8, chosen[old_raw])
        old_data = _u32(raw, off + 16)
        _put_u32(raw, off + 16, chosen[old_data])
        self.chunks[attr.chunk_index] = Chunk(chunk.kind, bytes(raw))

    def _write_int(self, attr: Attribute, value: int, allowed_types: tuple[int, ...]) -> None:
        raw = bytearray(self.chunks[attr.chunk_index].data)
        off = attr.offset
        if raw[off + 15] not in allowed_types:
            raise _fail(f"Attribute {attr.element}.{attr.name} has an unexpected typedValue type")
        _put_u32(raw, off + 8, NO_INDEX)
        _put_u32(raw, off + 16, value)
        self.chunks[attr.chunk_index] = Chunk(self.chunks[attr.chunk_index].kind, bytes(raw))

    def _find(self, element: str, name: str, namespace: str | None) -> Attribute:
        matches = [
            attr
            for attr in self.attributes()
            if attr.element == element and attr.name == name and attr.namespace == namespace
        ]
        if not matches:
            ns_label = "android:" if namespace == ANDROID_NS else ""
            raise C2AError("E0402", f"Manifest is missing attribute {element}.{ns_label}{name}", "Modify the template if the attribute must be added.")
        return matches[0]

    def package(self) -> str:
        attr = self._find("manifest", "package", None)
        return self.get_attribute(attr)

    def patch(
        self,
        *,
        package: str | None = None,
        name: str | None = None,
        version_code: int | None = None,
        version_name: str | None = None,
        orientation: str | int | None = None,
        allow_backup: bool | None = None,
    ) -> bytes:
        attrs = self.attributes()
        old_package = self.package()
        # Patch package-scoped provider authorities before changing the package string.
        if package is not None:
            permission_names = [
                attr for attr in attrs
                if attr.element in _PACKAGE_PERMISSION_ELEMENTS
                and attr.name == "name"
                and attr.namespace == ANDROID_NS
            ]
            for attr in permission_names:
                permission_name = self.get_attribute(attr)
                if permission_name.startswith(old_package + "."):
                    self._write_string(attr, package + permission_name[len(old_package):])

            authorities = [
                attr for attr in attrs
                if attr.element == "provider" and attr.name == "authorities" and attr.namespace == ANDROID_NS
            ]
            for attr in authorities:
                authority = self.get_attribute(attr)
                parts = authority.split(";")
                changed = [package + part[len(old_package):] if part.startswith(old_package + ".") else part for part in parts]
                if changed != parts:
                    self._write_string(attr, ";".join(changed))
            self._write_string(self._find("manifest", "package", None), package, fixed_bytes=len(self.pool.encoded_entry(old_package)))

        if name is not None:
            self._write_string(self._find("application", "label", ANDROID_NS), name)
        if version_code is not None:
            self._write_int(self._find("manifest", "versionCode", ANDROID_NS), version_code, (TYPE_INT_DEC, TYPE_INT_HEX))
        if version_name is not None:
            self._write_string(self._find("manifest", "versionName", ANDROID_NS), version_name)
        if orientation is not None:
            mapping = {"portrait": 1, "landscape": 0, "unspecified": -1}
            value = mapping.get(orientation, orientation) if isinstance(orientation, str) else orientation
            if isinstance(value, bool) or not isinstance(value, int) or value not in (-1, 0, 1):
                raise C2AError("E0108", f"Unsupported screen orientation: {orientation!r}", "Use portrait, landscape, or unspecified.")
            self._write_int(self._find("activity", "screenOrientation", ANDROID_NS), value, (TYPE_INT_DEC, TYPE_INT_HEX))
        if allow_backup is not None:
            self._write_int(
                self._find("application", "allowBackup", ANDROID_NS),
                0xFFFFFFFF if allow_backup else 0,
                (TYPE_INT_BOOLEAN,),
            )

        chunks = list(self.chunks)
        chunks[self.pool_index] = Chunk(RES_STRING_POOL_TYPE, self.pool.to_bytes())
        body = b"".join(chunk.data for chunk in chunks)
        header = bytearray(self.original_header)
        struct.pack_into("<I", header, 4, self.header_size + len(body))
        return bytes(header) + body

    @property
    def original_header(self) -> bytes:
        return getattr(self, "_original_header", b"")


def patch_manifest(
    data: bytes,
    *,
    package: str | None = None,
    name: str | None = None,
    version_code: int | None = None,
    version_name: str | None = None,
    orientation: str | int | None = None,
    allow_backup: bool | None = None,
) -> bytes:
    """Patch existing manifest values without adding or removing attributes."""
    document = BinaryXml(data)
    document._original_header = data[: document.header_size]
    return document.patch(
        package=package,
        name=name,
        version_code=version_code,
        version_name=version_name,
        orientation=orientation,
        allow_backup=allow_backup,
    )


def read_manifest_values(data: bytes) -> dict[str, Any]:
    """Return decoded package, application label, build values, and provider authorities."""
    document = BinaryXml(data)
    result: dict[str, Any] = {"package": document.package(), "authorities": []}
    for attr in document.attributes():
        if attr.namespace == ANDROID_NS and attr.name in {"label", "versionName", "authorities"}:
            value: Any = document.get_attribute(attr)
        elif attr.namespace == ANDROID_NS and attr.name in {"versionCode", "screenOrientation", "allowBackup"}:
            value = attr.data
            if attr.name == "screenOrientation" and value >= 0x80000000:
                value -= 0x100000000
            if attr.name == "allowBackup":
                value = value != 0
        else:
            continue
        if attr.name == "authorities":
            result["authorities"].append(value)
        else:
            result[attr.name] = value
    return result
