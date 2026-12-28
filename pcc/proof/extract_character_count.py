"""Read how the runtime counts the characters of a text by its words.

``python -m pcc.proof.extract_character_count`` reads ``_utf8_word_starts`` and
``_utf8_codepoint_count`` of ``py_str_accessors.py`` and prints
``pcc/proof/character_count_source.py``. A test repeats this.

This translator is trusted. It wants each statement below and writes its
numbers as they are. A word is the number that its eight bytes write, the
lowest first. That a shift by 7 and a cut to the lowest bit of each byte give
bit 7 of the same byte, and ``^`` with -1 the other bit, is what that notation says.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.extract_first_byte import WORD, eight, written
from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements

SOURCE = "py_str_accessors.py"
IN_A_WORD = [
    "more: i64 = word >> SEVEN & (word >> SIX ^ -1) & ONES",
    "total: i64 = i64(wrapping_mul_i64(more, ONES))",
    "return EIGHT - (total >> TOP)",
]
COUNT = [
    "end: i64 = i64(byte_len)",
    "count: i64 = 0",
    "at: i64 = 0",
    """while at + 32 <= end:
    first: i64 = i64(load_i64(data, at))
    second: i64 = i64(load_i64(data, at + 8))
    third: i64 = i64(load_i64(data, at + 16))
    fourth: i64 = i64(load_i64(data, at + 24))
    if (first | second | third | fourth) & {tops} == 0:
        count = count + {many}
    else:
        count = count + _utf8_word_starts(first) + _utf8_word_starts(second) + _utf8_word_starts(third) + _utf8_word_starts(fourth)
    at = at + 32""",
    """while at + 8 <= end:
    count = count + _utf8_word_starts(i64(load_i64(data, at)))
    at = at + 8""",
    """while at < end:
    if load_i8(data, at) & {high} != {continues}:
        count = count + 1
    at = at + 1""",
    "return int(count)",
]
HEAD = '''"""The numbers with which the runtime counts the characters of a text.

Written by ``python -m pcc.proof.extract_character_count``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat
'''


def bit(place):
    """Whether the byte has the bit of this place."""
    return f"byte // {1 << place} % 2 == 1"


def numbers_of(function, table):
    """The numbers that stand where the table has names, and nothing else may differ."""
    found = {}
    lines = statements(function)
    if len(lines) != len(table):
        raise Unsupported(function.name)
    for line, text in zip(lines, table):
        wanted = ast.parse(text).body[0]
        pairs = [(line, wanted)]
        while pairs:
            here, there = pairs.pop()
            if isinstance(there, ast.Name) and there.id.isupper() and isinstance(here, ast.Constant) and type(here.value) is int:
                if found.setdefault(there.id, here.value) != here.value:
                    raise Unsupported(f"two values of {there.id}")
            elif type(here) is not type(there):
                raise Unsupported(ast.unparse(line))
            elif isinstance(here, ast.AST):
                pairs += [(getattr(here, field, None), getattr(there, field, None)) for field in here._fields]
            elif isinstance(here, list):
                if len(here) != len(there):
                    raise Unsupported(ast.unparse(line))
                pairs += list(zip(here, there))
            elif here != there:
                raise Unsupported(ast.unparse(line))
    return found


def translate(root=RUNTIME):
    functions = functions_of(root, SOURCE)
    word = numbers_of(functions["_utf8_word_starts"], IN_A_WORD)
    if eight(word["ONES"], "ONES") != 1 or not (word["SIX"] < 8 and word["SEVEN"] < 8):
        raise Unsupported("_utf8_word_starts")
    count = functions["_utf8_codepoint_count"]
    texts = [ast.unparse(line) for line in statements(count)]
    constants = [node.value for node in ast.walk(count) if isinstance(node, ast.Constant) and type(node.value) is int]
    tops = -max(constants)
    many = next((ast.literal_eval(node.body[0].value.right) for node in ast.walk(count) if isinstance(node, ast.If) and node.orelse), 0)
    last = statements(count)[-2].body[0].test
    high, continues = last.left.right.value, last.comparators[0].value
    if texts != written([text.format(tops=tops, many=many, high=high, continues=continues) for text in COUNT]) or high != 192 or eight(tops, "TOPS").bit_count() != 1:
        raise Unsupported("_utf8_codepoint_count")
    return HEAD + f'''

def flag(byte: Nat) -> Nat:
    """``(word >> {word["SEVEN"]}) & ((word >> {word["SIX"]}) ^ -1) & ONES`` in one byte: its lowest bit."""
    return 1 if {bit(word["SEVEN"])} and not {bit(word["SIX"])} else 0


def starts(more: Nat) -> Nat:
    """What ``_utf8_word_starts`` answers for these flags."""
    return monus({word["EIGHT"]}, more * {word["ONES"]} % {WORD} // {1 << word["TOP"]})


def marked(byte: Nat) -> Bool:
    """Whether the test of four words finds something in this byte."""
    return {bit(eight(tops, "the test of four words").bit_length() - 1)}


def four_words() -> Nat:
    """What four words count for when the test finds nothing."""
    return {many}


def begins(byte: Nat) -> Bool:
    """``(byte & {high}) != {continues}``, for the bytes after the last word."""
    return not byte // 64 == {continues // 64}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
