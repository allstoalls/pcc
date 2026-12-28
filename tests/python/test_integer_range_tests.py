"""Two comparisons of one integer that decide one way are one comparison."""

from __future__ import annotations

import itertools

import pytest

from pcc.frontends.python.compiled_owned_passes import run_owned_passes
from pcc.ir.optimization.integer_ranges import OPPOSITE, bounds, compared_set, comparison, complement, intersection, single_test
from pcc.ir.structured.interpreter import execute_ir

WIDTH = 6
LOW, HIGH = bounds(WIDTH)
NUMBERS = range(LOW, HIGH + 1)
PREDICATES = {
    "eq": int.__eq__, "ne": int.__ne__, "slt": int.__lt__, "sle": int.__le__, "sgt": int.__gt__, "sge": int.__ge__,
    "ult": lambda a, b: a % 64 < b % 64, "uge": lambda a, b: a % 64 >= b % 64,
}


def members(intervals):
    return {number for first, last in intervals for number in range(first, last + 1)}


def test_the_sets_are_those_of_the_comparisons():
    for predicate, number in itertools.product(("eq", "ne", "slt", "sle", "sgt", "sge"), NUMBERS):
        said = compared_set(predicate, number, WIDTH)
        assert members(said) == {x for x in NUMBERS if PREDICATES[predicate](x, number)}
        assert members(complement(said, WIDTH)) == set(NUMBERS) - members(said)
    assert compared_set("ult", 3, WIDTH) is None and compared_set("sgt", 64, WIDTH) is None


def test_one_comparison_asks_for_each_pair():
    """Every pair of comparisons with a number: the one test says the same, or there is none."""
    sample = (LOW, LOW + 1, -1, 0, 1, 7, HIGH - 1, HIGH)
    sets = [compared_set(predicate, number, WIDTH) for predicate in ("eq", "ne", "slt", "sle", "sgt", "sge") for number in sample]
    joined = 0
    for one, other in itertools.product(sets, repeat=2):
        both = intersection(one, other)
        assert members(both) == members(one) & members(other)
        test = single_test(both, WIDTH)
        if test is None:
            continue
        yes, low, high = test
        subtracted, predicate, number = comparison(low, high, WIDTH)
        asks = PREDICATES[predicate if yes else OPPOSITE[predicate]]
        wrapped = lambda x: (x - subtracted + 32) % 64 - 32
        assert {x for x in NUMBERS if asks(wrapped(x), number)} == members(both)
        joined += 1
    assert joined > 1400


def _chain(first, second, on_true, again_true, a, b, extra=""):
    """``on_true``: the first comparison goes on to the second where it holds; ``again_true``: that one goes to %in."""
    then, other = ("%next", "%out") if on_true else ("%out", "%next")
    yes, no = ("%in", "%out") if again_true else ("%out", "%in")
    return f"""define i8 @f(i8 %x) {{
entry:
  %one = icmp {first} i8 %x, {a}
  br i1 %one, label {then}, label {other}
next:
  %two = icmp {second} i8 %x, {b}
{extra}  br i1 %two, label {yes}, label {no}
in:
  ret i8 1
out:
  ret i8 0
}}
"""


def test_the_pass_keeps_every_answer():
    numbers = ((0, 29), (100, 127), (-5, 5), (4, 5), (5, 4), (-128, 127), (3, 3))
    joined = 0
    for first, second in itertools.product(("eq", "ne", "slt", "sle", "sgt", "sge"), repeat=2):
        for on_true, again_true, (a, b) in itertools.product((True, False), (True, False), numbers):
            text = _chain(first, second, on_true, again_true, a, b)
            output = run_owned_passes(text, ["jump-thread"])
            joined += "range" in output
            for x in {0, 1, -1, 127, -128, a, b, a - 1 if a > -128 else a, a + 1, b - 1, b + 1 if b < 127 else b, 60}:
                assert execute_ir(output, (x % 256,)) == execute_ir(text, (x % 256,)), (text, output, x)
    assert joined > 400


def test_a_tag_is_asked_for_once():
    output = run_owned_passes(_chain("sge", "slt", True, True, 0, 29), ["jump-thread"])
    assert output.count("icmp") == 1 and "icmp ult i8 %x, 29" in output and output.count("br i1") == 1
    output = run_owned_passes(_chain("sge", "slt", True, True, 29, 100), ["jump-thread"])
    assert "sub i8 %x, 29" in output and "icmp ult i8 %range.from" in output


def test_three_numbers_in_a_row_are_one_test():
    text = """define i8 @f(i8 %x) {
entry:
  %a = icmp eq i8 %x, 4
  br i1 %a, label %leaf, label %second
second:
  %b = icmp eq i8 %x, 2
  br i1 %b, label %leaf, label %third
third:
  %c = icmp eq i8 %x, 3
  br i1 %c, label %leaf, label %other
leaf:
  ret i8 1
other:
  ret i8 0
}
"""
    output = run_owned_passes(text, ["jump-thread", "dce"])
    assert output.count("br i1") == 1, output
    for x in range(256):
        assert execute_ir(output, (x,)) == int(x in (2, 3, 4))


def test_a_comparison_that_another_branch_reads_stays():
    text = """define i8 @f(i8 %x, i1 %n) {
entry:
  %one = icmp sge i8 %x, 0
  br i1 %n, label %first, label %again
first:
  br i1 %one, label %next, label %out
next:
  %two = icmp slt i8 %x, 29
  br i1 %two, label %in, label %out
again:
  br i1 %one, label %next2, label %out
next2:
  %three = icmp slt i8 %x, 5
  br i1 %three, label %in, label %out
in:
  ret i8 1
out:
  ret i8 0
}
"""
    output = run_owned_passes(text, ["jump-thread"])
    for x in (0, 1, 4, 5, 28, 29, 127, 128, 255):
        for n in (0, 1):
            assert execute_ir(output, (x, n)) == execute_ir(text, (x, n)), output


@pytest.mark.parametrize("extra, reason", [
    ("  store i8 1, ptr @seen\n", "the block does something else"),
    ("  %three = zext i1 %two to i8\n  store i8 %three, ptr @seen\n", "the comparison has another reader"),
])
def test_a_block_with_more_in_it_stays(extra, reason):
    text = "@seen = global i8 0\n" + _chain("sge", "slt", True, True, 0, 29, extra)
    assert "range" not in run_owned_passes(text, ["jump-thread"]), reason
