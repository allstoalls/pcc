"""Link a program against the library modules it shares with other programs.

A program that imports ``asyncio`` has some 260 modules, and all but its own
are the same in the next program and after the next edit. This module links
those once, together with the runtime members they use, into a library image:
code, data, symbol tables and page hashes at the places they have in every
executable that uses them. A later link adds the program's own objects behind
them and resolves only what crosses.

An executable made so has the ordinary segments, laid out like this::

    __TEXT        header, library text and stubs, program text and stubs
    (a gap in the address space, which the program's text may grow into)
    __DATA_CONST  pointers to imports, the library's first
    __DATA        library data, then program data
    __LINKEDIT    fixups, symbols, signature

so nothing the program adds moves the library: its text pages are final, and
its data pages are too, but for pointers to symbols the program defines. The
library reaches what it does not define itself through a stub and a pointer,
whether libSystem or the program turns out to define it.

Only the objects pcc's own emitter writes are taken. An object of another
shape is linked with the program, and a link the image cannot carry raises
``PrelinkUnavailable`` and takes the ordinary route, which owns all
diagnostics.
"""

from __future__ import annotations

import hashlib
import struct

from . import macho_spec as spec
from .macho_archive import RUNTIME_MAIN_ENTRY
from .macho_codesign import _page_hashes, _signature_size, build_signature_from_hashes
from .macho_exec import (
    _DROPPED_UNWIND_SECTIONS, _S_THREAD_LOCAL_REGULAR, _S_THREAD_LOCAL_VARIABLES,
    _STUB_SIZE, PAGE, TEXT_BASE, _adrp_imm, _align, _build_seg_info,
    _chained_fixups, _command_space, _data_layout_rank, _image_header, _ImageLayout,
    _ldr_uimm12, _Out, _read_patch_signed64, _unwind_rows_name_handlers,
    _validate_import_names, _validate_input_load_commands, _write_patch_u64,
)
from .macho_prelink import (
    _PLAIN_SECTION_TYPES, _POINTER_SHAPE, _STACKMAP_KEY, _TABLE_SYMBOL, _TEXT_KEY,
    DamagedPrelink, PrelinkUnavailable, _address_bytes, _apply_text, _intact, _mark_uses,
    _name_rows, _NameIndex, _pack_blobs, _pack_words, _Pointers, _read_u32, _require,
    _section_key, _unpack_blobs,
)
from .native_object import (
    _HEADER, _RELOCATION, _SECTION, _ascending_symbol_targets, _project_ordered_macho_rows,
    _project_ordered_text_rows, _relocation_fields_at, ordered_macho_text_targets,
)
from .native_object import MAGIC as _PACKED_MAGIC

_MAGIC = b"pcc.library-image.v1\n"
_DIGEST_BYTES = 32
# The header and load commands lie before the library's text.
_TEXT_START = 0x1000
# Address space for the program's text. It takes no room in the file.
_TEXT_GAP = 0x4000000
# A branch reaches 128 MiB, so all text must lie within that.
_TEXT_LIMIT = 0x7F00000
_PROGRAM_IMPORTS = 1024
_SIGNED_PAGE = 0x1000
_IDENTIFIER = b"pcc-linked"

_EXTERNAL = 1
_PRIVATE = 2
_WEAK_REFERENCE = 4
_WEAK_DEFINITION = 8
# A packed symbol's fields and the length of the name that follows them.
_SYMBOL_AND_LENGTH = struct.Struct("<IQII")
_LENGTH = struct.Struct("<I")
_SYMBOL_ROW = struct.Struct("<IIQ")
_COMPACT_UNWIND_ROW = 32
_CODE_FLAGS = spec.S_REGULAR | spec.S_ATTR_PURE_INSTRUCTIONS | spec.S_ATTR_SOME_INSTRUCTIONS
_NEXT_BITS = 0xFFF << 51


class _Piece:
    """One input section and where its bytes and relocation rows lie."""

    __slots__ = ("key", "flags", "align", "start", "size", "rows", "count", "address", "base")

    def __init__(self, key, flags: int, align: int, start: int, size: int, rows: int, count: int,
                 address: int):
        self.key = key
        self.flags = flags
        self.align = align
        self.start = start
        self.size = size
        self.rows = rows
        self.count = count
        # Where the input's own symbol values put the section.
        self.address = address
        # Its image offset, once placed; -1 for a section that is dropped.
        self.base = -1


class _Part:
    """One input object: its sections and its symbols as columns."""

    __slots__ = ("data", "packed", "pieces", "names", "places", "offsets", "flags",
                 "local_count", "defined_count")

    def __init__(self, data: bytes, packed: bool, pieces, names, places, offsets, flags):
        self.data = data
        self.packed = packed
        self.pieces = pieces
        self.names = names
        self.places = places
        self.offsets = offsets
        self.flags = flags
        self.local_count = 0
        self.defined_count = 0
        _check_symbols(self)


def _check_symbols(part: _Part) -> None:
    """Prove the order and the ranges that every later pass relies on."""
    stage = 0
    sizes = [0] + [piece.size for piece in part.pieces]
    count = len(part.names)
    for index in range(count):
        place = part.places[index]
        flags = part.flags[index]
        kind = 2 if place == 0 else flags & _EXTERNAL
        if kind != stage:
            _require(kind > stage, "symbols are not in canonical order")
            if stage == 0:
                part.local_count = index
            if kind == 2:
                part.defined_count = index
            stage = kind
        if kind != 2:
            _require(part.offsets[index] < sizes[place] and not flags & _WEAK_DEFINITION,
                     "unsupported symbol definition")
    if stage == 0:
        part.local_count = count
    if stage != 2:
        part.defined_count = count
    names = b"\0" + b"\0".join(part.names) + b"\0"
    _require(names.isascii() and names.count(b"\0") == count + 1 and b"\0\0" not in names,
             "unsupported symbol name")


