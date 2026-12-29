"""Check private except* state replacement, including aborted selection."""

import ast
from pathlib import Path

import pytest

from pcc.proof import eqsat_star as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_unbox_is_checked_for_every_initial_state_and_clause_sequence():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("before, after", [
    ("same(original, proposed)", "True"),
    ("slots(later, original, left, pending, choose, merge)",
     "slots(later, original, rest, pending, choose, merge)"),
    ("pending = append(raised, outgoing)", "pending = append(outgoing, raised)"),
])
def test_reordering_or_losing_an_exception_invalidates_the_theorem(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat_star", source.replace(before, after))
    assert error.value.line > source[:source.index("def unbox(")].count("\n")


@pytest.mark.parametrize("before, after", [
    ("member(fields, 1)", "member(fields, 0)"),
    ("snapshot_trace(later, fields, a, d)", "snapshot_trace(later, [a, a, d], a, d)"),
    ("[message, children, display], args, attributes)", "[children, message, display], args, attributes)"),
])
def test_snapshot_swap_or_write_invalidates_stability(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
    assert error.value.line > source[:source.index("def snapshot_stable(")].count("\\n")


def test_group_builder_and_getters_use_the_checked_snapshot_layout():
    root = PROOF.parents[1]
    tree = ast.parse((root / "stdlib/_pcc_exception_groups.py").read_text())
    fields = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    payloads = [ast.unparse(n) for n in fields if ast.unparse(n.func) == "_new_group"]
    assert payloads == ["_new_group(cls, args, (message, items, shown))"]
    owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "BaseExceptionGroup")
    gets = {n.name: [arg.args[1].value for arg in ast.walk(n)
                     if isinstance(arg, ast.Call) and ast.unparse(arg.func) == "_field"]
            for n in owner.body if isinstance(n, ast.FunctionDef)
            and not any(isinstance(d, ast.Attribute) and d.attr == "setter" for d in n.decorator_list)}
    assert gets["message"] == gets["derive"] == [0]
    assert gets["exceptions"] == [1]
    assert set(gets["__repr__"]) == {0, 1, 2}
    runtime = ast.parse((root / "runtime/py/py_exc_objects.py").read_text())
    load = next(n for n in runtime.body if isinstance(n, ast.FunctionDef) and n.name == "py_exc_group_field")
    assert [ast.unparse(n.value) for n in ast.walk(load) if isinstance(n, ast.Return)
            and isinstance(n.value, ast.Call) and ast.unparse(n.value.func) == "py_tuple_get"] == [
        "py_tuple_get(fields, index)"
    ]


def test_selection_does_not_stop_at_an_empty_remainder():
    events = [model.Hit(2, 3, [10]), model.Miss(4), model.Hit(5, 0, [11]), model.Abort(12)]
    choose = lambda index: lambda rest: events[index]
    merge = lambda original: lambda rest: lambda pending: 100 * pending[0] + pending[1]
    for count, ending in [(3, [1011]), (4, [3, 0, 12])]:
        order = list(range(count))
        expected = [0, 1, 2, 1, 1, 3, 2, 4, 5, 1, *ending]
        assert model.boxed(order, model.State(1, 1, []), choose, merge) == expected
        assert model.slots(order, 1, 1, [], choose, merge) == expected
