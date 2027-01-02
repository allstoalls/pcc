"""Operations on the words of small ints: the theorems, and the emitted code against Python's ints."""

from __future__ import annotations

import operator
import re
from types import SimpleNamespace

import pytest

from pcc.frontends.python.codegen.tagged_int_words import emit_operation, has_word_form, note_literal
from pcc.ir.compat import ir
from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.lists import append, dropped, length
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Int, Nat, nonneg
from pcc.proof.small_int_words import (
    adds, and_word, below, both, checked, difference_or_not, differ, either, in_order, in_strict_order, low_bits,
    masked_word, multiplies, number, ones, or_word, packed, product_or_not, same_word, shift_or_not, shifted_word,
    small_quotient, sum_or_not, times, twice, word, xor_word, zeros)


def a_sum(x: Int, y: Int, half: Nat) -> Eq[checked(word(x) + twice(y), 0, half), packed(x + y, half)]:
    return sum_or_not(x, y, half)


def a_difference(x: Int, y: Int, half: Nat) -> Eq[checked(word(x) + -twice(y), 0, half), packed(x + -y, half)]:
    return difference_or_not(x, y, half)


def a_product(x: Int, y: Int, half: Nat) -> Eq[checked(twice(x) * y, 1, half), packed(x * y, half)]:
    return product_or_not(x, y, half)


def not_more(x: Int, y: Int) -> Eq[word(x) <= word(y), x <= y]:
    return in_order(x, y)


def less(x: Int, y: Int) -> Eq[word(x) < word(y), x < y]:
    return in_strict_order(x, y)


def one_int_one_word(x: Int, y: Int, e: Eq[word(x), word(y)]) -> Eq[x, y]:
    return same_word(x, y, e)


def an_and(xs: list[Bool], ys: list[Bool], p: Bool, q: Bool) -> Eq[
    number(both([True, *xs], [True, *ys]), p and q), word(number(both(xs, ys), p and q)),
]:
    return and_word(xs, ys, p, q)


def an_or(xs: list[Bool], ys: list[Bool], p: Bool, q: Bool) -> Eq[
    number(either([True, *xs], [True, *ys]), p or q), word(number(either(xs, ys), p or q)),
]:
    return or_word(xs, ys, p, q)


def an_xor(xs: list[Bool], ys: list[Bool], p: Bool, q: Bool) -> Eq[
    number(differ([True, *xs], [False, *ys]), not q if p else q), word(number(differ(xs, ys), not q if p else q)),
]:
    return xor_word(xs, ys, p, q)


def a_mask(low: list[Bool], high: list[Bool], sign: Bool) -> Eq[
    number(both([True, *append(low, high)], [True, *append(ones(low), zeros(high))]), sign and False),
    word(number(low, False)),
]:
    return masked_word(low, high, sign)


def a_remainder(low: list[Bool], high: list[Bool], sign: Bool) -> Eq[
    number(append(low, high), sign), number(low, False) + times(length(low), number(high, sign)),
]:
    return low_bits(low, high, sign)


def a_small_one(low: list[Bool]) -> Eq[
    nonneg(0) <= number(low, False) and number(low, False) < times(length(low), nonneg(1)), True,
]:
    return below(low)


def a_shift(x: Int, n: Nat, half: Nat) -> Eq[checked(twice(x) * times(n, nonneg(1)), 1, half), packed(times(n, x), half)]:
    return shift_or_not(x, n, half)


def a_shift_to_the_right(low: list[Bool], high: list[Bool], sign: Bool) -> Eq[
    number(either(dropped([True, *append(low, high)], length(low)), [True, *zeros(high)]), sign),
    word(number(high, sign)),
]:
    return shifted_word(low, high, sign)