def _packed_part(data: bytes) -> _Part:
    """The columns of one object in pcc's own format."""
    magic, section_count, symbol_count = _HEADER.unpack_from(data, 0)
    _require(magic == _PACKED_MAGIC, "not a packed object")
    cursor = _HEADER.size
    size = _LENGTH.unpack_from(data, cursor)[0]
    cursor += 4
    names = []
    places = []
    offsets = []
    flags = []
    read = _SYMBOL_AND_LENGTH.unpack_from
    for _index in range(symbol_count):
        end = cursor + size
        names.append(data[cursor:end])
        # The length that follows is the next name's, or the first segment's.
        place, offset, flag, size = read(data, end)
        places.append(place)
        offsets.append(offset)
        flags.append(flag)
        cursor = end + 20
    pieces = []
    for index in range(section_count):
        if index:
            size = _LENGTH.unpack_from(data, cursor)[0]
            cursor += 4
        segment = data[cursor:cursor + size].decode("ascii")
        cursor += size
        size = _LENGTH.unpack_from(data, cursor)[0]
        cursor += 4
        name = data[cursor:cursor + size].decode("ascii")
        cursor += size
        section_flags, align, zeros, length, count, regions = _SECTION.unpack_from(data, cursor)
        cursor += _SECTION.size
        _require(not zeros, "a section without contents")
        rows = cursor + length
        pieces.append(_Piece((segment, name), section_flags, align, cursor, length, rows, count, 0))
        cursor = rows + count * _RELOCATION.size + regions * 16
    _require(cursor == len(data), "truncated packed object")
    return _Part(data, True, pieces, names, places, offsets, flags)


def _member_part(obj: spec.MachOObject) -> _Part:
    """The columns of one Mach-O member of the runtime archive."""
    header = obj.header
    _require(header["filetype"] == spec.MH_OBJECT and header["cputype"] == spec.CPU_TYPE_ARM64
             and header["cpusubtype"] == spec.CPU_SUBTYPE_ARM64_ALL, "not an arm64 object")
    pieces = []
    for section in obj.sections():
        key = _section_key(section)
        _require(section["flags"] & spec.SECTION_TYPE not in (spec.S_ZEROFILL, 0x12) or key in _DROPPED_UNWIND_SECTIONS,
                 "a section without contents")
        pieces.append(_Piece(key, section["flags"], section["align"], section["offset"], section["size"],
                             section["reloff"], section["nreloc"], section["addr"]))
    names = []
    places = []
    offsets = []
    flags = []
    for symbol in obj.symbols():
        kind = symbol["n_type"] & spec.N_TYPE
        place = symbol["n_sect"]
        flag = 0
        if symbol["n_type"] & spec.N_EXT:
            flag |= _EXTERNAL
        if symbol["n_type"] & spec.N_PEXT:
            flag |= _PRIVATE
        offset = 0
        if kind == spec.N_UNDF:
            _require(flag & _EXTERNAL and place == 0 and symbol["n_value"] == 0, "undefined symbol shape")
            if symbol["n_desc"] & spec.N_WEAK_REF:
                flag |= _WEAK_REFERENCE
        else:
            _require(kind == spec.N_SECT and 1 <= place <= len(pieces), "unsupported symbol type")
            if symbol["n_desc"] & spec.N_WEAK_DEF:
                flag |= _WEAK_DEFINITION
            offset = symbol["n_value"] - pieces[place - 1].address
            _require(offset >= 0, "a symbol lies before its section")
        names.append(symbol["name"].encode("utf-8", "surrogateescape"))
        places.append(place)
        offsets.append(offset)
        flags.append(flag)
    return _Part(obj.data, False, pieces, names, places, offsets, flags)


def _admit_part(part: _Part) -> None:
    """Refuse a section or relocation the image has no place for."""
    symbol_count = len(part.names)
    for piece in part.pieces:
        kind = piece.flags & spec.SECTION_TYPE
        _require(piece.start >= 0 and piece.start + piece.size <= len(part.data), "truncated section")
        if piece.key in _DROPPED_UNWIND_SECTIONS:
            _require(piece.key == ("__LD", "__compact_unwind") and not _names_handlers(part, piece),
                     "unwind handlers")
            continue
        if piece.key == _TEXT_KEY:
            _require(kind == spec.S_REGULAR and piece.size % 4 == 0, "unexpected text section")
        else:
            _require(piece.key[0] == "__DATA" and piece.key != _STACKMAP_KEY
                     and not piece.flags & spec.S_ATTR_PURE_INSTRUCTIONS
                     and kind in (*_PLAIN_SECTION_TYPES, _S_THREAD_LOCAL_REGULAR, _S_THREAD_LOCAL_VARIABLES),
                     "unsupported section " + piece.key[1])
        _require(piece.align <= 12, "unsupported section alignment")
        _require(not piece.count or _rows_are_plain(part, piece, symbol_count), "unsupported relocation")
    text_places = {index + 1 for index in range(len(part.pieces)) if part.pieces[index].key == _TEXT_KEY}
    for index in range(part.defined_count):
        if part.places[index] in text_places:
            _require(part.offsets[index] % 4 == 0, "a text symbol is not aligned")


def _names_handlers(part: _Part, piece: _Piece) -> bool:
    """Whether an unwind row points at a personality routine or its data."""
    for index in range(piece.count):
        if part.packed:
            offset = _relocation_fields_at(part.data, piece.rows + index * 44)[0]
        else:
            offset = _read_u32(part.data, piece.rows + index * 8)
        if offset % _COMPACT_UNWIND_ROW:
            return True
    return False


