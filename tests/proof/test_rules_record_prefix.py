"""Parameters, universe specialization and earlier projections of a record."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_record_prefix as prefix
from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Context, KernelError
from pcc.proof.machine import Machine
from pcc.proof.recheck import recheck
from pcc.proof.session import CheckError, Session
from pcc.proof.terms import App, Const, Field, Leaf, Pi, Sort, Var, apps, level_add, level_parameter
from tests.proof.test_rules import kernel_with_numbers

CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.rules_record_prefix import Selected, exact, independent, projection, selected
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type


def computed[u: Level, S: Type[u], A: Type[u], B: Type[u]](
    step: Fn[S, A, S], domain: Fn[S, B], start: S, p: Nat, params: Fn[Nat, A], i: Nat, fields: Fn[Nat, A],
) -> Selected[S, A, B, step, domain, start, p, params, i, fields, projection(step, domain, start, p, params, i, fields)]:
    return selected(step, domain, start, p, params, i, fields)


def unique[u: Level, S: Type[u], A: Type[u], B: Type[u]](
    step: Fn[S, A, S], domain: Fn[S, B], start: S, p: Nat, params: Fn[Nat, A], i: Nat, fields: Fn[Nat, A],
    b: B, h: Selected[S, A, B, step, domain, start, p, params, i, fields, b],
) -> Eq[b, projection(step, domain, start, p, params, i, fields)]:
    return exact(step, domain, start, p, params, i, fields, b, h)


def no_later_fields[u: Level, S: Type[u], A: Type[u], B: Type[u]](
    step: Fn[S, A, S], domain: Fn[S, B], start: S, p: Nat, params: Fn[Nat, A], i: Nat, x: Fn[Nat, A], y: Fn[Nat, A],
    same: Pi[Nat, lambda j: Fn[Eq[j < i, True], Eq[x(j), y(j)]]],
) -> Eq[projection(step, domain, start, p, params, i, x), projection(step, domain, start, p, params, i, y)]:
    return independent(step, domain, start, p, params, i, x, y, same)
'''


def test_the_claims_hold():
    Session()._check_source("<projection>", "projection", CLAIMS)


@pytest.mark.parametrize("old, new", [
    ("advance(step, start, p, params)", "advance(step, start, p, fields)"),
    ("advance(step, after_params, i, fields)", "advance(step, after_params, suc(i), fields)"),
    ("rest = step(rest)(values(j))", "rest = step(rest)(values(0))"),
])
def test_wrong_binders_are_refused(old, new):
    text = Path(prefix.__file__).read_text()
    assert old in text
    with pytest.raises(CheckError):
        Session()._check_source("<bad binder>", "bad_binder", text.replace(old, new, 1))


def dependent_record():
    kernel = kernel_with_numbers()
    u = level_parameter(0)

    def params(body):
        return Pi("A", Sort(0), Pi("P", Pi("a", Var(0), Sort(u)), body))

    result = apps(Const("R", (u,)), (Var(5), Var(4)))
    second = App(Var(1), Var(0))
    fields = Pi("x", Var(1), Pi("y", second, Pi("T", Sort(u), Pi("value", Var(0), result))))
    kernel.add_data("R", 2, params(Sort(level_add(u, 1))), [("pack", params(fields))], nlevels=1)
    return kernel


def test_kernel_instantiates_parameters_then_exactly_the_earlier_fields(monkeypatch):
    kernel = dependent_record()
    nat = Const("Nat")
    family = Pi("n", nat, Sort(1))
    r = apps(Const("R", (1,)), (nat, Var(0)))
    ctx = Context().extend("F", kernel.machine(Context()).evaluate(family, ()))
    ctx = ctx.extend("r", kernel.machine(ctx).evaluate(r, ctx.env()))
    seen = []
    original = Machine.field

    def trace(self, field, subject):
        seen.append(field.index)
        return original(self, field, subject)

    monkeypatch.setattr(Machine, "field", trace)
    terms = [App(Field("pack", i), Var(0)) for i in range(4)]
    expected = (nat, App(Var(1), terms[0]), Sort(1), terms[2])
    for index, (term, wanted) in enumerate(zip(terms, expected)):
        seen.clear()
        actual = kernel.infer(ctx, term)
        assert seen == list(range(index))
        assert kernel.machine(ctx).quote(actual, ctx.size) == wanted
        kernel.add_function(f"read{index}", Pi("F", family, Pi("r", r, wanted)), 2, Leaf(term))
    assert recheck(certificate_lines(kernel)).checker.families["R"].record
    for i in (-1, 4):
        with pytest.raises(KernelError, match="has no field"):
            kernel.infer(ctx, App(Field("pack", i), Var(0)))
    with pytest.raises(KernelError, match="is read as"):
        kernel.infer(ctx, App(Field("pack", 0), Const("zero")))
