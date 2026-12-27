"""Link a program against its runtime without merging the runtime again.

Nearly all of a small program's link is the runtime archive's: some 126
members, 48 thousand symbols and 900 thousand relocations that are the same
for every program that selects those members. This module stores that part
once, already merged, and a later link adds only the program's own objects.

The stored part is one blob per selected member set. It keeps

* each merged section's payload, and where every member's piece of it lies;
* the relocations that depend on the final layout. A branch between two
  runtime functions does not: ``__text`` moves as one block, so its branches
  are resolved when the blob is built;
* a symbol table template and a sorted name index.

A link then places the program's sections and the members' pieces exactly
where ``macho_link`` would, resolves the remaining relocations and writes the
image with ``macho_exec``'s own layout, fixup, header and signature code. The
image is byte for byte the one an ordinary link produces. Every input outside
that contract raises ``PrelinkUnavailable`` and takes the ordinary link, which
also owns all diagnostics.
"""

from __future__ import annotations

import struct
from typing import cast

from pcc import i64
from pcc.extern import c_int64, c_obj, c_ptr, extern
from pcc.unsafe import (
    abi_constant, calloc, free, load_i32, load_i64, malloc, ptr_is_null,
    ptr_to_int, store_i32, store_i64,
)

from . import macho_spec as spec
from .macho_archive import RUNTIME_MAIN_ENTRY, _RUNTIME_ROOT_SCANNER
from .macho_codesign import _CD_HEADER_SIZE, _align8
from .macho_exec import (
    _DROPPED_UNWIND_SECTIONS, _NATIVE_PATCH_WORDS, _S_THREAD_LOCAL_REGULAR,
    _S_THREAD_LOCAL_VARIABLES, _STUB_SIZE, _VENEER_ISLAND_SPAN, _VENEER_SIZE,
    TEXT_BASE, _adrp_imm, _align, _apply_native_text_rows,
    _build_seg_info, _chained_fixups, _data_layout_rank, _finish_executable_image,
    _image_header, _layout_image, _ldr_uimm12, _mark_native_row_symbols,
    _native_patch_target, _Out,
    _pageoff12, _read_patch_signed64, _read_patch_word,
    _unwind_rows_name_handlers, _validate_import_names, _write_patch_u64,
    _write_patch_word,
)
from .macho_link import _TEXT_CHUNK_BYTES, LinkError, link_relocatable_native
from .macho_parallel import OutputRegion
from .native_object import OwnedMergedSourceView
from .precise_stackmap import (
    ARCH_AARCH64, PRECISE_STACKMAP_TABLE_SYMBOL, validate_stack_map_payload,
)

_MAGIC = b"pcc.prelinked-runtime.v1\n"
_TEXT_KEY = ("__TEXT", "__text")
_STACKMAP_KEY = ("__DATA", "__pcc_stackmaps")
_TABLE_SYMBOL = "_" + PRECISE_STACKMAP_TABLE_SYMBOL
_S_MOD_INIT_FUNC_POINTERS = 0x9
_PLAIN_SECTION_TYPES = (spec.S_REGULAR, _S_MOD_INIT_FUNC_POINTERS)
# r_pcrel 0, r_length 3, r_extern 1, ARM64_RELOC_UNSIGNED: a plain pointer.
_POINTER_SHAPE = 0x00010300
_ROW = struct.Struct("<III")
_SYMBOL_ROW = struct.Struct("<IIII")
_NLIST = struct.Struct("<IBBHQ")

_py_bytes_new: "extern" = extern("py_bytes_new", (c_ptr, c_int64), c_obj)


class PrelinkUnavailable(Exception):
    """This link is outside the prelinked contract: use the ordinary one."""


class DamagedPrelink(PrelinkUnavailable):
    """A stored file does not hold what its writer wrote."""


def _require(condition, reason: str) -> None:
    if not condition:
        raise PrelinkUnavailable(reason)


def _intact(condition) -> None:
    if not condition:
        raise DamagedPrelink("damaged prelinked file")


def _read_u32(data: bytes, offset: int) -> int:
    """One little-endian word; the caller keeps ``offset`` inside ``data``."""
    if _NATIVE_PATCH_WORDS:
        return load_i32(data, abi_constant("object.bytes.data_offset") + offset) & 0xFFFFFFFF
    return int.from_bytes(data[offset:offset + 4], "little")


def _pack_words(values: list[int]) -> bytes:
    """Little-endian u32 rows without one ``struct`` call per row."""
    count: int = len(values)
    if not _NATIVE_PATCH_WORDS:
        return struct.pack("<" + str(count) + "I", *values)
    table = malloc(count * 4 + 1)
    if ptr_is_null(table):
        raise MemoryError("prelinked table allocation failed")
    try:
        at: int = 0
        for value in values:
            _require(0 <= value <= 0xFFFFFFFF, "a prelinked table value exceeds 32 bits")
            store_i32(table, at, value)
            at += 4
        result = _py_bytes_new(table, count * 4)
        if ptr_is_null(result):
            raise MemoryError("prelinked table allocation failed")
        return result
    finally:
        free(table)


def _section_key(section: dict) -> tuple[str, str]:
    return section["segname_str"], section["sectname_str"]


# --- blobs --------------------------------------------------------------------

def _pack_blobs(lines: list[str], blobs: list[bytes]) -> bytes:
    """A text table and binary parts, with their sizes in front."""
    parts = ["\n".join(lines).encode("utf-8")]
    parts.extend(blobs)
    sizes = struct.pack("<Q", len(parts)) + b"".join([struct.pack("<Q", len(part)) for part in parts])
    return b"".join([_MAGIC, sizes] + parts + [_MAGIC])


def _unpack_blobs(data: bytes) -> tuple[list[str], list[bytes]]:
    cursor = len(_MAGIC)
    _intact(len(data) >= cursor + 8 and data[:cursor] == _MAGIC)
    count = struct.unpack_from("<Q", data, cursor)[0]
    cursor += 8
    _intact(0 < count < 256 and cursor + count * 8 <= len(data))
    sizes = struct.unpack_from("<" + str(count) + "Q", data, cursor)
    cursor += count * 8
    _intact(cursor + sum(sizes) + len(_MAGIC) == len(data) and data[-len(_MAGIC):] == _MAGIC)
    parts = []
    for size in sizes:
        parts.append(data[cursor:cursor + size])
        cursor += size
    return parts[0].decode("utf-8").split("\n"), parts[1:]


