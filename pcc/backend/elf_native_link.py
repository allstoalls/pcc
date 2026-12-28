"""Link static ELF executables straight from the raw input tables.

``elf_x86_64._link_static_executable_image`` owns the layout rules and every
diagnostic. It builds an object per symbol and decodes each relocation on its
own, which took a native compiler six seconds for the runtime archive alone.
This module produces the same bytes: it reads symbols and relocations as
machine integers and keeps Python objects only for sections and global names.

Anything it does not recognize, an invalid input included, raises
``Unproven``. The caller then links with the general linker, which reports the
error if there is one.
"""

from __future__ import annotations

import os
import struct
import sys
from typing import cast

from pcc import i64
from pcc.unsafe import (
    abi_constant, calloc, free, int_to_ptr, load_i32, load_i64, load_ptr,
    null, ptr_is_null, ptr_to_int, store_i32, store_i64,
)

from . import elf_x86_64 as elf
from .elf_aarch64_relocations import (
    apply_relocation, initialize_veneer_pool, veneer_pool_end,
)
from .elf_host_exports import HOST_EXPORT_SYMBOL, host_export_object
from .linux_c_library import exports_for_libraries
from .precise_stackmap import PRECISE_STACKMAP_TABLE_SYMBOL

# Explicit inputs up to this size stay in memory between the two passes. A
# compiler links hundreds of megabytes of objects; those are read twice.
_RESIDENT_BYTES = 64 * 1024 * 1024
_BOUNDARY_NAMES = (
    "__init_array_start", "__init_array_end", "__fini_array_start", "__fini_array_end",
)
_ROW = 24
_SYMBOL = 24

# One target entry per symbol: its address, then these flags.
_RESOLVED = 1
_FUNCTION = 2
_THREAD_LOCAL = 4


class Unproven(Exception):
    """The general linker must handle this link."""


def _native_words() -> bool:
    try:
        return ptr_is_null(null()) != 0 and sys.byteorder == "little"
    except NotImplementedError:
        return False


_NATIVE_WORDS = _native_words()


def available() -> bool:
    return _NATIVE_WORDS


class _Section:
    __slots__ = ("name", "type", "flags", "align", "offset", "size", "rows", "row_count",
                 "got", "branches", "place", "address", "before", "after")

    def __init__(self, name: str, kind: int, flags: int, align: int, offset: int, size: int):
        self.name = name
        self.type = kind
        self.flags = flags
        self.align = align
        self.offset = offset
        self.size = size
        self.rows = 0
        self.row_count = 0
        self.got = ()
        self.branches = 0
        self.place = 0
        self.address = -1
        self.before = 0
        self.after = 0


class _Object:
    __slots__ = ("path", "state", "payload", "machine", "sections", "numbers", "symbols",
                 "symbol_count", "local_count", "globals")

    def __init__(self, path: str, state: tuple, payload: bytes, machine: int):
        self.path = path
        self.state = state
        self.payload = payload
        self.machine = machine
        self.sections = []
        # Section by its number in the file; None for tables.
        self.numbers = []
        self.symbols = 0
        self.symbol_count = 0
        self.local_count = 0
        # (name, binding, section number, value, type) of each non-local symbol.
        self.globals = []


def _check_symbols(
    data: bytes, cursor: i64, end: i64, strings: i64, sections: i64, section_count: i64,
) -> i64:
    """Validate every symbol after the null one; return how many are local.

    ``sections`` holds a size, or -1 for a table, and the flags of each
    section number. The result includes the null symbol; -1 means unproven.
    """
    count: i64 = 1
    ordered: i64 = 1
    while cursor < end:
        name: i64 = cast(i64, load_i32(data, cursor)) & 0xFFFFFFFF
        # Type and binding, visibility, then the section number.
        info: i64 = cast(i64, load_i32(data, cursor + 4)) & 0xFFFFFFFF
        section: i64 = info >> 16
        value: i64 = cast(i64, load_i64(data, cursor + 8))
        size: i64 = cast(i64, load_i64(data, cursor + 16))
        binding: i64 = (info >> 4) & 15
        kind: i64 = info & 15
        if name >= strings or binding > 2 or (kind > 3 and kind != 6) or (info & 0x100) != 0:
            return -1
        if binding == 0:
            if ordered == 0:
                return -1
            count = count + 1
        else:
            ordered = 0
        if section == 0:
            if value != 0:
                return -1
        else:
            if section >= section_count:
                return -1
            limit: i64 = cast(i64, load_i64(int_to_ptr(sections), section * 16))
            if limit < 0 or value < 0 or size < 0 or value > limit - size:
                return -1
            flags: i64 = cast(i64, load_i64(int_to_ptr(sections), section * 16 + 8))
            if kind == 6 and (flags & 0x400) == 0:
                return -1
        cursor = cursor + 24
    return count


