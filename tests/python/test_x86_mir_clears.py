"""How the typed x86-64 route clears words of a frame, and which it need not."""

from __future__ import annotations

import random

import pytest

from pcc.backend import self_backend_x86_64_linux as x86
from pcc.backend.self_backend_x86_mir_clears import cleared_at_once
from pcc.backend.self_backend_x86_mir_layout import ending_blocks
from pcc.backend.x86_64_encode import encode_instruction
from tests.python.test_x86_inline_error_edges import _direct_module, _function_body

CLEAR = "  mov QWORD PTR [rbp - %d], 0"
STORES = (("  mov QWORD PTR [rbp - ", 8), ("  mov DWORD PTR [rbp - ", 4), ("  mov BYTE PTR [rbp - ", 1),
          ("  movss DWORD PTR [rbp - ", 4), ("  movlps QWORD PTR [rbp - ", 8), ("  movups XMMWORD PTR [rbp - ", 16))
OTHERS = ("  call f", ".L1:", "  mov QWORD PTR [rbp - 8], 1", "  mov QWORD PTR [rsp + 8], 0", "  xor ebx, eax",
          "  mov BYTE PTR [rbp - 24], 1", "  mov QWORD PTR [rbp - 24], rax")

REGISTERS = ("  mov ebx, 0", "  xor r12d, r12d")


def _written(line):
    """The bytes below the frame pointer that a store of zero writes, or None."""
    for text, width in STORES:
        if line.startswith(text) and line.endswith(("], 0", "], xmm0")):
            place = int(line[len(text):line.index("]")])
            return set(range(place - width, place))
    return None


def _effects(lines):
    """What is cleared between any two other lines, and those lines."""
    effects = [set()]
    for line in lines:
        cleared = _written(line)
        if cleared is not None:
            effects[-1] |= cleared
        elif line in REGISTERS:
            effects[-1].add(line)
        elif line != "  xorps xmm0, xmm0":
            effects += [line, set()]
    return effects


def _some_clear(choose):
    """A clear of a word, a half or a byte; the bytes are close together, as flags are."""
    text, width = choose.choice(STORES[:3])
    return text + str(width * choose.randint(1, 20 if width > 1 else 40)) + "], 0"


def test_the_same_words_are_cleared_between_the_same_lines():
    choose = random.Random(20261227)
    shorter = 0
    for _ in range(400):
        lines = [
            _some_clear(choose) if choose.random() < 0.8 else choose.choice(OTHERS + REGISTERS * 4)
            for _ in range(choose.randint(0, 30))
        ]
        kept = list(lines)
        found = cleared_at_once(lines)
        assert lines == kept and _effects(found) == _effects(lines), lines
        for index, line in enumerate(found):
            if line.endswith("xmm0") and "PTR" in line:
                # The register is zero from the start of the run on.
                before = index
                while found[before] != "  xorps xmm0, xmm0":
                    assert _written(found[before]), found
                    before -= 1
        shorter += len(found) < len(lines)
    assert shorter > 100


def test_a_run_takes_fewer_bytes():
    def size(lines):
        return sum(len(encode_instruction(line.strip(), pc=0, labels={}, section_name=".text").code) for line in lines)

    for places in ([8, 16], [160, 168], [8, 24], [8, 16, 24], [40, 32, 24, 16, 8], [200, 208, 216, 240]):
        lines = [CLEAR % place for place in places]
        assert size(cleared_at_once(lines)) < size(lines), places
    for flags in (4, 5, 7, 8, 11, 16, 30):
        lines = ["  mov BYTE PTR [rbp - %d], 0" % place for place in range(9, 9 + flags)]
        assert size(cleared_at_once(lines)) < size(lines), flags
    for alone in (CLEAR % 8, "  mov BYTE PTR [rbp - 8], 0"):
        assert cleared_at_once([alone]) == [alone]


SOURCE = """
def ends(table, key, other):
    return (table[key], other[key])


def goes_on(table, key, other):
    try:
        return (table[key], other[key])
    except KeyError:
        return len(table)
"""


@pytest.mark.parametrize("triple", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_only_a_way_on_through_the_function_clears_dead_pointers(tmp_path, monkeypatch, triple):
    module = _direct_module(tmp_path, monkeypatch, triple, SOURCE)
    asm = x86._emit_x86_64_module("", windows="windows" in triple, module=module)

    def clearing(name):
        body = _function_body(asm, name)
        found = 0
        for index, line in enumerate(body):
            if ".edge." in line and line.endswith(":"):
                found += not body[index + 2].startswith("  jmp ")
        return found

    assert clearing("user_edges_ends") == 0
    assert clearing("user_edges_goes_on") > 0


def test_a_block_ends_only_if_every_way_from_it_does(tmp_path, monkeypatch):
    from pcc.backend import self_backend_x86_mir_emit as emit

    module = _direct_module(tmp_path, monkeypatch, "x86_64-unknown-linux-gnu", SOURCE)
    seen = {}

    def observed(kernel, blocks):
        found = ending_blocks(kernel, blocks)
        for block in blocks:
            ways = [*block.successors, *(leave.target for leave in block.exits)]
            if found[block.block_id]:
                assert all(found[way] for way in ways), block.block_id
        seen[len(seen)] = (sum(found), len(found), found[0])
        return found

    monkeypatch.setattr(emit, "ending_blocks", observed)
    x86._emit_x86_64_module("", module=module)
    assert any(ending for ending, _count, _entry in seen.values())
    assert all(ending < count for ending, count, entry in seen.values() if not entry)


def test_an_arm_that_a_program_seldom_takes_lies_after_the_others(tmp_path, monkeypatch):
    from pcc.backend import self_backend_x86_mir_emit as emit
    from pcc.ir.ir import UNLIKELY_BLOCK

    module = _direct_module(tmp_path, monkeypatch, "x86_64-unknown-linux-gnu", """
def sizes(rows):
    total = 0
    for row in rows:
        first, second = row
        total += len(first) + second
    return total
""")
    orders = []
    order_blocks = emit.ordered_blocks

    def observed(kernel, blocks):
        order = order_blocks(kernel, blocks)
        orders.append([kernel.block_names[block.block_id] for block in order])
        assert sorted(block.block_id for block in order) == list(range(len(blocks)))
        return order

    monkeypatch.setattr(emit, "ordered_blocks", observed)
    x86._emit_x86_64_module("", module=module)
    seldom = 0
    for names in orders:
        found = [index for index, name in enumerate(names) if name.startswith(UNLIKELY_BLOCK)]
        ways_on = [index for index, name in enumerate(names) if name.startswith("for.obj.")]
        if found and ways_on:
            assert max(ways_on) < min(found), names
            seldom += len(found)
    assert seldom
