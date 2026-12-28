"""The words of big ints: the kernels of the runtime against the proofs."""

from __future__ import annotations

import ast
import operator
import random
from pathlib import Path

import pytest

from pcc.proof import word_bits, word_carry
from pcc.proof.session import Session

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"
WORD = (1 << 64) - 1

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.lists import append, length, total
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat
from pcc.proof.word_bits import added, after, at_most, either_half, highest, no_overflow, one_count
from pcc.proof.word_carry import above_an_and, an_xor_is_not_turned, as_wide, at_once, by_words, by_words_as_at_once, differ, firsts
from pcc.proof.word_carry import no_carry, or_is_and, plus, seconds, zero


def words_give_what_the_whole_ints_give(
    op: Fn[Bool, Bool, Bool], words: list[tuple[list[Bool], list[Bool]]], flip_a: Bool, flip_b: Bool, flip_r: Bool, carry_a: Bool,
    carry_b: Bool, carry_r: Bool, wide: Eq[as_wide(words), True],
) -> Eq[
    by_words(op, words, flip_a, flip_b, flip_r, carry_a, carry_b, carry_r),
    at_once(op, firsts(words), seconds(words), flip_a, flip_b, flip_r, carry_a, carry_b, carry_r),
]:
    return by_words_as_at_once(op, words, flip_a, flip_b, flip_r, carry_a, carry_b, carry_r, wide)


def without_a_carry_a_word_is_only_turned(bits: list[Bool]) -> Eq[plus(bits, False), bits]:
    return no_carry(bits)


def one_loop_makes_and_and_or(x: Bool, y: Bool, flip_r: Bool) -> Eq[differ(x or y, flip_r), differ(not x and not y, not flip_r)]:
    return or_is_and(x, y, flip_r)


def the_rest_is_a_copy_a_complement_or_one_value(a: Bool, flip_a: Bool, flip_b: Bool, flip_r: Bool) -> Eq[
    differ(differ(a, flip_a) and flip_b, flip_r), differ(a, differ(flip_a, flip_r)) if flip_b else flip_r
]:
    return above_an_and(a, flip_a, flip_b, flip_r)


def the_loop_for_xor_turns_nothing(a: Bool, b: Bool, flip_a: Bool, flip_b: Bool) -> Eq[
    differ(differ(differ(a, flip_a), differ(b, flip_b)), differ(flip_a, flip_b)), differ(a, b)
]:
    return an_xor_is_not_turned(a, b, flip_a, flip_b)


def a_half_tells_the_length(low: list[Bool], high: list[Bool]) -> Eq[
    highest(append(low, high)), highest(low) if zero(high) else highest(high) + length(low)
]:
    return either_half(low, high)


def neighbours_keep_the_sum(steps: Nat, counts: list[Nat]) -> Eq[total(after(steps, counts)), total(counts)]:
    return one_count(steps, counts)


def a_count_stays_in_its_field(counts: list[Nat], width: Nat, small: Eq[at_most(counts, width), True]) -> Eq[
    at_most(added(counts), width + width), True
]:
    return no_overflow(counts, width, small)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _digits(value, width):
    return [bool(value >> place & 1) for place in range(width)]


def _number(digits):
    return sum(1 << place for place, digit in enumerate(digits) if digit)


@pytest.mark.parametrize("op", [operator.and_, operator.or_, operator.xor])
def test_the_proved_loop_combines_negative_ints(op):
    """``at_once`` is two's complement: what CPython's ints say."""
    rng = random.Random(3)
    for _ in range(300):
        x, y = (rng.choice((1, -1)) * rng.choice((rng.getrandbits(9), rng.getrandbits(3) << 6)) for _ in range(2))
        result = op(x, y)
        flips = (x < 0, y < 0, result < 0)
        words = [
            (_digits(abs(x) >> place, width), _digits(abs(y) >> place, width))
            for place, width in ((0, 3), (3, 1), (4, 5), (9, 3))]
        curried = lambda a: lambda b: op(a, b)
        assert _number(word_carry.by_words(curried, words, *flips, *flips)) == abs(result)


def _words_of_the_runtime():
    tree = ast.parse((RUNTIME / "py_int_core.py").read_text("utf-8"))
    names = {"logical_shift_right_i64": lambda value, by: (value & WORD) >> by}
    tree.body = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in ("_word_bit_length", "_word_bit_count")]
    assert len(tree.body) == 2
    exec(compile(tree, "py_int_core", "exec"), names)
    return names["_word_bit_length"], names["_word_bit_count"]


def test_the_steps_of_the_runtime_are_the_proved_ones():
    bit_length, bit_count = _words_of_the_runtime()
    rng = random.Random(4)
    for _ in range(300):
        value = rng.getrandbits(rng.randrange(1, 65))
        digits = _digits(value, 64)
        assert [bit_count(value)] == word_bits.after(6, [int(digit) for digit in digits])
        value >>= 1
        digits, below = _digits(value, 64), 0
        for half in (32, 16, 8, 4, 2, 1):
            low, high = digits[:half], digits[half:]
            digits, below = (low, below) if word_carry.zero(high) else (high, below + half)
        assert bit_length(value) == below + digits[0] == value.bit_length()