class _NameIndex:
    """Exact lookup in NUL-terminated names, through a sorted offset table."""

    __slots__ = ("names", "rows", "count")

    def __init__(self, names: bytes, rows: bytes):
        self.names = names
        self.rows = rows
        self.count = len(rows) // 8

    def find(self, name: str) -> int:
        """The value stored with ``name``, or -1."""
        key = name.encode("utf-8") + b"\0"
        size = len(key)
        low = 0
        high = self.count
        while low < high:
            middle = (low + high) // 2
            start = _read_u32(self.rows, middle * 8)
            found = self.names[start:start + size]
            if found == key:
                return _read_u32(self.rows, middle * 8 + 4)
            if found < key:
                low = middle + 1
            else:
                high = middle
        return -1

    def find_all(self, names: list[str]) -> list[int]:
        """``find`` of every name. One search costs a dozen slices, one table row about one."""
        if len(names) * 8 < self.count:
            return [self.find(name) for name in names]
        table = self.names
        words = struct.unpack("<" + str(self.count * 2) + "I", self.rows)
        known = {}
        for row in range(self.count):
            start = words[row * 2]
            known[table[start:table.index(b"\0", start)].decode("utf-8")] = words[row * 2 + 1]
        return [known.get(name, -1) for name in names]


def _name_rows(encoded: list[bytes], starts: list[int], values: list[int]) -> bytes:
    words = []
    for _name, index in sorted([(encoded[index], index) for index in range(len(encoded))]):
        words.append(starts[index])
        words.append(values[index])
    return _pack_words(words)


# --- member selection ---------------------------------------------------------

class ArchiveIndex:
    """Which members an archive link selects, without reading the archive."""

    __slots__ = ("names", "needs", "member_count")

    def __init__(self, names: _NameIndex, needs: list[list[int]]):
        self.names = names
        self.needs = needs
        self.member_count = len(needs)

    def select(self, defined, pending, already=()) -> list[int]:
        """Member positions ``macho_archive.select_members`` would pull.

        ``already`` lists members a library image holds. They are not in the
        result, and what they need was selected with them.
        """
        find = self.names.find
        ours = list(defined)
        members = self.names.find_all(ours)
        for position in range(len(ours)):
            _require(members[position] < 0, "an object replaces the runtime symbol " + ours[position])
        selected = [False] * self.member_count
        for member in already:
            selected[member] = True
        work = [member for member in self.names.find_all(list(pending)) if member >= 0]
        scanner = find(_RUNTIME_ROOT_SCANNER)
        startup = find(RUNTIME_MAIN_ENTRY)
        main = find("_main")
        while work:
            member = work.pop()
            if not selected[member]:
                selected[member] = True
                work.extend(self.needs[member])
            if (not work and startup >= 0 and not selected[startup]
                    and scanner >= 0 and selected[scanner]
                    and ("_main" in defined or (main >= 0 and selected[main]))):
                work.append(startup)
        for member in already:
            selected[member] = False
        return [index for index in range(self.member_count) if selected[index]]


def encode_archive_index(members) -> bytes:
    owner = {}
    for position in range(len(members)):
        for name in members[position].defines:
            _require(name not in owner, "the archive defines a symbol twice")
            owner[name] = position
    lines = []
    for position in range(len(members)):
        needs = set()
        for name in members[position].undefined:
            provider = owner.get(name, position)
            if provider != position:
                needs.add(provider)
        lines.append(" ".join([str(value) for value in sorted(needs)]))
    encoded = []
    starts = []
    values = []
    cursor = 0
    for name, position in owner.items():
        raw = name.encode("utf-8") + b"\0"
        encoded.append(raw)
        starts.append(cursor)
        values.append(position)
        cursor += len(raw)
    return _pack_blobs(lines, [b"".join(encoded), _name_rows(encoded, starts, values)])


def decode_archive_index(data: bytes) -> ArchiveIndex:
    lines, blobs = _unpack_blobs(data)
    _intact(len(blobs) == 2)
    needs = [[int(value) for value in line.split()] for line in lines]
    return ArchiveIndex(_NameIndex(blobs[0], blobs[1]), needs)


# --- building -----------------------------------------------------------------

def _member_pieces(members, sizes: dict, index_of: dict) -> list[tuple[int, int, int, int, int]]:
    """``(section, offset, size, align, member)`` of every placed input section."""
    pieces = []
    cursors = {}
    for position in range(len(members)):
        for section in spec.parse_object(members[position].data).sections():
            key = _section_key(section)
            if key in _DROPPED_UNWIND_SECTIONS:
                continue
            _require(key in index_of, "a member section was merged elsewhere")
            align = section["align"]
            base = _align(cursors.get(key, 0), 1 << align)
            pieces.append((index_of[key], base, section["size"], align, position))
            cursors[key] = base + section["size"]
    for key in index_of:
        _require(cursors.get(key, 0) == sizes[key], "a merged section has an unexpected size")
    pieces.sort(key=lambda piece: piece[0])  # stable: member order inside a section
    return pieces


def _split_native_rows(rows: bytes, cursor: i64, end: i64, data: bytearray, base: i64, limit: i64,
                       targets: bytes, table: i64, symbol_count: i64, kept) -> i64:
    """``_split_text_rows`` over raw words: the bytes kept, or -1 for a bad row."""
    size: i64 = 0
    while cursor < end:
        offset: i64 = cast(i64, load_i32(rows, cursor)) & 0xFFFFFFFF
        symbol: i64 = cast(i64, load_i32(rows, cursor + 4)) & 0xFFFFFFFF
        shape: i64 = cast(i64, load_i32(rows, cursor + 8)) & 0xFFFFFFFF
        kind: i64 = shape >> 24
        if kind < 2 or kind > 6 or ((shape >> 16) & 0xFF) != 1 or symbol >= symbol_count or offset > limit:
            return -1
        target: i64 = -1
        if kind == 2:
            target = cast(i64, load_i64(targets, table + symbol * 8))
        if target >= 0:
            delta: i64 = target - offset
            if delta < -0x8000000 or delta >= 0x8000000 or (delta & 3) != 0:
                return -1
            word: i64 = cast(i64, load_i32(data, base + offset)) & 0xFC000000
            store_i32(data, base + offset, word | ((delta >> 2) & 0x03FFFFFF))
        else:
            store_i32(kept, size, offset)
            store_i32(kept, size + 4, symbol)
            store_i32(kept, size + 8, shape)
            size = size + 12
        cursor = cursor + 12
    return size


