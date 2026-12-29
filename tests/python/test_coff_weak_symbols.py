"""Weak definitions and references of pcc's own Windows objects, from the IR to the image."""

import struct

import pytest

from pcc.backend import coff_x86_64 as coff
from pcc.backend import pe_x86_64 as pe
from pcc.backend.owned_object_emit import emit_owned_object

TARGET = "x86_64-pc-windows-msvc"
FIRST, SECOND, STRONG = 0x1234567, 0x2345678, 0x3456789
MAIN = "declare i32 @value()\ndefine i32 @start() {\n  %r = call i32 @value()\n  ret i32 %r\n}\n"


def _object(text):
    return coff.parse_object(emit_owned_object('target triple = "' + TARGET + '"\n' + text, TARGET))


def _value(number, linkage):
    return _object(f"define {linkage}i32 @value() {{\n  ret i32 {number}\n}}\n")


def _called(image):
    """The code that ``start``, the entry of the image, goes to."""
    header = struct.unpack_from("<I", image, 60)[0]
    entry = struct.unpack_from("<I", image, header + 24 + 16)[0]
    count, size = struct.unpack_from("<H", image, header + 6)[0], struct.unpack_from("<H", image, header + 20)[0]

    def code(address):
        for index in range(count):
            length, start, _raw_size, raw = struct.unpack_from("<IIII", image, header + 24 + size + index * 40 + 8)
            if start <= address < start + length:
                return image[raw + address - start:raw + length]
        raise AssertionError(hex(address))

    body = code(entry)
    place = body.index(b"\xe9")  # A call in the last place is a jump.
    return code(entry + place + 5 + struct.unpack_from("<i", body, place + 1)[0])[:24]


def test_a_weak_definition_keeps_its_mark_in_the_object():
    symbols = [symbol for symbol in _value(FIRST, "weak ").symbols if symbol.name == "value"]
    assert [(symbol.external, symbol.weak, symbol.section > 0) for symbol in symbols] == [(True, True, True)]
    assert not any(symbol.weak for symbol in _value(FIRST, "").symbols)


@pytest.mark.parametrize("order", (0, 1))
def test_a_strong_definition_wins_in_either_order(order):
    values = [_value(FIRST, "weak "), _value(STRONG, "")]
    image = pe.link_executable([_object(MAIN), *(values[::-1] if order else values)], entry="start")
    assert struct.pack("<I", STRONG) in _called(image)


def test_the_first_of_two_weak_definitions_is_called():
    image = pe.link_executable([_object(MAIN), _value(FIRST, "weak "), _value(SECOND, "weak ")], entry="start")
    assert struct.pack("<I", FIRST) in _called(image)


def test_two_strong_definitions_are_an_error():
    with pytest.raises(coff.CoffError, match="duplicate COFF symbol: value"):
        pe.link_executable([_object(MAIN), _value(FIRST, ""), _value(SECOND, "")], entry="start")


def test_a_weak_reference_without_a_definition_is_no_error():
    text = ".intel_syntax noprefix\n.text\n.globl start\nstart:\n  mov rax, there[rip]\n  ret\n.data\nthere:\n  .quad value\n"
    weak = coff.parse_object(coff.emit_object(coff.assemble_text(text + ".weak value\n")))
    assert [(symbol.weak, symbol.section) for symbol in weak.symbols if symbol.name == "value"] == [(True, 0)]
    assert pe.link_executable([weak], entry="start").startswith(b"MZ")
    with pytest.raises(coff.CoffError, match="value"):
        pe.link_executable([_object(MAIN)], entry="start")
