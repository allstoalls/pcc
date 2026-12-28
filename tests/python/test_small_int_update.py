"""``x += y`` on locals that hold small ints stores the sum into the slot of
``x``. Every other pair goes the general way from the start, once."""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module

PROGRAM = r'''
import gc
import sys

BIG = 1 << 61


def add(xs, t=0):
    for i in xs:
        t += i
    return t


def generated(n):
    for i in range(n):
        yield i


def running(xs):
    t = 0
    for i in xs:
        t += i
        yield t


def operators(xs):
    a = 0
    b = 0
    c = 1
    d = 0
    e = -1
    f = 0
    g = 0
    for i in xs:
        a -= i
        b |= i
        c *= i
        d ^= i
        e &= i
        f += 1
        g -= -4611686018427387904
        if c > 1 << 70:
            c = 1
    return a, b, c, d, e, f, g


class Total:
    live = 0

    def __init__(self, value):
        self.value = value
        Total.live += 1

    def __del__(self):
        Total.live -= 1

    def __iadd__(self, other):
        self.value += other
        return self

    def __radd__(self, other):
        return Total(other + self.value)


class Sub(int):
    def __add__(self, other):
        return "Sub.add"


def attempt(name, f, *arguments):
    try:
        result = f(*arguments)
        print(name, type(result).__name__, result.value if isinstance(result, Total) else result)
    except Exception as error:
        print(name, type(error).__name__, error)


def unbound(k):
    if k:
        q = 1
    q += k
    return q


def later(k):
    t = 0
    for i in (1, 2, k):
        t += i
    del t
    t += k


def kept(x):
    """The object that a parameter came with stays the caller's."""
    y = x
    for i in (1, 2):
        x += i
    return x, y


def swapped(xs):
    t = 0
    last = object()
    for i in xs:
        last += i
        last = t
        t += last
    return t


def inner():
    t = 0

    def more(k):
        nonlocal t
        t += k
        return t

    for i in (1, 2, 3):
        t += more(i)
    return t


def twice(x):
    x += x
    x *= x
    return x


def cleaned(xs):
    t = 0
    try:
        for i in xs:
            t += i
    except TypeError as error:
        t -= 1
        return t, str(error)
    finally:
        t += 100
        print("finally", t)
    return t


attempt("list", add, [1, 2, 3])
attempt("generator", add, generated(10))
attempt("booleans", add, [True, 2, False])
attempt("floats", add, [1, 2.5, 3])
attempt("start", add, [1, 2], 1.5)
attempt("text", add, ["b", "c"], "a")
attempt("lists", add, [(2, 3), [4]], [1])
attempt("subclass", add, [1], Sub(4))
attempt("subclass item", add, [Sub(4), 1])
attempt("in place", add, [2, 3], Total(1))
attempt("reflected", add, [Total(5), 3], 1)
attempt("over", add, [BIG, BIG, BIG, -BIG, -BIG, -BIG, 7])
attempt("under", add, [-BIG, -BIG, -1, 1, BIG, BIG])
attempt("edges", add, [4611686018427387903, 1, -1, -4611686018427387904, -4611686018427387904, -1])
attempt("wrong", add, [1, "a"])
attempt("wrong text", add, ["a", 1], "")
attempt("operators", operators, list(range(1, 60)))
attempt("operators", operators, [True, 2, 3])
attempt("operators", operators, [1.5])
attempt("unbound", unbound, 0)
attempt("unbound", unbound, 3)
attempt("deleted", later, 3)
attempt("kept", kept, 1 << 80)
attempt("kept", kept, 5)
attempt("kept list", kept, [1])
attempt("swapped", swapped, [1])
attempt("inner", inner)
for value in (3, 1 << 40, -(1 << 31), 1.5, "ab", [1]):
    attempt("twice", twice, value)
attempt("cleaned", cleaned, [1, 2])
attempt("cleaned", cleaned, [1, None])
print(list(running([1, 2.5, BIG, -7])))
held = BIG * 8
before = sys.getrefcount(held)
for _ in range(1000):
    add([held, 1], held)
    kept(held)
after = sys.getrefcount(held)
print(after - before)
gc.collect()
print(Total.live)
'''


def test_the_sum_goes_straight_into_the_slot(tmp_path):
    source, ir_path = tmp_path / "small.py", tmp_path / "small.ll"
    source.write_text("def add(xs):\n    t = 0\n    for i in xs:\n        t += i\n    return t\n"
                      "def words(xs):\n    t = 0\n    for i in xs:\n        t //= i\n    return t\n", encoding="utf-8")
    compile_python(str(source), str(ir_path), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    text = ir_path.read_text(encoding="utf-8")
    body = re.search(r"^define[^\n]*@user_small_add\(.*?^}", text, re.M | re.S).group(0)
    packed = re.search(r"^int\.tag\.pack\.\d+:\n(.*?)\n\n", body, re.M | re.S).group(1)
    assert re.search(r"store ptr %tag\.ptr\.\S+, ptr %t\.addr", packed), packed
    assert re.search(r"br label %augassign\.done", packed), packed
    # A bool is added as the int it is; the other pairs find the operator's protocol.
    assert body.count("int.tag.fast") == 4 and body.count("@py_obj_inplace_op(") == 1
    assert "augassign.general" not in re.search(r"^define[^\n]*@user_small_words\(.*?^}", text, re.M | re.S).group(0)


@pytest.mark.integration
def test_updates_answer_as_in_cpython(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "updates.py", tmp_path / "updates"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for probe in ("", "1", "3"):
        environment = dict(os.environ)
        if probe:
            environment.update(PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe, PCC_GC_DEBT_THRESHOLD="4096")
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr), probe


# Python Language Reference 7.2.1. Meson's OptionStore updates a local
# first from an option and then from a short-circuited boolean expression.
BOOL_UPDATES = '''
def update(initial, opt):
    dirty = initial
    dirty |= not opt.yielding and bool(opt.parent)
    return dirty


def masks(initial, value):
    mask = initial
    mask &= bool(value)
    mask ^= not value
    return mask
'''


def test_boolean_updates_finish_the_operand_block(monkeypatch):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK", "1")
    module = infer_module(parse_and_lift(BOOL_UPDATES, "flags.py", "flags"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    codegen.generate(module)
    direct = codegen.module.direct_indexed_module()
    assert {"user_flags_update", "user_flags_masks"} <= {fn.name for fn in direct.functions}
    assert codegen.module._direct_indexed_fallback_records == 0


def test_boolean_updates_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "flag_updates.py"
    source.write_text(BOOL_UPDATES + '''

class Option:
    def __init__(self, yielding):
        self.yielding = yielding

    @property
    def parent(self):
        print("parent")
        return 42


class Flag:
    def __ior__(self, value):
        return "ior", value is True, value is False


for initial in (False, True, 0, 2, Flag()):
    for state in (True, False):
        result = update(initial, Option(state))
        print(type(result).__name__, result)
        if not isinstance(initial, Flag):
            print(masks(initial, state))
''', encoding="utf-8")
    binary = source.with_suffix("")
    reference = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, check=True, timeout=15)
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, timeout=30)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, reference.stderr)
