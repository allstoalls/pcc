"""Write the runtime's walk over a dict's slots as checked definitions.

``python -m pcc.proof.extract_dict_slots`` reads the dict case of
``pcc_gc_visit_object_slots_slice`` and prints ``pcc/proof/dict_slots_source.py``.
A test repeats this, so the source cannot change without its proof being
checked against the new text.

It is ``pcc.proof.extract_counted``, and is trusted like it, with two more
operations: ``n >> 1`` and ``n & 1`` of a position are ``half`` and ``odd``.
The function that it writes is the two parts of the source that are about a
dict, one after the other: the number of positions, and the loop over them.
What the source does before and after, for every kind of object, is the test of
the tag, and the two words of ``state_out`` that say where the walk stopped.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract import RUNTIME, Module, Unsupported
from pcc.proof.extract_counted import Counted

FILE = "freestanding_gc_object_slots.py"
FUNCTION = "pcc_gc_visit_object_slots_slice"
TAG = "tag == abi_constant('object.type.dict')"
HEADER = '''"""The runtime's walk over the slots of a dict, translated from its source.

Written by ``python -m pcc.proof.extract_dict_slots``. Do not edit: change
``{file}`` and write it again.
"""
from __future__ import annotations

from pcc.proof.dict_positions import half, odd
from pcc.proof.integer import int_add, int_eq, int_lt, int_mul
from pcc.proof.memory import Done, Memory, Out, Ptr, Unfinished, World, bind, is_null, item, load_i64, load_ptr
from pcc.proof.prelude import And, Both, Tt, Unit
from pcc.proof.runtime import Fn, Int, Nat, nonneg


'''


class Walk(Counted):
    given = "w"
    declared = "w: World"

    def binary(self, node, env, kind, then):
        name = {ast.RShift: "half", ast.BitAnd: "odd"}.get(type(node.op))
        if name:
            if kind != "Int" or self.literal(node.right) != 1:
                raise Unsupported(node, "this operation on the bits of a number")
            return self.value(node.left, env, kind, lambda n: then(f"{name}({n})"))
        return super().binary(node, env, kind, then)


def branch(function, test):
    """The body of the one ``if`` with this test."""
    found = [node.body for node in ast.walk(function) if isinstance(node, ast.If) and ast.unparse(node.test) == test]
    if len(found) != 1:
        raise Unsupported(function, f"{len(found)} tests {test}")
    return found[0]


def dict_walk(function):
    """The count of a dict's positions and the loop over them, as a function."""
    count, family = branch(function, TAG)
    if ast.unparse(count.targets[0]) != "total" or ast.unparse(family.targets[0]) != "family":
        raise Unsupported(count, "the positions of a dict")
    (loop,) = branch(function, f"family == {family.value.value}")
    (one,) = ast.parse(
        "def visit_dict_slots(o, cursor: i64, limit: i64, visitor, context) -> pair:\n"
        f"    total: i64 = {ast.unparse(count.value)}\n    examined: i64 = 0\n    return (cursor, examined)"
    ).body
    one.body.insert(2, loop)
    return one


def translate(root=RUNTIME):
    module = Module()
    found = module.parse(os.path.join(root, FILE))
    Walk(module, dict_walk(found[FUNCTION])).write()
    return HEADER.format(file=FILE) + "\n\n".join(module.lines)


if __name__ == "__main__":
    sys.stdout.write(translate())
