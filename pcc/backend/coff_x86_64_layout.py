"""COFF input, unwind layout and plain assembly shared with the PE linker.

Linking text and objects needs no IR selector or compiler symbol table.
Compiler-owned stack-map plans are resolved by the adapter in coff_x86_64.
"""

import struct
from dataclasses import dataclass

ADDR64 = 1
ADDR32 = 2
ADDR32NB = 3
REL32 = 4
SECTION = 10
SECREL = 11
# Storage classes, and how a weak external finds its default.
EXTERNAL, STATIC, WEAK_EXTERNAL = 2, 3, 105
WEAK_SEARCH_ALIAS = 3


class CoffError(ValueError):
    pass


def weak_default_name(name: str) -> str:
    """The static symbol at the definition that a weak external falls back to."""
    return ".weak." + name + ".default"


@dataclass(frozen=True)
class CoffSymbol:
    """A symbol of one object.

    A ``weak`` definition gives way to a strong one of another object, and to
    an earlier weak one. A weak reference without a definition is address 0.
    """
    name: str
    section: int
    value: int = 0
    external: bool = True
    function: bool = False
    weak: bool = False


@dataclass(frozen=True)
class CoffRelocation:
    offset: int
    symbol: int
    kind: int


@dataclass(frozen=True)
class CoffSection:
    name: str
    data: bytes
    flags: int
    align: int = 1
    relocations: tuple = ()


@dataclass(frozen=True)
class CoffObject:
    sections: tuple
    symbols: tuple


def _width(kind):
    if kind == ADDR64:
        return 8
    if kind == SECTION:
        return 2
    if kind in (ADDR32, ADDR32NB, SECREL) or 4 <= kind <= 9:
        return 4
    raise CoffError("unsupported AMD64 COFF relocation: " + str(kind))


