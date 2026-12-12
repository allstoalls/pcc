"""How one collector's death cascade runs in pcc_dealloc_with_trash.

Nested deaths up to the inline depth are torn down at once, depth first
(CPython's trashcan allowance and __del__ order), and only the outermost
death drains the trash queue. Past that depth a death whose type can be
deferred is queued instead, which bounds the C stack; one that cannot be,
or that the queue refuses, is torn down inline. With one collector no
cascade touches the shared active-cascade word: counting it cost two
acq_rel adds on one line all carriers share, and only the removed GC4
zpage recycling read it.
"""
import ast
from pathlib import Path
import types

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_obj_dealloc.py"


def run(depth=0, nested=False, defers=False, enqueues=True):
    words = {"pcc_dealloc_depth": depth}
    events = []
    tree = ast.parse(RUNTIME.read_text())
    node = next(node for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == "pcc_dealloc_with_trash")
    node.decorator_list = []

    def rmw(op, name, offset, value, order):
        raise AssertionError("a cascade touched the shared word " + name)

    def dispatch(o, tag):
        events.append(("dispatch", o, words["pcc_dealloc_depth"]))
        if nested and o == "outer":
            namespace["pcc_dealloc_with_trash"]("inner", tag)

    def enqueue(o, tag):
        events.append(("enqueue", o))
        return enqueues

    namespace = {
        "global_addr": lambda name: name,
        "load_i32": lambda name, offset: words[name],
        "store_i32": lambda name, offset, value: words.__setitem__(name, value),
        "atomic_rmw_i64": rmw,
        "_dealloc_should_defer": lambda tag: defers,
        "_trash_enqueue": enqueue,
        "_dealloc_dispatch": dispatch,
        "_trash_drain": lambda: events.append(("drain",)),
    }
    code = compile(ast.Module([node], type_ignores=[]), str(RUNTIME), "exec")
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            namespace[const.co_name] = types.FunctionType(const, namespace)
    namespace["pcc_dealloc_with_trash"]("outer", 7)
    assert words["pcc_dealloc_depth"] == depth
    return events


def test_nested_deaths_run_inline_and_the_outermost_drains_once():
    assert run(nested=True, defers=True) == [
        ("dispatch", "outer", 1), ("dispatch", "inner", 2), ("drain",)]


def test_a_death_inside_a_cascade_leaves_the_drain_to_the_outermost():
    assert run(depth=3, defers=True) == [("dispatch", "outer", 4)]


def test_a_deferrable_death_past_the_inline_depth_is_queued():
    assert run(depth=48, defers=True) == [("dispatch", "outer", 49)]
    assert run(depth=49, defers=True) == [("enqueue", "outer")]


def test_a_death_past_the_inline_depth_runs_inline_when_it_cannot_be_queued():
    assert run(depth=49, defers=False) == [("dispatch", "outer", 50)]
    assert run(depth=49, defers=True, enqueues=False) == [
        ("enqueue", "outer"), ("dispatch", "outer", 50)]
