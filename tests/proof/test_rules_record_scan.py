"""The running machine uses the same field traversal as the checked proof."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_record_scan as record
from pcc.proof.kernel import Context
from pcc.proof.prelude import No, Yes
from pcc.proof.session import CheckError, Session
from pcc.proof.terms import App, Const, Field, Pi, Sort, Var, apps
from tests.proof.test_rules import kernel_with_numbers

CLAIMS = '''
from pcc.proof.prelude import And, Dec, Eq
from pcc.proof.rules_record_scan import Agreement, Compare, Saturated, allowed, decide_fields, necessary, ready, requirements, scan, sufficient
from pcc.proof.runtime import Bool, Nat


def no_partial(record: Bool, p: Nat, n: Nat, m: Nat, h: Eq[ready(record, p, n, m), True]) -> And[
    Eq[record, True], And[Eq[0 < n, True], Eq[p + n, m]]
]:
    return requirements(record, p, n, m, h)


def full(record: Bool, p: Nat, n: Nat, m: Nat, h: Saturated[record, p, n, m]) -> Eq[ready(record, p, n, m), True]:
    return allowed(record, p, n, m, h)


def every_field(p: Nat, n: Nat, eq: Compare, h: Eq[scan(p, n, eq), True], i: Nat, lt: Eq[i < n, True]) -> Eq[eq(p + i)(i), True]:
    return necessary(p, n, eq, h, i, lt)


def all_suffice(p: Nat, n: Nat, eq: Compare, h: Agreement[p, n, eq]) -> Eq[scan(p, n, eq), True]:
    return sufficient(p, n, eq, h)


def decides(p: Nat, n: Nat, eq: Compare) -> Dec[Agreement[p, n, eq]]:
    return decide_fields(p, n, eq)
'''


def test_the_claims_hold():
    Session()._check_source("<field scan>", "field_scan", CLAIMS)


@pytest.mark.parametrize("old, new", [
    ("ok and compare(params + i)(i)", "ok and compare(i)(i)"),
    ("ok and compare(params + i)(i)", "ok and compare(params + i)(0)"),
    ("params + count == supplied", "count == supplied"),
])
def test_wrong_offsets_and_arity_are_refused(old, new):
    text = Path(record.__file__).read_text()
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong field>", "wrong_field", text.replace(old, new))


def test_a_wide_record_checks_every_field_in_order_and_stops_comparing_after_a_mismatch():
    seen = []

    def compare(i):
        return lambda j: seen.append((i, j)) is None and j != 2048

    assert not record.scan(3, 4096, compare)
    assert seen == [(3 + j, j) for j in range(2049)]
    assert isinstance(record.decide_fields(2, 5, lambda i: lambda j: i == 2 + j), Yes)
    assert isinstance(record.decide_fields(2, 5, lambda i: lambda j: j != 4), No)
    assert not record.ready(True, 1, 0, 1)
    assert not record.ready(False, 1, 2, 3)


def test_real_parameterized_record_uses_the_checked_scan_in_both_directions(monkeypatch):
    kernel = kernel_with_numbers()
    a, r = Const("Nat"), Const("Two")
    kernel.add_data("Two", 1, Pi("A", Sort(0), Sort(0)), [
        ("two", Pi("A", Sort(0), Pi("x", Var(0), Pi("y", Var(1), App(r, Var(2)))))),
    ])
    outer = Context()
    ctx = outer.extend("p", kernel.machine(outer).evaluate(App(r, a), ()))
    m, env = kernel.machine(ctx), ctx.env()
    x, y = (App(Field("two", i), Var(0)) for i in range(2))
    built = apps(Const("two"), (a, x, y))
    assert m.quote(kernel.infer(ctx, built), 1) == App(r, a)
    calls = []
    scan = record.scan

    def observe(params, count, compare):
        calls.append((params, count))
        return scan(params, count, compare)

    monkeypatch.setattr(record, "scan", observe)
    p, packed = m.evaluate(Var(0), env), m.evaluate(built, env)
    assert m.conv(p, packed, 1) and m.conv(packed, p, 1)
    assert not m.conv(p, m.evaluate(apps(Const("two"), (a, y, x)), env), 1)
    assert not m.conv(p, m.evaluate(apps(Const("two"), (a, x)), env), 1)
    assert calls == [(1, 2)] * 3
