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
    ("chosen == op and accepts(order)", "accepts(order)"),
    ("[chosen, storage(left), right]", "[chosen, left, right]"),
    ("invoke(0)([chosen, left, right])", "invoke(0)([chosen, right, left])"),
    ("invoke(1)([chosen, storage(left), right])", "invoke(0)([chosen, storage(left), right])"),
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


@pytest.mark.parametrize("wrapper, operator, tag, name", [
    ("py_obj_add_list_rhs", "py_obj_add", "PY_TYPE_LIST", "__add__"),
    ("py_obj_or_set_rhs", "py_obj_or", "PY_TYPE_SET", "__or__"),
])
def test_container_wrappers_invoke_exactly_one_operator_with_the_proved_inputs(
        wrapper, operator, tag, name):
    tree = ast.parse(RUNTIME.with_name("py_class_members.py").read_text())
    fn = next(f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == wrapper)
    assert [ast.unparse(stmt) for stmt in fn.body] == [
        f"storage = _inherited_binary_storage(receiver, other, {tag}, cstr('{name}'))",
        f"if ptr_is_null(storage) != 0:\n    return {operator}(receiver, other)",
        f"return {operator}(storage, other)",
    ]


def test_container_error_is_final_and_does_not_retry_the_operator():
    calls = []

    def invoke(path):
        def apply(args):
            calls.append((path, args))
            return model.Failed(42)
        return apply

    for selected in (False, True):
        result = model.guarded_container(1, selected, [7, 7], lambda slot: slot + 1, invoke)
        assert result == model.Failed(42)
    assert calls == [(0, [1, 7, 7]), (1, [1, 8, 7])]
