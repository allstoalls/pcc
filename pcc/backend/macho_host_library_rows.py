"""The library image's passes over relocation rows, for CPython.

``macho_library_image`` reads millions of rows when it links a set of library
modules for the first time. These passes check a column of them at a time and
patch with one short loop per row. They give what that module's own loops
give, which run where pcc compiled the linker.
"""

from __future__ import annotations

import struct
from itertools import islice
from operator import lt

from . import macho_spec as spec
from .macho_exec import _STUB_SIZE, PAGE
from .macho_prelink import PrelinkUnavailable, _require
from .native_object_host_rows import _KINDS, _LENGTH_OF, _PCREL_OF, _ROW_BYTES, _ROW_WORDS

_UNSIGNED = int(spec.ARM64_RELOC_UNSIGNED)
_ALIGNED = bytes(range(0, 256, 4))
_TEXT_KINDS = _KINDS.replace(bytes([_UNSIGNED]), b"")
# The high byte of a Mach-O r_info holds pcrel, length, extern and type.
_MEMBER_POINTER = b"\x0e"
_MEMBER_TEXT = bytes([0x2D, 0x3D, 0x4C, 0x5D, 0x6C])
_KIND_OF_SHAPE = bytes([shape >> 4 for shape in range(256)])


def rows_are_plain(data: bytes, packed: bool, start: int, count: int, size: int,
                   symbol_count: int, is_text: bool) -> bool:
    """Whether every row is one field that names one symbol by number."""
    stride = _ROW_BYTES if packed else 8
    if start < 0 or start + count * stride > len(data):
        return False
    with memoryview(data) as view, view[start:start + count * stride] as rows, rows.cast("I") as words:
        if packed:
            kinds = rows[12::_ROW_BYTES].tobytes()
            if (kinds.translate(None, _TEXT_KINDS if is_text else bytes([_UNSIGNED]))
                    or rows[16::_ROW_BYTES] != kinds.translate(_PCREL_OF)
                    or rows[17::_ROW_BYTES] != kinds.translate(_LENGTH_OF)):
                return False
            zeros = bytes(count * 4)
            ones = b"\xff" * (count * 4)
            for column in (1, 5, 6):  # the offset's high half and the addend
                if words[column::_ROW_WORDS].tobytes() != zeros:
                    return False
            for column in (7, 8, 9, 10):  # what companion rows and section targets fill
                if words[column::_ROW_WORDS].tobytes() != ones:
                    return False
            if any(rows[13::_ROW_BYTES]) or any(rows[14::_ROW_BYTES]) or any(rows[15::_ROW_BYTES]):
                return False
        elif rows[7::8].tobytes().translate(None, _MEMBER_TEXT if is_text else _MEMBER_POINTER):
            return False
        # Uses of a text row's symbol are bounded by the target lists.
        if is_text:
            return not rows[0::stride].tobytes().translate(None, _ALIGNED)
        offsets = words[0::stride // 4].tolist()
        numbers = words[(2 if packed else 1)::stride // 4].tolist()
        if not packed:
            numbers = [number & 0xFFFFFF for number in numbers]
            offsets.reverse()
        return (max(numbers) < symbol_count and max(offsets) <= size - 8
                and all(map(lt, offsets, islice(offsets, 1, None))))


def pointer_rows(data: bytes, packed: bool, start: int, count: int) -> tuple[list[int], list[int]]:
    """The fields of one data section, by offset, and the symbols they name.

    ``rows_are_plain`` has proven the order: pcc's own ascends, a Mach-O
    object's descends.
    """
    stride = _ROW_BYTES if packed else 8
    with memoryview(data) as view, view[start:start + count * stride] as rows, rows.cast("I") as words:
        offsets = words[0::stride // 4].tolist()
        numbers = words[(2 if packed else 1)::stride // 4].tolist()
    if not packed:
        offsets.reverse()
        numbers = [number & 0xFFFFFF for number in reversed(numbers)]
    return offsets, numbers


def patch_text(text: bytearray, data: bytes, packed: bool, start: int, count: int, base: int,
               targets: list[int], stubs: int, pointers: int) -> None:
    """Resolve the rows of one code section that lies ``base`` bytes into the image.

    ``targets`` are image offsets; a negative one names a symbol the library
    lacks, which has the stub and the pointer of its ordinal.
    """
    # Distances within the image are small integers, which CPython adds and
    # shifts several times faster than whole addresses.
    calls = [target - base if target >= 0 else stubs + (-1 - target) * _STUB_SIZE - base for target in targets]
    pages = [target >> 12 if target >= 0 else None for target in targets]
    lows = [(target & 0xFFF) << 10 for target in targets]
    # A pointer is loaded only where the library has no definition.
    loads = [0x91000000 | (target & 0xFFF) << 10 if target >= 0
             else 0xF9400000 | (pointers + (-1 - target) * 8 & 0xFFF) << 7 for target in targets]
    load_pages = [target >> 12 if target >= 0 else pointers + (-1 - target) * 8 >> 12 for target in targets]
    stride = _ROW_BYTES if packed else 8
    try:
        with (memoryview(data) as view, view[start:start + count * stride] as rows, rows.cast("I") as fields,
              memoryview(text) as raw, raw.cast("I") as words):
            if packed:
                symbols = fields[2::_ROW_WORDS].tolist()
                kinds = rows[12::_ROW_BYTES].tobytes()
            else:
                symbols = [info & 0xFFFFFF for info in fields[1::2].tolist()]
                kinds = rows[7::8].tobytes().translate(_KIND_OF_SHAPE)
            for offset, symbol, kind in zip(fields[0::stride // 4].tolist(), symbols, kinds):
                slot = offset >> 2
                word = words[slot]
                if kind == 2:  # BRANCH26
                    words[slot] = word & 0xFC000000 | calls[symbol] - offset >> 2 & 0x03FFFFFF
                elif kind == 3:  # PAGE21
                    delta = pages[symbol] - (base + offset >> 12)
                    words[slot] = word & 0x9F00001F | (delta & 3) << 29 | (delta & 0x1FFFFC) << 3
                elif kind == 4:  # PAGEOFF12, scaled by a load or store's width
                    low = lows[symbol]
                    if word & 0x3B000000 == 0x39000000:
                        scale = 4 if word & 0x04800000 == 0x04800000 else word >> 30
                        if low & (0x400 << scale) - 1:
                            raise PrelinkUnavailable("a load is not aligned")
                        low >>= scale
                    words[slot] = word & 0xFFC003FF | low
                elif kind == 5:  # GOT_LOAD_PAGE21
                    delta = load_pages[symbol] - (base + offset >> 12)
                    words[slot] = word & 0x9F00001F | (delta & 3) << 29 | (delta & 0x1FFFFC) << 3
                else:  # GOT_LOAD_PAGEOFF12
                    words[slot] = loads[symbol] | word & 0x3FF
    except (IndexError, TypeError):
        # Outside the section, the symbols, or at a symbol without an address.
        raise PrelinkUnavailable("unsupported text relocation") from None


def chain_sites(region: bytearray, places: list[int], values: list[int]) -> list[int]:
    """Encode the pointers for dyld and return each page's first one."""
    starts = [0xFFFF] * (len(region) // PAGE)
    if not places:
        return starts
    _require(all([after - place >= 8 for place, after in zip(places, islice(places, 1, None))]), "pointers overlap")
    last = PAGE - 8
    read = struct.Struct("<Q").unpack_from
    write = struct.Struct("<Q").pack_into
    following = places[1:]
    following.append(1 << 62)
    page = -1
    for place, value, after in zip(places, values, following):
        within = place & PAGE - 1
        _require(within <= last and not place & 3, "a pointer is not aligned")
        word = read(region, place)[0]
        if value >= 0:
            word = value + word & 0xFFFFFFFFFFFFFFFF
            _require(word < 1 << 36, "pointer target")
        else:
            _require(word < 256, "import pointer addend")
            word = 1 << 63 | word << 24 | -1 - value
        if place >> 14 != page:
            page = place >> 14
            starts[page] = within
        if after >> 14 == page:
            word |= after - place >> 2 << 51
        write(region, place, word)
    return starts