def _split_text_rows(payload: bytes, rows: bytes, targets: list[int]) -> tuple[bytes, bytes]:
    """Resolve the branches that stay inside the text block; keep the other rows.

    ``targets`` holds each text definition's offset, and -1 for other symbols.
    """
    data = bytearray(payload)
    reason = "unsupported runtime text relocation"
    if not _NATIVE_PATCH_WORDS:
        kept = []
        branch = spec.ARM64_RELOC_BRANCH26
        for place, symbol, shape in _ROW.iter_unpack(rows):
            kind = shape >> 24
            _require(2 <= kind <= 6 and (shape >> 16) & 0xFF == 1, reason)
            if kind != branch or targets[symbol] < 0:
                kept.append(_ROW.pack(place, symbol, shape))
                continue
            delta = targets[symbol] - place
            _require(delta % 4 == 0 and -(1 << 27) <= delta < (1 << 27), reason)
            word = _read_patch_word(data, place)
            _write_patch_word(data, place, (word & 0xFC000000) | ((delta >> 2) & 0x03FFFFFF))
        return bytes(data), b"".join(kept)
    _require(_native_patch_target(rows, data) and len(data) >= 4, reason)
    buffer = malloc(len(rows) + 1)
    if ptr_is_null(buffer):
        raise MemoryError("runtime relocation allocation failed")
    try:
        base: int = abi_constant("object.bytes.data_offset")
        size: i64 = _split_native_rows(
            rows, i64(base), i64(base + len(rows)), data, i64(abi_constant("object.bytearray.data_offset")),
            i64(len(data) - 4), _address_bytes(targets), i64(base), i64(len(targets)), buffer,
        )
        _require(size >= 0, reason)
        result = _py_bytes_new(buffer, size)
        if ptr_is_null(result):
            raise MemoryError("runtime relocation allocation failed")
        return bytes(data), result
    finally:
        free(buffer)


def _mark_uses(view, sections, symbol_count: int) -> bytes:
    """Per symbol: 1 relocated, 2 needs a stub or GOT slot, 4 called."""
    branch = spec.ARM64_RELOC_BRANCH26
    got_page = spec.ARM64_RELOC_GOT_LOAD_PAGE21
    got_offset = spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12
    if _NATIVE_PATCH_WORDS:
        flags = calloc(symbol_count + 1, 1)
        if ptr_is_null(flags):
            raise MemoryError("relocation symbol flags allocation failed")
        try:
            base: int = abi_constant("object.bytes.data_offset")
            for section in sections:
                rows = view.compact_relocation_rows(section)
                end: i64 = i64(base + len(rows))
                stopped: i64 = _mark_native_row_symbols(
                    rows, i64(base), end, i64(ptr_to_int(flags)), i64(symbol_count),
                    i64(branch), i64(got_page), i64(got_offset), i64(0),
                )
                _require(stopped == end, "relocation outside the symbol table")
            result = _py_bytes_new(flags, symbol_count)
            if ptr_is_null(result):
                raise MemoryError("relocation symbol flags allocation failed")
            return result
        finally:
            free(flags)
    uses = bytearray(symbol_count)
    for section in sections:
        rows = view.compact_relocation_rows(section)
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            from .native_object_host_rows import symbol_uses
            if symbol_uses(rows, uses, branch, (got_page, got_offset)):
                continue
        for _place, symbol, shape in _ROW.iter_unpack(rows):
            if not (shape >> 16) & 0xFF:
                continue
            _require(symbol < symbol_count, "relocation outside the symbol table")
            kind = shape >> 24
            if kind == branch:
                uses[symbol] |= 7
            elif kind == got_page or kind == got_offset:
                uses[symbol] |= 3
            else:
                uses[symbol] |= 1
    return bytes(uses)