def _rows_are_plain(part: _Part, piece: _Piece, symbol_count: int) -> bool:
    """Whether every row is one field that names one symbol."""
    is_text = piece.key == _TEXT_KEY
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        from .macho_host_library_rows import rows_are_plain
        return rows_are_plain(part.data, part.packed, piece.rows, piece.count, piece.size, symbol_count, is_text)
    if part.packed:
        if _ascending_symbol_targets(part.data, piece.rows, piece.count, piece.size, symbol_count) is None:
            return False
        for index in range(piece.count):
            if (_read_u32(part.data, piece.rows + index * 44 + 12) != 0) != is_text:
                return False
        return True
    if is_text:
        return ordered_macho_text_targets(
            part.data, piece.rows, piece.count, piece.size, symbol_count) is not None
    for index in range(piece.count):
        offset = _read_u32(part.data, piece.rows + index * 8)
        info = _read_u32(part.data, piece.rows + index * 8 + 4)
        if info >> 24 != 0x0E or info & 0xFFFFFF >= symbol_count or offset > piece.size - 8:
            return False
    return True


# --- building -----------------------------------------------------------------

class _Section:
    """One output section of the library's data."""

    __slots__ = ("key", "flags", "align", "size", "pieces", "offset")

    def __init__(self, key, flags: int):
        self.key = key
        self.flags = flags
        self.align = 0
        self.size = 0
        self.pieces = []
        self.offset = 0


def _merge_sections(parts: list[_Part]) -> tuple[_Section, list[_Section]]:
    """Give every piece its place in one section per name, in input order."""
    sections = {}
    for part in parts:
        for piece in part.pieces:
            if piece.key in _DROPPED_UNWIND_SECTIONS:
                continue
            section = sections.get(piece.key)
            if section is None:
                section = _Section(piece.key, piece.flags & spec.SECTION_TYPE)
                sections[piece.key] = section
            _require(section.flags & spec.SECTION_TYPE == piece.flags & spec.SECTION_TYPE,
                     "section type conflict")
            section.flags |= piece.flags & spec.SECTION_ATTRIBUTES
            section.align = max(section.align, piece.align)
            base = _align(section.size, 1 << piece.align)
            piece.base = base
            section.pieces.append((part, piece))
            section.size = base + piece.size
    text = sections.pop(_TEXT_KEY, None)
    _require(text is not None, "the library has no text")
    data = [section for section in sections.values() if section.size]
    data.sort(key=_data_layout_rank)
    return text, data


def _section_bytes(section: _Section, prepared) -> bytes:
    """A section's payload with its alignment gaps."""
    chunks = []
    cursor = 0
    for part, piece in section.pieces:
        gap = piece.base - section.offset - cursor
        if gap:
            chunks.append(b"\0" * gap)
        chunks.append(prepared(part, piece))
        cursor += gap + piece.size
    return b"".join(chunks)


class _Addresses:
    """Where the symbols of the library are, by input object."""

    __slots__ = ("names", "holes", "weak", "stubs", "pointers")

    def __init__(self):
        self.names = {}
        # Names the library uses and does not define, in ordinal order.
        self.holes = {}
        self.weak = []
        self.stubs = 0
        self.pointers = 0


def _collect_names(parts: list[_Part]) -> _Addresses:
    known = _Addresses()
    for part in parts:
        for index in range(part.local_count, part.defined_count):
            _require(part.names[index] not in known.names, "a symbol is defined twice")
            known.names[part.names[index]] = 0
    weak = {}
    for part in parts:
        for index in range(part.defined_count, len(part.names)):
            name = part.names[index]
            if name not in known.names:
                weak[name] = weak.get(name, True) and bool(part.flags[index] & _WEAK_REFERENCE)
    for name in sorted(weak):
        known.holes[name] = len(known.holes)
        known.weak.append(weak[name])
    return known


def _defined_addresses(part: _Part) -> list[int]:
    """The image offset of each definition of one object."""
    bases = [0] + [piece.base for piece in part.pieces]
    result = []
    for index in range(part.defined_count):
        result.append(bases[part.places[index]] + part.offsets[index])
    return result


def _symbol_targets(part: _Part, addresses: list[int], known: _Addresses) -> list[int]:
    """Per symbol an image offset, or ``-1 - ordinal`` for one the library lacks."""
    result = list(addresses)
    for index in range(part.defined_count, len(part.names)):
        name = part.names[index]
        hole = known.holes.get(name, -1)
        result.append(known.names[name] if hole < 0 else -1 - hole)
    return result


def _patched_text(part: _Part, piece: _Piece, targets: list[int], known: _Addresses) -> bytearray:
    """One object's code with every relocation resolved."""
    data = bytearray(part.data[piece.start:piece.start + piece.size])
    if not piece.count:
        return data
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        from .macho_host_library_rows import patch_text
        patch_text(data, part.data, part.packed, piece.rows, piece.count, piece.base, targets,
                   known.stubs, known.pointers)
        return data
    # The rows name symbols by number, and the shared projection by name.
    labels = [str(number) for number in range(len(targets))]
    numbers = {labels[number]: number for number in range(len(labels))}
    if part.packed:
        rows = _project_ordered_text_rows(part.data, piece.rows, piece.count, 0, labels, numbers)
    else:
        rows = _project_ordered_macho_rows(part.data, piece.rows, piece.count, 0, labels, numbers)
    stubs = [-1 if target >= 0 else known.stubs + (-1 - target) * _STUB_SIZE for target in targets]
    slots = {number: known.pointers + (-1 - targets[number]) * 8
             for number in range(len(targets)) if targets[number] < 0}
    _apply_text(rows, ((0, piece.count),), data, piece.base,
                _address_bytes([max(target, -1) for target in targets]), _address_bytes(stubs), slots)
    return data


