"""Check the exact operand order offered to the borrowed vector ABI."""

import ast
from pathlib import Path

import pytest

from pcc.proof import selected_binary as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)
RUNTIME = PROOF.parents[1] / "runtime/py/py_class_special.py"


def test_checked_order_is_the_one_consumed_by_the_binder():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    tree = ast.parse(RUNTIME.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
              and n.name == "_binary_function_slots")
    stores = [n.value for n in fn.body if isinstance(n, ast.Expr)
              and isinstance(n.value, ast.Call) and ast.unparse(n.value.func) == "store_ptr"]
    assert [ast.unparse(call.args[0]) for call in stores] == ["sources", "sources"]
    assert [ast.unparse(call.args[1]) for call in stores] == ["0", "C_POINTER_SIZE"]
    roles = {"ptr_add(slots, receiver_index * C_POINTER_SIZE)": 0,
             "ptr_add(slots, argument_index * C_POINTER_SIZE)": 1}
    assert model.accepts([roles[ast.unparse(call.args[2])] for call in stores])
    calls = [ast.unparse(n) for n in ast.walk(fn) if isinstance(n, ast.Call)
             and ast.unparse(n.func) == "py_obj_call_vector_borrowed_roots"]
    assert calls == ["py_obj_call_vector_borrowed_roots(method, null(), sources, 2, candidate, 0)"]


@pytest.mark.parametrize("before, after", [
    ("same(order, [0, 1])", "True"),
    ("receiver if i == 0 else other", "other if i == 0 else receiver"),
    ("return packed(binds, receiver, other, extra)", "return [receiver, other]"),
    ("*using_slots(order, rest)", "*original([])"),
])
def test_a_different_call_plan_is_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
    assert error.value.line > source[:source.index("def same_inputs(")].count("\n")


def test_declining_advances_to_the_reflected_call_but_a_failure_stops():
    attempts = [
        model.Selected(8, 1, 2, True, []),
        model.Selected(9, 2, 1, True, []),
        model.Selected(10, 5, 5, True, [7]),
    ]
    observed = []

    def call(fn):
        def invoke(args):
            observed.append((fn, args))
            return model.Declined() if fn == 8 else model.Failed(11)
        return invoke

    plan = model.using_slots([0, 1], attempts)
    assert plan == [(8, [1, 2]), (9, [2, 1]), (10, [5, 5, 7])]
    assert model.trace(plan, call) == [(8, model.Declined()), (9, model.Failed(11))]
    assert observed == plan[:2]