def a_quotient(n: Nat, d: Nat, half: Nat, some: Eq[0 < d, True], small: Eq[n < half, True]) -> Eq[n * 1 // d < half, True]:
    return small_quotient(n, d, half, some, small)
'''
I64 = ir.IntType(64)
POINTER = ir.IntType(8).as_pointer()
HALF = 1 << 62
OPERATIONS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "%": operator.mod, "&": operator.and_,
              "|": operator.or_, "^": operator.xor, "<<": operator.lshift, ">>": operator.rshift}
AT_THE_EDGES = (0, 1, 2, 3, 7, 8, 1 << 31, (1 << 31) + 1, HALF // 2 - 1, HALF // 2, HALF - 2, HALF - 1)
NUMBERS = sorted({sign * number for number in AT_THE_EDGES for sign in (1, -1)} | {-HALF, -HALF + 1})


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


class _Host:
    def __init__(self):
        self.module = ir.Module(name="words")
        self.current_function = ir.Function(self.module, ir.FunctionType(POINTER, [POINTER, POINTER]), name="f")
        self.builder = ir.IRBuilder(self.current_function.append_basic_block("entry"))
        self.names = 0

    def _fresh(self, name):
        self.names += 1
        return f"{name}.{self.names}"

    def _python_mod_i64(self, left, right):
        remainder = ir.Function(self.module, ir.FunctionType(I64, [I64, I64]), name="remainder")
        return self.builder.call(remainder, [left, right], name=self._fresh("remainder"))


def _signed(number):
    return ((number + (1 << 63)) & ((1 << 64) - 1)) - (1 << 63)


def _run(text, left, right):
    """The function's answer for two words: a word, or None where it goes to the slow block."""
    blocks = {}
    for line in text.splitlines():
        if re.fullmatch(r'"?[\w.]+"?:', line.strip()):
            block = blocks.setdefault(line.strip().strip('":'), [])
        elif blocks and line.strip() not in ("", "}"):
            block.append(line.strip().replace('"', ""))
    arguments = re.findall(r'%"?([\w.]+)"?(?=[,)])', text.split("{")[0])
    values = dict(zip(arguments, (left, right)))

    def read(word):
        return values[word[1:]] if word.startswith("%") else int(word)

    place = "entry"
    while True:
        for line in blocks[place]:
            found = re.match(r"(?:%([\w.]+) = )?(.*)", line)
            name, text = found.groups()
            words = re.findall(r"%[\w.]+|(?<![\w.])-?\d+(?![\w.])", text)
            if text.startswith("br i1"):
                place = (words[1] if read(words[0]) else words[2])[1:]
                break
            if text.startswith("ret"):
                return None if text.endswith("null") else read(words[-1])
            if text.startswith(("ptrtoint", "inttoptr")):
                values[name] = read(words[0])
            elif "with.overflow" in text:
                kind = re.search(r"llvm\.s(\w+)\.with", text)[1]
                exact = {"add": operator.add, "sub": operator.sub, "mul": operator.mul}[kind](*map(read, words[-2:]))
                values[name] = _signed(exact), int(exact != _signed(exact))
            elif text.startswith("extractvalue"):
                values[name] = read(words[0])[int(words[1])]
            elif "@remainder" in text or "@\"remainder" in text:
                values[name] = read(words[-2]) % read(words[-1])
            elif text.startswith("icmp"):
                compare = {"ne": operator.ne, "slt": operator.lt, "eq": operator.eq,
                           "ult": lambda x, y: x % (1 << 64) < y % (1 << 64)}[text.split()[1]]
                values[name] = int(compare(*map(read, words[-2:])))
            else:
                step = {"and": operator.and_, "or": operator.or_, "xor": operator.xor, "sub": operator.sub,
                        "shl": operator.lshift, "ashr": operator.rshift, "udiv": operator.floordiv}[text.split()[0]]
                values[name] = _signed(step(*map(read, words[-2:])))
        else:
            raise AssertionError("a block has no end")


def _emitted(op, left=None, right=None):
    host = _Host()
    slow = host.current_function.append_basic_block("slow")
    ir.IRBuilder(slow).ret(ir.Constant(POINTER, None))
    operands = list(host.current_function.args)
    for place, number in enumerate((left, right)):
        if number is not None:
            operands[place] = ir.Constant(I64, 2 * number + 1).inttoptr(POINTER)
            note_literal(host, operands[place], number)
    host.builder.ret(emit_operation(host, op, *operands, slow))
    return str(host.module)


def _expected(op, x, y):
    if op in ("<<", ">>") and not 0 <= y <= 62:
        return None
    result = OPERATIONS[op](x, y)
    return 2 * result + 1 if -HALF <= result < HALF else None


@pytest.mark.parametrize("op", OPERATIONS)
def test_small_ints_and_other_objects(op):
    text = _emitted(op)
    for x in NUMBERS:
        for y in NUMBERS:
            if op != "%" or y:
                assert _run(text, 2 * x + 1, 2 * y + 1) == _expected(op, x, y), (x, op, y)
    for left, right in ((0, 0), (0, 3), (3, 0), (4096, 8192), (4096, 2 * HALF - 1), (-2 * HALF + 1, 4096)):
        assert _run(text, left, right) is None


@pytest.mark.parametrize("op", OPERATIONS)
def test_a_literal_operand(op):
    for number in NUMBERS:
        if (op != "%" or number) and (op not in ("<<", ">>") or 0 <= number <= 62):
            text = _emitted(op, right=number)
            assert text.count("icmp") == 1
            for x in NUMBERS:
                assert _run(text, 2 * x + 1, 12345) == _expected(op, x, number), (x, op, number)
            assert _run(text, 4096, 12345) is None
        text = _emitted(op, left=number)
        for y in NUMBERS:
            if op != "%" or y:
                assert _run(text, 12345, 2 * y + 1) == _expected(op, number, y), (number, op, y)
        assert _run(text, 12345, 4096) is None


def test_the_remainder_for_a_power_of_two_is_a_mask():
    for power in range(62):
        text = _emitted("%", right=1 << power)
        assert "remainder" not in text
        assert all(_run(text, 2 * x + 1, 0) == 2 * (x % (1 << power)) + 1 for x in NUMBERS)


def test_the_places_of_a_shift():
    numbers = (*NUMBERS, 5, -5)
    for op in ("<<", ">>"):
        text = _emitted(op)
        for places in range(-2, 70):
            known = _emitted(op, right=places) if 0 <= places <= 62 else text
            for x in numbers:
                wanted = _expected(op, x, places)
                assert _run(text, 2 * x + 1, 2 * places + 1) == _run(known, 2 * x + 1, 2 * places + 1) == wanted


def test_a_quotient_by_a_positive_literal():
    for divisor in (1, 2, 3, 7, 10, 64, 1000, 1 << 61, HALF - 1):
        text = _emitted("//", right=divisor)
        for x in (*NUMBERS, 999, -999, 1000, -1000, 1001, -1001):
            assert _run(text, 2 * x + 1, 0) == 2 * (x // divisor) + 1
        assert _run(text, 4096, 0) is None


def test_which_operations_have_a_word_form():
    def form(op, number):
        operand = ir.Constant(I64, 0)
        if number is not None:
            note_literal(host, operand, number)
        return has_word_form(host, op, operand)

    host = _Host()
    assert all(form(op, None) for op in OPERATIONS)
    assert [number for number in (-1, 0, 1, 62, 63) if form("<<", number) and form(">>", number)] == [0, 1, 62]
    assert [number for number in (None, -3, 0, 1, 10) if form("//", number)] == [1, 10]
    assert not form("**", 2)