def parse_object(data: bytes) -> CoffObject:
    if len(data) < 20:
        raise CoffError("truncated COFF header")
    machine, count, _stamp, symoff, nsyms, optional, _flags = struct.unpack_from("<HHIIIHH", data)
    if machine != 0x8664 or optional or count > 32767 or 20 + count * 40 > len(data):
        raise CoffError("unsupported AMD64 COFF header")
    stroff = symoff + nsyms * 18
    if symoff < 20 + count * 40 or stroff + 4 > len(data):
        raise CoffError("COFF symbol table outside file")
    strlen = struct.unpack_from("<I", data, stroff)[0]
    if strlen < 4 or stroff + strlen > len(data):
        raise CoffError("truncated COFF string table")
    def string(offset):
        if offset < 4 or offset >= strlen:
            raise CoffError("COFF string offset outside table")
        end = data.find(b"\0", stroff + offset, stroff + strlen)
        if end < 0:
            raise CoffError("unterminated COFF name")
        return data[stroff + offset:end].decode("utf-8")
    symbols = []
    symbol_map = {}
    weak_defaults = {}  # File index: the section, value and function flag there.
    weak_externals = []
    # Several objects may hold one COMDAT section, such as an inline function
    # of a header. Its first symbol after the section's own is then kept once:
    # it reads as a weak definition. The code of the other copies stays in the
    # image, where only its own unwind and debug sections still name it.
    comdats = {}
    followers = set()
    own = {}  # File index of such a symbol: this object's copy, for followers.
    for number in range(1, count + 1):
        if struct.unpack_from("<I", data, 20 + number * 40 - 4)[0] & 0x1000:
            comdats[number] = -1
    index = 0
    while index < nsyms:
        name, value, section, kind, storage, aux = struct.unpack_from("<8sIhHBB", data, symoff + index * 18)
        name = string(struct.unpack_from("<I", name, 4)[0]) if name[:4] == b"\0" * 4 else name.rstrip(b"\0").decode()
        if index + aux >= nsyms:
            raise CoffError("truncated auxiliary symbol")
        if storage == STATIC and section >= -1 and name.startswith(".weak.") and name.endswith(".default"):
            weak_defaults[index] = (name, section, value, bool(kind & 0x20))
            index += 1 + aux
            continue
        if storage == WEAK_EXTERNAL and section == 0 and aux == 1:
            weak_externals.append((len(symbols), name, struct.unpack_from("<I", data, symoff + (index + 1) * 18)[0]))
            symbol_map[index] = len(symbols)
            symbols.append(None)
            index += 2
            continue
        if storage == 103 or (storage == STATIC and section < 0):
            # Source file names and static absolute or debug symbols, such as
            # the compiler's @feat.00 flags, address nothing in the image. A
            # relocation against one fails below: it has no mapped symbol.
            index += 1 + aux
            continue
        if storage not in (EXTERNAL, STATIC) or section < 0 or section > count:
            raise CoffError("unsupported COFF symbol linkage: " + name)
        shared = False
        if section in comdats:
            selection = comdats[section]
            if selection < 0:
                if storage != STATIC or not aux:
                    raise CoffError("COMDAT section without its section symbol: " + name)
                selection = data[symoff + (index + 1) * 18 + 14]
                # Any, same size or exact match; 1 allows no second copy and an
                # associative section (5) follows another one.
                if selection not in (1, 2, 3, 4, 5):
                    raise CoffError("unsupported COMDAT selection " + str(selection) + ": " + name)
                comdats[section] = selection
                if selection == 5:
                    followers.add(section)
            elif selection:
                shared = storage == EXTERNAL and selection in (2, 3, 4)
                comdats[section] = 0
        symbol_map[index] = len(symbols)
        symbols.append(CoffSymbol(name, section, value, storage == EXTERNAL, bool(kind & 0x20), shared))
        index += 1 + aux
        if shared:
            own[index - 1 - aux] = len(symbols)
            symbols.append(CoffSymbol(name, section, value, False, bool(kind & 0x20)))
    for place, name, default in weak_externals:
        found, section, value, function = weak_defaults.get(default, ("", 0, 0, False))
        if found != weak_default_name(name) or section > count or not section or (section < 0 and value):
            raise CoffError("unsupported default of a weak COFF symbol: " + name)
        symbols[place] = CoffSymbol(name, max(section, 0), value, True, function, True)
    sections = []
    for index in range(count):
        name, _vs, _va, size, raw, relptr, _line, nrel, _nl, flags = struct.unpack_from("<8sIIIIIIHHI", data, 20 + index * 40)
        name = name.rstrip(b"\0").decode()
        if name.startswith("/"):
            name = string(int(name[1:]))
        if raw + size > len(data):
            raise CoffError("COFF section outside file")
        skip = 0
        if flags & 0x01000000:
            if nrel != 65535 or relptr + 10 > len(data):
                raise CoffError("malformed COFF relocation overflow")
            nrel = struct.unpack_from("<I", data, relptr)[0]
            skip = 1
        if relptr + nrel * 10 > len(data):
            raise CoffError("truncated COFF relocation table")
        records = []
        for ordinal in range(skip, nrel):
            offset, symbol, kind = struct.unpack_from("<IIH", data, relptr + ordinal * 10)
            if symbol not in symbol_map or offset + _width(kind) > size:
                raise CoffError("invalid COFF relocation")
            place = own.get(symbol, symbol_map[symbol]) if index + 1 in followers else symbol_map[symbol]
            records.append(CoffRelocation(offset, place, kind))
        log = (flags >> 20) & 15
        sections.append(CoffSection(name, data[raw:raw + size], flags & ~0x01F01000,
                                    1 << (log - 1) if log else 1, tuple(records)))
    return CoffObject(tuple(sections), tuple(symbols))


def _unwind_source(text):
    lines = []
    procedures = []
    current = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith(".seh_"):
            lines.append(line)
            continue
        op, _, args = stripped.partition(" ")
        if op == ".seh_proc":
            current = [args, [], "", ""]
            procedures.append(current)
            continue
        if current is None:
            raise CoffError("unwind directive outside a function")
        label = ".Lpcc_seh_" + str(len(procedures)) + "_" + str(len(lines))
        lines.append(label + ":")
        if op == ".seh_endprologue":
            current[2] = label
        elif op == ".seh_endproc":
            current[3] = label
            current = None
        else:
            current[1].append((label, op, args))
    if current is not None:
        raise CoffError("unterminated unwind procedure")
    return "\n".join(lines), procedures


