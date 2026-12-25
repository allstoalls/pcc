"""Owned Linux shared libraries: ET_DYN images for x86-64 and AArch64.

The image carries the gABI dynamic tables, so the owned runtime's ``dlopen``
and any other ELF loader can map it. A name the library defines binds inside
the library, as with ``-Bsymbolic``. Every other name is an import that the
loading program must provide; there is no DT_NEEDED entry and no runtime
archive is linked here. All relocations apply while the library loads.
"""

from __future__ import annotations

import struct

from . import elf_aarch64_relocations as arm, elf_x86_64 as elf


ET_DYN = 3
PT_DYNAMIC = 2
PT_GNU_STACK = 0x6474E551
PT_GNU_RELRO = 0x6474E552

DT_NULL = 0
DT_HASH = 4
DT_STRTAB = 5
DT_SYMTAB = 6
DT_RELA = 7
DT_RELASZ = 8
DT_RELAENT = 9
DT_STRSZ = 10
DT_SYMENT = 11
DT_INIT_ARRAY = 25
DT_FINI_ARRAY = 26
DT_INIT_ARRAYSZ = 27
DT_FINI_ARRAYSZ = 28
DT_FLAGS = 30
DF_BIND_NOW = 8

_DYNAMIC = struct.Struct("<QQ")
_IGNORED_METADATA = (".note.GNU-stack", ".comment", ".llvm_addrsig")

# What a relocation asks of the link, by its type.
_ADDRESS = 1   # an eight-byte address, completed when the library loads
_GOT = 2       # the distance to a slot that holds an address
_BRANCH = 3    # a branch, which may go through a stub to an import
_NEAR = 4      # a distance inside the library

_X86_USES = {
    elf.R_X86_64_64: _ADDRESS, elf.R_X86_64_PC32: _NEAR, elf.R_X86_64_PLT32: _BRANCH,
    elf.R_X86_64_GOTPCREL: _GOT, elf.R_X86_64_GOTPCRELX: _GOT, elf.R_X86_64_REX_GOTPCRELX: _GOT,
}
_ARM_USES = {
    arm.R_AARCH64_ABS64: _ADDRESS, arm.R_AARCH64_PREL64: _NEAR, arm.R_AARCH64_PREL32: _NEAR,
    arm.R_AARCH64_ADR_PREL_LO21: _NEAR, arm.R_AARCH64_ADR_PREL_PG_HI21: _NEAR,
    arm.R_AARCH64_ADD_ABS_LO12_NC: _NEAR, arm.R_AARCH64_LDST8_ABS_LO12_NC: _NEAR,
    arm.R_AARCH64_LDST16_ABS_LO12_NC: _NEAR, arm.R_AARCH64_LDST32_ABS_LO12_NC: _NEAR,
    arm.R_AARCH64_LDST64_ABS_LO12_NC: _NEAR, arm.R_AARCH64_LDST128_ABS_LO12_NC: _NEAR,
    arm.R_AARCH64_JUMP26: _BRANCH, arm.R_AARCH64_CALL26: _BRANCH,
    arm.R_AARCH64_ADR_GOT_PAGE: _GOT, arm.R_AARCH64_LD64_GOT_LO12_NC: _GOT,
}
# Dynamic relocations: base + addend, symbol, symbol + addend.
_X86_DYNAMIC = (8, 6, elf.R_X86_64_64)
_ARM_DYNAMIC = (1027, 1025, arm.R_AARCH64_ABS64)

_STUB_SIZE = {elf.EM_X86_64: 8, elf.EM_AARCH64: 16}
_IMPORT = -1


def symbol_hash(name: bytes) -> int:
    """The gABI hash of a dynamic symbol name."""
    value = 0
    for byte in name:
        value = (value << 4) + byte
        high = value & 0xF0000000
        value = (value ^ (high >> 24)) & ~high & 0xFFFFFFFF
    return value