def _check_arm_rows(
    data: bytes, cursor: i64, end: i64, symbol_count: i64, size: i64,
) -> i64:
    """1 when a row needs a GOT slot, 0 when none does, -1 for an unknown row."""
    got: i64 = 0
    while cursor < end:
        offset: i64 = cast(i64, load_i64(data, cursor))
        kind: i64 = cast(i64, load_i32(data, cursor + 8)) & 0xFFFFFFFF
        symbol: i64 = cast(i64, load_i32(data, cursor + 12)) & 0xFFFFFFFF
        width: i64 = 4
        if kind == 283 or kind == 275 or kind == 277:
            width = 4
        elif kind == 257 or kind == 260:
            width = 8
        elif kind == 311 or kind == 312 or kind == 541 or kind == 542:
            got = 1
        elif not (kind == 258 or kind == 261 or kind == 274 or kind == 278 or kind == 282
                  or (kind >= 284 and kind <= 286) or kind == 299 or kind == 549 or kind == 551):
            return -1
        if symbol >= symbol_count or offset < 0 or offset > size - width:
            return -1
        cursor = cursor + 24
    return got


def _check_x86_rows(
    data: bytes, cursor: i64, end: i64, symbol_count: i64, size: i64,
) -> i64:
    """As ``_check_arm_rows``, for x86-64 rows."""
    got: i64 = 0
    while cursor < end:
        offset: i64 = cast(i64, load_i64(data, cursor))
        kind: i64 = cast(i64, load_i32(data, cursor + 8)) & 0xFFFFFFFF
        symbol: i64 = cast(i64, load_i32(data, cursor + 12)) & 0xFFFFFFFF
        width: i64 = 4
        if kind == 1:
            width = 8
        elif kind == 9 or kind == 22 or kind == 41 or kind == 42:
            got = 1
        elif not (kind == 2 or kind == 4 or kind == 10 or kind == 11 or kind == 23):
            return -1
        if symbol >= symbol_count or offset < 0 or offset > size - width:
            return -1
        cursor = cursor + 24
    return got


def _names_weak_definition(data: bytes, cursor: i64, end: i64, symbols: i64) -> i64:
    while cursor < end:
        symbol: i64 = cast(i64, load_i32(data, cursor + 12)) & 0xFFFFFFFF
        info: i64 = cast(i64, load_i32(data, symbols + symbol * 24 + 4)) & 0xFFFFFFFF
        if ((info >> 4) & 15) == 2 and (info >> 16) != 0:
            return 1
        cursor = cursor + 24
    return 0


def _count_branch_symbols(data: bytes, cursor: i64, end: i64, marks: i64) -> i64:
    """How many symbols the branches name; -1 when one carries an addend."""
    count: i64 = 0
    while cursor < end:
        kind: i64 = cast(i64, load_i32(data, cursor + 8)) & 0xFFFFFFFF
        if kind == 283 or kind == 282:
            addend: i64 = cast(i64, load_i64(data, cursor + 16))
            if addend != 0:
                return -1
            symbol: i64 = cast(i64, load_i32(data, cursor + 12)) & 0xFFFFFFFF
            seen: i64 = cast(i64, load_i32(int_to_ptr(marks), symbol * 4))
            if seen == 0:
                count = count + 1
                store_i32(int_to_ptr(marks), symbol * 4, count)
        cursor = cursor + 24
    return count


def _next_got_row(data: bytes, cursor: i64, end: i64) -> i64:
    """The next row whose type takes a GOT slot on either machine, or ``end``."""
    while cursor < end:
        kind: i64 = cast(i64, load_i32(data, cursor + 8)) & 0xFFFFFFFF
        if (kind == 311 or kind == 312 or kind == 541 or kind == 542
                or kind == 9 or kind == 22 or kind == 41 or kind == 42):
            return cursor
        cursor = cursor + 24
    return end


def _resolve_own_symbols(
    data: bytes, cursor: i64, end: i64, addresses: i64, targets: i64,
) -> None:
    """Fill the entry of each symbol that this object itself settles."""
    entry: i64 = targets
    while cursor < end:
        info: i64 = cast(i64, load_i32(data, cursor + 4)) & 0xFFFFFFFF
        section: i64 = info >> 16
        binding: i64 = (info >> 4) & 15
        if section == 0:
            if binding == 0:
                store_i64(int_to_ptr(entry), 8, 1)
        elif binding != 2:
            base: i64 = cast(i64, load_i64(int_to_ptr(addresses), section * 8))
            if base >= 0:
                flags: i64 = 1
                if (info & 15) == 2:
                    flags = 3
                elif (info & 15) == 6:
                    flags = 5
                value: i64 = cast(i64, load_i64(data, cursor + 8))
                store_i64(int_to_ptr(entry), 0, base + value)
                store_i64(int_to_ptr(entry), 8, flags)
        cursor = cursor + 24
        entry = entry + 16


