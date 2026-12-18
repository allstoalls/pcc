"""Zero fills and chunked copies reach every byte, also past offset 4095.

ADD (immediate) encodes 12 bits. A larger offset needs a register, which must
not be the one that holds the zero, the data or a base address.
"""
import re

import pytest

from pcc.backend.self_backend_aarch64_darwin_slots import copy_address_to_address, zero_address

SIZES = {"x": 8, "w": 4}


def _run(lines, registers, memory):
    """Execute the few A64 forms these helpers emit."""
    for line in map(str, lines):
        op, *operands = re.split(r"[ ,]+", line.strip())
        if op in ("movz", "movk"):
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
            name, address = "x" + operands[0][1:], registers[operands[1].strip("[]")]
            if op.startswith("ldr"):
                registers[name] = int.from_bytes(memory[address:address + size], "little")
            else:
                assert op.startswith("str"), line
                mask = (1 << 8 * size) - 1
                memory[address:address + size] = (registers[name] & mask).to_bytes(size, "little")


@pytest.mark.parametrize("size", [1, 7, 24, 4096, 4104, 8191, 70003])
@pytest.mark.parametrize("base", ["x9", "x12", "x13", "x14", "x15"])
def test_zero_address_clears_exactly_its_range(base, size):
    memory = bytearray(b"\xff" * (size + 32))
    _run(zero_address(base, size), {base: 16}, memory)
    assert memory == b"\xff" * 16 + bytes(size) + b"\xff" * 16


@pytest.mark.parametrize("size", [1, 7, 24, 4096, 4104, 8191, 70003])
@pytest.mark.parametrize("source,target", [
    ("x12", "sp"), ("x12", "x13"), ("x12", "x14"), ("x13", "x12"), ("x13", "x14"),
    ("x14", "x13"), ("x14", "x15"), ("x16", "x15"), ("x15", "x17"), ("x9", "x13"),
])
def test_copy_address_to_address_copies_exactly_its_range(source, target, size):
    data = bytes((index * 7 + index // 251) & 255 for index in range(size))
    memory = bytearray(b"\xff" * 16 + data + b"\xff" * (size + 32))
    _run(copy_address_to_address(source, target, size), {source: 16, target: 32 + size}, memory)
    assert memory == b"\xff" * 16 + data + b"\xff" * 16 + data + b"\xff" * 16
