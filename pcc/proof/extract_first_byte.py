"""Read how the runtime looks for a byte in the words of a text.

``python -m pcc.proof.extract_first_byte`` reads ``pcc_memchr`` of
``freestanding_mem_str.py`` and prints ``pcc/proof/first_byte_source.py``. A
test repeats this.

This translator is trusted. It wants each statement below at each place where
the function marks a word and where it counts the bytes under the lowest mark,
and no other use of the marks, and writes the eight bytes of their constants,
which have to be alike, as numbers. That a difference of words has the bytes
that ``less`` gives, and ``^``, ``&`` and a shift by 7 those of each byte, is
what the notation of a number by its bytes says.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements

SOURCE = "freestanding_mem_str.py"
WORD = 1 << 64
#: What marks a word. ``differ`` has the complement of the target in each byte xored in.
MARKS = "(FEW - differ) & differ & TOPS"
#: The marks of the two words of a round are cut to the top bits where they are used.
ROUND = [
    "differ: i64 = load_i64(word, 0) ^ others",
    "differ_next: i64 = load_i64(word, 8) ^ others",
    "marks = (FEW - differ) & differ",
    "marks_next = (FEW - differ_next) & differ_next",
    "if (marks | marks_next) & TOPS != 0:\n    break",
    "word = ptr_add(word, 16)",
]
AFTER = [
    "marks = marks & TOPS",
    """if marks == 0:
    marks = marks_next & TOPS
    if marks != 0:
        word = ptr_add(word, 8)
    else:
        if ptr_diff(last, word) > 0:
            differ = load_i64(word, 0) ^ others
            marks = (FEW - differ) & differ & TOPS
        if marks == 0:
            word = last
            differ = load_i64(word, 0) ^ others
            marks = (FEW - differ) & differ & TOPS
            if marks == 0:
                return null()""",
    "lowest: i64 = logical_shift_right_i64(marks, 7)",
    "below: i64 = (lowest - 1) & (lowest ^ -1) & ONES",
    "return ptr_add(word, logical_shift_right_i64(wrapping_mul_i64(below, ONES), 56))",
]
BEFORE = [
    "target: i64 = value & 255",
    """if size < 8:
    at: i64 = 0
    while at < size:
        if load_i8(ptr, at) & 255 == target:
            return ptr_add(ptr, at)
        at = at + 1
    return null()""",
    "others: i64 = wrapping_mul_i64(target, ONES) ^ -1",
    "word = ptr",
    "last = ptr_add(ptr, size - 8)",
    "marks: i64 = 0",
    "marks_next: i64 = 0",
]
HEAD = '''"""The marks that the runtime puts on the bytes of a word when it looks for one.

Written by ``python -m pcc.proof.extract_first_byte``. Do not edit: change the
runtime and write it again. A word is the list of its bytes, the lowest first.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def owed(borrow: Bool) -> Nat:
    return 1 if borrow else 0


def borrows(a: Nat, b: Nat, borrow: Bool) -> Bool:
    return a < b + owed(borrow)


def less(a: Nat, b: Nat, borrow: Bool) -> Nat:
    """The byte of a difference, after the byte below it has taken its borrow."""
    return monus(a + (256 if borrows(a, b, borrow) else 0), b + owed(borrow))
'''


def written(texts):
    """The statements as ``ast.unparse`` writes them."""
    return [ast.unparse(ast.parse(text)) for text in texts]


def eight(number, name):
    """The byte that is each of the eight bytes of this constant."""
    byte = number % 256
    if number % WORD != sum(byte << 8 * place for place in range(8)):
        raise Unsupported(f"{name}: {number}")
    return byte


class Named(ast.NodeTransformer):
    """Puts the names of the three constants for their numbers."""

    def __init__(self, names):
        self.names = names

    def visit_UnaryOp(self, node):
        if isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
            return self.visit_Constant(ast.Constant(-node.operand.value))
        return node

    def visit_Constant(self, node):
        name = self.names.get(node.value)
        if name:
            return ast.Name(name)
        return node if not isinstance(node.value, int) or node.value >= 0 else ast.parse(str(node.value), mode="eval").body


def translate(root=RUNTIME):
    function = functions_of(root, SOURCE)["pcc_memchr"]
    lines = statements(function)
    numbers = {node.value * sign for sign in (1, -1) for node in ast.walk(function) if isinstance(node, ast.Constant)
               and isinstance(node.value, int) and node.value > 1 << 32}
    negative = {-node.operand.value for node in ast.walk(function) if isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant)}
    numbers = {number for number in numbers if number < 0 and number in negative or number > 0 and -number not in negative}
    byte = {number: eight(number, "a constant") for number in numbers}
    names = {number: {1: "ONES", 128: "TOPS"}.get(value, "FEW") for number, value in byte.items()}
    if sorted(names.values()) != ["FEW", "ONES", "TOPS"]:
        raise Unsupported(f"the constants {sorted(byte.values())}")
    texts = [ast.unparse(Named(names).visit(line)) for line in lines]
    loop = lines[len(BEFORE)]
    if not isinstance(loop, ast.While) or ast.unparse(loop.test) != "ptr_diff(last, word) > 8" or loop.orelse:
        raise Unsupported("the rounds of two words")
    # Its ``break`` stands outside a loop in the table, which only unparse reads.
    if [texts[:len(BEFORE)], texts[len(BEFORE) + 1:], list(map(ast.unparse, loop.body))] != [*map(written, (BEFORE, AFTER, ROUND))]:
        raise Unsupported("the statements of pcc_memchr")
    few = next(value for number, value in byte.items() if names[number] == "FEW")
    return HEAD + f'''

def marked(differ: Nat, borrow: Bool) -> Bool:
    """``{MARKS}`` in one byte: its top bit."""
    return 128 <= less({few}, differ, borrow) and 128 <= differ


def goes_on(differ: Nat, borrow: Bool) -> Bool:
    return borrows({few}, differ, borrow)


def under(mark: Bool, borrow: Bool) -> Nat:
    """``(lowest - 1) & (lowest ^ -1) & ONES`` in one byte: its lowest bit. ``lowest`` has 1 for a mark."""
    match mark, borrow:
''' + "".join(
        f"        case {mark}, {borrow}:\n            return {(mark - borrow) % 256 & (mark ^ 255) & 1}\n" for mark in (True, False) for borrow in (True, False)
    ) + '''

def counted(ones: Nat) -> Nat:
    """The top byte of ``below * ONES``, where this many of the lowest bytes of ``below`` are 1."""
    match ones:
''' + "".join(
        f"        case {ones}:\n            return {sum(1 << 8 * place for place in range(ones)) * sum(1 << 8 * place for place in range(8)) % WORD >> 56}\n"
        for ones in range(8)) + "        case _:\n            return 0\n"


if __name__ == "__main__":
    sys.stdout.write(translate())