def _assembly_inputs(text):
    clean, procedures = _unwind_source(text)
    # The unwind markers are unreferenced local labels, which the assembler
    # otherwise leaves out of .symtab; _append_unwind reads their offsets.
    markers = set()
    for _name, actions, prolog_end, end in procedures:
        markers.update(label for label, _op, _args in actions)
        markers.update((prolog_end, end))
    return clean, procedures, markers


def assemble_text(text: str, *, phase_timing=None) -> CoffObject:
    from .x86_64_asm_driver import assemble_file_keeping_labels

    clean, procedures, markers = _assembly_inputs(text)
    if phase_timing is None:
        elf = assemble_file_keeping_labels(clean, markers)
    else:
        elf = assemble_file_keeping_labels(clean, markers, phase_timing=phase_timing)
    return _coff_from_elf(elf, procedures)


def _coff_from_elf(elf, procedures) -> CoffObject:
    from .elf_x86_64 import SHF_EXECINSTR, SHF_WRITE, SHF_TLS, STB_LOCAL, STB_WEAK, STT_FUNC
    symbols = [CoffSymbol(sym.name, sym.section_index, sym.value,
                          sym.binding != STB_LOCAL, sym.type == STT_FUNC, sym.binding == STB_WEAK)
               for sym in elf.symbols[1:]]
    sections = []
    for sec in elf.sections:
        name = ".tls$" + ("B" if sec.name == ".tbss" else "A") if sec.flags & SHF_TLS else sec.name
        if sec.name.startswith(".init_array."):
            name = ".pccinit$" + sec.name.rsplit(".", 1)[1]
        elif sec.name.startswith(".fini_array."):
            name = ".pccfini$" + sec.name.rsplit(".", 1)[1]
        flags = (0x60000020 if sec.flags & SHF_EXECINSTR else
                 0xC0000040 if sec.flags & SHF_WRITE else 0x40000040)
        sections.append(CoffSection(name, sec.data or b"\0" * sec.mem_size, flags, sec.align))
    got = bytearray()
    got_relocs = []
    got_slots = {}
    converted = []
    got_section = len(sections) + 1
    for sec, source in zip(sections, elf.sections):
        payload = bytearray(sec.data)
        records = []
        for r in source.relocations:
            symbol = r.symbol_index - 1
            addend = r.addend
            if r.type in (9, 22, 41, 42):
                key = (symbol, r.type == 22)
                if key not in got_slots:
                    slot = len(got)
                    got.extend(b"\0" * 8)
                    got_relocs.append(CoffRelocation(slot, symbol, SECREL if r.type == 22 else ADDR64))
                    got_slots[key] = len(symbols)
                    symbols.append(CoffSymbol(".Lpcc_got_" + str(slot), got_section, slot, False))
                symbol = got_slots[key]
                kind, addend = REL32, addend + 4
            elif r.type in (2, 4):
                kind, addend = REL32, addend + 4
            elif r.type == 1:
                kind = ADDR64
            elif r.type == 23:
                # ELF's local-exec offset becomes the Windows module TLS
                # offset. The 32-bit MOV zero-extends the unsigned SECREL.
                kind = SECREL
            elif r.type in (10, 11):
                kind = ADDR32
            else:
                raise CoffError("unmapped x86 internal relocation: " + str(r.type))
            width = _width(kind)
            payload[r.offset:r.offset + width] = (addend & ((1 << (width * 8)) - 1)).to_bytes(width, "little")
            records.append(CoffRelocation(r.offset, symbol, kind))
        converted.append(CoffSection(sec.name, bytes(payload), sec.flags, sec.align, tuple(records)))
    if got:
        converted.append(CoffSection(".rdata$got", bytes(got), 0x40000040, 8, tuple(got_relocs)))
    if procedures:
        _append_unwind(converted, symbols, procedures)
    return CoffObject(tuple(converted), tuple(symbols))


