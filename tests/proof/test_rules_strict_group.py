"""One sibling or one later binder can invalidate a shared permission."""
from __future__ import annotations

import pytest

from pcc.proof.prelude import No, Yes
from pcc.proof.rules_strict import Member, Through, Variable
from pcc.proof.rules_strict_group import Telescope, decide, group, infer, parameter
from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.prelude import Both, Dec, Empty, Refl, sym
from pcc.proof.rules_record_eligible import Occurs
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_strict_group import Constructors, Group, Parameter, Valid, decide, infer
from pcc.proof.runtime import Nat


def all_members(n: Nat, cs: Constructors) -> Dec[Group[n, cs]]:
    return decide(n, cs)


def position(m: Nat, later: Occurs, n: Nat, cs: Constructors) -> Dec[Parameter[m, later, n, cs]]:
    return infer(m, later, n, cs)


def sibling(m: Nat, later: Occurs, cs: Constructors, h: Parameter[m, later, 2, cs]) -> Valid[cs(1)]:
    match h:
        case Both(_, all_ok):
            return all_ok(1)(Refl())


def used_later(n: Nat, cs: Constructors, h: Parameter[1, lambda i: True, n, cs]) -> Empty:
    match h:
        case Both(free, _):
            return contradiction(sym(free(0)(Refl())))
'''


def test_the_group_and_parameter_claims_are_checked():
    Session()._check_source("<group>", "group", CLAIMS)


def never(i):
    return False


HEAD = Variable(True, 0, never)
ONE = Telescope(1, lambda i: HEAD, 0, never)
RECURSIVE = Telescope(1, lambda i: Member(1, 0, 1, lambda j: True, never), 0, never)


@pytest.mark.parametrize("sibling", [
    Telescope(3, lambda i: Through(1, lambda j: i == 2, HEAD), 0, never),
    Telescope(0, lambda i: HEAD, 3, lambda i: i == 2),
    Telescope(1, lambda i: Variable(True, 1, lambda j: True), 0, never),
])
def test_a_sibling_can_rule_out_an_otherwise_positive_parameter(sibling):
    cs = (ONE, RECURSIVE, sibling).__getitem__
    assert group(2, cs) and isinstance(infer(4, never, 2, cs), Yes)
    assert not group(3, cs) and isinstance(decide(3, cs), No)
    assert not parameter(4, never, 3, cs) and isinstance(infer(4, never, 3, cs), No)


def test_a_later_parameter_or_index_type_is_checked_even_for_an_empty_family():
    def unexpected(_):
        raise AssertionError("no constructor should be inspected")

    assert isinstance(decide(0, unexpected), Yes)
    assert isinstance(infer(0, unexpected, 0, unexpected), Yes)
    assert not parameter(4, lambda i: i == 3, 0, unexpected)
    assert isinstance(infer(4, lambda i: i == 3, 0, unexpected), No)
