"""Zero fills and chunked copies reach every byte, also past offset 4095.

ADD (immediate) encodes 12 bits. A larger offset needs a register, which must
not be the one that holds the zero, the data or a base address.
"""
import re
from types import SimpleNamespace

import pytest

from pcc.backend.self_backend_aarch64_darwin_slots import copy_address_to_address, zero_address

SIZES = {"x": 8, "w": 4}
#: Without a function there is no name for a loop, so every byte is moved in line.
FUNCTIONS = [None, SimpleNamespace(name="f", platform_intrinsic_labels=0)]


def _run(lines, registers, memory):
    """Execute the few A64 forms these helpers emit."""
    lines = list(map(str, lines))
    position = 0
    while position < len(lines):
        line = lines[position]
        position += 1
        if line.endswith(":"):
            continue
        op, *operands = re.split(r"[ ,]+", line.strip())
        if op == "cbnz":
            if registers[operands[0]]:
                position = lines.index(operands[1] + ":")
        elif op == "sub":
            registers[operands[0]] = registers[operands[1]] - int(operands[2][1:], 0)
        elif op in ("movz", "movk"):
            shift = int(operands[3].lstrip("#")) if len(operands) > 2 else 0
            name = "x" + operands[0][1:]
            kept = registers[name] & ~(0xFFFF << shift) if op == "movk" else 0
            registers[name] = kept | int(operands[1].lstrip("#"), 0) << shift
        elif op == "mov":
            registers[operands[0]] = registers[operands[1]]
        elif op == "add":
            right = operands[2]
            registers[operands[0]] = registers[operands[1]] + (
                int(right[1:], 0) if right.startswith("#") else registers[right])
        else:
            size = {"b": 1, "h": 2}.get(op[-1], SIZES[operands[0][0]])
            name = "x" + operands[0][1:]
            address = sum(registers[part.strip("[]")] for part in operands[1:])
            if op.startswith("ldr"):
                registers[name] = int.from_bytes(memory[address:address + size], "little")
            else:
                assert op.startswith("str"), line
                mask = (1 << 8 * size) - 1
                memory[address:address + size] = (registers[name] & mask).to_bytes(size, "little")


@pytest.mark.parametrize("size", [1, 7, 24, 256, 257, 4096, 4104, 8191, 70003])
@pytest.mark.parametrize("base", ["x9", "x12", "x13", "x14", "x15"])
@pytest.mark.parametrize("func", FUNCTIONS)
def test_zero_address_clears_exactly_its_range(base, size, func):
    memory = bytearray(b"\xff" * (size + 32))
    _run(zero_address(base, size, func), {base: 16}, memory)
    assert memory == b"\xff" * 16 + bytes(size) + b"\xff" * 16


@pytest.mark.parametrize("size", [1, 7, 24, 256, 257, 4096, 4104, 8191, 70003])
@pytest.mark.parametrize("source,target", [
    ("x12", "sp"), ("x12", "x13"), ("x12", "x14"), ("x13", "x12"), ("x13", "x14"),
    ("x14", "x13"), ("x14", "x15"), ("x16", "x15"), ("x15", "x17"), ("x9", "x13"),
])
@pytest.mark.parametrize("func", FUNCTIONS)
def test_copy_address_to_address_copies_exactly_its_range(source, target, size, func):
    data = bytes((index * 7 + index // 251) & 255 for index in range(size))
    memory = bytearray(b"\xff" * 16 + data + b"\xff" * (size + 32))
    _run(copy_address_to_address(source, target, size, func), {source: 16, target: 32 + size}, memory)
    assert memory == b"\xff" * 16 + data + b"\xff" * 16 + data + b"\xff" * 16


def test_the_code_of_a_long_copy_does_not_grow():
    func = SimpleNamespace(name="f", platform_intrinsic_labels=0)
    lengths = {len(copy_address_to_address("x12", "x13", size, func)) for size in (264, 4096, 65528)}
    assert lengths == {5 + 1}
    assert len(zero_address("x13", 1 << 30, func)) < 10
    assert func.platform_intrinsic_labels == 4


def test_an_object_holds_the_loops_in_their_order():
    """The owned object is written without assembly text, one record per instruction as it is made."""
    from pcc.backend.macho_spec import parse_object
    from pcc.backend.owned_object_emit import emit_owned_object
    data = emit_owned_object("""target triple = "arm64-apple-darwin"
declare void @use([500 x i64]*)
define void @f([500 x i64]* %from) {
entry:
  %filled = alloca [500 x i64]
  %copied = alloca [500 x i64]
  store [500 x i64] zeroinitializer, [500 x i64]* %filled
  %value = load [500 x i64], [500 x i64]* %from
  store [500 x i64] %value, [500 x i64]* %copied
  call void @use([500 x i64]* %filled)
  call void @use([500 x i64]* %copied)
  ret void
}
""", "arm64-apple-darwin")
    section = next(s for s in parse_object(data).sections() if s["sectname_str"] == "__text")
    code = data[section["offset"]:section["offset"] + section["size"]]
    words = [int.from_bytes(code[at:at + 4], "little") for at in range(0, len(code), 4)]
    loops = 0
    for at, word in enumerate(words):
        back = (word >> 5 & 0x7FFFF) - (1 << 19)
        if word & 0xFF000000 != 0xB5000000 or back >= 0:
            continue
        index, body = word & 31, words[at + back:at]
        assert words[at + back - 1] == 0xD2800000 | 4000 << 5 | index  # movz index, #4000
        assert body[0] == 0xD1000000 | 8 << 10 | index << 5 | index  # sub index, index, #8
        assert body[-1] & 0xFFE0FC00 == 0xF8206800 and body[-1] >> 16 & 31 == index  # str
        assert [w & 0xFFE0FC00 for w in body[1:-1]] in ([], [0xF8606800])  # ldr
        loops += 1
    assert loops >= 2
