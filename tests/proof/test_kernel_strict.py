"""The live checker consumes the checked decisions. Replay uses its own rules."""
from __future__ import annotations

import pytest

from pcc.proof import rules_strict, rules_strict_group
from pcc.proof.certificate import HEADER, certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.recheck import Rejected, recheck
from pcc.proof.terms import App, Const, Pi, Sort, Var
from tests.proof.shadow import Disagreement
from tests.proof.kernel_dsl import A, C, L, TYPE, V, data, fn


def test_admission_and_permission_depend_on_the_decisions(monkeypatch):
    k = Kernel()
    with monkeypatch.context() as patch:
        patch.setattr(rules_strict_group, "constructor", lambda c: False)
        # Forcing a false refusal must split the two independent verdicts.
        with pytest.raises(Disagreement, match="recheck: accepted"):
            data(k, "D", [], [], [("roll", [("x", C("D"))], [])])
        assert not k.accepted and not k.sig.datas
    k = Kernel()
    data(k, "D", [], [], [("roll", [("x", C("D"))], [])])

    monkeypatch.setattr(rules_strict_group, "parameter", lambda m, later, n, cs: False)
    data(k, "Box", [("A", TYPE)], [], [("box", [("x", V("A"))], [])])
    assert k.sig.datas["Box"].positive == (False,)
    assert recheck(certificate_lines(k)).checker.families["Box"].positive == [True]


def test_replay_independently_rejects_the_original_negative_declaration():
    with pytest.raises(Rejected, match="not strictly positive"):
        recheck([HEADER, "s 0", "c D", "p 1 1", "p 2 1", "data D 0 0 0 bad 3", "end 1"])


@pytest.mark.parametrize("in_field", [False, True])
def test_sibling_in_recursive_or_result_index_rolls_back_the_group(in_field):
    k = Kernel()
    sibling = App(Const("B"), Const("A"))
    result = Pi("X", Sort(0), Pi("x", sibling, App(Const("B"), Var(1)))) if in_field else sibling
    with pytest.raises(KernelError, match="A occurs in its own index"):
        k.add_families([
            ("A", Sort(0), [("start", Const("A"))]),
            ("B", Pi("I", Sort(0), Sort(1)), [("bad", result)]),
        ], 0)
    assert not k.accepted and not k.sig.datas and not k.sig.constructors


def test_later_parameters_later_indices_and_result_indices():
    k = Kernel()
    data(k, "Pair", [("A", TYPE), ("x", V("A"))], [], [])
    data(k, "At", [("A", TYPE)], [("x", V("A"))], [])
    k.add_data("Tag", 1, Pi("A", Sort(0), Pi("X", Sort(0), Sort(1))), [
        ("tag", Pi("A", Sort(0), App(App(Const("Tag"), Var(0)), Var(0)))),
    ])
    replay = recheck(certificate_lines(k)).checker
    for name, expected in [("Pair", (False, True)), ("At", (False,)), ("Tag", (False,))]:
        assert tuple(replay.families[name].positive) == k.sig.datas[name].positive == expected


def test_a_higher_order_slot_is_opened_at_fresh_variables(monkeypatch):
    k = Kernel()
    data(k, "N", [], [], [("z", [], [])])
    data(k, "Fam", [("F", fn(C("N"), TYPE))], [], [("pack", [("x", A(V("F"), C("z")))], [])])
    seen = []
    original = rules_strict.accepts

    def trace(v):
        seen.append(v)
        return original(v)

    monkeypatch.setattr(rules_strict, "accepts", trace)
    for domain in (fn(C("D"), C("N")), fn(fn(C("D"), C("N")), C("N"))):
        with pytest.raises(KernelError, match="does not occur strictly positively"):
            data(k, "D", [], [], [("roll", [("x", A(C("Fam"), L("n", C("N"), domain)))], [])])
    data(k, "D", [], [], [("roll", [("x", A(C("Fam"), L("n", C("N"), fn(C("N"), C("D")))))], [])])
    assert any(isinstance(v, rules_strict.Argument) and v.count == 1 for v in seen)
    assert any(isinstance(v, rules_strict.Through) for v in seen)
    assert not recheck(certificate_lines(k)).checker.families["D"].record


def test_occurrences_erased_by_reduction_do_not_disqualify_a_field():
    k = Kernel()
    data(k, "N", [], [], [])
    erased = A(L("X", TYPE, C("N")), C("D"))
    data(k, "D", [], [], [("mk", [("f", fn(erased, C("N")))], [])])
    assert k.sig.datas["D"].record
    assert recheck(certificate_lines(k)).checker.families["D"].record