def encode_prelinked_runtime(members) -> bytes:
    """Merge the selected members once, into the form every later link reads."""
    view = link_relocatable_native(
        [member.data for member in members],
        _consume_inputs=True, _source_view=True, _final_executable=True,
    )
    sections = view.sections()
    symbols = view.symbols()
    sizes = {}
    index_of = {}
    text_index = -1
    for index in range(len(sections)):
        section = sections[index]
        key = _section_key(section)
        if key in _DROPPED_UNWIND_SECTIONS:
            _require(not _unwind_rows_name_handlers(view, section, True), "runtime unwind handlers")
            continue
        kind = section["flags"] & spec.SECTION_TYPE
        _require(key != _STACKMAP_KEY, "the runtime has stack maps")
        if key == _TEXT_KEY:
            text_index = index
            _require(kind == spec.S_REGULAR, "unexpected text section")
        else:
            _require(key[0] == "__DATA" and not section["flags"] & spec.S_ATTR_PURE_INSTRUCTIONS
                     and kind in (*_PLAIN_SECTION_TYPES, _S_THREAD_LOCAL_REGULAR, _S_THREAD_LOCAL_VARIABLES),
                     "unsupported runtime section " + key[1])
        index_of[key] = index
        sizes[key] = section["size"]
    _require(text_index >= 0, "the runtime has no text")

    pieces = _member_pieces(members, sizes, index_of)
    section_pieces = {index: [] for index in index_of.values()}
    for number in range(len(pieces)):
        piece = pieces[number]
        # Zero-sized pieces take part in placement but own no symbol.
        section_pieces[piece[0]].append(number)
        if piece[0] == text_index:
            _require(piece[2] % 4 == 0 and piece[3] == 2, "runtime text is not one rigid block")

    lines = []
    for index in range(len(sections)):
        section = sections[index]
        key = _section_key(section)
        if key in index_of:
            lines.append("\t".join(["S", str(index), key[0], key[1], str(section["flags"]),
                                    str(section["align"]), str(section["size"])]))
    for piece in pieces:
        lines.append("\t".join(["P", str(piece[0]), str(piece[1]), str(piece[2]), str(piece[3])]))

    # Symbols: locals then externals, each by section and offset, then the
    # undefined names, exactly as the merged view numbers them.
    uses = _mark_uses(view, sections, len(symbols))
    template = []
    encoded = []
    starts = []
    text_targets = [-1] * len(symbols)
    cursor = 0
    chunk = None
    previous = (-1, "")
    walk = []
    walk_at = 0
    defined = 0
    for number in range(len(symbols)):
        symbol = symbols[number]
        name = symbol["name"]
        _require(name and name.isascii() and "\0" not in name and "$link" not in name, "runtime symbol name")
        if symbol["n_type"] & spec.N_TYPE == spec.N_UNDF:
            _require(uses[number] & 1, "an undefined runtime symbol has no relocation")
            weak = 1 if symbol["n_desc"] & spec.N_WEAK_REF else 0
            lines.append("\t".join(["U", name, str(weak), str(uses[number])]))
            continue
        _require(defined == number and not symbol["n_desc"], "unexpected runtime symbol order")
        defined += 1
        index = symbol["n_sect"] - 1
        _require(index in section_pieces, "a runtime symbol lies in a dropped section")
        external = 1 if symbol["n_type"] & spec.N_EXT else 0
        if chunk is None or chunk[0] != external or chunk[1] != index:
            if chunk is not None:
                lines.append("\t".join(["C"] + [str(value) for value in chunk] + [str(number), str(cursor)]))
            chunk = (external, index, number, cursor)
            previous = (-1, "")
            walk = section_pieces[index]
            walk_at = 0
        offset = symbol["n_value"] - sections[index]["addr"]
        _require((offset, name) > previous, "runtime symbols are not in address order")
        previous = (offset, name)
        while walk_at < len(walk) and offset >= pieces[walk[walk_at]][1] + pieces[walk[walk_at]][2]:
            walk_at += 1
        _require(walk_at < len(walk) and offset >= pieces[walk[walk_at]][1], "a runtime symbol lies between members")
        piece = pieces[walk[walk_at]]
        raw = name.encode("ascii") + b"\0"
        if offset == piece[1]:
            # The previous member could end with a label here.
            member = members[piece[4]]
            _require(name in member.defines if external else member.data.find(b"\0" + raw) >= 0,
                     "a runtime symbol marks the end of its member")
        template.append(cursor)
        template.append(spec.N_SECT | (symbol["n_type"] & (spec.N_EXT | spec.N_PEXT)))
        template.append(walk[walk_at])
        template.append(offset - piece[1])
        if index == text_index:
            text_targets[number] = offset
        encoded.append(raw)
        starts.append(cursor)
        cursor += len(raw)
    _require(chunk is not None, "the runtime defines nothing")
    lines.append("\t".join(["C"] + [str(value) for value in chunk] + [str(defined), str(cursor)]))
    lines.append("B\t" + str(sum([1 for value in uses if value & 4])))

    blobs = [_pack_words(template), b"".join(encoded),
             _name_rows(encoded, starts, list(range(defined))), uses]
    for index in range(len(sections)):
        if index not in section_pieces:
            continue
        section = sections[index]
        rows = view.compact_relocation_rows(section)
        payload = view.section_data(section)
        if index == text_index:
            payload, rows = _split_text_rows(payload, rows, text_targets)
        else:
            rows = _piece_rows(rows, pieces, section_pieces[index])
        blobs.append(bytes(payload))
        blobs.append(rows)
    return _pack_blobs(lines, blobs)


def _piece_rows(rows: bytes, pieces, numbers) -> bytes:
    """Pointer rows as ``(piece, offset in it, symbol)``, in address order."""
    entries = []
    for at in range(0, len(rows), 12):
        _require(_read_u32(rows, at + 8) == _POINTER_SHAPE, "unsupported runtime data relocation")
        entries.append((_read_u32(rows, at), _read_u32(rows, at + 4)))
    entries.sort()
    result = []
    walk = 0
    for offset, symbol in entries:
        while offset >= pieces[numbers[walk]][1] + pieces[numbers[walk]][2]:
            walk += 1
        piece = pieces[numbers[walk]]
        _require(piece[1] <= offset and offset + 8 <= piece[1] + piece[2], "a runtime pointer crosses members")
        result.append(numbers[walk])
        result.append(offset - piece[1])
        result.append(symbol)
    return _pack_words(result)


# --- linking ------------------------------------------------------------------

class PrelinkedRuntime:
    """A decoded blob. Links only read it."""

    __slots__ = ("sections", "pieces", "chunks", "undefined", "undefined_index", "called",
                 "symbols", "names", "index", "uses", "defined_count", "local_count")

    def __init__(self, data: bytes):
        lines, blobs = _unpack_blobs(data)
        self.sections = []
        self.pieces = []
        self.chunks = []
        self.undefined = []
        self.called = 0
        for line in lines:
            fields = line.split("\t")
            kind = fields[0]
            if kind == "S":
                self.sections.append([int(fields[1]), (fields[2], fields[3]), int(fields[4]),
                                      int(fields[5]), int(fields[6]), b"", b""])
            elif kind == "P":
                self.pieces.append((int(fields[1]), int(fields[2]), int(fields[3]), int(fields[4])))
            elif kind == "C":
                self.chunks.append(tuple([int(value) for value in fields[1:]]))
            elif kind == "U":
                self.undefined.append((fields[1], fields[2] == "1", int(fields[3])))
            elif kind == "B":
                self.called = int(fields[1])
            else:
                raise DamagedPrelink("damaged prelinked file")
        _intact(len(blobs) == 4 + 2 * len(self.sections))
        self.symbols = blobs[0]
        self.names = blobs[1]
        self.index = _NameIndex(blobs[1], blobs[2])
        self.uses = blobs[3]
        for position in range(len(self.sections)):
            self.sections[position][5] = blobs[4 + 2 * position]
            self.sections[position][6] = blobs[5 + 2 * position]
        self.defined_count = len(self.symbols) // 16
        _intact(len(self.symbols) == self.defined_count * 16)
        self.local_count = 0
        for external, _section, first, _name, last, _end in self.chunks:
            if not external:
                self.local_count = last
            _intact(first <= last <= self.defined_count)
        self.undefined_index = {}
        for position in range(len(self.undefined)):
            self.undefined_index[self.undefined[position][0]] = self.defined_count + position
        _intact(len(self.uses) == self.defined_count + len(self.undefined))


class _Placed:
    """One output section and what it is made of."""

    __slots__ = ("out", "user", "user_size", "runtime", "shift")

    def __init__(self, out, user, user_size: int, runtime, shift: int):
        self.out = out
        self.user = user
        self.user_size = user_size
        self.runtime = runtime
        self.shift = shift


