"""Each way to a branch takes the branch itself: the theorems, and compiled functions with the pass."""

from __future__ import annotations

import re

import pytest

from pcc.backend.target_objects import emit_indexed_assembly
from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat
from pcc.proof.threaded_join import branch, brought, joined, known, known_not, same_value, same_way_on, threaded


def both_go_on_in_one_place(way: Nat, answers: list[Bool], yes: Nat, no: Nat) -> Eq[
        threaded(way, answers, yes, no), joined(way, answers, yes, no)]:
    return same_way_on(way, answers, yes, no)


def a_phi_gets_the_same(way: Nat, ways: list[Nat], value: Nat) -> Eq[brought(way, ways, value), value]:
    return same_value(way, ways, value)


def a_constant_needs_no_branch(yes: Nat, no: Nat, answer: Bool, settled: Eq[answer, True]) -> Eq[branch(answer, yes, no), yes]:
    return known(yes, no, answer, settled)


def nor_does_the_other_one(yes: Nat, no: Nat, answer: Bool, settled: Eq[answer, False]) -> Eq[branch(answer, yes, no), no]:
    return known_not(yes, no, answer, settled)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


SOURCE = '''
def compared(value):
    if value == 3:
        return "three"
    kept = value
    if value == 4:
        kept = "four"
    return kept


print(compared(3), compared(4), compared("3"))
'''


@pytest.fixture(scope="module")
def kernels(tmp_path_factory):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.type_infer import infer_module

    monkeypatch = pytest.MonkeyPatch()
    found = {}
    try:
        monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
        monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
        source = tmp_path_factory.mktemp("joins") / "joins.py"
        source.write_text(SOURCE, encoding="utf-8")
        for passes in ((), ("mem2reg", "sroa")):
            modules, exports, derived = build_closed_world_context([str(source)], ["joins"])
            typed = infer_module(modules[-1], external_exports=exports, derived_class_map=derived)
            codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
            codegen.module.triple = "x86_64-unknown-linux-gnu"
            codegen.module._direct_indexed_passes = passes
            codegen._generate_initial_module()
            found[bool(passes)] = codegen._direct_indexed_module
        return found
    finally:
        monkeypatch.undo()


def _function(module, name):
    return next(function for function in module.functions if function.name == name)


def test_the_answer_of_a_comparison_is_not_joined(kernels):
    """int.eq.done has nothing but the branch: no way goes there any more."""
    blocks = {passes: list(_function(module, "user_joins_compared").indexed_kernel.block_names)
              for passes, module in kernels.items()}
    assert sum(name.startswith("int.eq.done") for name in blocks[False]) == 2
    assert sum(name.startswith("int.eq.done") for name in blocks[True]) == 0


def test_the_machine_code_makes_no_bit_of_it(kernels):
    text = {passes: emit_indexed_assembly(module) for passes, module in kernels.items()}
    count = {passes: len(re.findall(r"\bset(?:n?e)\b", assembly)) for passes, assembly in text.items()}
    assert count[True] < count[False]