def _data_sites(part: _Part, piece: _Piece, targets: list[int], thread_start: int, thread_end: int,
                region: bytearray, start: int, places: list[int], values: list[int]) -> None:
    """Append each pointer field's place in the data and what it points at."""
    descriptors = piece.flags & spec.SECTION_TYPE == _S_THREAD_LOCAL_VARIABLES
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython" and not descriptors:
        from .macho_host_library_rows import pointer_rows
        offsets, numbers = pointer_rows(part.data, part.packed, piece.rows, piece.count)
        first = piece.base - start
        places.extend([first + offset for offset in offsets])
        values.extend([targets[number] for number in numbers])
        return
    rows = []
    if part.packed:
        for index in range(piece.count):
            at = piece.rows + index * 44
            rows.append((_read_u32(part.data, at), _read_u32(part.data, at + 8)))
    else:
        for index in range(piece.count):
            at = piece.rows + index * 8
            rows.append((_read_u32(part.data, at), _read_u32(part.data, at + 4) & 0xFFFFFF))
        rows.sort()
    base = piece.base - start
    for offset, symbol in rows:
        target = targets[symbol]
        if descriptors:
            if thread_start <= target < thread_end:
                _write_patch_u64(region, base + offset, target - thread_start)
                continue
            _write_patch_u64(region, base + offset, 0)
        places.append(base + offset)
        values.append(target)