def _place_sections(runtime: PrelinkedRuntime, view, piece_offsets: list[int]) -> list[_Placed]:
    """Output sections in merged order, filled as the ordinary merge fills them."""
    runtime_by_key = {section[1]: section for section in runtime.sections}
    placed = []
    stack_maps = []
    seen = set()
    for section in view.sections():
        key = _section_key(section)
        if key in _DROPPED_UNWIND_SECTIONS:
            _require(not _unwind_rows_name_handlers(view, section, True), "program unwind handlers")
            continue
        flags = section["flags"]
        _require((key == _TEXT_KEY or key[0] == "__DATA")
                 and flags & spec.SECTION_TYPE in _PLAIN_SECTION_TYPES, "program section " + key[1])
        data = view.section_data(section)
        _require(len(data) == section["size"], "program section size")
        base = runtime_by_key.get(key)
        align = section["align"]
        if base is not None:
            _require(key != _STACKMAP_KEY and base[2] & spec.SECTION_TYPE == flags & spec.SECTION_TYPE,
                     "section type conflict")
            flags |= base[2] & spec.SECTION_ATTRIBUTES
            align = max(align, base[3])
            seen.add(key)
        parts = [data]
        shift = _append_runtime_pieces(runtime, base, parts, len(data), piece_offsets)
        item = _Placed(_Out(key[0], key[1], flags, align, bytearray(b"".join(parts))),
                       section, len(data), base, shift)
        if key == _STACKMAP_KEY:
            stack_maps.append(item)
        else:
            placed.append(item)
    for section in runtime.sections:
        if section[1] in seen:
            continue
        key = section[1]
        parts = []
        shift = _append_runtime_pieces(runtime, section, parts, 0, piece_offsets)
        placed.append(_Placed(_Out(key[0], key[1], section[2], section[3], bytearray(b"".join(parts))),
                              None, 0, section, shift))
    placed.extend(stack_maps)
    placed.sort(key=lambda item: 0 if item.out.segname == "__TEXT" else 1)
    return placed


def _append_runtime_pieces(runtime, section, parts: list, size: int, piece_offsets: list[int]) -> int:
    """Append a runtime section after ``size`` bytes; return a rigid block's offset."""
    if section is None:
        return 0
    index = section[0]
    payload = section[5]
    start = _align(size, 1 << section[3])
    if start == size:
        # The block starts on its own strictest boundary: every gap repeats.
        for number in range(len(runtime.pieces)):
            piece = runtime.pieces[number]
            if piece[0] == index:
                piece_offsets[number] = start + piece[1]
        parts.append(payload)
        return start
    _require(section[1] != _TEXT_KEY, "misaligned program text")
    cursor = size
    for number in range(len(runtime.pieces)):
        piece = runtime.pieces[number]
        if piece[0] != index:
            continue
        base = _align(cursor, 1 << piece[3])
        if base != cursor:
            parts.append(b"\0" * (base - cursor))
        parts.append(payload[piece[1]:piece[1] + piece[2]])
        piece_offsets[number] = base
        cursor = base + piece[2]
    return 0


def _address_bytes(values: list[int]) -> bytes:
    return struct.pack("<" + str(len(values)) + "q", *values)


def _fill_addresses(symbols: bytes, cursor: i64, end: i64, pieces: bytes, base: i64,
                    piece_count: i64, table) -> i64:
    """Store each symbol's address; return the cursor of a damaged row, or ``end``."""
    at: i64 = 0
    while cursor < end:
        piece: i64 = cast(i64, load_i32(symbols, cursor + 8)) & 0xFFFFFFFF
        if piece >= piece_count:
            return cursor
        offset: i64 = cast(i64, load_i32(symbols, cursor + 12)) & 0xFFFFFFFF
        address: i64 = cast(i64, load_i64(pieces, base + piece * 8))
        store_i64(table, at, address + offset)
        at = at + 8
        cursor = cursor + 16
    return end


def _symbol_addresses(runtime: PrelinkedRuntime, piece_addresses: list[int], undefined: list[int]) -> bytes:
    """Every runtime symbol's address as an i64 row, or -1 for an import."""
    if not _NATIVE_PATCH_WORDS:
        values = [piece_addresses[piece] + offset
                  for _name, _type, piece, offset in _SYMBOL_ROW.iter_unpack(runtime.symbols)]
        return _address_bytes(values + undefined)
    size: int = runtime.defined_count * 8
    table = malloc(size + 1)
    if ptr_is_null(table):
        raise MemoryError("runtime symbol address allocation failed")
    try:
        base: int = abi_constant("object.bytes.data_offset")
        end: i64 = i64(base + size * 2)
        stopped: i64 = _fill_addresses(
            runtime.symbols, i64(base), end, _address_bytes(piece_addresses), i64(base),
            i64(len(piece_addresses)), table,
        )
        _intact(stopped == end)
        result = _py_bytes_new(table, size)
        if ptr_is_null(result):
            raise MemoryError("runtime symbol address allocation failed")
    finally:
        free(table)
    return result + _address_bytes(undefined)


def _fill_symbol_rows(symbols: bytes, cursor: i64, end: i64, addresses: bytes, address_at: i64,
                      name_shift: i64, section: i64, table) -> None:
    at: i64 = 0
    while cursor < end:
        name: i64 = cast(i64, load_i32(symbols, cursor))
        kind: i64 = cast(i64, load_i32(symbols, cursor + 4))
        address: i64 = cast(i64, load_i64(addresses, address_at))
        store_i32(table, at, name + name_shift)
        store_i32(table, at + 4, kind | section)
        store_i64(table, at + 8, address)
        address_at = address_at + 8
        at = at + 16
        cursor = cursor + 16


def _runtime_symbol_rows(runtime, chunk, addresses: bytes, name_shift: int, section: int) -> bytes:
    """The nlist rows of one contiguous run of runtime symbols."""
    first = chunk[2]
    last = chunk[4]
    if not _NATIVE_PATCH_WORDS:
        values = struct.unpack_from("<" + str(last - first) + "q", addresses, first * 8)
        rows = _SYMBOL_ROW.iter_unpack(runtime.symbols[first * 16:last * 16])
        return b"".join([
            _NLIST.pack(row[0] + name_shift, row[1], section, 0, value)
            for row, value in zip(rows, values)
        ])
    size: int = (last - first) * 16
    table = malloc(size + 1)
    if ptr_is_null(table):
        raise MemoryError("symbol table allocation failed")
    try:
        base: int = abi_constant("object.bytes.data_offset")
        _fill_symbol_rows(runtime.symbols, i64(base + first * 16), i64(base + last * 16), addresses,
                          i64(base + first * 8), i64(name_shift), i64(section << 8), table)
        result = _py_bytes_new(table, size)
        if ptr_is_null(result):
            raise MemoryError("symbol table allocation failed")
        return result
    finally:
        free(table)