def _patch_arm_rows(
    rows: bytes, cursor: i64, stop: i64, image: bytearray, base: i64, start: i64, size: i64,
    address: i64, targets: i64, symbol_count: i64, marks: i64, before: i64, after: i64,
) -> i64:
    """Apply rows until one needs a GOT or thread-local value, or is refused.

    Returns the cursor of that row, or ``stop``. ``start`` is the section's
    file offset and ``base`` the image's first byte. A branch beyond 128 MiB
    goes through the slot its symbol owns in the pool ``before`` or ``after``
    the section; slots count up in the order branches name new symbols, and
    the entry after the last symbol in ``marks`` keeps that count.
    """
    while cursor < stop:
        offset: i64 = cast(i64, load_i64(rows, cursor))
        kind: i64 = cast(i64, load_i32(rows, cursor + 8)) & 0xFFFFFFFF
        symbol: i64 = cast(i64, load_i32(rows, cursor + 12)) & 0xFFFFFFFF
        if symbol >= symbol_count or offset < 0 or offset > size - 4:
            return cursor
        branch: i64 = 0
        slot: i64 = 0
        if kind == 283 or kind == 282:
            branch = 1
            if before != 0:
                slot = cast(i64, load_i32(int_to_ptr(marks), symbol * 4))
                if slot == 0:
                    slot = cast(i64, load_i32(int_to_ptr(marks), symbol_count * 4))
                    slot = slot + 1
                    store_i32(int_to_ptr(marks), symbol_count * 4, slot)
                    store_i32(int_to_ptr(marks), symbol * 4, slot)
        entry: i64 = targets + symbol * 16
        flags: i64 = cast(i64, load_i64(int_to_ptr(entry), 8))
        if (flags & 1) == 0:
            return cursor
        addend: i64 = cast(i64, load_i64(rows, cursor + 16))
        target: i64 = cast(i64, load_i64(int_to_ptr(entry), 0))
        target = target + addend
        place: i64 = address + offset
        site: i64 = base + start + offset
        if kind == 257 or kind == 260:
            if offset > size - 8:
                return cursor
            if kind == 260:
                target = target - place
            elif target < 0:
                return cursor
            store_i64(image, site, target)
            cursor = cursor + 24
            continue
        if kind == 258 or kind == 261:
            if kind == 261:
                target = target - place
                if target < -0x80000000 or target >= 0x80000000:
                    return cursor
            elif target < 0 or target > 0xFFFFFFFF:
                return cursor
            store_i32(image, site, target)
            cursor = cursor + 24
            continue
        if ((start + offset) & 3) != 0:
            return cursor
        word: i64 = cast(i64, load_i32(image, site)) & 0xFFFFFFFF
        if branch != 0:
            delta: i64 = target - place
            if (delta & 3) != 0:
                return cursor
            if delta < -0x8000000 or delta >= 0x8000000:
                if (flags & 2) == 0 or slot == 0 or target < 0 or ((target | place) & 3) != 0:
                    return cursor
                opcode: i64 = 0x94000000
                if kind == 282:
                    opcode = 0x14000000
                if (word & 0xFC000000) != opcode:
                    return cursor
                index: i64 = slot - 1
                inside: i64 = index * 16 + (1 + index // 65535) * 8
                veneer: i64 = before + inside
                delta = veneer - start - offset
                if delta < -0x8000000 or delta >= 0x8000000:
                    veneer = after + inside
                    delta = veneer - start - offset
                    if delta < -0x8000000 or delta >= 0x8000000:
                        return cursor
                # ldr x16, [pc, #8]; br x16; the absolute target.
                store_i32(image, base + veneer, 0x58000050)
                store_i32(image, base + veneer + 4, 0xD61F0200)
                store_i64(image, base + veneer + 8, target)
            word = (word & 0xFC000000) | ((delta >> 2) & 0x03FFFFFF)
        elif kind == 275 or kind == 274:
            pages: i64 = target - place
            if kind == 275:
                pages = (target >> 12) - (place >> 12)
            if pages < -0x100000 or pages >= 0x100000:
                return cursor
            word = (word & 0x9F00001F) | ((pages & 3) << 29) | (((pages >> 2) & 0x7FFFF) << 5)
        elif kind == 277:
            word = (word & 0xFFC003FF) | ((target & 0xFFF) << 10)
        else:
            scale: i64 = 0
            if kind == 286:
                scale = 3
            elif kind == 285:
                scale = 2
            elif kind == 284:
                scale = 1
            elif kind == 299:
                scale = 4
            elif kind != 278:
                return cursor
            low: i64 = target & 0xFFF
            scaled: i64 = low >> scale
            if (scaled << scale) != low:
                return cursor
            word = (word & 0xFFC003FF) | (scaled << 10)
        store_i32(image, site, word)
        cursor = cursor + 24
    return stop


def _patch_x86_rows(
    rows: bytes, cursor: i64, stop: i64, image: bytearray, base: i64, start: i64, size: i64,
    address: i64, targets: i64, symbol_count: i64,
) -> i64:
    """As ``_patch_arm_rows``, for x86-64 rows."""
    while cursor < stop:
        offset: i64 = cast(i64, load_i64(rows, cursor))
        kind: i64 = cast(i64, load_i32(rows, cursor + 8)) & 0xFFFFFFFF
        symbol: i64 = cast(i64, load_i32(rows, cursor + 12)) & 0xFFFFFFFF
        if symbol >= symbol_count or offset < 0 or offset > size - 4:
            return cursor
        entry: i64 = targets + symbol * 16
        flags: i64 = cast(i64, load_i64(int_to_ptr(entry), 8))
        if (flags & 1) == 0:
            return cursor
        addend: i64 = cast(i64, load_i64(rows, cursor + 16))
        target: i64 = cast(i64, load_i64(int_to_ptr(entry), 0))
        target = target + addend
        site: i64 = base + start + offset
        if kind == 1:
            if target < 0 or offset > size - 8:
                return cursor
            store_i64(image, site, target)
        else:
            if kind == 2 or kind == 4:
                target = target - address - offset
                if target < -0x80000000 or target >= 0x80000000:
                    return cursor
            elif kind == 11:
                if target < -0x80000000 or target >= 0x80000000:
                    return cursor
            elif kind == 10:
                if target < 0 or target > 0xFFFFFFFF:
                    return cursor
            else:
                return cursor
            store_i32(image, site, target)
        cursor = cursor + 24
    return stop


def _file_state(path: str) -> tuple:
    state = os.stat(path)
    return (state.st_ino, state.st_size, state.st_mtime_ns, state.st_ctime_ns)


def _read_file(path: str, state: tuple) -> bytes:
    with open(path, "rb") as stream:
        data = stream.read()
    if len(data) != state[1] or _file_state(path) != state:
        raise Unproven("input changed while it was read: " + path)
    return data


def _name(data: bytes, offset: int, end: int) -> str:
    if offset < 0 or offset >= end:
        raise Unproven("name outside its table")
    stop = data.find(b"\0", offset, end)
    if stop < 0:
        raise Unproven("unterminated name")
    try:
        return data[offset:stop].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Unproven("name is not UTF-8") from exc


def _allocate(size: int):
    block = calloc(size, 1)
    if ptr_is_null(block):
        raise MemoryError("ELF link table allocation failed")
    return block


def _read_sections(obj: _Object, headers: list, names: list, symtab: int, skipped: tuple) -> None:
    for number in range(len(headers)):
        raw = headers[number]
        kind = raw[1]
        if number in skipped or kind == elf.SHT_RELA:
            obj.numbers.append(None)
            continue
        name = names[number]
        flags = raw[2]
        align = raw[8] or 1
        if (kind not in (elf.SHT_PROGBITS, elf.SHT_NOBITS)
                and not (kind == elf.SHT_X86_64_UNWIND and obj.machine == elf.EM_X86_64
                         and name == ".eh_frame" and flags == elf.SHF_ALLOC)):
            raise Unproven("section type")
        if raw[4] >> 62 or raw[5] >> 62 or raw[8] >> 62:
            raise Unproven("section range")
        if raw[6] or raw[7] or raw[9] or align & (align - 1) or not name or name == ".pcc_stackmaps":
            raise Unproven("section shape")
        if not flags & elf.SHF_ALLOC:
            if name not in (".note.GNU-stack", ".comment", ".llvm_addrsig"):
                raise Unproven("section without an address")
        elif not flags & elf.SHF_WRITE and (kind == elf.SHT_NOBITS or flags & elf.SHF_TLS):
            raise Unproven("read-only section kind")
        elif flags & elf.SHF_WRITE and flags & elf.SHF_EXECINSTR:
            raise Unproven("writable code")
        if kind != elf.SHT_NOBITS and (raw[4] > len(obj.payload) or raw[5] > len(obj.payload) - raw[4]):
            raise Unproven("section outside its file")
        section = _Section(name, kind, flags, align, raw[4], raw[5])
        obj.sections.append(section)
        obj.numbers.append(section)
    if len(set([section.name for section in obj.sections])) != len(obj.sections):
        raise Unproven("repeated section name")


def _got_uses(obj: _Object, section: _Section) -> list:
    """Each symbol and slot kind the section's GOT rows name, in row order.

    A use is (symbol, wants a thread offset, section number, value, type).
    """
    data = obj.payload
    first: int = abi_constant("object.bytes.data_offset")
    cursor: i64 = i64(first + section.rows)
    stop: i64 = i64(first + section.rows + section.row_count * _ROW)
    seen = set()
    uses = []
    while True:
        cursor = _next_got_row(data, cursor, stop)
        if cursor >= stop:
            return uses
        position: int = int(cursor)
        _offset, info, _addend = elf._RELA.unpack_from(data, position - first)
        cursor = cursor + 24
        thread = info & 0xFFFFFFFF in (541, 542, elf.R_X86_64_GOTTPOFF)
        key = (info >> 32, thread)
        if key in seen:
            continue
        seen.add(key)
        _name_offset, kind, _other, number, value, _size = elf._SYMBOL.unpack_from(
            data, obj.symbols + (info >> 32) * _SYMBOL)
        uses.append((info >> 32, thread, number, value, kind & 15))


def _read_rows(obj: _Object, raw: tuple, symtab: int) -> None:
    section = obj.numbers[raw[7]] if 0 < raw[7] < len(obj.numbers) else None
    if (section is None or raw[6] != symtab or raw[9] != _ROW or raw[5] % _ROW or section.row_count
            or section.type == elf.SHT_NOBITS or not section.flags & elf.SHF_ALLOC
            or raw[4] > len(obj.payload) or raw[5] > len(obj.payload) - raw[4]):
        raise Unproven("relocation table")
    if not raw[5]:
        return
    section.rows = raw[4]
    section.row_count = raw[5] // _ROW
    first: int = abi_constant("object.bytes.data_offset")
    start: i64 = i64(first + raw[4])
    end: i64 = i64(first + raw[4] + raw[5])
    if obj.machine == elf.EM_AARCH64:
        got: i64 = _check_arm_rows(obj.payload, start, end, i64(obj.symbol_count), i64(section.size))
    else:
        got = _check_x86_rows(obj.payload, start, end, i64(obj.symbol_count), i64(section.size))
    if got < 0:
        raise Unproven("relocation row")
    if got != 0:
        section.got = tuple(_got_uses(obj, section))
    if section.name in (".eh_frame", ".debug_frame") and _names_weak_definition(
            obj.payload, start, end, i64(first + obj.symbols)) != 0:
        raise Unproven("metadata names a weak definition")
    if (obj.machine == elf.EM_AARCH64 and section.flags & elf.SHF_EXECINSTR
            and not section.flags & elf.SHF_WRITE):
        marks = _allocate(obj.symbol_count * 4)
        try:
            section.branches = int(_count_branch_symbols(obj.payload, start, end, i64(ptr_to_int(marks))))
        finally:
            free(marks)
        if section.branches < 0:
            raise Unproven("branch with an addend")


def _read_symbols(obj: _Object, header: tuple, strings: tuple) -> None:
    data = obj.payload
    offset, size = header[4], header[5]
    end = strings[4] + strings[5]
    if (header[9] != _SYMBOL or size % _SYMBOL or not size or offset > len(data)
            or size > len(data) - offset or strings[4] > len(data) or end > len(data)
            or not strings[5] or data[strings[4]] != 0 or data[end - 1] != 0
            or data[offset:offset + _SYMBOL] != b"\0" * _SYMBOL):
        raise Unproven("symbol table")
    obj.symbols = offset
    obj.symbol_count = size // _SYMBOL
    first: int = abi_constant("object.bytes.data_offset")
    limits = _allocate(len(obj.numbers) * 16)
    try:
        for number in range(len(obj.numbers)):
            section = obj.numbers[number]
            store_i64(limits, number * 16, -1 if section is None else section.size)
            store_i64(limits, number * 16 + 8, 0 if section is None else section.flags)
        obj.local_count = int(_check_symbols(
            data, i64(first + offset + _SYMBOL), i64(first + offset + size), i64(strings[5]),
            i64(ptr_to_int(limits)), i64(len(obj.numbers))))
    finally:
        free(limits)
    if obj.local_count < 0:
        raise Unproven("symbol")
    for index in range(obj.local_count, obj.symbol_count):
        name_offset, info, _other, number, value, _size = elf._SYMBOL.unpack_from(
            data, offset + index * _SYMBOL)
        name = _name(data, strings[4] + name_offset, end)
        obj.globals.append((name, info >> 4, number, value, info & 15))


def read_object(data: bytes, path: str = "", state: tuple = ()) -> _Object:
    """Index one relocatable object after checking all of its tables."""
    if type(data) is not bytes or len(data) < 64:
        raise Unproven("object payload")
    header = elf._ELF_HEADER.unpack_from(data, 0)
    ident, count, names_index, table = header[0], header[12], header[13], header[6]
    if (ident[:7] != b"\x7fELF\x02\x01\x01" or header[1] != elf.ET_REL or header[3] != 1
            or header[2] not in (elf.EM_X86_64, elf.EM_AARCH64) or header[5] or header[10]
            or header[9] not in (0, 56) or header[8] != 64 or header[11] != 64
            or table < 64 or table + count * 64 > len(data) or not 0 < names_index < count):
        raise Unproven("object header")
    headers = [elf._SECTION_HEADER.unpack_from(data, table + number * 64) for number in range(count)]
    if data[table:table + 64] != b"\0" * 64:
        raise Unproven("section zero")
    strings = headers[names_index]
    limit = strings[4] + strings[5]
    if strings[1] == elf.SHT_NOBITS or limit > len(data):
        raise Unproven("section names")
    names = [_name(data, strings[4] + raw[0], limit) for raw in headers]
    tables = [number for number in range(count) if headers[number][1] == elf.SHT_SYMTAB]
    if len(tables) != 1:
        raise Unproven("symbol table count")
    symtab = tables[0]
    link = headers[symtab][6]
    if not 0 < link < count or headers[link][1] != elf.SHT_STRTAB:
        raise Unproven("symbol names")
    obj = _Object(path, state, data, header[2])
    _read_sections(obj, headers, names, symtab, (0, symtab, link, names_index))
    _read_symbols(obj, headers[symtab], headers[link])
    for raw in headers:
        if raw[1] == elf.SHT_RELA:
            _read_rows(obj, raw, symtab)
    return obj


def _definitions(objects: list) -> tuple:
    """Map each global name to its definition; list strong names without one.

    A definition is (object, section, value, type, symbol). The names of the
    initializer tables' ends belong to the linker.
    """
    definitions = {name: (None, None, 0, 0, 0) for name in _BOUNDARY_NAMES}
    weak = {}
    undefined = set()
    for obj in objects:
        symbol: int = obj.local_count
        for name, binding, number, value, kind in obj.globals:
            if name:
                if number == 0:
                    if binding != elf.STB_WEAK:
                        undefined.add(name)
                elif binding == elf.STB_WEAK:
                    if name not in weak:
                        weak[name] = (obj, obj.numbers[number], value, kind, symbol)
                elif name in definitions:
                    raise Unproven("repeated definition of " + name)
                else:
                    definitions[name] = (obj, obj.numbers[number], value, kind, symbol)
            symbol += 1
    for name, target in weak.items():
        if name not in definitions:
            definitions[name] = target
    return definitions, set([name for name in undefined if name not in definitions])


def _archive_member(name: str, data: bytes):
    obj = read_object(data)
    defined = set()
    undefined = set()
    for symbol, binding, number, _value, _kind in obj.globals:
        if symbol:
            if number:
                defined.add(symbol)
            elif binding != elf.STB_WEAK:
                undefined.add(symbol)
    return elf.ElfArchiveMember(name, obj, frozenset(defined), frozenset(undefined))


def _select(objects: list, archives: list, entry: str) -> tuple:
    definitions, undefined = _definitions(objects)
    if HOST_EXPORT_SYMBOL in definitions:
        raise Unproven("host export table")
    exports = exports_for_libraries(undefined, objects[0].machine)
    if exports:
        objects.append(read_object(elf.emit_relocatable(
            host_export_object(exports, machine=objects[0].machine))))
        definitions, undefined = _definitions(objects)
    for data in archives:
        if entry not in definitions:
            undefined.add(entry)
        members = tuple([_archive_member(name, payload)
                         for name, payload in elf.read_archive_payloads(data)])
        selected, _rest = elf.select_archive_members(
            members, undefined, already_defined=set(definitions))
        objects.extend(selected)
        definitions, undefined = _definitions(objects)
    if HOST_EXPORT_SYMBOL in undefined:
        objects.append(read_object(elf.emit_relocatable(
            host_export_object((), machine=objects[0].machine))))
        definitions, undefined = _definitions(objects)
    if (undefined or entry not in definitions or PRECISE_STACKMAP_TABLE_SYMBOL in definitions
            or any([obj.machine != objects[0].machine for obj in objects])):
        raise Unproven("symbol closure")
    return definitions


class _Layout:
    """Where the general linker puts every section, pool and header."""

    def __init__(self, objects: list, got_count: int, base: int):
        arm = objects[0].machine == elf.EM_AARCH64
        code, constants, writable, tdata, tbss, bss = [], [], [], [], [], []
        for obj in objects:
            for section in obj.sections:
                flags = section.flags
                if not flags & elf.SHF_ALLOC:
                    continue
                if not flags & elf.SHF_WRITE:
                    if arm and not flags & elf.SHF_EXECINSTR:
                        constants.append(section)
                    else:
                        code.append(section)
                elif section.type == elf.SHT_NOBITS:
                    if flags & elf.SHF_TLS:
                        tbss.append(section)
                    else:
                        bss.append(section)
                elif flags & elf.SHF_TLS:
                    tdata.append(section)
                else:
                    writable.append(section)
        writable.sort(key=_writable_order)
        self.base = base
        self.has_rw = bool(writable or tdata or tbss or bss or got_count)
        self.has_tls = bool(tdata or tbss)
        self.pools = []
        self.padding = []
        pooled = any([section.branches for section in code])
        align = elf._align
        cursor = align(64 + 56 * (1 + int(self.has_rw) + int(self.has_tls)), 4096)
        for section in code + constants:
            slots = section.branches
            if slots:
                section.before = align(cursor, 8)
                self.padding.append((cursor, section.before))
                self.pools.append((section.before, slots))
                cursor = veneer_pool_end(section.before, slots)
            start = align(cursor, section.align)
            if pooled and section.flags & elf.SHF_EXECINSTR:
                self.padding.append((cursor, start))
            cursor = self._put(section, start, base + start)
            if slots:
                section.after = align(cursor, 8)
                self.padding.append((cursor, section.after))
                self.pools.append((section.after, slots))
                cursor = veneer_pool_end(section.after, slots)
        self.rx_end = cursor
        self.rw_start = align(cursor, 4096) if self.has_rw else 0
        cursor = self.rw_start
        for section in writable:
            cursor = self._put(section, align(cursor, section.align), None)
        self.got = align(cursor, 8)
        cursor = self.got + got_count * 8
        self.tls_align = max([1] + [section.align for section in tdata + tbss])
        self.tls_start = align(cursor, self.tls_align) if self.has_tls else 0
        if self.has_tls:
            cursor = self.tls_start
        for section in tdata:
            cursor = self._put(section, align(cursor, section.align), None)
        self.tls_file_end = cursor
        memory = cursor
        for section in tbss:
            memory = align(memory, section.align)
            self._put(section, cursor, base + memory)
            memory += section.size
        self.tls_memory_end = memory
        for section in bss:
            memory = align(memory, section.align)
            self._put(section, cursor, base + memory)
            memory += section.size
        self.rw_file_end = cursor
        self.rw_memory_end = memory
        self.size = max(self.rx_end, self.rw_file_end)
        self.boundaries = {}
        for family in ("init", "fini"):
            placed = [section for obj in objects for section in obj.sections
                      if section.address >= 0 and section.name.startswith("." + family + "_array")]
            self.boundaries["__" + family + "_array_start"] = min(
                [section.address for section in placed], default=0)
            self.boundaries["__" + family + "_array_end"] = max(
                [section.address + section.size for section in placed], default=0)

    def _put(self, section: _Section, start: int, address) -> int:
        section.place = start
        section.address = self.base + start if address is None else address
        return start + section.size

    def thread_offset(self, address: int, arm: bool) -> int:
        if arm:
            return address - (self.base + self.tls_start) + elf._align(16, self.tls_align)
        return address - (self.base + self.tls_start
                          + elf._align(self.tls_memory_end - self.tls_start, self.tls_align))


def _writable_order(section: _Section) -> tuple:
    name = section.name
    if name.startswith(".init_array"):
        return (1, name)
    if name.startswith(".fini_array"):
        return (2, name)
    return (0, "")


class _Link:
    def __init__(self, objects: list, definitions: dict):
        self.objects = objects
        self.definitions = definitions
        self.arm = objects[0].machine == elf.EM_AARCH64
        # (identity, wants a thread offset) -> (slot, section, value), or a
        # name without a section.
        self.slots = {}
        for obj in objects:
            for section in obj.sections:
                for use in section.got:
                    self._reserve(obj, use)

    def _identity(self, obj: _Object, symbol: int):
        """The object's own symbol, or the name it shares with other objects."""
        if symbol < obj.local_count:
            return (id(obj), symbol)
        name, binding, number, _value, _kind = obj.globals[symbol - obj.local_count]
        if number and binding != elf.STB_WEAK:
            return (id(obj), symbol)
        return name

    def _reserve(self, obj: _Object, use: tuple) -> None:
        symbol, thread, number, value, kind = use
        identity = self._identity(obj, symbol)
        key = (identity, thread)
        if key in self.slots:
            return
        section = obj.numbers[number]
        if type(identity) is str:
            target = self.definitions.get(identity)
            if target is None or target[0] is None:
                # An absent weak name is zero; the linker's own names mark
                # the ends of the initializer tables.
                if thread:
                    raise Unproven("thread offset without a section")
                self.slots[key] = (len(self.slots) * 8, None, identity)
                return
            section, value, kind = target[1], target[2], target[3]
        if section is None or not section.flags & elf.SHF_ALLOC or (kind == elf.STT_TLS) != thread:
            raise Unproven("GOT slot target")
        self.slots[key] = (len(self.slots) * 8, section, value)

    def _fill_targets(self, obj: _Object, table, layout: _Layout) -> None:
        addresses = _allocate(len(obj.numbers) * 8)
        first: int = abi_constant("object.bytes.data_offset")
        try:
            for number in range(len(obj.numbers)):
                section = obj.numbers[number]
                store_i64(addresses, number * 8, -1 if section is None else section.address)
            _resolve_own_symbols(
                obj.payload, i64(first + obj.symbols),
                i64(first + obj.symbols + obj.symbol_count * _SYMBOL),
                i64(ptr_to_int(addresses)), i64(ptr_to_int(table)))
        finally:
            free(addresses)
        at: int = obj.local_count * 16
        for name, binding, number, _value, _kind in obj.globals:
            if number == 0 or binding == elf.STB_WEAK:
                target = self.definitions.get(name)
                address = 0
                flags = _RESOLVED
                if target is None:
                    if binding != elf.STB_WEAK:
                        raise Unproven("undefined symbol")
                elif target[0] is None:
                    address = layout.boundaries[name]
                elif target[1].address < 0:
                    flags = 0
                else:
                    address = target[1].address + target[2]
                    if target[3] == elf.STT_FUNC:
                        flags = _RESOLVED | _FUNCTION
                    elif target[3] == elf.STT_TLS:
                        flags = _RESOLVED | _THREAD_LOCAL
                store_i64(table, at, address)
                store_i64(table, at + 8, flags)
            at += 16

    def _apply_row(self, obj: _Object, section: _Section, position: int, image: bytearray,
                   table, layout: _Layout) -> None:
        """Apply one row that names a GOT slot or a thread-local offset."""
        offset, info, addend = elf._RELA.unpack_from(obj.payload, position)
        symbol, kind = info >> 32, info & 0xFFFFFFFF
        address = section.address + offset
        thread = False
        if kind in (311, 312, 541, 542) if self.arm else kind in (9, 22, 41, 42):
            key = (self._identity(obj, symbol), kind in (541, 542, 22))
            target = layout.base + layout.got + self.slots[key][0]
        elif kind in (549, 551) if self.arm else kind == 23:
            if load_i64(table, symbol * 16 + 8) & _THREAD_LOCAL == 0:
                raise Unproven("thread offset of an ordinary symbol")
            thread = True
            target = layout.thread_offset(load_i64(table, symbol * 16), self.arm)
        else:
            raise Unproven("relocation value")
        try:
            if self.arm:
                apply_relocation(image, section.place + offset, kind, target + addend, address)
            else:
                elf._write_int(image, section.place + offset,
                               target + addend - (0 if thread else address), 32, True)
        except (ValueError, elf.ElfError) as exc:
            raise Unproven(str(exc)) from exc

    def _relocate(self, obj: _Object, image: bytearray, layout: _Layout) -> None:
        if not any([section.row_count for section in obj.sections]):
            return
        first: int = abi_constant("object.bytes.data_offset")
        base: i64 = i64(abi_constant("object.bytearray.data_offset"))
        symbols: i64 = i64(obj.symbol_count)
        table = _allocate(obj.symbol_count * 16)
        targets: i64 = i64(ptr_to_int(table))
        marks = null()
        try:
            self._fill_targets(obj, table, layout)
            for section in obj.sections:
                if not section.row_count:
                    continue
                if section.branches:
                    free(marks)
                    marks = null()
                    marks = _allocate(obj.symbol_count * 4 + 4)
                slots: i64 = i64(ptr_to_int(marks))
                place: i64 = i64(section.place)
                size: i64 = i64(section.size)
                address: i64 = i64(section.address)
                before: i64 = i64(section.before)
                after: i64 = i64(section.after)
                cursor: i64 = i64(first + section.rows)
                stop: i64 = i64(first + section.rows + section.row_count * _ROW)
                while cursor < stop:
                    if self.arm:
                        cursor = _patch_arm_rows(
                            obj.payload, cursor, stop, image, base, place, size, address,
                            targets, symbols, slots, before, after)
                    else:
                        cursor = _patch_x86_rows(
                            obj.payload, cursor, stop, image, base, place, size, address,
                            targets, symbols)
                    if cursor < stop:
                        position: int = int(cursor)
                        self._apply_row(obj, section, position - first, image, table, layout)
                        cursor = cursor + 24
        finally:
            free(marks)
            free(table)

    def image(self, entry: str, base: int) -> bytearray:
        layout = _Layout(self.objects, len(self.slots), base)
        image = bytearray(layout.size)
        if ptr_is_null(load_ptr(image, abi_constant("object.bytearray.block_offset"))) == 0:
            raise Unproven("image storage")
        for start, end in layout.padding:
            for offset in range(elf._align(start, 4), end - 3, 4):
                struct.pack_into("<I", image, offset, 0xD503201F)
        for start, slots in layout.pools:
            initialize_veneer_pool(image, start, slots)
        for key, (slot, section, value) in self.slots.items():
            address = layout.boundaries.get(value, 0) if section is None else section.address + value
            if key[1]:
                address = layout.thread_offset(address, self.arm)
            elf._write_int(image, layout.got + slot, address, 64, address < 0)
        for obj in self.objects:
            kept = obj.payload
            if kept is None:
                obj.payload = _read_file(obj.path, obj.state)
            for section in obj.sections:
                if section.address >= 0 and section.type != elf.SHT_NOBITS and section.size:
                    image[section.place:section.place + section.size] = (
                        obj.payload[section.offset:section.offset + section.size])
            self._relocate(obj, image, layout)
            obj.payload = kept
        self._write_headers(image, entry, layout)
        return image

    def _write_headers(self, image: bytearray, entry: str, layout: _Layout) -> None:
        target = self.definitions[entry]
        if target[0] is None or not target[1].flags & elf.SHF_EXECINSTR:
            raise Unproven("entry point")
        base = layout.base
        pack = elf._PROGRAM_HEADER.pack
        headers = [pack(elf.PT_LOAD, elf.PF_R | elf.PF_X, 0, base, base,
                        layout.rx_end, layout.rx_end, 4096)]
        if layout.has_rw:
            start = layout.rw_start
            headers.append(pack(
                elf.PT_LOAD, elf.PF_R | elf.PF_W, start, base + start, base + start,
                layout.rw_file_end - start, layout.rw_memory_end - start, 4096))
        if layout.has_tls:
            start = layout.tls_start
            headers.append(pack(
                elf.PT_TLS, elf.PF_R, start, base + start, base + start,
                layout.tls_file_end - start, layout.tls_memory_end - start, layout.tls_align))
        ident = b"\x7fELF\x02\x01\x01" + b"\0" * 9
        head = elf._ELF_HEADER.pack(
            ident, elf.ET_EXEC, self.objects[0].machine, 1, target[1].address + target[2],
            64, 0, 0, 64, 56, len(headers), 0, 0, 0) + b"".join(headers)
        image[:len(head)] = head


def link_image(inputs, extra_objects, archives, *, entry: str, machine: int,
               base_address: int = elf._BASE) -> bytearray:
    """Link object files and archive bytes into the general linker's image.
    An input is the path of an object file or an object that was assembled."""
    objects = []
    resident = 0
    for path in inputs:
        if not isinstance(path, str):
            objects.append(read_object(elf.emit_relocatable(path)))
            continue
        state = _file_state(path)
        obj = read_object(_read_file(path, state), path, state)
        resident += state[1]
        if resident > _RESIDENT_BYTES:
            obj.payload = None
        objects.append(obj)
    for obj in extra_objects:
        objects.append(read_object(elf.emit_relocatable(obj)))
    if not objects or objects[0].machine != machine:
        raise Unproven("no input for this machine")
    definitions = _select(objects, list(archives), entry)
    return _Link(objects, definitions).image(entry, base_address)