def _chain_sites(region: bytearray, places: list[int], values: list[int]) -> list[int]:
    """Encode the pointers for dyld and return each page's first one."""
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        from .macho_host_library_rows import chain_sites
        return chain_sites(region, places, values)
    starts = [0xFFFF] * (len(region) // PAGE)
    count = len(places)
    for index in range(count):
        place = places[index]
        page = place // PAGE
        _require(place % 4 == 0 and place % PAGE <= PAGE - 8, "a pointer is not aligned")
        _require(index == 0 or place >= places[index - 1] + 8, "pointers overlap")
        word = _pointer_word(_read_patch_signed64(region, place), values[index])
        if index + 1 < count and places[index + 1] // PAGE == page:
            word |= ((places[index + 1] - place) // 4) << 51
        if starts[page] == 0xFFFF:
            starts[page] = place % PAGE
        _write_patch_u64(region, place, word)
    return starts


def _pointer_word(addend: int, value: int) -> int:
    if value < 0:
        _require(0 <= addend < 256, "import pointer addend")
        return (1 << 63) | (addend << 24) | (-1 - value)
    _require(0 <= value + addend < (1 << 36), "pointer target")
    return value + addend


def _symbol_rows(parts: list[_Part], all_addresses, numbers, external: bool, size: int):
    """nlist rows and the names of one kind of definition, ``size`` bytes in."""
    rows = []
    strings = []
    pack = _SYMBOL_ROW.pack
    for position in range(len(parts)):
        part = parts[position]
        addresses = all_addresses[position]
        kinds = [0] + [numbers.get(piece.key, 0) << 8 | spec.N_SECT for piece in part.pieces]
        first = part.local_count if external else 0
        last = part.defined_count if external else part.local_count
        for index in range(first, last):
            place = part.places[index]
            name = part.names[index]
            kind = kinds[place]
            if part.pieces[place - 1].base < 0:
                continue  # a label in dropped unwind rows
            if external:
                kind |= spec.N_EXT
                if part.flags[index] & _PRIVATE:
                    kind |= spec.N_PEXT
            rows.append(pack(size, kind, TEXT_BASE + addresses[index]))
            strings.append(name)
            size += len(name) + 1
    strings.append(b"")
    return b"".join(rows), strings, size


def read_objects(objects: list[bytes]) -> list:
    """Each packed object's columns, or None for one the image cannot take."""
    result = []
    for data in objects:
        part = None
        try:
            part = _packed_part(data)
            _admit_part(part)
        except (PrelinkUnavailable, struct.error, UnicodeDecodeError, IndexError):
            part = None
        result.append(part)
    return result


def external_names(part: _Part) -> tuple[list[str], list[str]]:
    """What an object defines for others, and what it needs from them."""
    defined = [name.decode("ascii") for name in part.names[part.local_count:part.defined_count]]
    needed = [part.names[index].decode("ascii") for index in range(part.defined_count, len(part.names))
              if not part.flags[index] & _WEAK_REFERENCE]
    return defined, needed


def build_library_image(objects: list, members: list[bytes], member_numbers) -> bytes:
    """The image of these objects, from ``read_objects``, and runtime members.

    There may be no objects. It names the objects it could not take by
    position, and its members by their positions in the archive.
    """
    parts = [part for part in objects if part is not None]
    left_out = [position for position in range(len(objects)) if objects[position] is None]
    _require(len(parts) > 0 or not objects and len(members) > 0, "no object fits the image")
    parsed = [spec.parse_object(member) for member in members]
    _validate_input_load_commands(parsed)
    for obj in parsed:
        part = _member_part(obj)
        _admit_part(part)
        parts.append(part)

    known = _collect_names(parts)
    text, data = _merge_sections(parts)
    text.offset = _align(_TEXT_START, 1 << text.align)
    known.stubs = _align(text.offset + text.size, 4)
    text_end = _align(known.stubs + len(known.holes) * _STUB_SIZE, _SIGNED_PAGE)
    _require(text_end < _TEXT_LIMIT, "library text exceeds a branch's reach")
    pointer_start = _align(text_end, PAGE) + _TEXT_GAP
    pointer_size = _align(8 * (len(known.holes) + _PROGRAM_IMPORTS), PAGE)
    known.pointers = pointer_start
    data_start = pointer_start + pointer_size
    cursor = data_start
    thread_start = thread_end = 0
    for section in data:
        section.offset = _align(cursor, 1 << section.align)
        cursor = section.offset + section.size
        if section.flags & spec.SECTION_TYPE == _S_THREAD_LOCAL_REGULAR:
            _require(thread_end == 0, "several thread data sections")
            thread_start = section.offset
            thread_end = cursor
    data_size = _align(cursor - data_start, PAGE)
    for section in [text] + data:
        for _part, piece in section.pieces:
            piece.base += section.offset

    all_addresses = [_defined_addresses(part) for part in parts]
    for position in range(len(parts)):
        part = parts[position]
        for index in range(part.local_count, part.defined_count):
            known.names[part.names[index]] = all_addresses[position][index]
    all_targets = {}
    for position in range(len(parts)):
        all_targets[id(parts[position])] = _symbol_targets(parts[position], all_addresses[position], known)

    code = [b"\0" * (text.offset - _TEXT_START), _section_bytes(
        text, lambda part, piece: _patched_text(part, piece, all_targets[id(part)], known))]
    code.append(b"\0" * (known.stubs - text.offset - text.size))
    code.append(stub_bodies(known.stubs, [known.pointers + 8 * index for index in range(len(known.holes))]))
    code_bytes = b"".join(code)
    code_bytes += b"\0" * (text_end - _TEXT_START - len(code_bytes))

    chunks = []
    cursor = data_start
    for section in data:
        chunks.append(b"\0" * (section.offset - cursor))
        chunks.append(_section_bytes(
            section, lambda part, piece: part.data[piece.start:piece.start + piece.size]))
        cursor = section.offset + section.size
    chunks.append(b"\0" * (data_start + data_size - cursor))
    region = bytearray(b"".join(chunks))
    places = []
    values = []
    for section in data:
        for part, piece in section.pieces:
            if piece.count:
                _data_sites(part, piece, all_targets[id(part)], thread_start, thread_end,
                            region, data_start, places, values)
    starts = _chain_sites(region, places, values)
    # A pointer to a symbol the program may define is written again then.
    open_fields = []
    for index in range(len(places)):
        if values[index] < 0:
            open_fields.append(places[index])
            open_fields.append(-1 - values[index])

    # The program's text and stubs come third and fourth, the pointers fifth.
    numbers = {_TEXT_KEY: 1}
    for index in range(len(data)):
        numbers[data[index].key] = 6 + index
    local_rows, local_names, size = _symbol_rows(parts, all_addresses, numbers, False, 1)
    external_rows, external_names, size = _symbol_rows(parts, all_addresses, numbers, True, size)
    strings = b"\0" + b"\0".join(local_names) + b"\0".join(external_names)
    _require(len(strings) == size and size < 1 << 31, "symbol name table")
    external_names.pop()
    first_name = len(strings) - sum([len(name) + 1 for name in external_names])
    name_starts = []
    for name in external_names:
        name_starts.append(first_name)
        first_name += len(name) + 1

    lines = ["\t".join(["I"] + [str(value) for value in (
        text.offset, text.size, text.flags, text.align, known.stubs, text_end, pointer_start, pointer_size,
        data_start, len(region))])]
    for section in data:
        lines.append("\t".join(["S", section.key[0], section.key[1], str(section.flags), str(section.align),
                                str(section.offset), str(section.size)]))
    for name, ordinal in known.holes.items():
        lines.append("\t".join(["H", name.decode("ascii"), "1" if known.weak[ordinal] else "0"]))
    lines.append("\t".join(["X"] + [str(position) for position in left_out]))
    lines.append("\t".join(["M"] + [str(position) for position in member_numbers]))
    data_bytes = bytes(region)
    blobs = [
        code_bytes, data_bytes, local_rows, external_rows, strings,
        _name_rows([name + b"\0" for name in external_names], name_starts, list(range(len(external_names)))),
        _pack_words(open_fields), struct.pack("<" + str(len(starts)) + "H", *starts),
        _page_hashes(code_bytes, len(code_bytes), False), _page_hashes(data_bytes, len(data_bytes), False),
    ]
    return _pack_blobs(lines, blobs)


def stub_bodies(start: int, pointers: list[int]) -> bytes:
    """Stubs from image offset ``start``, one jump through each pointer."""
    words = []
    for index in range(len(pointers)):
        at = start + index * _STUB_SIZE
        words.append(_adrp_imm(0x90000010, (pointers[index] >> 12) - (at >> 12)))
        words.append(_ldr_uimm12(0xF9400210, pointers[index] & 0xFFF, 8))
        words.append(0xD61F0200)
    return _pack_words(words)


# --- the file -----------------------------------------------------------------

def sealed(contents: bytes) -> list[bytes]:
    """A file's bytes, with a digest that proves them whole."""
    return [_MAGIC, hashlib.sha256(contents).digest(), contents]


def unsealed(data: bytes) -> bytes:
    start = len(_MAGIC) + _DIGEST_BYTES
    _intact(data[:len(_MAGIC)] == _MAGIC)
    contents = data[start:]
    _intact(hashlib.sha256(contents).digest() == data[len(_MAGIC):start])
    return contents


class LibraryImage:
    """A decoded image. Links only read it."""

    __slots__ = ("text_offset", "text_size", "text_flags", "text_align", "stubs", "text_end",
                 "pointers", "pointer_size", "data_start", "data_size", "sections", "holes", "weak",
                 "left_out", "members", "code", "data", "local_rows", "external_rows", "strings",
                 "exports", "open_fields", "page_starts", "code_hashes", "data_hashes")

    def __init__(self, contents: bytes):
        lines, blobs = _unpack_blobs(contents)
        self.sections = []
        self.holes = []
        self.weak = []
        self.left_out = []
        self.members = []
        fields = lines[0].split("\t")
        _intact(fields[0] == "I" and len(fields) == 11 and len(blobs) == 10)
        values = [int(value) for value in fields[1:]]
        self.text_offset = values[0]
        self.text_size = values[1]
        self.text_flags = values[2]
        self.text_align = values[3]
        self.stubs = values[4]
        self.text_end = values[5]
        self.pointers = values[6]
        self.pointer_size = values[7]
        self.data_start = values[8]
        self.data_size = values[9]
        for line in lines[1:]:
            fields = line.split("\t")
            if fields[0] == "S":
                self.sections.append((fields[1], fields[2], int(fields[3]), int(fields[4]),
                                      int(fields[5]), int(fields[6])))
            elif fields[0] == "H":
                self.holes.append(fields[1])
                self.weak.append(fields[2] == "1")
            elif fields[0] == "X":
                self.left_out = [int(value) for value in fields[1:]]
            else:
                _intact(fields[0] == "M")
                self.members = [int(value) for value in fields[1:]]
        self.code = blobs[0]
        self.data = blobs[1]
        self.local_rows = blobs[2]
        self.external_rows = blobs[3]
        self.strings = blobs[4]
        self.exports = _NameIndex(blobs[4], blobs[5])
        self.open_fields = blobs[6]
        self.page_starts = blobs[7]
        self.code_hashes = blobs[8]
        self.data_hashes = blobs[9]
        _intact(len(self.code) == self.text_end - _TEXT_START and len(self.data) == self.data_size)

    def export_address(self, number: int) -> int:
        """The image offset of one exported symbol."""
        return struct.unpack_from("<Q", self.external_rows, number * 16 + 8)[0] - TEXT_BASE

    def defines(self, names: list[str]) -> list[int]:
        """Each name's number among the exported symbols, or -1."""
        return self.exports.find_all(names)


# --- linking ------------------------------------------------------------------

class _Spot:
    """One section of the image, as its header describes it."""

    __slots__ = ("segname", "sectname", "flags", "align_log2", "addr", "fileoff", "vm_size",
                 "reserved1", "reserved2", "zerofill_size")

    def __init__(self, segname: str, sectname: str, flags: int, align: int, offset: int,
                 file_offset: int, size: int):
        self.segname = segname
        self.sectname = sectname
        self.flags = flags
        self.align_log2 = align
        self.addr = TEXT_BASE + offset
        self.fileoff = file_offset
        self.vm_size = size
        self.reserved1 = 0
        self.reserved2 = 0
        self.zerofill_size = 0


def _program_section_name(name: str) -> str:
    """The program's part of a section, next to the library's own."""
    return name[:8] + "_program"


class _Imports:
    """What the program and the library take from libSystem, by ordinal."""

    __slots__ = ("names", "weak", "ordinals", "stub_at", "slot_at", "slot_count")

    def __init__(self, image: LibraryImage):
        self.names = list(image.holes)
        self.weak = list(image.weak)
        self.ordinals = {}
        self.stub_at = {}
        self.slot_at = {}
        for index in range(len(self.names)):
            name = self.names[index]
            self.ordinals[name] = index
            self.stub_at[name] = TEXT_BASE + image.stubs + index * _STUB_SIZE
            self.slot_at[name] = TEXT_BASE + image.pointers + index * 8
        self.slot_count = len(self.names)


def link_with_library_image(image: LibraryImage, view, *, identifier: bytes = _IDENTIFIER) -> list[bytes]:
    """Link the program merged in ``view``; return the signed file in pieces."""
    symbols = view.symbols()
    names = [symbol["name"] for symbol in symbols]
    for name in names:
        _require(name and name.isascii() and "\0" not in name, "program symbol name")
    uses = _mark_uses(view, view.sections(), len(symbols))
    numbers = image.defines(names)

    # Place the program's sections behind the library's.
    text = None
    text_section = None
    data_out = []
    by_section = {}
    data_end = image.data_start + image.data_size
    for section in view.sections():
        key = _section_key(section)
        if key in _DROPPED_UNWIND_SECTIONS:
            _require(not _unwind_rows_name_handlers(view, section, True), "program unwind handlers")
            continue
        payload = view.section_data(section)
        _require(key != _STACKMAP_KEY and len(payload) == section["size"]
                 and section["flags"] & spec.SECTION_TYPE in _PLAIN_SECTION_TYPES, "program section " + key[1])
        out = _Out(key[0], _program_section_name(key[1]), section["flags"], section["align"], bytearray(payload))
        if key[0] == "__TEXT":
            _require(key == _TEXT_KEY and text is None, "program section " + key[1])
            text = out
            text_section = section
            out.addr = TEXT_BASE + _align(image.text_end, 1 << out.align_log2)
        else:
            _require(key[0] == "__DATA", "program section " + key[1])
            data_end = _align(data_end, 1 << out.align_log2)
            out.addr = TEXT_BASE + data_end
            data_end += len(out.data)
            data_out.append((out, section))
        by_section[section["_pcc_source_index"]] = (out, section["addr"])
    _require(text is not None, "the program has no text")

    # Bind names both ways: the program may define what the library lacks.
    imports = _Imports(image)
    hole_count = len(imports.names)
    provided = {}
    addresses = []
    fresh = []
    for index in range(len(symbols)):
        symbol = symbols[index]
        name = names[index]
        if symbol["n_type"] & spec.N_TYPE != spec.N_UNDF:
            place = by_section.get(symbol["n_sect"] - 1)
            _require(place is not None and not symbol["n_desc"], "program symbol placement")
            address = place[0].addr + symbol["n_value"] - place[1]
            if symbol["n_type"] & spec.N_EXT:
                _require(numbers[index] < 0 and name != _TABLE_SYMBOL, "the program defines a library symbol")
                if name in imports.ordinals:
                    provided[name] = address
            addresses.append(address)
        elif numbers[index] >= 0:
            addresses.append(TEXT_BASE + image.export_address(numbers[index]))
        else:
            addresses.append(-1)
            weak = bool(symbol["n_desc"] & spec.N_WEAK_REF)
            ordinal = imports.ordinals.get(name, -1)
            if ordinal >= 0:
                imports.weak[ordinal] = imports.weak[ordinal] and weak
                continue
            _require(uses[index] & 1, "an import has no relocation")
            imports.ordinals[name] = len(imports.names)
            imports.names.append(name)
            imports.weak.append(weak)
            if uses[index] & 2:
                fresh.append(name)
    _require(len(fresh) <= _PROGRAM_IMPORTS, "too many program imports")
    stubs = _align(text.addr - TEXT_BASE + len(text.data), 4)
    for name in fresh:
        imports.stub_at[name] = TEXT_BASE + stubs + 12 * (imports.slot_count - hole_count)
        imports.slot_at[name] = TEXT_BASE + image.pointers + 8 * imports.slot_count
        imports.slot_count += 1
    program_end = stubs + _STUB_SIZE * len(fresh)
    _require(program_end <= _TEXT_LIMIT and program_end <= image.pointers, "program text exceeds a branch's reach")

    # The program's own relocations.
    rows = view.compact_relocation_rows(text_section)
    if rows:
        runs = view._ordered_text_runs(text_section, rows)
        _require(runs is not None, "program text relocations are not ordered")
        _apply_text(
            rows, runs, text.data, text.addr, _address_bytes(addresses),
            _address_bytes([imports.stub_at.get(names[index], -1) if addresses[index] < 0 else -1
                            for index in range(len(names))]),
            {index: imports.slot_at[names[index]] for index in range(len(names))
             if addresses[index] < 0 and names[index] in imports.slot_at},
        )
    pointers = _Pointers(0, 0)
    for out, section in data_out:
        rows = view.compact_relocation_rows(section)
        for at in range(0, len(rows), 12):
            _require(_read_u32(rows, at + 8) == _POINTER_SHAPE, "unsupported program data relocation")
            number = _read_u32(rows, at + 4)
            pointers.add(out, _read_u32(rows, at), addresses[number], imports.ordinals.get(names[number], 0))

    # What the library left open and the program defines.
    library_data = image.data
    data_hashes = image.data_hashes
    if provided:
        library_data, data_hashes = _close_fields(image, provided)
    table = _import_table(imports, provided)
    actual = [index for index in range(len(imports.names)) if imports.names[index] not in provided]
    _validate_import_names([imports.names[index] for index in actual],
                           {imports.names[index] for index in actual if imports.weak[index]})
    slots = _Out("__DATA_CONST", "__got", spec.S_REGULAR, 3, bytearray(8 * imports.slot_count),
                 addr=TEXT_BASE + image.pointers)
    slot_words = []
    for name, address in imports.slot_at.items():
        target = provided.get(name, -1)
        word = (1 << 63) | imports.ordinals[name] if target < 0 else target - TEXT_BASE
        slot_words.append((address, slots, address - slots.addr, word))

    # The file: the gap takes address space only.
    text_size = _align(program_end, PAGE)
    gap = image.pointers - text_size
    slots.fileoff = image.pointers - gap
    infos = {
        2: _build_seg_info(slot_words, slots.addr, image.pointer_size, image.pointers),
        3: _data_page_info(image, pointers.sites, data_end),
    }
    fixups = _chained_fixups(infos, 5, table[0], {}, table[1])
    data_file_end = _align(data_end, PAGE) - gap
    spots = [
        _Spot("__TEXT", "__text", image.text_flags, image.text_align, image.text_offset, image.text_offset,
              image.text_size),
        _Spot("__TEXT", "__stubs", _CODE_FLAGS, 2, image.stubs, image.stubs, _STUB_SIZE * hole_count),
        _Spot("__TEXT", text.sectname, text.flags, text.align_log2, text.addr - TEXT_BASE, text.addr - TEXT_BASE,
              len(text.data)),
        _Spot("__TEXT", _program_section_name("__stubs"), _CODE_FLAGS, 2, stubs, stubs, _STUB_SIZE * len(fresh)),
    ]
    data_spots = []
    for segment, name, flags, align, offset, size in image.sections:
        data_spots.append(_Spot(segment, name, flags, align, offset, offset - gap, size))
    for out, _section in data_out:
        out.fileoff = out.addr - TEXT_BASE - gap
        data_spots.append(out)
    layout = _ImageLayout(
        spots, *_command_space(len(spots), 1, len(data_spots), 0, frameworks=False, exports=False),
        text_size, image.pointers - gap, image.data_start - gap, image.data_start - gap, data_end - gap,
        data_file_end, data_file_end, data_file_end, data_file_end + gap, 0,
        data_file_end, data_file_end + gap, gap,
    )

    section_numbers = {text_section["_pcc_source_index"]: 3}
    for index in range(len(data_out)):
        section_numbers[data_out[index][1]["_pcc_source_index"]] = 6 + len(image.sections) + index
    nlists, strings, local_count, external_count = _symbol_table(
        image, symbols, addresses, section_numbers, imports, actual)
    symtab_off = _align(data_file_end + len(fixups), 8)
    strtab_off = symtab_off + len(nlists)
    exports_off = strtab_off + len(strings)
    sig_off = _align(exports_off, 16)

    entry = -1
    for name in (RUNTIME_MAIN_ENTRY, "_main"):
        number = image.defines([name])[0]
        if entry < 0 and number >= 0:
            entry = image.export_address(number)
        elif entry < 0 and name in names and symbols[names.index(name)]["n_type"] & spec.N_EXT:
            entry = addresses[names.index(name)] - TEXT_BASE
    _require(0 <= entry < program_end, "no entry point")
    page_count = (sig_off + _SIGNED_PAGE - 1) // _SIGNED_PAGE
    sig_size = _signature_size(sig_off, identifier)
    header = _image_header(
        layout, slots, data_spots, [],
        fixups=fixups, fixups_off=data_file_end, nlists=nlists, symtab_off=symtab_off,
        strtab=strings, strtab_off=strtab_off, exports=b"", exports_off=exports_off,
        n_local=local_count, n_extdef=external_count, n_imports=len(actual),
        entry_offset=entry, minos=(12, 0), frameworks=False, sig_off=sig_off, sig_size=sig_size,
        thread_locals=any([flags & spec.SECTION_TYPE == _S_THREAD_LOCAL_VARIABLES
                           for _segment, _name, flags, _align_log2, _offset, _size in image.sections]),
    )
    _require(len(header) <= _TEXT_START, "load commands exceed their page")

    program_text = _filled([(image.text_end, b""), (text.addr - TEXT_BASE, bytes(text.data)),
                            (stubs, stub_bodies(stubs, [imports.slot_at[name] - TEXT_BASE for name in fresh]))],
                           text_size)
    program_data = _filled([(image.data_start + image.data_size, b"")]
                           + [(out.addr - TEXT_BASE, bytes(out.data)) for out, _section in data_out],
                           _align(data_end, PAGE))
    linkedit = _filled([(data_file_end, fixups), (symtab_off, nlists), (strtab_off, strings)], sig_off)
    pieces = [
        header + b"\0" * (_TEXT_START - len(header)), image.code, program_text,
        bytes(slots.data) + b"\0" * (image.pointer_size - len(slots.data)), library_data, program_data, linkedit,
    ]
    hashes = []
    for piece in pieces:
        if piece is image.code:
            hashes.append(image.code_hashes)
        elif piece is library_data:
            hashes.append(data_hashes)
        else:
            hashes.append(_page_hashes(piece, len(piece), False))
    joined = b"".join(hashes)
    _require(len(joined) == page_count * 32, "signed pages")
    pieces.append(build_signature_from_hashes(
        joined, sig_off, identifier=identifier, exec_seg_base=0, exec_seg_limit=text_size, exec_seg_flags=1))
    _require(len(pieces[-1]) == sig_size, "signature size")
    return pieces


def _filled(items: list[tuple[int, bytes]], end: int) -> bytes:
    """Bytes at increasing offsets, from the first offset to ``end``."""
    parts = []
    cursor = items[0][0]
    for offset, data in items:
        _require(offset >= cursor, "output overlaps")
        parts.append(b"\0" * (offset - cursor))
        parts.append(data)
        cursor = offset + len(data)
    _require(end >= cursor, "output overlaps")
    parts.append(b"\0" * (end - cursor))
    return b"".join(parts)


def _close_fields(image: LibraryImage, provided) -> tuple[bytes, bytes]:
    """Point the library's open data fields at the program's definitions."""
    targets = {}
    for ordinal in range(len(image.holes)):
        address = provided.get(image.holes[ordinal], -1)
        if address >= 0:
            targets[ordinal] = address - TEXT_BASE
    changes = []
    for at in range(0, len(image.open_fields), 8):
        target = targets.get(_read_u32(image.open_fields, at + 4), -1)
        if target >= 0:
            changes.append((_read_u32(image.open_fields, at), target))
    if not changes:
        return image.data, image.data_hashes
    data = bytearray(image.data)
    pages = set()
    for place, target in changes:
        word = struct.unpack_from("<Q", data, place)[0]
        struct.pack_into("<Q", data, place, target + (word >> 24 & 0xFF) | word & _NEXT_BITS)
        pages.add(place // _SIGNED_PAGE)
        pages.add((place + 7) // _SIGNED_PAGE)
    hashes = bytearray(image.data_hashes)
    for page in pages:
        start = page * _SIGNED_PAGE
        hashes[page * 32:page * 32 + 32] = hashlib.sha256(bytes(data[start:start + _SIGNED_PAGE])).digest()
    return bytes(data), bytes(hashes)


def _import_table(imports: _Imports, provided) -> tuple[list[str], set[str]]:
    """The names dyld binds, by ordinal, and the weak ones.

    The ordinal of a name the program provides stays, because the library's
    fields hold the others. No field uses it, so it repeats a real import.
    """
    spare = ""
    for name in imports.names:
        if name not in provided:
            spare = name
            break
    _require(spare != "", "the executable imports nothing")
    names = [spare if name in provided else name for name in imports.names]
    return names, {imports.names[index] for index in range(len(names))
                   if imports.weak[index] and imports.names[index] not in provided}


def _data_page_info(image: LibraryImage, sites, data_end: int) -> bytes:
    """The chain starts of __DATA: the library's pages, then the program's."""
    starts = image.page_starts
    if sites:
        first = image.data_start + image.data_size
        starts += _build_seg_info(
            sites, TEXT_BASE + first, _align(data_end, PAGE) - first, first)[22:]
    count = len(starts) // 2
    _require(0 < count < 0x10000, "fixup pages")
    return struct.pack("<IHHQIH", 22 + len(starts), PAGE, 6, image.data_start, 0, count) + starts


def _symbol_table(image: LibraryImage, symbols, addresses: list[int], section_numbers, imports: _Imports,
                  actual: list[int]) -> tuple[bytes, bytes, int, int]:
    """Symbol rows and names: locals, externals and imports, the library's first."""
    size = len(image.strings)
    strings = [image.strings]
    rows = [image.local_rows]
    counts = [len(image.local_rows) // 16, len(image.external_rows) // 16]
    for external in (0, 1):
        if external:
            rows.append(image.external_rows)
        for index in range(len(symbols)):
            symbol = symbols[index]
            if (symbol["n_type"] & spec.N_TYPE == spec.N_UNDF
                    or (1 if symbol["n_type"] & spec.N_EXT else 0) != external):
                continue
            kind = spec.N_SECT | symbol["n_type"] & (spec.N_EXT | spec.N_PEXT)
            rows.append(_SYMBOL_ROW.pack(size, kind | section_numbers[symbol["n_sect"] - 1] << 8, addresses[index]))
            name = symbol["name"].encode("ascii") + b"\0"
            strings.append(name)
            size += len(name)
            counts[external] += 1
    for index in actual:
        name = imports.names[index].encode("ascii") + b"\0"
        flags = (1 << 8) | (spec.N_WEAK_REF if imports.weak[index] else 0)
        rows.append(_SYMBOL_ROW.pack(size, spec.N_UNDF | spec.N_EXT | flags << 16, 0))
        strings.append(name)
        size += len(name)
    strings.append(b"\0" * (-size % 8))
    return b"".join(rows), b"".join(strings), counts[0], counts[1]
