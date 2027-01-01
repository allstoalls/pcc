"""Use the same family binder in the core and in actual declarations."""
from __future__ import annotations

import pytest

from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.prelude import No
from pcc.proof.recheck import recheck
from pcc.proof.terms import Const, Pi, Sort
from tests.proof.test_rules import P, V
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_record_declaration import classify


def test_inductive_admission_separates_two_non_records():
    assert isinstance(classify(row(), 0, row(V(0))), No)
    assert isinstance(classify(row(), 0, row(P(V(0), V(1)))), No)

    k = Kernel()
    d = Const("D")
    with pytest.raises(KernelError, match="bad: D occurs negatively"):
        k.add_data("D", 0, Sort(0), [("bad", Pi("f", Pi("x", d, d), d))])
    assert "D" not in k.sig.datas and "bad" not in k.sig.constructors

    k.add_data("D", 0, Sort(0), [("roll", Pi("x", d, d))])
    assert k.sig.datas["D"].constructors == ("roll",)
    assert not k.sig.datas["D"].record
    assert not recheck(certificate_lines(k)).checker.families["D"].record
