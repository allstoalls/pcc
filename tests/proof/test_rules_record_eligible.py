"""Recognition of records among already checked family declarations."""
from __future__ import annotations

from itertools import product
from pathlib import Path

import pytest

from pcc.proof import rules_record_eligible as rules
from pcc.proof.certificate import certificate_lines
from pcc.proof.prelude import No, Yes
from pcc.proof.recheck import recheck
from pcc.proof.session import CheckError, Session
from pcc.proof.terms import App, Const, Lam, Pi, Sort, Var
from tests.proof.test_rules import kernel_with_numbers

CLAIMS = '''
from pcc.proof.prelude import And, Dec, Empty, Eq
from pcc.proof.rules_record_eligible import Eligible, Occurs, complete, decide, eligible, recursive_field_is_refused, sound
from pcc.proof.runtime import Fn, Nat, Pi


def only_records(g: Nat, i: Nat, c: Nat, p: Nat, n: Nat, hit: Occurs, ok: Eq[eligible(g, i, c, p, n, hit), True]) -> And[
    And[Eq[g, 1], And[Eq[i, 0], Eq[c, 1]]], And[Eq[0 < n, True], Pi[Nat, lambda j: Fn[Eq[j < p + n, True], Eq[hit(j), False]]]]
]:
    return sound(g, i, c, p, n, hit, ok)


def every_record(g: Nat, i: Nat, c: Nat, p: Nat, n: Nat, hit: Occurs, h: Eligible[g, i, c, p, n, hit]) -> Eq[
    eligible(g, i, c, p, n, hit), True
]:
    return complete(g, i, c, p, n, hit, h)


def answer(g: Nat, i: Nat, c: Nat, p: Nat, n: Nat, hit: Occurs) -> Dec[Eligible[g, i, c, p, n, hit]]:
    return decide(g, i, c, p, n, hit)


def recursive(h: Eligible[1, 0, 1, 0, 1, lambda j: True]) -> Empty:
    return recursive_field_is_refused(h)
'''


def test_the_claims_hold():
    Session()._check_source("<eligibility>", "eligibility", CLAIMS)


@pytest.mark.parametrize("old, new", [
    ("families == 1 and", "families == 2 and"),
    ("indices == 0 and", "indices == 1 and"),
    ("constructors == 1)", "constructors == 2)"),
    ("0 < fields and", "0 <= fields and"),
    ("clear(params + fields, occurs)", "clear(fields, occurs)"),
    ("not occurs(j)", "False"),
])
def test_wrong_qualification_is_rejected(old, new):
    text = Path(rules.__file__).read_text()
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong eligibility>", "wrong_eligibility", text.replace(old, new))


def test_all_small_headers_and_every_self_reference_position():
    for g, i, c, p, n in product(range(1, 3), range(2), range(3), range(3), range(4)):
        for bits in product((False, True), repeat=p + n):
            ok = (g, i, c) == (1, 0, 1) and n > 0 and not any(bits)
            assert rules.eligible(g, i, c, p, n, bits.__getitem__) == ok
            assert isinstance(rules.decide(g, i, c, p, n, bits.__getitem__), Yes if ok else No)


def test_kernel_passes_only_normalized_domains_and_includes_parameters(monkeypatch):
    kernel = kernel_with_numbers()
    seen = []
    eligible = rules.eligible

    def trace(g, i, c, p, n, occurs):
        seen.append((g, i, c, p, n, tuple(occurs(j) for j in range(p + n))))
        return eligible(g, i, c, p, n, occurs)

    monkeypatch.setattr(rules, "eligible", trace)
    kernel.add_data("Box", 1, Pi("T", Sort(0), Sort(0)), [
        ("box", Pi("T", Sort(0), Pi("x", Var(0), App(Const("Box"), Var(1))))),
    ])
    # Reduction removes the occurrence in the first declaration, but
    # the next two have a real occurrence under a type constructor or Pi.
    for name, domain in (
        ("Gone", App(Lam("T", Sort(0), Const("Nat")), Const("Gone"))),
        ("Nested", App(Const("Box"), Const("Nested"))),
        ("Under", Pi("x", Const("Nat"), Const("Under"))),
    ):
        kernel.add_data(name, 0, Sort(0), [("mk" + name, Pi("x", domain, Const(name)))])
    assert seen == [(1, 0, 1, 1, 1, (False, False)), (1, 0, 1, 0, 1, (False,)),
                    (1, 0, 1, 0, 1, (True,)), (1, 0, 1, 0, 1, (True,))]
    checker = recheck(certificate_lines(kernel)).checker
    for name in ("Box", "Gone", "Nested", "Under"):
        assert checker.families[name].record == kernel.sig.datas[name].record == (name in ("Box", "Gone"))