def _append_unwind(sections, symbols, procedures):
    from .x86_64_symbol_names import object_symbol_name

    by_name = {sym.name: (index, sym) for index, sym in enumerate(symbols)}
    xdata = bytearray()
    pdata = bytearray()
    relocations = []
    xindex = len(sections) + 1
    registers = {"rax": 0, "rcx": 1, "rdx": 2, "rbx": 3, "rsp": 4, "rbp": 5,
                 "rsi": 6, "rdi": 7, "r8": 8, "r9": 9, "r10": 10, "r11": 11,
                 "r12": 12, "r13": 13, "r14": 14, "r15": 15}
    for name, actions, prolog_end, end in procedures:
        begin_index, begin = by_name[object_symbol_name(name)]
        if begin.weak:
            # The record describes this code, also when another definition prevails.
            begin_index = len(symbols)
            symbols.append(CoffSymbol(".Lbegin_" + name, begin.section, begin.value, False, True))
        if not prolog_end or not end:
            raise CoffError("incomplete unwind data for " + name)
        prolog_size = by_name[prolog_end][1].value - begin.value
        if not 0 <= prolog_size <= 255:
            raise CoffError("Win64 prologue exceeds unwind encoding")
        codes = bytearray()
        frame = 0
        for label, op, args in reversed(actions):
            offset = by_name[label][1].value - begin.value
            fields = [part.strip() for part in args.split(",")]
            if op == ".seh_pushreg":
                codes.extend(bytes((offset, registers[fields[0]] << 4)))
            elif op == ".seh_stackalloc":
                size = int(fields[0])
                if size <= 128:
                    codes.extend(bytes((offset, (((size - 8) // 8) << 4) | 2)))
                elif size // 8 <= 65535:
                    codes.extend(bytes((offset, 1)) + struct.pack("<H", size // 8))
                else:
                    codes.extend(bytes((offset, 17)) + struct.pack("<I", size))
            elif op == ".seh_setframe":
                frame = registers[fields[0]] | ((int(fields[1]) // 16) << 4)
                codes.extend(bytes((offset, 3)))
            elif op in (".seh_savereg", ".seh_savexmm"):
                xmm = op == ".seh_savexmm"
                register = int(fields[0][3:]) if xmm else registers[fields[0]]
                scaled = int(fields[1]) // (16 if xmm else 8)
                if scaled > 65535:
                    codes.extend(bytes((offset, (register << 4) | (9 if xmm else 5))) + struct.pack("<I", int(fields[1])))
                else:
                    codes.extend(bytes((offset, (register << 4) | (8 if xmm else 4))) + struct.pack("<H", scaled))
            else:
                raise CoffError("unsupported unwind directive " + op)
        count = len(codes) // 2
        if count > 255:
            raise CoffError("too many unwind slots")
        xdata.extend(b"\0" * ((-len(xdata)) & 3))
        unwind_symbol = len(symbols)
        symbols.append(CoffSymbol(".Lunwind_" + name, xindex, len(xdata), False))
        xdata.extend(bytes((1, prolog_size, count, frame)) + codes)
        if count & 1:
            xdata.extend(b"\0\0")
        base = len(pdata)
        pdata.extend(b"\0" * 12)
        for offset, symbol in ((0, begin_index), (4, by_name[end][0]), (8, unwind_symbol)):
            relocations.append(CoffRelocation(base + offset, symbol, ADDR32NB))
    sections.append(CoffSection(".xdata", bytes(xdata), 0x40000040, 4))
    sections.append(CoffSection(".pdata", bytes(pdata), 0x40000040, 4, tuple(relocations)))


def stack_probe_assembly() -> str:
    # Preserve argument registers and RAX. Touch every guard page without
    # moving the caller's stack pointer; the caller makes one unwind-described
    # allocation after returning. The helper is a leaf and changes no
    # nonvolatile registers.
    return """.intel_syntax noprefix
.text
.globl __pcc_chkstk
.type __pcc_chkstk, @function
__pcc_chkstk:
  mov r10, rsp
  add r10, 8
  mov r11, rax
.Lpcc_probe_loop:
  cmp r11, 4096
  jb .Lpcc_probe_tail
  sub r10, 4096
  test BYTE PTR [r10], al
  sub r11, 4096
  jmp .Lpcc_probe_loop
.Lpcc_probe_tail:
  sub r10, r11
  test BYTE PTR [r10], al
  ret
.size __pcc_chkstk, .-__pcc_chkstk
"""
