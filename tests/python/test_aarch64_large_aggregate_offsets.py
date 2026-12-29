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
