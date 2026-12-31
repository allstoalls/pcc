"""How a comparison goes on with methods written in Python: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import declined_compare_source, extract_declined_compare
from pcc.proof.session import CheckError, Session

PROOF = Path(declined_compare_source.__file__).parent

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.declined_compare import as_cpython, asks, identity, possible
from pcc.proof.declined_compare_source import Operator, Side, compared
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool


def left_then_right(a: Side, b: Side, op: Operator, same: Bool, direct: Bool, may_be: Eq[possible(a, b, op, False, same, direct), True]) -> Eq[
        compared(a, b, op, False, same, direct), asks(a, op, same, asks(b, op, same, identity(op, same)))]:
    return as_cpython(a, b, op, False, same, direct, may_be)


def right_then_left(a: Side, b: Side, op: Operator, same: Bool, direct: Bool, may_be: Eq[possible(a, b, op, True, same, direct), True]) -> Eq[
        compared(a, b, op, True, same, direct), asks(b, op, same, asks(a, op, same, identity(op, same)))]:
    return as_cpython(a, b, op, True, same, direct, may_be)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "declined_compare_source.py").read_text("utf-8") == extract_declined_compare.translate(), (
        "run python -m pcc.proof.extract_declined_compare > pcc/proof/declined_compare_source.py and repair the proof"
    )


def test_the_theorem_says_that_one_class_is_asked_after_the_other():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    # A builtin comparison although both methods declined.
    ("    if number == 2:\n        return by_identity(op, same)\n", ""),
    # That of the operand whose method declined.
    ("held_by(b) if number == 3 else", "held_by(a) if number == 3 else"),
    # != by identity where the class has object's __ne__.
    ("return inverted(not (number == 3) and plain(a), eq_of(a),", "return inverted(False, eq_of(a),"),
    # The method of the right operand before what the left one has.
    ("match (Nothing() if right_first else at_once(a)):", "match (Nothing() if True else at_once(a)):"),
    ("if plain(a) and (selects(b) and not right_first):", "if plain(a) and (selects(b) and False):"),
    ("            return Truth(not same)\n", "            return Truth(same)\n"),
    # Two builtin values that no type compares, equal or in order.
    ("                    return Truth(False)\n", "                    return Truth(True)\n"),
    ("                    return Truth(True)\n", "                    return Truth(False)\n"),
    # The values of the operands although a class has a method.
    ("    if not direct:\n        return by_methods(a, b, op, right_first, same)\n", ""),
])
def test_another_rule_is_not_proved(old, new):
    source = (PROOF / "declined_compare_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<source>", "pcc.proof.declined_compare_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "declined_compare.py"), "pcc.proof.declined_compare", (PROOF / "declined_compare.py").read_text("utf-8"))


def test_another_runtime_is_not_read():
    source = extract_declined_compare.SOURCE.read_text("utf-8")
    choice = extract_declined_compare.CHOICE.read_text("utf-8")
    for old, new in (
        ("if chosen != 3 and plain_a != 0:", "if plain_a != 0:"),
        ("                if asked != 0:\n", "                if asked == 0:\n"),
        ("    if chosen == 4 and _type_compares", "    if chosen == 5 and _type_compares"),
    ):
        assert source.count(old) == 1
        with pytest.raises(extract_declined_compare.Unsupported):
            extract_declined_compare.translate(source.replace(old, new), choice)
    values = extract_declined_compare.VALUES.read_text("utf-8")
    for old, new in (
        ("            answer = 1 - answer\n", "            answer = answer\n"),
        ("        answer = py_obj_ge(left, right)\n", "        answer = py_obj_gt(left, right)\n"),
        ("if left_kind != right_kind or left_kind == _COMPLEX", "if left_kind == _COMPLEX"),
    ):
        assert values.count(old) == 1
        with pytest.raises(extract_declined_compare.Unsupported):
            extract_declined_compare.translate(source, choice, values.replace(old, new))
    for old, new in (("exhausted = 4", "exhausted = 2"), ("return 1 if derived == 0 else 0", "return 1")):
        assert choice.count(old) == 1
        with pytest.raises(extract_declined_compare.Unsupported):
            extract_declined_compare.translate(source, choice.replace(old, new))
