"""COMDAT sections in the objects that other Windows compilers write."""

import struct

import pytest

from pcc.backend import coff_x86_64 as coff
from pcc.backend import pe_x86_64 as pe

CODE, UNWIND, COMDAT = 0x60000020, 0x40000040, 0x1000
ANY, NO_DUPLICATES, ASSOCIATIVE, LARGEST = 2, 1, 5, 6


def _object(own, copied, selection=ANY):
    """An object with a function ``own`` and the shared function ``twice``.

    ``copied`` is the code of ``twice`` here; a `.pdata` section that follows
    it names the function by its symbol, as clang and Microsoft's compiler do.
    """
    sections = [(b".text", own[1], CODE, ()),
                (b".text", copied, CODE | COMDAT, ()),
                (b".pdata", bytes(12), UNWIND | COMDAT, ((0, 5, 3), (4, 5, 3), (8, 5, 3)))]
    symbols = []
    for number, chosen in ((1, 0), (2, selection), (3, ASSOCIATIVE)):
        symbols.append(struct.pack("<8sIhHBB", sections[number - 1][0], 0, number, 0, 3, 1))
        symbols.append(struct.pack("<IHHIHB3x", len(sections[number - 1][1]), 0, 0, 0, 2, chosen))
        if number == 2:
            symbols.append(struct.pack("<8sIhHBB", own[0], 0, 1, 0x20, 2, 0))
            symbols.append(struct.pack("<8sIhHBB", b"twice", 0, 2, 0x20, 2, 0))
    at = 20 + 40 * len(sections)
    headers, bodies = [], []
    for name, data, flags, relocations in sections:
        table = b"".join(struct.pack("<IIH", *row) for row in relocations)
        headers.append(struct.pack("<8sIIIIIIHHI", name, 0, 0, len(data), at, at + len(data), 0,
                                   len(relocations), 0, flags))
        bodies.append(data + table)
        at += len(data) + len(table)
    head = struct.pack("<HHIIIHH", 0x8664, len(sections), 0, at, len(symbols), 0, 0)
    return head + b"".join(headers) + b"".join(bodies) + b"".join(symbols) + struct.pack("<I", 4)


FIRST = _object((b"start", b"\x31\xc0\xc3"), b"\x90\xc3")
SECOND = _object((b"other", b"\xc3"), b"\x90\x90\xc3")


def test_a_shared_function_reads_as_a_weak_definition():
    parsed = coff.parse_object(FIRST)
    twice = [symbol for symbol in parsed.symbols if symbol.name == "twice"]
    assert [(symbol.external, symbol.weak, symbol.section) for symbol in twice] == [(True, True, 2), (False, False, 2)]
    # The unwind data describes this object's copy, whichever copy is called.
    assert {parsed.symbols[row.symbol].external for row in parsed.sections[2].relocations} == {False}
    assert not any(section.flags & COMDAT for section in parsed.sections)


def test_two_objects_with_one_function_link_and_describe_both_copies():
    image = pe.link_executable([coff.parse_object(FIRST), coff.parse_object(SECOND)], entry="start")
    address, size = struct.unpack_from("<II", image, 152 + 112 + 3 * 8)
    count = struct.unpack_from("<H", image, 134)[0]
    for index in range(count):
        _name, _size, rva, _raw_size, raw = struct.unpack_from("<8sIIII", image, 152 + 240 + index * 40)
        if rva == address:
            begins = [struct.unpack_from("<I", image, raw + at)[0] for at in range(0, size, 12)]
    assert size == 24 and len(set(begins)) == 2


def test_a_function_that_allows_no_copy_is_refused_twice():
    objects = [coff.parse_object(_object((name, b"\xc3"), b"\xc3", NO_DUPLICATES)) for name in (b"start", b"other")]
    with pytest.raises(coff.CoffError, match="duplicate COFF symbol: twice"):
        pe.link_executable(objects, entry="start")


def test_the_largest_copy_is_not_chosen_silently():
    with pytest.raises(coff.CoffError, match="unsupported COMDAT selection 6"):
        coff.parse_object(_object((b"start", b"\xc3"), b"\xc3", LARGEST))
