"""These contrasts compare expressive coverage, with both kernels in agreement."""
from __future__ import annotations

import pytest

from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.prelude import Yes
from pcc.proof.recheck import recheck
from pcc.proof.rules_inductive_ref import view
from pcc.proof.rules_strict import accepts
from pcc.proof.terms import App, Const, Pi, Sort
from tests.proof.kernel_dsl import A as app, C, data
from tests.proof.test_rules import A, V, Z
from tests.proof.test_rules_inductive import classify
from tests.proof.test_rules_record_check import row


def test_a_recursive_field_at_zero_needs_an_indexed_header():
    assert not accepts(view(0, 0, A(V(0), Z())))
    k = Kernel()
    data(k, "N", [], [], [("z", [], [])])
    data(k, "D", [], [("i", C("N"))], [("roll", [("x", app(C("D"), C("z")))], [C("z")])])
    assert k.sig.datas["D"].nindices == 1
    assert not recheck(certificate_lines(k)).checker.families["D"].record


def test_no_fields_does_not_mean_no_occurrence_in_the_result():
    assert isinstance(classify(row(), row()), Yes)
    k = Kernel()
    with pytest.raises(KernelError, match="A occurs in its own index"):
        k.add_families([
            ("A", Sort(0), []),
            ("B", Pi("I", Sort(0), Sort(1)), [("bad", App(Const("B"), Const("A")))]),
        ], 0)
    assert not k.accepted and not k.sig.datas
