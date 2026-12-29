"""A signature is compared with its bound signature once: the theorem, and the runtime that it is about."""

from __future__ import annotations

import ast
from pathlib import Path

from pcc.proof import compared_once as proof
from pcc.proof.session import Session

#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.compared_once import after, bound, compared, same_method
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat


def every_binding(bindings: Nat, same: Bool, projection: Nat, copy: Nat) -> Eq[
        bound(after(bindings, same), same, projection, copy), compared(same, projection, copy)]:
    return same_method(bindings, same, projection, copy)


def a_mark_takes_the_projection(same: Bool, projection: Nat, copy: Nat) -> Eq[bound(True, same, projection, copy), projection]:
    return Refl()


def without_one_it_compares(same: Bool, projection: Nat, copy: Nat) -> Eq[
        bound(False, same, projection, copy), compared(same, projection, copy)]:
    return Refl()


def a_difference_gives_the_copy(projection: Nat, copy: Nat) -> Eq[compared(False, projection, copy), copy]:
    return Refl()
'''


def test_the_theorem():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_mark_is_set_after_a_comparison_that_said_yes_and_nowhere_else():
    runtime = Path(proof.__file__).parents[1] / "runtime/py"
    users = {}
    for path in runtime.glob("*.py"):
        text = path.read_text("utf-8")
        if path.name != "py_abi_constants.py" and "PY_FLAG_TUPLE_BOUND_SIGNATURE" in text:
            for node in ast.parse(text).body:
                if isinstance(node, ast.FunctionDef) and "PY_FLAG_TUPLE_BOUND_SIGNATURE" in ast.unparse(node):
                    users[node.name] = node
    assert sorted(users) == ["_bind_compared_signature", "_bound_signature_prepared_projection"]
    # The comparison leaves at each difference, so its last two statements follow a yes.
    comparison = users["_bound_signature_prepared_projection"]
    mark, answer = comparison.body[-2:]
    assert ast.unparse(mark).startswith("atomic_rmw_i32('or', ") and "PY_FLAG_TUPLE_BOUND_SIGNATURE" in ast.unparse(mark)
    assert ast.unparse(answer) == "return 1"
    others = [node for node in ast.walk(comparison) if isinstance(node, ast.Return) and node is not answer]
    assert others and {ast.unparse(node) for node in others} <= {"return 0", "return -1"}
    # A binding only asks for the mark.
    asked = [node for node in ast.walk(users["_bind_compared_signature"]) if isinstance(node, ast.If)
             and "PY_FLAG_TUPLE_BOUND_SIGNATURE" in ast.unparse(node.test)]
    assert len(asked) == 1 and ast.unparse(asked[0].body[0]) == "return null()"
