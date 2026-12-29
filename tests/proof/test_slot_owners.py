"""The moves and copies between two stack cells that compiled code makes, against the runtime's and the proof."""

from __future__ import annotations

import ast
from pathlib import Path

from pcc.proof import slot_owners as proof
from pcc.proof.session import Session

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.slot_owners import Cells, copy_keeps, counted, held, move_keeps, runtime_copy, runtime_move, same_copy, same_move
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def the_runtime_moves_as_two_stores(destination: Nat, source: Nat, empty: Eq[destination, 0]) -> Eq[
        runtime_move(destination, source), Cells(0, source, 0)]:
    return same_move(destination, source, empty)


def the_runtime_copies_as_one_store(destination: Nat, source: Nat, empty: Eq[destination, 0]) -> Eq[
        runtime_copy(destination, source), Cells(0, source, source)]:
    return same_copy(destination, source, empty)


def a_move_keeps_the_owners(object: Nat, source: Nat) -> Eq[held(object, Cells(0, source, 0)), held(object, Cells(0, 0, source))]:
    return move_keeps(object, source)


def a_copy_adds_the_one_that_it_counts(object: Nat, source: Nat, references: Nat, others: Nat, real: Eq[0 == object, False],
        before: Eq[references, others + held(object, Cells(0, 0, source))]) -> Eq[
        counted(object, references, source), others + held(object, Cells(0, source, source))]:
    return copy_keeps(object, source, references, others, real, before)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _lone_branch(name):
    """What the runtime's ``name`` does in a process of one collector, without a log."""
    runtime = Path(proof.__file__).parents[1] / "runtime/py/py_obj.py"
    function = next(node for node in ast.parse(runtime.read_text("utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == name)
    branch = [node for node in function.body if isinstance(node, ast.If)
              and "pcc_gc_config_initialized" in ast.unparse(node.test)]
    assert len(branch) == 1
    return [ast.unparse(statement) for statement in branch[0].body]


def test_the_runtime_is_as_modelled():
    refuse = "if ptr_is_null(load_ptr(destination, 0)) == 0:\n    return -4"
    assert _lone_branch("pcc_gc_root_move") == [
        refuse, "store_ptr(destination, 0, load_ptr(source, 0))", "store_ptr(source, 0, null())", "return 0"]
    assert _lone_branch("pcc_gc_root_copy_local") == [
        refuse, "value = load_ptr(source, 0)",
        "if is_tagged_int(value) == 0 and ptr_is_null(value) == 0:\n    py_incref(value)",
        "store_ptr(destination, 0, value)", "return 0"]
    assert proof.runtime_move(0, 7) == proof.Cells(0, 7, 0) and proof.runtime_move(3, 7) == proof.Cells(4, 3, 7)
