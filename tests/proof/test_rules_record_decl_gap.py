"""A recursive one-field view and a genuine two-field dependency."""
from __future__ import annotations

import pytest

from pcc.proof import rules_record_decl_gap as gap
from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Context, Kernel, KernelError
from pcc.proof.prelude import Just, Refl
from pcc.proof.recheck import recheck
from pcc.proof.rules_record_check import declaration
from pcc.proof.rules_terms import Var as CoreVar
from pcc.proof.terms import App, Const, Field, Leaf, Pi, Sort, Var


def test_an_identity_reader_does_not_make_a_recursive_family_a_record():
    assert gap.view_checks() == Refl()
    assert isinstance(declaration(0, gap.BASE, gap.valid(), CoreVar(0), gap.ONE, gap.ONE), Just)
    kernel = Kernel()
    r = Const("R")
    kernel.add_data("R", 0, Sort(0), [("roll", Pi("field", r, r))])
    assert not kernel.sig.datas["R"].record
    assert not recheck(certificate_lines(kernel)).checker.families["R"].record
    with pytest.raises(KernelError, match="has no field"):
        kernel.add_function("read", Pi("r", r, r), 1, Leaf(App(Field("roll", 0), Var(0))))


def test_the_first_dependent_projection_is_typed_by_the_preceding_projection():
    kernel = Kernel()
    r = Const("R")
    kernel.add_data("R", 0, Sort(1), [("pack", Pi("A", Sort(0), Pi("x", Var(0), r)))])
    ctx = Context().extend("r", kernel.machine(Context()).evaluate(r, ()))
    a = App(Field("pack", 0), Var(0))
    x = App(Field("pack", 1), Var(0))
    assert kernel.machine(ctx).quote(kernel.infer(ctx, x), 1) == a
    kernel.add_function("value", Pi("r", r, a), 1, Leaf(x))
    assert recheck(certificate_lines(kernel)).checker.families["R"].record
