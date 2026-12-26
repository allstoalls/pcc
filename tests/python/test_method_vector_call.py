"""Dynamic method calls run plain compiled methods through their vector entry.

`obj.name(args)` on a receiver the compiler cannot type loads the method
and calls `py_obj_call_method`. That built `(self,) + args` and ran the
generic call protocol (pins, frame, signature binding) before the tuple
adapter unpacked it again. A function without `*args` and `**kwargs` now
carries an `{entry, shape}` descriptor in its vectorcall word; the runtime
passes a registered root frame `[inner captures, self, args...]` to the vector
entry instead. Defaults, keywords and bound methods are tested in
test_general_vector_call.py. Every other shape -- variadic formals, more than
eight formals, roles -- keeps the tuple path.

The semantic programs are compared with CPython under the single collector.
The allocation probe shows the per-call `(self,) + args` tuple is gone.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.codegen.user_function_lowering import (
    NATIVE_VECTOR_ARGS_SLOT,
    NATIVE_VECTOR_CAPTURES_SLOT,
    NATIVE_VECTOR_MAX_ARGS,
    native_vector_arity,
    native_vector_shape,
)
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_ast import Arg


SEMANTIC_PROGRAM = '''import gc


class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def norm1(self):
        return abs(self.x) + abs(self.y)

    def add(self, other):
        return Point(self.x + other.x, self.y + other.y)

    def scale(self, k: int) -> int:
        return (self.x + self.y) * k

    def many(self, a, b, c, d, e, f, g):
        return [self.x, a, b, c, d, e, f, g]

    def too_many(self, a, b, c, d, e, f, g, h):
        return [a, h]

    def defaults(self, a, b=10):
        return a + b

    def kwonly(self, a, *, b=3):
        return a * b

    def star(self, *items):
        return len(items)

    def nothing(self, a):
        self.last = a

    def boom(self, a):
        raise ValueError("boom " + str(a))

    def collect_then(self, a, b):
        gc.collect()
        return [a, b, self.x]

    def gen(self, n):
        for i in range(n):
            yield i * self.x

    def pos_only(self, a, /, b):
        return a - b


def make_scaler(factor, offset):
    class Scaler:
        def apply(self, value):
            return value * factor + offset

    return Scaler()


def receivers(count):
    items = []
    i = 0
    while i < count:
        if i % 3 == 0:
            items.append(Point(i, -i))
        elif i % 3 == 1:
            items.append(make_scaler(i, 1))
        else:
            items.append(Point(-1, i))
        i += 1
    return items


def drive(items, rounds):
    total = 0
    acc = Point(0, 0)
    r = 0
    while r < rounds:
        for item in items:
            if isinstance(item, Point):
                total += item.norm1()
                acc = acc.add(item)
                total += item.scale(3)
                item.nothing(r)
                total += item.defaults(r)
                total += item.defaults(r, 1)
                total += item.kwonly(2)
                total += item.kwonly(2, b=5)
                total += item.star(1, 2, 3)
                total += item.pos_only(9, 4)
                total += sum(item.gen(4))
                total += len(item.many(1, 2, 3, 4, 5, 6, 7))
                total += item.too_many(1, 2, 3, 4, 5, 6, 7, 8)[1]
            else:
                total += item.apply(r)
        r += 1
    return total, acc.x, acc.y


def failures(point):
    out = []
    try:
        point.boom(7)
    except ValueError as exc:
        out.append(str(exc))
    for call in (lambda: point.norm1(1), lambda: point.many(1)):
        try:
            call()
        except TypeError as exc:
            out.append(type(exc).__name__)
    return out


def main():
    items = receivers(12)
    print(drive(items, 300))
    point = items[0]
    kept = []
    i = 0
    while i < 200:
        kept.append(point.collect_then([i], str(i)) if i % 50 == 0 else point.add(Point(i, i)))
        i += 1
    print(len(kept), kept[0], kept[50], kept[199].x, kept[199].y)
    print(failures(point))
    print(point.last, list(point.gen(3)))


main()
'''


ALLOCATION_PROGRAM = '''from pcc.extern import c_int64, extern

allocation_count = extern("pcc_gc_metric_allocation_count", (), c_int64)


class Box:
    def __init__(self, value):
        self.value = value

    def mix(self, a, b):
        return self.value + a + b

    def mix_any(self, a, *rest):
        return self.value + a + rest[0]


def run(items, rounds, variadic):
    total = 0
    r = 0
    while r < rounds:
        for item in items:
            if variadic:
                total += item.mix_any(r, 1)
            else:
                total += item.mix(r, 1)
        r += 1
    return total


def main():
    items = [Box(1), Box(2), Box(3), Box(4)]
    run(items, 10, 0)
    run(items, 10, 1)
    for label, variadic in (("VECTOR", 0), ("TUPLE", 1)):
        before = allocation_count()
        total = run(items, 2500, variadic)
        after = allocation_count()
        print(label, total, (after - before) / 10000.0)


main()
'''


def _formals(*kinds):
    return tuple(Arg(name=f"a{i}", annotation=None, default=None, kind=kind)
                 for i, kind in enumerate(kinds))


def test_vector_arity_admits_only_plain_positional_formals():
    assert (NATIVE_VECTOR_CAPTURES_SLOT, NATIVE_VECTOR_ARGS_SLOT) == (0, 1)
    assert native_vector_arity(()) == 0
    assert native_vector_arity(_formals("pos", "pos_only", "pos")) == 3
    assert native_vector_arity(_formals(*["pos"] * NATIVE_VECTOR_MAX_ARGS)) == NATIVE_VECTOR_MAX_ARGS
    assert native_vector_arity(_formals(*["pos"] * (NATIVE_VECTOR_MAX_ARGS + 1))) is None
    for kind in ("kw_only", "*args", "**kwargs"):
        assert native_vector_arity(_formals("pos", kind)) is None


def test_a_vector_shape_counts_the_keyword_only_formals():
    assert native_vector_shape(()) == 0
    assert native_vector_shape(_formals("pos", "pos_only", "pos")) == 3
    assert native_vector_shape(_formals("pos", "kw_only", "kw_only")) == 3 + 2 * 256
    assert native_vector_shape(_formals("kw_only")) == 1 + 256
    assert native_vector_shape(_formals(*["kw_only"] * (NATIVE_VECTOR_MAX_ARGS + 1))) is None
    assert native_vector_shape(_formals("pos", "*args")) == 2 + 65536
    assert native_vector_shape(_formals("pos", "**kwargs")) == 2 + 2 * 65536
    assert native_vector_shape(_formals("*args", "kw_only", "**kwargs")) == 3 + 256 + 3 * 65536


def test_borrowing_requires_a_synchronous_pointer_abi(tmp_path):
    # Python reference 6.3.4, 6.2.9 and 7.2. Borrowing the inputs of an
    # adapter cannot make a borrowed return or a suspended borrow legal.
    source = tmp_path / "borrow.py"
    source.write_text('''class Box:
    def read(self, key):
        return key

def choose(x, y):
    return y

def suspended(item):
    yield item

def converted(x: float) -> float:
    return x * 2.0

def factory(x):
    def inner(y):
        return x, y
    return inner

print(choose, suspended, converted, factory(1), Box)
''')
    path = tmp_path / "borrow.ll"
    compile_python(str(source), str(path), emit_llvm_only=True, ir_scaffold_mode="on")
    text = path.read_text()

    def adapter(suffix):
        body = re.search(r"^define ptr @user_borrow_" + suffix + r"\([^\n]*\{\n(.*?)^}",
                         text, re.M | re.S)
        assert body is not None, suffix
        return body[1]

    for name in ("choose", "Box_read_method"):
        vector = adapter(name + "_native_adapter_vector")
        assert "@pcc_gc_retain(" not in vector and "@pcc_gc_release(" not in vector
        assert vector.count("load ptr,") == 2
        assert vector.count("call ") == 1 and "@user_borrow_" in vector
        generic = adapter(name + "_native_adapter")
        assert generic.count("@py_tuple_get_known(") == 2
        assert generic.count("@pcc_gc_release(") == 2
    # A closure's captures are lent like its arguments: the caller owns the
    # function, and the function its captures tuple.
    vector = adapter(r"\w*inner_native_adapter_vector")
    assert "@pcc_gc_retain(" not in vector and "@pcc_gc_release(" not in vector
    assert vector.count("load ptr,") == 3 and vector.count("call ") == 1
    for name in ("suspended", "converted"):
        vector = adapter(name + "_native_adapter_vector")
        assert "@pcc_gc_retain(" in vector and "@pcc_gc_release(" in vector


def test_runtime_frame_layout_matches_codegen():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py" / "py_func.py").read_text()
    assert f"_VECTOR_FRAME_CAPTURES_SLOT = {NATIVE_VECTOR_CAPTURES_SLOT}\n" in source
    assert f"_VECTOR_FRAME_ARGS_SLOT = {NATIVE_VECTOR_ARGS_SLOT}\n" in source
    assert f"_VECTOR_FRAME_MAX_ARGS = {NATIVE_VECTOR_MAX_ARGS}\n" in source
    slots = 1 + NATIVE_VECTOR_MAX_ARGS
    assert f"_VECTOR_FRAME_BYTES = {slots * 8}\n" in source
    assert f'define_global_i32("pcc_vector_call_frame_map", {slots})' in source


def _compile(tmp_path, name, program, archive):
    source = tmp_path / f"{name}.py"
    source.write_text(program)
    binary = tmp_path / name
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(archive))
    return source, binary


def _run(binary):
    return subprocess.run([str(binary)], capture_output=True, text=True, timeout=120,
                          env=dict(os.environ, PATH="/nonexistent"))


@pytest.mark.integration
@pytest.mark.parametrize("unpack", [False, True])
def test_exact_function_value_dispatch_matches_cpython(tmp_path, pcc_runtime_archive, unpack):
    program = '''import gc

def zero():
    return 42

def many(a,b,c,d,e,f,g,h):
    return [a,b,c,d,e,f,g,h]

def dispatch(fn):
    return fn()

def eight(fn):
    return fn(1,2,3,4,5,6,7,8)

def invoke(fn, x):
    return fn(x, x)

def keywords(fn, x):
    return fn(y=x, x=None)

class Payload:
    def __del__(self):
        drops.append('dropped')

def reenter(x, callback):
    callback()
    gc.collect()
    print(drops, x is not None)
    return x

def ephemeral(fn):
    return fn(Payload(), collect)

def collect():
    print(dispatch(zero))
    gc.collect()

def alias(x, y):
    x = None
    gc.collect()
    return y

def save(x, y):
    saved.append(y)
    return x

def fail(x, y):
    x.append(1)
    gc.collect()
    raise ValueError("once")

def variadic(*values):
    return len(values)

def defaults(a=5):
    return a

class Callable:
    def __call__(self, a, b):
        return a is b
    def method(self, a, b):
        return b is a

print(dispatch(zero), dispatch(defaults), eight(many), eight(variadic))
saved = []
obj = [1, 2]
print(invoke(alias, obj) is obj, invoke(save, obj) is obj, keywords(alias, obj) is obj)
drops = []
result = ephemeral(reenter)
print(drops)
result = None
gc.collect()
print(drops)
obj = None
gc.collect()
print(saved, invoke(Callable(), 1), invoke(Callable().method, 1))
try:
    invoke(fail, saved)
except ValueError as exc:
    print(exc, saved)
try:
    dispatch(alias)
except TypeError:
    print("arity")
'''
    if unpack:
        # Keep the exact tuple-producing calls even for zero and eight
        # arguments. The empty mapping does not change the call signature.
        program, count = re.subn(r"return fn\((.*)\)", lambda m:
            "return fn(" + (m[1] + ", " if m[1] else "") + "**{})", program)
        assert count == 5
    source, binary = _compile(tmp_path, "exact_dispatch", program, pcc_runtime_archive)
    expected = subprocess.run([sys.executable, str(source)], text=True, capture_output=True,
                              check=True, timeout=20)
    run = _run(binary)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")


# native Darwin execution
@pytest.mark.pcc_gate(platforms=("darwin",))
def test_method_calls_match_cpython_on_every_collector(tmp_path, pcc_runtime_archive):
    source, binary = _compile(tmp_path, "method_vector_call", SEMANTIC_PROGRAM, pcc_runtime_archive)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True,
                              timeout=120)
    assert expected.returncode == 0, expected.stderr
    run = _run(binary)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")


# native Darwin execution
@pytest.mark.pcc_gate(platforms=("darwin",))
def test_vector_method_call_allocates_no_argument_tuple(tmp_path, pcc_runtime_archive):
    _source, binary = _compile(tmp_path, "method_vector_allocations", ALLOCATION_PROGRAM,
                               pcc_runtime_archive)
    expected_total = str(sum(4 * r + 14 for r in range(2500)))
    run = _run(binary)
    assert run.returncode == 0, run.stderr
    rows = {label: (total, float(per_call))
            for label, total, per_call in (line.split() for line in run.stdout.splitlines())}
    assert rows["VECTOR"][0] == rows["TUPLE"][0] == expected_total, run.stdout
    # A method with *args needs the one tuple that it receives. The other
    # method needs at most the caller's (r, 1).
    assert 0.9 < rows["TUPLE"][1] - rows["VECTOR"][1] < 1.5, run.stdout
    assert rows["VECTOR"][1] < 0.5, run.stdout
