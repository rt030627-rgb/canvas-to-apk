"""Four-byte-only ``resources.arsc`` color patching for the c2a splash."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from ..errors import C2AError
from .axml import StringPool

RES_TABLE_TYPE = 0x0002
RES_TABLE_PACKAGE_TYPE = 0x0200
RES_TABLE_TYPE_TYPE = 0x0201
TYPE_INT_COLOR_MIN = 0x1C
TYPE_INT_COLOR_MAX = 0x1F
NO_ENTRY = 0xFFFFFFFF
FLAG_COMPLEX = 0x0001
FLAG_SPARSE = 0x01
FLAG_OFFSET16 = 0x02


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _error(message: str) -> C2AError:
    return C2AError("E0406", f"Could not process resources.arsc: {message}", "Check the template resource table.")


def _color_argb(color: int | str) -> int:
    if isinstance(color, bool):
        raise TypeError("bool cannot be used as a color value.")
    if isinstance(color, int):
        if 0 <= color <= 0xFFFFFFFF:
            return color
        raise ValueError("An ARGB color must be within the 32-bit range.")
    if not isinstance(color, str):
        raise TypeError("A color must be #RRGGBB, #AARRGGBB, or a 32-bit integer.")
    text = color.strip()
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 6:
            digits = "FF" + digits
        if len(digits) == 8:
            try:
                return int(digits, 16)
            except ValueError as exc:
                raise ValueError(f"Invalid ARGB color: {color!r}") from exc
    raise ValueError(f"Color must be #RRGGBB or #AARRGGBB: {color!r}")


@dataclass(frozen=True)
class SplashColorPatch:
    data: bytes
    changed: int
    warnings: tuple[dict[str, str], ...] = ()


def patch_splash_color(data: bytes, color: int | str, *, key_name: str = "c2a_splash") -> SplashColorPatch:
    """Patch matching simple color values in every configuration without rebuilding arsc."""
    argb = _color_argb(color)
    try:
        if len(data) < 12 or _u16(data, 0) != RES_TABLE_TYPE or _u32(data, 4) != len(data):
            raise _error("The RES_TABLE_TYPE header or total size is invalid.")
        root_header_size = _u16(data, 2)
        package_count = _u32(data, 8)
        if root_header_size < 12 or root_header_size > len(data):
            raise _error("The resource table header size is invalid.")
        cursor = root_header_size
        global_pool_seen = False
        changed_offsets: list[int] = []
        for _ in range(100000):
            if cursor >= len(data):
                break
            if cursor + 8 > len(data):
                raise _error("The chunk header is truncated.")
            kind, header_size, chunk_size = struct.unpack_from("<HHI", data, cursor)
            if header_size < 8 or chunk_size < header_size or cursor + chunk_size > len(data):
                raise _error(f"Invalid chunk boundary: 0x{kind:04x}")
            if kind == 0x0001 and cursor == root_header_size:
                global_pool_seen = True
            if kind == RES_TABLE_PACKAGE_TYPE:
                if header_size < 284:
                    raise _error("The package header is too short.")
                type_pool_rel = _u32(data, cursor + 268)
                key_pool_rel = _u32(data, cursor + 276)
                if type_pool_rel >= chunk_size or key_pool_rel >= chunk_size:
                    raise _error("The type/key string-pool offset exceeds the package boundary.")
                type_pool_pos = cursor + type_pool_rel
                key_pool_pos = cursor + key_pool_rel
                type_pool_size = _u32(data, type_pool_pos + 4)
                key_pool_size = _u32(data, key_pool_pos + 4)
                if type_pool_pos + type_pool_size > cursor + chunk_size or key_pool_pos + key_pool_size > cursor + chunk_size:
                    raise _error("The type/key string-pool exceeds the package boundary.")
                type_pool = StringPool(data[type_pool_pos : type_pool_pos + type_pool_size])
                key_pool = StringPool(data[key_pool_pos : key_pool_pos + key_pool_size])
                key_indices = [i for i, text in enumerate(key_pool.values) if text == key_name]
                type_id_offset = _u32(data, cursor + 284) if header_size >= 288 else 0
                wanted_type_ids = {i + 1 + type_id_offset for i, text in enumerate(type_pool.values) if text == "color"}
                sub = cursor + header_size
                package_end = cursor + chunk_size
                while sub < package_end:
                    if sub + 8 > package_end:
                        raise _error("The package child-chunk header is truncated.")
                    child_type, child_header, child_size = struct.unpack_from("<HHI", data, sub)
                    if child_header < 8 or child_size < child_header or sub + child_size > package_end:
                        raise _error("The package child-chunk boundary is invalid.")
                    if child_type == RES_TABLE_TYPE_TYPE and child_header >= 20:
                        type_id = data[sub + 8]
                        flags = data[sub + 9]
                        entry_count = _u32(data, sub + 12)
                        entries_start = _u32(data, sub + 16)
                        if type_id in wanted_type_ids and key_indices:
                            if flags & (FLAG_SPARSE | FLAG_OFFSET16):
                                raise _error("sparse/offset16 color chunks are not supported.")
                            offsets_end = sub + child_header + 4 * entry_count
                            entries_base = sub + entries_start
                            if offsets_end > sub + child_size or entries_start < child_header + 4 * entry_count or entries_base > sub + child_size:
                                raise _error("The type entry offset array exceeds the chunk boundary.")
                            for entry_index in range(entry_count):
                                entry_offset = _u32(data, sub + child_header + 4 * entry_index)
                                if entry_offset == NO_ENTRY:
                                    continue
                                entry_pos = entries_base + entry_offset
                                if entry_pos + 8 > sub + child_size:
                                    raise _error("ResTable_entry exceeds the type chunk.")
                                entry_size = _u16(data, entry_pos)
                                entry_flags = _u16(data, entry_pos + 2)
                                key_index = _u32(data, entry_pos + 4)
                                if entry_size < 8 or entry_pos + entry_size > sub + child_size:
                                    raise _error("The ResTable_entry size is invalid.")
                                if key_index not in key_indices or entry_flags & FLAG_COMPLEX:
                                    continue
                                value_pos = entry_pos + entry_size
                                if value_pos + 8 > sub + child_size:
                                    raise _error("Res_value exceeds the type chunk.")
                                value_size = _u16(data, value_pos)
                                data_type = data[value_pos + 3]
                                if value_size < 8:
                                    raise _error("The Res_value size is less than 8.")
                                if TYPE_INT_COLOR_MIN <= data_type <= TYPE_INT_COLOR_MAX:
                                    changed_offsets.append(value_pos + 4)
                    sub += child_size
            cursor += chunk_size
        if cursor != len(data):
            raise _error("The top-level chunk does not match the file size.")
        if package_count and not global_pool_seen:
            raise _error("The global string pool is missing.")
        if not changed_offsets:
            return SplashColorPatch(
                data=data,
                changed=0,
                warnings=({"code": "SPLASH_COLOR_STATIC", "severity": "warn", "detail": f"Could not find color value for {key_name} in resources.arsc."},),
            )
        patched = bytearray(data)
        for offset in changed_offsets:
            struct.pack_into("<I", patched, offset, argb)
        return SplashColorPatch(data=bytes(patched), changed=len(changed_offsets))
    except C2AError:
        raise
    except (IndexError, struct.error, OverflowError) as exc:
        raise _error(f"Truncated binary structure: {exc}") from exc
