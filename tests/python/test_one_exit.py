"""A function empties the cells of its names in one place, whichever way it leaves."""

from __future__ import annotations

import re
import subprocess
import sys

import pytest

from pcc.backend.target_objects import emit_indexed_assembly
from tests.python.test_x86_inline_error_edges import _direct_module, _function_body

WAYS = '''
def many(flag):
    first = [flag]
    if flag == 0:
        return first
    second = [first]
    if flag == 1:
        return second
    third = str(flag) + "x"
    if flag == 2:
        raise ValueError(third)
    return (first, second, third)


def turns(items):
    last = None
    for item in items:
        last = [item]
    return last


def total(left, right):
    if left is None:
        return right
    return left + right


def total_then(left, right):
    try:
        return left + right
    finally:
        turns([])


print(many(0), many(1), turns([1]), total(1, 2), total_then(1, 2))
'''


@pytest.fixture(scope="module")
def assembly(tmp_path_factory):
    monkeypatch = pytest.MonkeyPatch()
    try:
        module = _direct_module(tmp_path_factory.mktemp("ways"), monkeypatch, "x86_64-unknown-linux-gnu", WAYS)
        return emit_indexed_assembly(module)
    finally:
        monkeypatch.undo()


def _calls(assembly, name):
    text = "\n".join(_function_body(assembly, name))
    return re.findall(r"call\s+(\w+)", text)


def test_a_function_has_one_exit(assembly):
    """Three returns and the errors: one place leaves, and lets go of each name there."""
    called = _calls(assembly, "user_edges_many")
    # The other one is where the function did not start: too deep a recursion.
    assert called.count("py_recursion_leave") == 2
    assert "pcc_gc_clear_owned_root" not in called
    leaves = [index for index, name in enumerate(called) if name == "py_recursion_leave"]
    # Three names, each assigned once: one call lets go of them, and no assignment does.
    assert [called[leave - 1] for leave in leaves].count("pcc_gc_clear_roots") == 1
    assert called[:leaves[0]].count("pcc_gc_clear_root") == 0


def test_a_cell_has_no_flag(assembly):
    """The bytes that a flag would take do not exist, so nothing asks one."""
    for name in ("user_edges_many", "user_edges_turns"):
        text = "\n".join(_function_body(assembly, name))
        assert not re.search(r"\bmovb\s+\$[01],", text), name


def test_a_result_that_leaves_at_once_has_no_cell(assembly):
    """The exit empties a cell for the result only where a finally clause runs before it."""
    assert "pcc_gc_clear_root" not in _calls(assembly, "user_edges_total")
    called = _calls(assembly, "user_edges_total_then")
    assert "pcc_gc_clear_root" in called[called.index("user_edges_turns"):]


PROGRAM = '''
import gc
import weakref


class D:
    live = 0

    def __init__(self, n=0):
        self.n = n
        D.live += 1

    def __del__(self):
        D.live -= 1
        print("del", self.n)

    def __repr__(self):
        return "D(%r)" % (self.n,)

    def __add__(self, other):
        if other is None:
            raise TypeError("nothing to add")
        return D((self.n, other.n))


def in_order():
    b = D("b"); a = D("a"); c = D("c")
    print("in order")


def returned(flag):
    z = D("z")
    if flag:
        y = D("y")
        return z
    x = D("x")
    return D("other")


def parameters(x, y, z=None):
    y = D("py"); x = D("px"); w = D("pw"); z = D("pz")


def fails(flag):
    q = D("q")
    if flag:
        p = D("p")
        raise KeyError("k")
    raise ValueError("v")


def handled(flag):
    # The traceback of a handled error keeps the names of CPython's frame for a while.
    try:
        fails(flag)
    except (KeyError, ValueError) as error:
        error.__traceback__ = None
        return type(error).__name__


def through_finally(n):
    a = D("fa")
    try:
        b = D("fb")
        if n:
            return b
    finally:
        c = D("fc")
        print("finally")
    return a


def in_a_loop(n):
    last = None
    for i in range(n):
        current = D(i)
        last = current
        if i == 3:
            return current
    print("end")
    return last


def added(x, y):
    k = D("kept")
    return x + y


def added_through_finally(x, y):
    try:
        return x + y
    finally:
        print("finally")


def added_twice(x, y):
    # The second result replaces the first, which ends.
    try:
        return x + y
    finally:
        return y + x


def not_added(x):
    try:
        return x + None
    except TypeError as error:
        return str(error)


def deleted(again):
    a = D("da")
    del a
    if again:
        a = D("db")
    try:
        return a
    except UnboundLocalError as error:
        return str(error)


def of_a_branch(flag):
    if flag:
        v = D("v")
    try:
        return repr(v)
    except NameError as error:
        return type(error).__name__


def kept_error():
    try:
        raise ValueError("kept")
    except ValueError as error:
        saved = error
    try:
        error
    except NameError as gone:
        return str(saved), type(gone).__name__


def unpacked():
    a, (b, *c) = D("ua"), (D("ub"), D("uc"), D("ud"))
    a, b = b, a
    print(a, b, c)
    c = None
    return a


def rebound(p, q=3):
    p = [p, p]
    p = p + [q]
    q = p
    return q


def shared():
    x = y = D("same")
    del x
    print("y", y)
    y = None
    print("after")


def captured():
    v = D("cv")
    return lambda: v


def numbers(x: int, y: float, s: str):
    x += 1
    y *= 2.0
    s += "b"
    big = x ** 40
    big -= 1
    return x, y, s, big


def generated(n):
    held = D("held")
    for i in range(n):
        t = D(i)
        yield i


def walrus(xs):
    out = []
    while (x := next(xs, None)) is not None:
        out.append(x)
    return out, x


def cycle():
    o = D("cycle")
    o.n = o
    return weakref.ref(o)


in_order()
for flag in (0, 1):
    print(returned(flag))
    print(handled(flag))
    print(through_finally(flag))
    print(deleted(flag))
    print(of_a_branch(flag))
for way in (added, added_through_finally, added_twice):
    print(way(D("l"), D("r")))
print(not_added(D("n")))
parameters(1, 2)
print(in_a_loop(2), in_a_loop(9), in_a_loop(0))
print(kept_error())
print(unpacked())
print(rebound(1))
shared()
print(captured()())
print(numbers(10 ** 20, 1.5, "a"))
print(list(generated(2)))
print(walrus(iter([1, 2])))
print(D.live)
'''


@pytest.mark.integration
def test_names_end_as_in_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    """The order in which a function lets go of its names, and that it does so once."""
    source = tmp_path / "ways.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, timeout=30, check=True)
    output = tmp_path / "ways"
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], capture_output=True, timeout=30)
    assert (result.returncode, result.stdout.decode(), result.stderr.decode()) == (0, expected.stdout.decode(), "")
