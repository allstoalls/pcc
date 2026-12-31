"""Project pcc's owned AArch64 instruction/section transport into ELF64.

The instruction encoder's internal @PAGE spelling is shared with Darwin;
the serialized object has ELF sections, ELF symbols and AArch64 RELA fixups.
No Mach-O object is serialized or linked on this path.
"""

import struct

from . import macho_spec as ms
from .arm64_asm_driver import assemble_file as assemble_sections
from .elf_x86_64 import (
    EM_AARCH64, ElfError, ElfObject, ElfRelocation, ElfSection, ElfSymbol,
    SHF_ALLOC, SHF_EXECINSTR, SHF_TLS, SHF_WRITE, SHN_UNDEF,
    SHT_NOBITS, SHT_PROGBITS, STB_GLOBAL, STB_LOCAL, STB_WEAK, STT_FUNC,
    STT_NOTYPE, STT_OBJECT, STT_TLS, STV_DEFAULT, STV_HIDDEN,
)

_SECTIONS = {
    ("__TEXT", "__text"): (".text", SHF_ALLOC | SHF_EXECINSTR),
    ("__TEXT", "__pcc_asm"): (".text.pcc_asm", SHF_ALLOC | SHF_EXECINSTR),
    ("__TEXT", "__cstring"): (".rodata.str", SHF_ALLOC),
    ("__TEXT", "__const"): (".rodata", SHF_ALLOC),
    ("__DATA", "__const"): (".data.rel.ro", SHF_ALLOC),
    ("__DATA", "__data"): (".data", SHF_ALLOC | SHF_WRITE),
    ("__DATA", "__bss"): (".bss", SHF_ALLOC | SHF_WRITE),
    ("__DATA", "__thread_data"): (".tdata", SHF_ALLOC | SHF_WRITE | SHF_TLS),
    ("__DATA", "__thread_bss"): (".tbss", SHF_ALLOC | SHF_WRITE | SHF_TLS),
    ("__DATA", "__mod_init_func"): (".init_array", SHF_ALLOC | SHF_WRITE),
    ("__DATA", "__pcc_stackmaps"): (".pcc_stackmaps", SHF_ALLOC),
}


def _section_spec(section):
    if section.segname == "__PCC" and section.sectname.startswith(("__init", "__fini")):
        family = "init" if section.sectname.startswith("__init") else "fini"
        return ("." + family + "_array." + section.sectname[6:], SHF_ALLOC | SHF_WRITE)
    key = (section.segname, section.sectname)
    if key not in _SECTIONS:
        raise ElfError("unsupported AArch64 ELF section: " + str(key))
    return _SECTIONS[key]