def _hash_table(names: list) -> bytes:
    """DT_HASH for the dynamic symbols after the null symbol, in their order."""
    count = max(1, len(names))
    buckets = [0] * count
    chains = [0] * (len(names) + 1)
    for index, name in enumerate(names, start=1):
        bucket = symbol_hash(name) % count
        chains[index] = buckets[bucket]
        buckets[bucket] = index
    words = [count, len(chains)] + buckets + chains
    return struct.pack("<" + str(len(words)) + "I", *words)


class _Piece:
    """One input section of the image and what its relocations ask for."""

    def __init__(self, object_index: int, section, uses: list):
        self.object_index = object_index
        self.section = section
        self.uses = uses
        self.address = 0

    def holds_address(self) -> bool:
        return any(use == _ADDRESS for use, _row, _target in self.uses)


class _SharedLink:
    def __init__(self, objects: list, export_symbols: tuple, import_symbols: tuple):
        self.objects = objects
        self.machine = objects[0].machine
        self.definitions, undefined = elf._global_state(objects)
        missing = sorted(name for name in undefined if name not in import_symbols)
        if missing:
            raise elf.ElfError("undefined shared-library symbols: " + ", ".join(missing))
        self.imports = []           # names, in the order of their first use
        self.import_index = {}
        self.strong_imports = undefined
        self.slots = []             # GOT targets
        self.slot_index = {}
        self.stubs = []             # imports that branches reach
        self.stub_index = {}
        self.pieces = {}            # (object, section) -> _Piece
        for object_index, obj in enumerate(objects):
            if obj.machine != self.machine:
                raise elf.ElfError("cannot mix ELF machines in a link")
            for section_index, section in enumerate(obj.sections, start=1):
                if self._belongs_to_image(section):
                    self.pieces[(object_index, section_index)] = _Piece(
                        object_index, section, self._section_uses(object_index, section))
        self.exports = self._exports(export_symbols)

    @staticmethod
    def _belongs_to_image(section) -> bool:
        name = section.name
        if not section.flags & elf.SHF_ALLOC:
            if section.relocations or name not in _IGNORED_METADATA:
                raise elf.ElfError(f"non-alloc section {name!r} is not proven")
            return False
        if section.type == elf.SHT_NOTE:
            if name == ".note.gnu.property" and not section.relocations:
                return False
            raise elf.ElfError(f"allocated NOTE section {name!r} is not proven")
        if section.flags & elf.SHF_TLS:
            raise elf.ElfError("owned ELF shared libraries do not support thread-local storage: " + name)
        if name == ".pcc_stackmaps":
            raise elf.ElfError("a shared library cannot publish precise stack maps")
        if section.flags & elf.SHF_WRITE and section.flags & elf.SHF_EXECINSTR:
            raise elf.ElfError("writable executable ELF sections are not supported")
        if section.type == elf.SHT_NOBITS and (section.relocations or not section.flags & elf.SHF_WRITE):
            raise elf.ElfError(f"NOBITS section {name!r} must be writable and carry no relocations")
        if section.align > elf._PAGE:
            raise elf.ElfError(f"section {name!r} is aligned beyond a page")
        return True

    def _target(self, object_index: int, symbol_index: int) -> tuple:
        """The one definition a symbol means, or an import."""
        symbol = self.objects[object_index].symbols[symbol_index]
        if symbol.binding == elf.STB_LOCAL:
            target = (object_index, symbol_index)
        else:
            target = self.definitions.get(symbol.name)
            if target is None:
                index = self.import_index.get(symbol.name)
                if index is None:
                    index = len(self.imports)
                    self.import_index[symbol.name] = index
                    self.imports.append(symbol.name)
                return (_IMPORT, index)
        definition = self.objects[target[0]].symbols[target[1]]
        if definition.section_index in (elf.SHN_UNDEF, elf.SHN_ABS):
            raise elf.ElfError(f"shared-library symbol {definition.name!r} has no section")
        return target

    def _section_uses(self, object_index: int, section) -> list:
        kinds = _ARM_USES if self.machine == elf.EM_AARCH64 else _X86_USES
        uses = []
        for row in section.relocations:
            if row.type == 0:
                continue
            use = kinds.get(row.type)
            if use is None:
                raise elf.ElfError(f"relocation type {row.type} in {section.name!r} "
                                   "is not position independent")
            target = self._target(object_index, row.symbol_index)
            imported = target[0] == _IMPORT
            if use == _ADDRESS and (section.flags & elf.SHF_EXECINSTR or row.offset % 8):
                raise elf.ElfError(f"shared-library code in {section.name!r} holds an address")
            if use == _NEAR and imported:
                raise elf.ElfError("shared-library code reaches an import without the global offset table: "
                                   + self.imports[target[1]])
            if (use == _GOT or use == _BRANCH and imported) and target not in self.slot_index:
                self.slot_index[target] = len(self.slots)
                self.slots.append(target)
            if use == _BRANCH and imported and target[1] not in self.stub_index:
                self.stub_index[target[1]] = len(self.stubs)
                self.stubs.append(target[1])
            uses.append((use, row, target))
        return uses

    def _exports(self, requested: tuple) -> list:
        """The public definitions, or the requested ones, as (name, target)."""
        hidden = set()
        for obj in self.objects:
            for symbol in obj.symbols[1:]:
                if symbol.binding != elf.STB_LOCAL and symbol.visibility != elf.STV_DEFAULT:
                    hidden.add(symbol.name)
        for name in requested:
            if name not in self.definitions:
                raise elf.ElfError("owned shared library does not define its export: " + name)
            if name in hidden:
                raise elf.ElfError("owned shared-library export is hidden: " + name)
        exports = []
        for name in sorted(requested or self.definitions):
            if name in hidden:
                continue
            target = self.definitions[name]
            symbol = self.objects[target[0]].symbols[target[1]]
            if (target[0], symbol.section_index) not in self.pieces:
                raise elf.ElfError(f"shared-library symbol {name!r} has no section")
            exports.append((name, target))
        return exports

    def _place(self, pieces: list, cursor: int) -> int:
        for piece in pieces:
            piece.address = elf._align(cursor, piece.section.align)
            cursor = piece.address + piece.section.size
        return cursor

    def _address(self, target: tuple) -> int:
        symbol = self.objects[target[0]].symbols[target[1]]
        return self.pieces[(target[0], symbol.section_index)].address + symbol.value

    def _write_stubs(self, image: bytearray, address: int, got: int) -> None:
        for index, imported in enumerate(self.stubs):
            place = address + index * _STUB_SIZE[self.machine]
            slot = got + 8 * self.slot_index[(_IMPORT, imported)]
            if self.machine == elf.EM_AARCH64:
                # adrp x16, slot; ldr x17, [x16, slot]; br x17; nop
                struct.pack_into("<4I", image, place, 0x90000010, 0xF9400211, 0xD61F0220, 0xD503201F)
                arm.apply_relocation(image, place, arm.R_AARCH64_ADR_PREL_PG_HI21, slot, place)
                arm.apply_relocation(image, place + 4, arm.R_AARCH64_LDST64_ABS_LO12_NC, slot, place + 4)
            else:
                # jmp *slot(%rip); int3; int3
                image[place:place + 8] = b"\xff\x25\0\0\0\0\xcc\xcc"
                elf._write_int(image, place + 2, slot - (place + 6), 32, True)

    def _relocate(self, image: bytearray, piece: _Piece, stubs: int, got: int) -> None:
        for use, row, target in piece.uses:
            if use == _ADDRESS:
                continue
            if use == _GOT:
                value = got + 8 * self.slot_index[target]
            elif target[0] == _IMPORT:
                value = stubs + self.stub_index[target[1]] * _STUB_SIZE[self.machine]
            else:
                value = self._address(target)
            place = piece.address + row.offset
            if self.machine == elf.EM_AARCH64:
                try:
                    arm.apply_relocation(image, place, row.type, value + row.addend, place)
                except ValueError as exc:
                    raise elf.ElfError(f"{exc} in {piece.section.name!r}") from exc
            else:
                elf._write_int(image, place, value + row.addend - place, 32, True)

    def _dynamic_relocations(self, got: int) -> bytes:
        relative, imported, imported_offset = (
            _ARM_DYNAMIC if self.machine == elf.EM_AARCH64 else _X86_DYNAMIC)
        rows = []
        for piece in self.pieces.values():
            for use, row, target in piece.uses:
                if use != _ADDRESS:
                    continue
                place = piece.address + row.offset
                if target[0] == _IMPORT:
                    rows.append((place, (target[1] + 1) << 32 | imported_offset, row.addend))
                else:
                    rows.append((place, relative, self._address(target) + row.addend))
        for index, target in enumerate(self.slots):
            if target[0] == _IMPORT:
                rows.append((got + 8 * index, (target[1] + 1) << 32 | imported, 0))
            else:
                rows.append((got + 8 * index, relative, self._address(target)))
        rows.sort()
        return b"".join(elf._RELA.pack(place, info, addend) for place, info, addend in rows)

    def _dynamic_symbols(self, name_offsets: list) -> bytes:
        rows = [elf._SYMBOL.pack(0, 0, 0, 0, 0, 0)]
        for index, name in enumerate(self.imports):
            binding = elf.STB_GLOBAL if name in self.strong_imports else elf.STB_WEAK
            rows.append(elf._SYMBOL.pack(name_offsets[index], binding << 4, 0, elf.SHN_UNDEF, 0, 0))
        for index, (_name, target) in enumerate(self.exports, start=len(self.imports)):
            symbol = self.objects[target[0]].symbols[target[1]]
            # The image has no section headers. A loader only asks whether
            # the index says that the symbol is defined.
            rows.append(elf._SYMBOL.pack(name_offsets[index], symbol.binding << 4 | symbol.type, 0, 1,
                                         self._address(target), symbol.size))
        return b"".join(rows)

    def image(self) -> bytes:
        names = [name.encode("utf-8") for name in self.imports + [name for name, _target in self.exports]]
        name_offsets = []
        strings = bytearray(b"\0")
        for name in names:
            name_offsets.append(len(strings))
            strings += name + b"\0"
        hash_table = _hash_table(names)
        code, constants, protected, initializers, finalizers, writable, zeroed = [], [], [], [], [], [], []
        for piece in self.pieces.values():
            section = piece.section
            if section.type == elf.SHT_NOBITS:
                zeroed.append(piece)
            elif section.name.startswith(".init_array"):
                initializers.append(piece)
            elif section.name.startswith(".fini_array"):
                finalizers.append(piece)
            elif section.flags & elf.SHF_WRITE and not section.name.startswith(".data.rel.ro"):
                writable.append(piece)
            elif section.flags & elf.SHF_EXECINSTR:
                code.append(piece)
            elif piece.holds_address():
                protected.append(piece)
            else:
                constants.append(piece)
        initializers.sort(key=lambda piece: piece.section.name)
        finalizers.sort(key=lambda piece: piece.section.name)

        # Read and execute: headers, dynamic tables, constants, code, stubs.
        hash_at = elf._align(elf._ELF_HEADER.size + 5 * elf._PROGRAM_HEADER.size, 8)
        symbols_at = elf._align(hash_at + len(hash_table), 8)
        relocations_at = symbols_at + (len(names) + 1) * elf._SYMBOL.size
        relocation_count = len(self.slots) + sum(
            use == _ADDRESS for piece in self.pieces.values() for use, _row, _target in piece.uses)
        strings_at = relocations_at + relocation_count * elf._RELA.size
        cursor = self._place(code, self._place(constants, strings_at + len(strings)))
        stubs_at = elf._align(cursor, 16)
        code_end = stubs_at + len(self.stubs) * _STUB_SIZE[self.machine]
        # Written while loading, then read-only.
        protected_at = elf._align(code_end, elf._PAGE)
        initializers_at = elf._align(self._place(protected, protected_at), 8)
        initializers_end = self._place(initializers, initializers_at)
        finalizers_at = elf._align(initializers_end, 8)
        finalizers_end = self._place(finalizers, finalizers_at)
        got_at = elf._align(finalizers_end, 8)
        dynamic_at = got_at + 8 * len(self.slots)
        dynamic = [
            (DT_HASH, hash_at), (DT_STRTAB, strings_at), (DT_SYMTAB, symbols_at),
            (DT_STRSZ, len(strings)), (DT_SYMENT, elf._SYMBOL.size),
        ]
        if relocation_count:
            dynamic += [(DT_RELA, relocations_at), (DT_RELASZ, relocation_count * elf._RELA.size),
                        (DT_RELAENT, elf._RELA.size)]
        if initializers:
            dynamic += [(DT_INIT_ARRAY, initializers_at), (DT_INIT_ARRAYSZ, initializers_end - initializers_at)]
        if finalizers:
            dynamic += [(DT_FINI_ARRAY, finalizers_at), (DT_FINI_ARRAYSZ, finalizers_end - finalizers_at)]
        dynamic += [(DT_FLAGS, DF_BIND_NOW), (DT_NULL, 0)]
        dynamic_size = len(dynamic) * _DYNAMIC.size
        # Read and write.
        writable_at = elf._align(dynamic_at + dynamic_size, elf._PAGE)
        file_end = self._place(writable, writable_at)
        memory_end = self._place(zeroed, file_end)

        image = bytearray(file_end)
        for piece in self.pieces.values():
            if piece.section.type != elf.SHT_NOBITS:
                image[piece.address:piece.address + piece.section.size] = piece.section.data
        for piece in self.pieces.values():
            self._relocate(image, piece, stubs_at, got_at)
        self._write_stubs(image, stubs_at, got_at)
        for start, table in (
            (hash_at, hash_table), (symbols_at, self._dynamic_symbols(name_offsets)),
            (relocations_at, self._dynamic_relocations(got_at)), (strings_at, bytes(strings)),
            (dynamic_at, b"".join(_DYNAMIC.pack(tag, value) for tag, value in dynamic)),
        ):
            image[start:start + len(table)] = table

        headers = (
            (elf.PT_LOAD, elf.PF_R | elf.PF_X, 0, code_end, code_end, elf._PAGE),
            (elf.PT_LOAD, elf.PF_R | elf.PF_W, protected_at, file_end - protected_at,
             memory_end - protected_at, elf._PAGE),
            (PT_DYNAMIC, elf.PF_R | elf.PF_W, dynamic_at, dynamic_size, dynamic_size, 8),
            (PT_GNU_RELRO, elf.PF_R, protected_at, writable_at - protected_at, writable_at - protected_at, 1),
            (PT_GNU_STACK, elf.PF_R | elf.PF_W, 0, 0, 0, 16),
        )
        ident = elf.ELF_MAGIC + bytes((elf.ELFCLASS64, elf.ELFDATA2LSB, elf.EV_CURRENT, elf.ELFOSABI_SYSV))
        position = elf._ELF_HEADER.size
        image[:position] = elf._ELF_HEADER.pack(
            ident.ljust(16, b"\0"), ET_DYN, self.machine, elf.EV_CURRENT, 0, position, 0, 0,
            position, elf._PROGRAM_HEADER.size, len(headers), 0, 0, 0,
        )
        for kind, flags, start, file_size, memory_size, alignment in headers:
            image[position:position + elf._PROGRAM_HEADER.size] = elf._PROGRAM_HEADER.pack(
                kind, flags, start, start, start, file_size, memory_size, alignment)
            position += elf._PROGRAM_HEADER.size
        return bytes(image)


def link_shared_library(objects, *, export_symbols=(), host_import_symbols=()) -> bytes:
    """Return a loadable ET_DYN image, without an external linker.

    Every public definition is exported unless *export_symbols* names the
    exports. A strong import must be one of *host_import_symbols*, the names
    the loading program provides; an undefined weak name may stay absent.
    """
    objects = list(objects)
    if not objects:
        raise elf.ElfError("owned shared library requires at least one object")
    return _SharedLink(objects, tuple(export_symbols), tuple(host_import_symbols)).image()
