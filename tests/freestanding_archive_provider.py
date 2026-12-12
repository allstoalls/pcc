"""Actual ELF archive-provider availability, independent of member extraction.

The container reader understands GNU/BSD/COFF ar framing; this function still
requires an ELF member of the caller's explicit machine. It makes no Mach-O or
COFF object-support claim and never builds, links, or executes a program.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from pcc.backend import elf_x86_64 as elf


def _required_symbol(archive_path, *, member_name, symbol_name, machine):
    data = Path(archive_path).read_bytes()
    archive_sha256 = hashlib.sha256(data).hexdigest()
    members = elf.read_archive_payloads(data)
    del data
    matches = [payload for name, payload in members if name == member_name]
    assert len(matches) == 1, "archive must contain exactly one required provider member"
    payload = matches[0]
    del members, matches
    member_sha256 = hashlib.sha256(payload).hexdigest()
    obj = elf.parse_relocatable(payload)
    assert obj.machine == machine, "provider ELF machine differs"
    symbols = [symbol for symbol in obj.symbols if symbol.name == symbol_name]
    assert len(symbols) == 1, "provider must contain exactly one required symbol"
    symbol = symbols[0]
    assert symbol.binding == elf.STB_GLOBAL, "provider must be a strong global definition"
    witness = {
        "archive_sha256": archive_sha256,
        "member_sha256": member_sha256,
        "member": member_name,
        "symbol": symbol_name,
        "machine": machine,
    }
    return obj, symbol, witness


def _defined_section(obj, symbol):
    assert 1 <= symbol.section_index <= len(obj.sections), "provider must be section-defined"
    return obj.sections[symbol.section_index - 1]


def require_elf_archive_function(archive_path, *, member_name, symbol_name, machine):
    obj, symbol, witness = _required_symbol(archive_path, member_name=member_name,
                                            symbol_name=symbol_name, machine=machine)
    assert symbol.type == elf.STT_FUNC, "provider must be a function"
    section = _defined_section(obj, symbol)
    assert section.type == elf.SHT_PROGBITS and section.flags & elf.SHF_EXECINSTR, (
        "provider function must belong to executable object code"
    )
    return witness


def require_elf_archive_object(archive_path, *, member_name, symbol_name, machine, expected_data):
    obj, symbol, witness = _required_symbol(archive_path, member_name=member_name,
                                            symbol_name=symbol_name, machine=machine)
    assert symbol.type == elf.STT_OBJECT, "provider must be an object"
    section = _defined_section(obj, symbol)
    assert (section.type == elf.SHT_PROGBITS
            and section.flags & elf.SHF_ALLOC and section.flags & elf.SHF_WRITE
            and not section.flags & elf.SHF_EXECINSTR), "provider object must belong to allocated writable data"
    assert expected_data and symbol.size in (0, len(expected_data)), "provider object extent differs"
    # The owned writer may omit the object size. The source-defined data's
    # exact bytes must still be present at that symbol, within its section.
    end = symbol.value + len(expected_data)
    assert 0 <= symbol.value < end <= len(section.data), "provider object lies outside provider section"
    assert section.data[symbol.value:end] == expected_data, "provider object initial data differs"
    return witness