def from_sections(sections, undefined=(), *, pic: bool = False) -> ElfObject:
    local = []
    public = []
    tls_names = set()
    storage_sections = []
    for section in sections:
        if (section.segname, section.sectname) == ("__PCC", "__tls_refs"):
            if section.symbols or section.relocations or section.is_zerofill:
                raise ElfError("invalid AArch64 external TLS metadata")
            if section.data and not section.data.endswith(b"\0"):
                raise ElfError("unterminated AArch64 external TLS metadata")
            for raw_name in section.data.split(b"\0"):
                if raw_name:
                    tls_names.add(raw_name.decode("utf-8"))
        else:
            storage_sections.append(section)
    sections = storage_sections
    for index, section in enumerate(sections, 1):
        name, flags = _section_spec(section)
        for symbol in section.symbols:
            kind = STT_TLS if flags & SHF_TLS else (
                STT_FUNC if flags & SHF_EXECINSTR else STT_OBJECT
            )
            binding = STB_GLOBAL if symbol.external else STB_LOCAL
            if symbol.weak_definition:
                # The shared encoder leaves a named relocation even for a
                # call in the defining unit. ELF chooses the winning symbol
                # for that call and for every address taken in other units.
                if not symbol.external or not symbol.name:
                    raise ElfError("AArch64 ELF weak definitions require a named external symbol")
                if name not in (".text", ".rodata", ".data.rel.ro", ".data", ".tdata", ".tbss"):
                    raise ElfError("unsupported AArch64 ELF weak definition section: " + name)
                binding = STB_WEAK
            record = ElfSymbol(symbol.name, index, symbol.offset, 0, binding,
                               kind, STV_HIDDEN if symbol.private_external else STV_DEFAULT)
            (public if symbol.external else local).append(record)
            if kind == STT_TLS:
                tls_names.add(symbol.name)
    defined = {symbol.name for symbol in local + public}
    missing = set(undefined)
    for section in sections:
        for relocation in section.relocations:
            if relocation.section is not None or relocation.minuend is not None:
                raise ElfError("AArch64 ELF requires named, non-subtractor relocations")
            if relocation.symbol not in defined:
                missing.add(relocation.symbol)
    public.extend(ElfSymbol(name, SHN_UNDEF, 0, 0, STB_GLOBAL,
                           STT_TLS if name in tls_names else STT_NOTYPE)
                  for name in sorted(missing - defined))
    symbols = [ElfSymbol.null()] + local + public
    indices = {symbol.name: index for index, symbol in enumerate(symbols)}
    output = []
    for section in sections:
        name, flags = _section_spec(section)
        # The loader writes absolute pointers here before applying RELRO.
        if pic and name == ".data.rel.ro":
            flags |= SHF_WRITE
        data = bytearray(section.data)
        relocs = []
        for relocation in section.relocations:
            offset = relocation.offset
            addend = relocation.addend
            kind = relocation.type
            if kind == ms.ARM64_RELOC_UNSIGNED:
                width = 1 << relocation.length
                if width not in (4, 8):
                    raise ElfError("unsupported AArch64 absolute fixup width")
                addend += int.from_bytes(data[offset:offset + width], "little", signed=True)
                data[offset:offset + width] = b"\0" * width
                elf_kind = 257 if width == 8 else 258
            elif kind == ms.ARM64_RELOC_BRANCH26:
                word = struct.unpack_from("<I", data, offset)[0]
                elf_kind = 283 if word & 0x80000000 else 282
            elif kind == ms.ARM64_RELOC_PAGE21:
                elf_kind = 275
            elif kind == ms.ARM64_RELOC_PAGEOFF12:
                word = struct.unpack_from("<I", data, offset)[0]
                if word & 0x3B000000 == 0x39000000:
                    scale = (word >> 30) & 3
                    if word & 0x04000000 and word & 0x00800000:
                        scale = 4
                    elf_kind = (278, 284, 285, 286, 299)[scale]
                else:
                    elf_kind = 277
            elif kind == ms.ARM64_RELOC_GOT_LOAD_PAGE21:
                elf_kind = 541 if relocation.symbol in tls_names else 311
            elif kind == ms.ARM64_RELOC_GOT_LOAD_PAGEOFF12:
                elf_kind = 542 if relocation.symbol in tls_names else 312
            else:
                raise ElfError("unsupported AArch64 transport relocation: " + str(kind))
            relocs.append(ElfRelocation(offset, indices[relocation.symbol], elf_kind, addend))
        output.append(ElfSection(name, SHT_NOBITS if section.is_zerofill else SHT_PROGBITS,
                                 flags, 1 << section.align_log2, bytes(data),
                                 section.zerofill_size, tuple(relocs)))
    return ElfObject(tuple(output), tuple(symbols), EM_AARCH64)


def _validate_pic_relocations(obj: ElfObject) -> None:
    """Admit only the supported AAELF64 small-code-model PIC forms."""
    from . import BackendUnavailable
    from . import elf_aarch64_relocations as arm

    if any(symbol.type == STT_TLS for symbol in obj.symbols):
        raise BackendUnavailable("Linux arm64 PIC does not implement dynamic TLS")
    for section in obj.sections:
        if not section.flags & SHF_ALLOC:
            continue
        for row in section.relocations:
            if row.type in (0, arm.R_AARCH64_CALL26, arm.R_AARCH64_JUMP26,
                            arm.R_AARCH64_ADR_GOT_PAGE, arm.R_AARCH64_LD64_GOT_LO12_NC):
                continue
            if row.type == arm.R_AARCH64_ABS64 and section.flags & SHF_WRITE and not section.flags & SHF_EXECINSTR:
                continue
            symbol = obj.symbols[row.symbol_index]
            if (symbol.section_index != SHN_UNDEF
                    and (symbol.binding == STB_LOCAL or symbol.visibility == STV_HIDDEN)
                    and row.type in (
                        arm.R_AARCH64_ADR_PREL_PG_HI21, arm.R_AARCH64_ADD_ABS_LO12_NC,
                        arm.R_AARCH64_LDST8_ABS_LO12_NC, arm.R_AARCH64_LDST16_ABS_LO12_NC,
                        arm.R_AARCH64_LDST32_ABS_LO12_NC, arm.R_AARCH64_LDST64_ABS_LO12_NC,
                        arm.R_AARCH64_LDST128_ABS_LO12_NC,
                    )):
                continue
            raise BackendUnavailable(
                f"Linux arm64 PIC cannot publish relocation {row.type} "
                f"in {section.name} against {symbol.name!r}"
            )


def assemble_pic_file(text: str) -> ElfObject:
    from .arm64_asm_driver import AArch64ModuleBuilder

    builder = AArch64ModuleBuilder()
    try:
        builder.append_chunk(text)
        sections, undefined = builder.finish(preemptible=True)
    finally:
        builder.close()
    obj = from_sections(sections, undefined, pic=True)
    _validate_pic_relocations(obj)
    return obj


def assemble_file(text: str) -> ElfObject:
    sections, undefined = assemble_sections(text)
    return from_sections(sections, undefined)
