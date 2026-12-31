"""The check of the native stack that the runtime's own recursion makes.

py_recursion_runtime.py's functions run here on a modelled stack; the native
fixture deep_nesting.py runs them on a real one."""

import ast
from pathlib import Path

import pytest


RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_recursion_runtime.py"
FUNCTIONS = {"_stack_floor", "_append", "_raise_overflow", "py_stack_exhausted", "_entry_refused",
             "py_recursion_entry_limit_publish"}
CONSTANTS = {"_UNCHECKED_DEPTH", "_STACK_SPARE", "_STATE_TOP", "_STATE_DEPTH", "_STATE_FLOOR"}
MEGABYTE = 1 << 20
LOW = 1 << 32


class Block(dict):
    """Some bytes of the stack, or one global."""


class Machine:
    """A thread whose stack goes from ``low`` to ``high`` and is used down to ``here``."""

    def __init__(self, low=LOW, high=LOW + 8 * MEGABYTE):
        self.low, self.high, self.here = low, high, high - 4096
        self.state, self.errors, self.asked = Block({0: 0, 8: 0, 16: 0}), [], 0
        self.limits = {"pcc_py_recursion_limit": 1000, "pcc_py_recursion_entry_limit": 1000, "pcc_signal_pending": 0}
        self.handler_fails = False
        names = {
            "c_abi_export": lambda name: lambda function: function,
            "cstr": lambda text: Block(enumerate(text.encode() + b"\0")),
            "global_addr": lambda name: self.state if name == "pcc_py_frame_state" else name,
            "stack_alloc": lambda size: Block(),
            "ptr_to_int": lambda block: self.here,
            "ptr_add": lambda block, offset: Block({key - offset: value for key, value in block.items()}),
            "load_i64": Block.__getitem__, "load_i8": Block.__getitem__,
            "store_i64": Block.__setitem__, "store_i8": Block.__setitem__,
            "atomic_load_i32": lambda name, offset, order: self.limits[name],
            "atomic_store_i32": lambda name, offset, value, order: self.limits.__setitem__(name, value),
            "pcc_thread_stack_bounds": self.bounds,
            "py_signal_poll": lambda: int(self.handler_fails),
            "py_exc_new": lambda code, text: (code, bytes(text[index] for index in range(len(text)) if text.get(index)).decode()),
            "py_raise_owned": self.errors.append,
        }
        tree = ast.parse(RUNTIME.read_text(encoding="utf-8"))
        kept = [node for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS
                or isinstance(node, ast.Assign) and node.targets[0].id in CONSTANTS]
        assert len(kept) == len(FUNCTIONS) + len(CONSTANTS)
        exec(compile(ast.Module(body=kept, type_ignores=[]), str(RUNTIME), "exec"), names)
        self.names, self.text = names, names["cstr"]

    def bounds(self, block):
        self.asked += 1
        block[0], block[8] = self.low, self.high

    def exhausted(self, where=" in comparison"):
        return self.names["py_stack_exhausted"](self.text(where))

    def refused(self, depth):
        return self.names["_entry_refused"](depth)


@pytest.mark.parametrize("size,spare", [
    (8 * MEGABYTE, MEGABYTE), (64 * MEGABYTE, MEGABYTE), (4 * MEGABYTE, MEGABYTE),
    (4 * MEGABYTE - 4096, MEGABYTE - 1024), (512 * 1024, 128 * 1024), (16384, 4096),
])
def test_the_spare_part_of_a_stack(size, spare):
    machine = Machine(high=LOW + size)
    machine.here = LOW + spare + 1
    assert machine.exhausted() == 0 and not machine.errors
    machine.here = LOW + spare
    assert machine.exhausted() == 1
    assert machine.errors == [(56, f"Stack overflow (used {(size - spare) >> 10} kB) in comparison")]


def test_the_bounds_are_asked_for_once():
    machine = Machine()
    for _ in range(5):
        assert machine.exhausted() == 0
    assert machine.asked == 1


@pytest.mark.parametrize("low,high", [(0, 0), (LOW, LOW), (LOW, 0), (0, LOW)])
def test_a_stack_without_known_bounds_is_never_exhausted(low, high):
    machine = Machine(low, high)
    for here in (LOW * 2, LOW, 4096):
        machine.here = here
        assert machine.exhausted() == 0 and machine.refused(5000) in (0, 1)
    assert machine.asked == 1


@pytest.mark.parametrize("used,text", [(0, ""), (1023, ""), (1024, "1"), (10 * 1024, "10"), (7168 * 1024, "7168")])
def test_the_number_in_the_message(used, text):
    machine = Machine()
    machine.here = machine.high - used
    machine.names["_raise_overflow"](machine.here, machine.text(" while hashing a tuple"))
    assert machine.errors == [(56, f"Stack overflow (used {text} kB) while hashing a tuple")]


def test_an_entry_looks_at_the_stack_only_beyond_the_usual_limit():
    machine = Machine()
    machine.limits["pcc_py_recursion_limit"] = 5000
    machine.here = LOW + 1  # Nothing is left.
    assert machine.refused(999) == 0 and machine.asked == 0
    assert machine.refused(1000) == 1
    machine.here = LOW + MEGABYTE + 1
    assert machine.refused(1000) == 0 and machine.refused(4999) == 0
    assert machine.refused(5000) == 1
    assert machine.errors == [(56, "maximum recursion depth exceeded")] * 2


def test_a_failing_signal_handler_refuses_the_entry_without_another_error():
    machine = Machine()
    machine.handler_fails = True
    assert machine.refused(1) == 1 and not machine.errors


@pytest.mark.parametrize("limit,pending,published", [
    (50, 0, 50), (1000, 0, 1000), (1001, 0, 1000), (100000, 0, 1000), (100000, 1, 0), (50, 1, 0),
])
def test_entries_beyond_the_usual_limit_take_the_checked_way(limit, pending, published):
    machine = Machine()
    machine.limits.update(pcc_py_recursion_limit=limit, pcc_signal_pending=pending)
    machine.names["py_recursion_entry_limit_publish"]()
    assert machine.limits["pcc_py_recursion_entry_limit"] == published
