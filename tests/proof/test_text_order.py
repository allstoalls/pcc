"""The order of a str and one ASCII character: the code generator against the proof."""

from __future__ import annotations

from itertools import product
from pathlib import Path

import pytest

from pcc.proof import extract_text_order, text_order_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(text_order_source.__file__).parent
SOURCE = Path(extract_text_order.SOURCE)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "text_order_source.py").read_text("utf-8") == extract_text_order.translate(), (
        "run python -m pcc.proof.extract_text_order > pcc/proof/text_order_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat
from pcc.proof.text_order import before, behind, less_is_before, more_is_behind, not_less_is_not_before, not_more_is_not_behind, other
from pcc.proof.text_order_source import less, more, not_less, not_more


def smaller(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[less(a(0), b(0), n), before(a, n, b, 0, 1)]:
    return less_is_before(a, n, b, letter, ends)


def at_least(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[
    not_less(a(0), b(0), n), other(before(a, n, b, 0, 1))
]:
    return not_less_is_not_before(a, n, b, letter, ends)


def greater(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[more(a(0), b(0), n), behind(a, n, b, 0, 1)]:
    return more_is_behind(a, n, b, letter, ends)


def at_most(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[
    not_more(a(0), b(0), n), other(behind(a, n, b, 0, 1))
]:
    return not_more_is_not_behind(a, n, b, letter, ends)
'''


def test_the_theorems_say_that_the_answer_is_the_order_of_the_bytes():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_answers_are_those_of_cpython():
    for size in range(3):
        for data in product((0, 1, 5, 6, 7, 255), repeat=size):
            text, first = bytes(data), (*data, 0)[0]
            for letter in (1, 6, 127):
                side = bytes([letter])
                assert text_order_source.less(first, letter, size) == (text < side)
                assert text_order_source.not_less(first, letter, size) == (text >= side)
                assert text_order_source.more(first, letter, size) == (text > side)
                assert text_order_source.not_more(first, letter, size) == (text <= side)


@pytest.mark.parametrize(("old", "new"), [
    ("(length == 1 if first == letter else False)", "(length <= 2 if first == letter else False)"),
    ("return letter <= first", "return letter < first"),
    ("(False if length == 1 else True)", "(False if length == 0 else True)"),
])
def test_another_answer_is_not_proved(old, new):
    source = (PROOF / "text_order_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<text_order_source>", "pcc.proof.text_order_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "text_order.py"), "pcc.proof.text_order", (PROOF / "text_order.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ('if kind in ("<", ">="):\n            return', 'if kind in ("<", ">"):\n            return'),
    ("if len(data) != 1 or data[0] == 0:", "if len(data) != 1:"),
    ('_TURNED = {"<": ">", "<=": ">="', '_TURNED = {"<": ">=", "<=": ">="'),
    ('icmp_signed("==" if kind == "<=" else "!="', 'icmp_signed("<=" if kind == "<=" else "!="'),
    ("return expr.rhs, expr.lhs, _TURNED.get(expr.op, expr.op)", "return expr.rhs, expr.lhs, expr.op"),
])
def test_another_generator_is_not_read(tmp_path, old, new):
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / "text_test_lowering.py").write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_text_order.translate(tmp_path / "text_test_lowering.py")
