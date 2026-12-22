"""Fail-closed relocation gate for the finite Linux x86-64 PIC object mode."""
from . import BackendUnavailable
from .elf_x86_64 import (
    R_X86_64_64,
    R_X86_64_GOTPCREL,
    R_X86_64_NONE,
    R_X86_64_PC32,
    R_X86_64_PLT32,
    SHF_ALLOC,
    SHF_WRITE,
    SHN_UNDEF,
    STB_LOCAL,
    STV_HIDDEN,
)


def validate_pic_relocations(obj) -> None:
    for section in obj.sections:
        if not section.flags & SHF_ALLOC:
            continue
        for row in section.relocations:
            if row.type in (R_X86_64_NONE, R_X86_64_GOTPCREL, R_X86_64_PLT32):
                continue
            if row.type == R_X86_64_64 and section.flags & SHF_WRITE:
                continue
            symbol = obj.symbols[row.symbol_index]
            if (row.type == R_X86_64_PC32 and symbol.section_index != SHN_UNDEF
                    and (symbol.binding == STB_LOCAL or symbol.visibility == STV_HIDDEN)):
                continue
            raise BackendUnavailable(
                f"Linux x86-64 PIC cannot publish relocation {row.type} "
                f"in {section.name} against {symbol.name!r}"
            )
