"""Empty, nullary, functional and dependent constructor lists."""
from __future__ import annotations

import pytest

from pcc.proof import rules_inductive_family as family
from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.prelude import Just, Nil, No, Nothing, Yes
from pcc.proof.recheck import recheck
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.kernel_dsl import A as app, C, TYPE, V as var, data, fn
from tests.proof.test_rules import A, N, P, S, V, Z
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Both, Cons, Dec, Empty, Maybe, Nil, Pair, Refl, Tt, sym
from pcc.proof.rules_fits import Small
from pcc.proof.rules_inductive import any_run
from pcc.proof.rules_inductive_family import Constructors, Family, Typed, decide, form, height
from pcc.proof.rules_normal import NeVar, NfNeutral, NfProd, Normal, Tower
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_reduction import Stay
from pcc.proof.rules_terms import Prod, Term, Var
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def type_checked(fuel: Nat, outer: Terms, d: Valid[outer], ps: Terms, level: Nat, cs: Constructors) -> Maybe[Typed[outer, ps, level, cs]]:
    return form(fuel, outer, d, ps, level, cs)


def all_constructors[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, ps: Terms, level: Nat, cs: Constructors,
    d: Typed[outer, ps, level, cs], ok: Small[height(outer, ps, level, cs, d), n],
) -> Dec[Family[outer, ps, level, cs]]:
    return decide(n, low, tower, outer, ps, level, cs, d, ok)


def bad_normal() -> Normal[Prod(Var(0), Var(1))]:
    return NfProd(NfNeutral(NeVar()), NfNeutral(NeVar()))


def bad_second(rest: Constructors, h: Family[Nil(), Nil(), 0, Cons(Nil(), Cons(Cons(Prod(Var(0), Var(1)), Nil()), rest))]) -> Empty:
    match h:
        case Both(_, Both(Both(_, fields), _)):
            t = Prod(Var(0), Var(1))
            nf = bad_normal()
            match any_run(0, 0, Cons(t, Nil()), Both(Pair(t, Both(Stay(), nf)), Tt()), 0, fields(0)(Refl())):
                case Both(domains, _):
                    return contradiction(sym(domains(0)(Refl())))
'''


def test_decision_and_refutation_for_an_arbitrary_tail_are_checked():
    Session()._check_source("<family>", "family", CLAIMS)


def classify(ps, *cs):
    rows = row(*cs)
    d = family.form(5, Nil(), Empty_(), ps, 0, rows)
    assert isinstance(d, Just)
    inputs = Nil(), ps, 0, rows, d.value
    n = family.height(*inputs)
    return family.decide(n, None, tower_at(n), *inputs, small_same(n))


def test_empty_family_and_nullary_constructor_still_need_a_header():
    assert isinstance(classify(row()), Yes)
    assert isinstance(classify(row(), row()), Yes)
    assert family.form(5, Nil(), Empty_(), row(Z()), 0, row()) == Nothing()
    assert family.form(5, Nil(), Empty_(), row(), 0, row(row(), row(S(0)))) == Nothing()
    # A field of one constructor cannot supply a variable to the next.
    assert family.form(5, Nil(), Empty_(), row(), 0, row(row(N()), row(V(1)))) == Nothing()


def test_one_shared_parameter_and_three_constructors():
    cs = (row(), row(V(0), A(V(2), V(1))), row(P(V(0), A(V(2), V(1)))))
    assert isinstance(classify(row(S(0)), *cs), Yes)
    k = Kernel()
    ref = app(C("Tree"), var("A"))
    data(k, "Tree", [("A", TYPE)], [], [
        ("leaf", [], []), ("step", [("x", var("A")), ("tree", ref)], []),
        ("branch", [("children", fn(var("A"), ref))], []),
    ])
    assert k.sig.datas["Tree"].positive == (False,)
    assert recheck(certificate_lines(k)).checker.families["Tree"].positive == [False]


@pytest.mark.parametrize("position", [0, 1, 2])
def test_a_negative_field_anywhere_refutes_the_declaration(position):
    cs = [row(), row(V(0))]
    cs.insert(position, row(P(V(0), V(1))))
    assert isinstance(classify(row(), *cs), No)
    k = Kernel()
    ref = C("D")
    cases = [("start", [], []), ("roll", [("x", ref)], [])]
    cases.insert(position, ("bad", [("f", fn(ref, ref))], []))
    with pytest.raises(KernelError, match="occurs negatively"):
        data(k, "D", [], [], cases)
    assert not k.accepted and not k.sig.datas and not k.sig.constructors