def _apply_text(rows: bytes, runs, data: bytearray, address: int, targets: bytes, stubs: bytes, slots) -> None:
    """Resolve one block of proven text rows. ``slots`` maps an import to its GOT slot."""
    remaining = None
    if _native_patch_target(rows, data):
        remaining = _apply_native_text_rows(rows, runs, data, address, targets, stubs)
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        from .macho_host_text import apply_defined_text_rows
        shape = "<" + str(len(targets) // 8) + "q"
        remaining = apply_defined_text_rows(
            rows, data, address,
            [None if value < 0 else value for value in struct.unpack(shape, targets)],
            _pageoff12, LinkError,
            stubs=[None if value < 0 else value for value in struct.unpack(shape, stubs)],
        )
    _require(remaining is not None, "text patches need raw words")
    for index in remaining:
        at = index * 12
        offset = _read_u32(rows, at)
        slot = slots.get(_read_u32(rows, at + 4))
        kind = _read_u32(rows, at + 8) >> 24
        _require(slot is not None, "unresolved text relocation")
        word = _read_patch_word(data, offset)
        if kind == spec.ARM64_RELOC_GOT_LOAD_PAGE21:
            word = _adrp_imm(word, (slot >> 12) - ((address + offset) >> 12))
        elif kind == spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12:
            word = _ldr_uimm12(word, slot & 0xFFF, 8)
        else:
            raise PrelinkUnavailable("unsupported import relocation")
        _write_patch_word(data, offset, word)


class _Pointers:
    """Chained-fixup sites of ``__DATA``, and the thread block they describe."""

    __slots__ = ("sites", "thread_start", "thread_end", "thread_locals")

    def __init__(self, thread_start: int, thread_end: int):
        self.sites = []
        self.thread_start = thread_start
        self.thread_end = thread_end
        self.thread_locals = False

    def add(self, out, offset: int, target: int, ordinal: int) -> None:
        """Resolve one pointer field: ``target`` is -1 for import ``ordinal``."""
        data = out.data
        descriptor = (out.flags & spec.SECTION_TYPE) == _S_THREAD_LOCAL_VARIABLES
        if target < 0:
            addend = 0
            if descriptor:
                self.thread_locals = True
            else:
                addend = _read_patch_signed64(data, offset)
                _require(0 <= addend < 256, "import pointer addend")
            _write_patch_u64(data, offset, 0)
            self.sites.append((out.addr + offset, out, offset, (1 << 63) | (addend << 24) | ordinal))
            return
        if descriptor and self.thread_start <= target < self.thread_end:
            _write_patch_u64(data, offset, target - self.thread_start)
            return
        image_offset = target + _read_patch_signed64(data, offset) - TEXT_BASE
        _require(0 <= image_offset < (1 << 36), "rebase target")
        _write_patch_u64(data, offset, image_offset)
        self.sites.append((out.addr + offset, out, offset, image_offset))


def program_symbol_state(view: OwnedMergedSourceView) -> tuple[set[str], set[str]]:
    """External definitions and strong references, as archive selection reads them."""
    defined = set()
    pending = set()
    for symbol in view.symbols():
        if symbol["n_type"] & spec.N_TYPE == spec.N_UNDF:
            if not symbol["n_desc"] & spec.N_WEAK_REF:
                pending.add(symbol["name"])
        elif symbol["n_type"] & spec.N_EXT:
            defined.add(symbol["name"])
    return defined, pending


def _address_at(addresses: bytes, symbol: int) -> int:
    if _NATIVE_PATCH_WORDS:
        return load_i64(addresses, abi_constant("object.bytes.data_offset") + symbol * 8)
    return struct.unpack_from("<q", addresses, symbol * 8)[0]


def link_prelinked_executable(
    runtime: PrelinkedRuntime, view: OwnedMergedSourceView, *,
    identifier: bytes = b"pcc-linked", phase_callback=None, coordinator_timing=None,
) -> bytes:
    """Link the program merged in ``view`` against ``runtime``."""
    symbols = view.symbols()
    sections = view.sections()
    names = [symbol["name"] for symbol in symbols]
    uses = _mark_uses(view, sections, len(symbols))

    piece_offsets = [0] * len(runtime.pieces)
    placed = _place_sections(runtime, view, piece_offsets)
    by_user_section = {}
    for item in placed:
        if item.user is not None:
            by_user_section[item.user["_pcc_source_index"]] = item
    has_table = any([(item.out.segname, item.out.sectname) == _STACKMAP_KEY for item in placed])

    # Bind names both ways. A runtime symbol is found by number; the
    # program's own definitions may satisfy the runtime's references.
    user_defined = {}
    links = []  # per program symbol: runtime symbol number, or -1
    extra_called = 0
    user_undefined = []
    for name in names:
        _require(name and name.isascii() and "\0" not in name and name != RUNTIME_MAIN_ENTRY, "program symbol name")
    runtime_numbers = runtime.index.find_all(names)
    for number in range(len(symbols)):
        symbol = symbols[number]
        name = names[number]
        found = runtime_numbers[number]
        reference = runtime.undefined_index.get(name, -1)
        if symbol["n_type"] & spec.N_TYPE == spec.N_UNDF:
            _require(found < 0 or found >= runtime.local_count, "a reference shares a runtime local's name")
            if found < 0:
                user_undefined.append(number)
        else:
            _require(found < 0 and name != _TABLE_SYMBOL, "a program symbol shares a runtime name")
            _require(symbol["n_type"] & spec.N_EXT or reference < 0, "a local shares an imported name")
            section = symbol["n_sect"] - 1
            item = by_user_section.get(section)
            _require(item is not None and not symbol["n_desc"], "program symbol placement")
            # A label at the very end would tie with the next runtime symbol.
            _require(symbol["n_value"] - sections[section]["addr"] < item.user_size, "program end label")
            user_defined[name] = number
        links.append(found if found >= 0 else reference)
        if uses[number] & 4 and (links[number] < 0 or not runtime.uses[links[number]] & 4):
            extra_called += 1

    import_uses = {}
    weak = {}
    for position in range(len(runtime.undefined)):
        name, is_weak, name_uses = runtime.undefined[position]
        if name in user_defined or (has_table and name == _TABLE_SYMBOL):
            continue
        import_uses[name] = name_uses
        weak[name] = is_weak
    for number in user_undefined:
        name = names[number]
        if has_table and name == _TABLE_SYMBOL:
            continue
        import_uses[name] = import_uses.get(name, 0) | uses[number]
        weak[name] = weak.get(name, True) and bool(symbols[number]["n_desc"] & spec.N_WEAK_REF)
    imports = sorted(import_uses)
    weak_imports = {name for name in imports if weak[name]}
    for name in imports:
        _require(import_uses[name] & 1, "an import has no relocation")
    _validate_import_names(imports, weak_imports)
    import_ordinal = {imports[index]: index for index in range(len(imports))}
    code_imports = [name for name in imports if import_uses[name] & 2]
    called = runtime.called + extra_called

    # Layout, with the ordinary link's one thunk table. No branch needs a
    # thunk while text stays inside one island's span.
    text_out = [item.out for item in placed if item.out.segname == "__TEXT"]
    data_out = [item.out for item in placed if item.out.segname == "__DATA"]
    data_out.sort(key=_data_layout_rank)
    code_flags = spec.S_REGULAR | spec.S_ATTR_PURE_INSTRUCTIONS | spec.S_ATTR_SOME_INSTRUCTIONS
    stubs = _Out("__TEXT", "__stubs", code_flags, 2, bytearray(_STUB_SIZE * len(code_imports)))
    got = _Out("__DATA_CONST", "__got", spec.S_REGULAR, 3, bytearray(8 * len(code_imports)))
    text_size = sum([len(out.data) for out in text_out]) + len(stubs.data) + _VENEER_SIZE * called
    _require(called > 0 and len(text_out) == 1 and text_size <= _VENEER_ISLAND_SPAN
             and len(text_out[0].data) <= _TEXT_CHUNK_BYTES, "text span")
    veneers = _Out("__TEXT", "__veneers", code_flags, 2, bytearray(_VENEER_SIZE * called))
    layout = _layout_image(text_out, data_out, [], stubs, got, [veneers], frameworks=False, exports=False)

    stub_address = {}
    got_address = {}
    for index in range(len(code_imports)):
        at = stubs.addr + index * _STUB_SIZE
        slot = got.addr + index * 8
        stub_address[code_imports[index]] = at
        got_address[code_imports[index]] = slot
        struct.pack_into(
            "<3I", stubs.data, index * _STUB_SIZE,
            _adrp_imm(0x90000010, (slot >> 12) - (at >> 12)),
            _ldr_uimm12(0xF9400210, slot & 0xFFF, 8), 0xD61F0200,
        )

    # Addresses.
    table_address = -1
    out_of_section = {}
    text_item = None
    thread_start = thread_end = 0
    for item in placed:
        out = item.out
        if (out.segname, out.sectname) == _STACKMAP_KEY:
            table_address = out.addr
        elif out.segname == "__TEXT":
            text_item = item
        if item.runtime is not None:
            out_of_section[item.runtime[0]] = out
        if (out.flags & spec.SECTION_TYPE) == _S_THREAD_LOCAL_REGULAR:
            _require(thread_end == 0, "several thread data sections")
            thread_start = out.addr
            thread_end = out.addr + len(out.data)
    user_addresses = []
    for number in range(len(symbols)):
        symbol = symbols[number]
        if symbol["n_type"] & spec.N_TYPE == spec.N_UNDF:
            user_addresses.append(-1)
        else:
            section = symbol["n_sect"] - 1
            user_addresses.append(by_user_section[section].out.addr + symbol["n_value"] - sections[section]["addr"])
    undefined_addresses = []
    for name, _is_weak, _uses in runtime.undefined:
        if name in user_defined:
            undefined_addresses.append(user_addresses[user_defined[name]])
        else:
            undefined_addresses.append(table_address if has_table and name == _TABLE_SYMBOL else -1)
    piece_addresses = [
        out_of_section[runtime.pieces[number][0]].addr + piece_offsets[number]
        for number in range(len(runtime.pieces))
    ]
    addresses = _symbol_addresses(runtime, piece_addresses, undefined_addresses)
    for number in range(len(symbols)):
        if user_addresses[number] < 0:
            if links[number] >= 0:
                user_addresses[number] = _address_at(addresses, links[number])
            elif has_table and names[number] == _TABLE_SYMBOL:
                user_addresses[number] = table_address

    # Text: the program's rows, then the runtime block's.
    _require(text_item is not None and text_item.runtime is not None, "runtime text")
    text = text_item.out
    parts = []
    if text_item.user is not None:
        rows = view.compact_relocation_rows(text_item.user)
        user_text = bytearray(view.section_data(text_item.user))
        if rows:
            runs = view._ordered_text_runs(text_item.user, rows)
            _require(runs is not None, "program text relocations are not ordered")
            _apply_text(
                rows, runs, user_text, text.addr, _address_bytes(user_addresses),
                _address_bytes([stub_address.get(name, -1) for name in names]),
                {number: got_address[names[number]] for number in range(len(names)) if names[number] in got_address},
            )
        parts.append(bytes(user_text))
        parts.append(b"\0" * (text_item.shift - len(user_text)))
    rows = text_item.runtime[6]
    runtime_text = bytearray(text_item.runtime[5])
    _apply_text(
        rows, ((0, len(rows) // 12),), runtime_text, text.addr + text_item.shift, addresses,
        b"\xff" * (runtime.defined_count * 8)
        + _address_bytes([stub_address.get(row[0], -1) for row in runtime.undefined]),
        {runtime.undefined_index[name]: got_address[name] for name in got_address if name in runtime.undefined_index},
    )
    parts.append(bytes(runtime_text))
    text.data = b"".join(parts)
    parts = runtime_text = None

    # Data pointers.
    pointers = _Pointers(thread_start, thread_end)
    total = len(addresses) // 8
    for item in placed:
        out = item.out
        if out is text:
            continue
        if item.user is not None:
            rows = view.compact_relocation_rows(item.user)
            for at in range(0, len(rows), 12):
                _require(_read_u32(rows, at + 8) == _POINTER_SHAPE, "unsupported program data relocation")
                number = _read_u32(rows, at + 4)
                pointers.add(out, _read_u32(rows, at), user_addresses[number], import_ordinal.get(names[number], 0))
        if item.runtime is not None:
            rows = item.runtime[6]
            for at in range(0, len(rows), 12):
                number = _read_u32(rows, at + 8)
                piece = _read_u32(rows, at)
                _intact(number < total and piece < len(piece_offsets))
                target = _address_at(addresses, number)
                ordinal = 0
                if target < 0:
                    ordinal = import_ordinal[runtime.undefined[number - runtime.defined_count][0]]
                pointers.add(out, piece_offsets[piece] + _read_u32(rows, at + 4), target, ordinal)
    for item in placed:
        if (item.out.segname, item.out.sectname) == _STACKMAP_KEY:
            validate_stack_map_payload(bytes(item.out.data), expected_arch=ARCH_AARCH64, final_image=True)

    # Chained fixups.
    infos = {}
    if code_imports:
        infos[2] = _build_seg_info(
            [(got.addr + index * 8, got, index * 8, (1 << 63) | import_ordinal[code_imports[index]])
             for index in range(len(code_imports))],
            TEXT_BASE + layout.data_const_off, layout.data_const_end - layout.data_const_off, layout.data_const_off,
        )
    if pointers.sites:
        infos[3] = _build_seg_info(
            pointers.sites, TEXT_BASE + layout.data_off, layout.data_file_end - layout.data_off, layout.data_off,
        )
    fixups = _chained_fixups(infos, 4 + (1 if data_out else 0), imports, {}, weak_imports)
    symtab_off = _align(layout.linkedit_off + len(fixups), 8)

    nlists, strtab, n_local, n_extdef = _symbol_table(
        runtime, placed, layout, got if code_imports else None, data_out, symbols, sections,
        user_addresses, addresses, imports, weak_imports, table_address if has_table else -1,
    )
    strtab_off = symtab_off + len(nlists)
    exports_off = strtab_off + len(strtab)
    sig_off = _align(exports_off, 16)
    sig_size = _align8(20 + _CD_HEADER_SIZE + len(identifier) + 1 + ((sig_off + 4095) // 4096) * 32)

    startup = runtime.index.find(RUNTIME_MAIN_ENTRY)
    if startup >= 0:
        entry_address = _address_at(addresses, startup)
    else:
        _require("_main" in user_defined, "no entry point")
        entry_address = user_addresses[user_defined["_main"]]
    _require(text.addr <= entry_address < text.addr + len(text.data), "entry point outside text")
    header = _image_header(
        layout, got if code_imports else None, data_out, [],
        fixups=fixups, fixups_off=layout.linkedit_off, nlists=nlists, symtab_off=symtab_off,
        strtab=strtab, strtab_off=strtab_off, exports=b"", exports_off=exports_off,
        n_local=n_local, n_extdef=n_extdef, n_imports=len(imports),
        entry_offset=entry_address - TEXT_BASE, minos=(12, 0), frameworks=False,
        sig_off=sig_off, sig_size=sig_size, thread_locals=pointers.thread_locals,
    )
    regions = [OutputRegion(0, header, "header/load commands")]
    for out in layout.text_sections + ([got] if code_imports else []) + data_out:
        regions.append(OutputRegion(out.fileoff, bytes(out.data), out.segname + "," + out.sectname))
    regions.append(OutputRegion(layout.linkedit_off, fixups, "chained fixups"))
    regions.append(OutputRegion(symtab_off, nlists, "symbol table"))
    regions.append(OutputRegion(strtab_off, strtab, "string table"))
    plan = (sig_off, regions, sig_size, layout.text_filesize)
    return _finish_executable_image(plan, identifier, phase_callback, coordinator_timing=coordinator_timing)


def _symbol_table(runtime, placed, layout, got, data_out, symbols, sections, user_addresses,
                  addresses: bytes, imports, weak_imports, table_address: int):
    """nlist rows and strings: locals, then externals, by address, then imports."""
    numbers = {}
    number = 0
    for out in layout.text_sections + ([got] if got is not None else []) + data_out:
        number += 1
        numbers[id(out)] = number
    _require(number < 256, "too many sections")
    ordered = sorted(placed, key=lambda item: item.out.addr)
    chunks = {(chunk[0], chunk[1]): chunk for chunk in runtime.chunks}
    own = {}
    for index in range(len(symbols)):
        symbol = symbols[index]
        if symbol["n_type"] & spec.N_TYPE != spec.N_UNDF:
            key = (1 if symbol["n_type"] & spec.N_EXT else 0, symbol["n_sect"] - 1)
            if key not in own:
                own[key] = []
            own[key].append((user_addresses[index], symbol["name"], symbol["n_type"]))
    rows = []
    strings = [b"\0"]
    size = 1
    counts = [0, 0]
    visibility = spec.N_EXT | spec.N_PEXT
    for external in (0, 1):
        for item in ordered:
            section = numbers[id(item.out)]
            mine = []
            if item.user is not None:
                mine = sorted(own.get((external, item.user["_pcc_source_index"]), []))
            if external and table_address >= 0 and item.out.addr == table_address:
                mine.append((table_address, _TABLE_SYMBOL, spec.N_EXT))
            for address, name, kind in mine:
                raw = name.encode("ascii") + b"\0"
                rows.append(_NLIST.pack(size, spec.N_SECT | (kind & visibility), section, 0, address))
                strings.append(raw)
                size += len(raw)
            counts[external] += len(mine)
            if item.runtime is None:
                continue
            chunk = chunks.get((external, item.runtime[0]))
            if chunk is not None:
                rows.append(_runtime_symbol_rows(runtime, chunk, addresses, size - chunk[3], section))
                strings.append(runtime.names[chunk[3]:chunk[5]])
                size += chunk[5] - chunk[3]
                counts[external] += chunk[4] - chunk[2]
    for name in imports:
        raw = name.encode("ascii") + b"\0"
        rows.append(_NLIST.pack(
            size, spec.N_UNDF | spec.N_EXT, spec.NO_SECT,
            (1 << 8) | (spec.N_WEAK_REF if name in weak_imports else 0), 0,
        ))
        strings.append(raw)
        size += len(raw)
    strings.append(b"\0" * (-size % 8))
    return b"".join(rows), b"".join(strings), counts[0], counts[1]
