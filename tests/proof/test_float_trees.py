"""The value of an expression over floats: the code generator against the proof."""

from __future__ import annotations

from pathlib import Path
import random
import types

import pytest

from pcc.frontends.python.codegen import float_tree_lowering as lowering
from pcc.frontends.python.py_ast import BinOp, DynType, FloatLit, FloatType, IntLit, IntType, Name
from pcc.proof import extract_float_trees, float_trees
from pcc.proof.session import Session
from pcc.proof.ways import Unsupported

#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.float_trees import Float, Held, Is, OfFloats, Tree, kind, number, the_tree_is_the_value, value
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat


def the_same(
    tree: Tree, place: Fn[Nat, Held], allowed: Fn[Nat, Bool], real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]], bits: Nat,
    a_float: Eq[kind(tree, allowed), OfFloats()], has: Eq[number(tree, place, allowed, real, zero, does), Is(bits)],
) -> Eq[value(tree, place, real, zero, does), Float(bits)]:
    return the_tree_is_the_value(tree, place, allowed, real, zero, does, bits, a_float, has)
'''
SPAN = None
NAMES = "abcd"


def test_the_functions_are_those_that_the_proof_speaks_of():
    extract_float_trees.validate()


def test_another_function_is_refused(tmp_path):
    text = (Path(extract_float_trees.CODEGEN) / extract_float_trees.FILE).read_text("utf-8")
    old = 'return builder.fsub(left, right, '
    assert text.count(old) == 1
    (tmp_path / extract_float_trees.FILE).write_text(text.replace(old, 'return builder.fsub(right, left, '), "utf-8")
    with pytest.raises(Unsupported):
        extract_float_trees.validate(str(tmp_path))


def test_the_theorem():
    Session()._check_source("<claims>", "claims", CLAIMS)


def expression(rng, depth):
    """An expression as the code generator and as the proof have it."""
    if depth == 0 or rng.random() < 0.3:
        pick = rng.randrange(4)
        if pick == 0:
            return FloatLit(SPAN, FloatType("float"), 1.5), float_trees.Literal(0)
        if pick == 1:
            return IntLit(SPAN, IntType("int"), 3), float_trees.Whole(3)
        name = rng.randrange(len(NAMES))
        return Name(SPAN, DynType("dyn"), NAMES[name]), float_trees.Place(name)
    op = rng.choice("+-*/")
    left, first = expression(rng, depth - 1)
    right, second = expression(rng, depth - 1)
    return BinOp(SPAN, DynType("dyn"), op, left, right), float_trees.Operation(op == "/", ord(op), first, second)


def test_the_kinds_are_those_of_the_code_generator():
    host = types.SimpleNamespace(_slot_call_in_place_operand=lambda expr: True)
    kinds = {
        lowering._REFUSED: float_trees.Refused, lowering._INT: float_trees.OfInts, lowering._FLOAT: float_trees.OfFloats,
        lowering._LEAF: float_trees.Either,
    }
    rng, seen = random.Random(7), set()
    for _ in range(4000):
        expr, tree = expression(rng, 3)
        leaves = {}
        found = lowering._tree_kind(host, expr, leaves)
        if found == lowering._REFUSED:
            continue  # It can refuse more than it has to: with one wish for each place, whatever the others want.
        as_well = [leaves.get(name, (None, False))[1] for name in NAMES]
        # A place by itself is asked for again by what stands around it.
        expected = float_trees.kind(tree, lambda name: as_well[name])
        assert type(expected) is kinds[found], (expr, leaves)
        seen.add(found)
    assert seen == {lowering._INT, lowering._FLOAT, lowering._LEAF}
