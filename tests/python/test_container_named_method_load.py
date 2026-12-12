"""A container-named method on a dynamic receiver is loaded, not bound.

`obj.get(...)`, `obj.pop(...)`, `obj.append(...)`, `obj.strip(...)` and the
other container and string method names take a native fast path on a `dyn`
receiver only after a runtime type-tag test. Every other receiver -- a user
instance whose class defines the same name is the common case -- went to a
generic arm that bound a method object with `py_obj_getattr` and called it
through `py_obj_call_slots`: a fresh function object with captures, a
prepared signature projection and a keyword binder for one call. For
`node.get()` that was about 18,500 instructions per call, where an ordinary
dynamic method call (`node.fetch()`) costs about 1,500.

The generic arm resolves the name with `py_obj_load_method` instead, as
CPython's LOAD_ATTR method form does: a plain class function comes back
with the receiver as `self`, anything else (an instance attribute, a
property result, a `__getattr__` answer, a static or class method) as the
ordinary attribute. Resolution still precedes argument evaluation.
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline


_PROGRAM = '''\
class Box:
    def __init__(self, v):
        self.v = v

    def get(self, *a):
        return ("get", self.v) + a

    def keys(self):
        return ("keys", self.v)

    def items(self):
        return ("items", self.v)

    def setdefault(self, k, d=None):
        return ("setdefault", self.v, k, d)

    def pop(self, *a):
        return ("pop", self.v) + a

    def append(self, x):
        self.v = self.v + 1
        return ("append", x)

    def extend(self, x):
        return ("extend", x)

    def count(self, x):
        return ("count", x)

    def index(self, x):
        return ("index", x)

    def discard(self, x):
        return ("discard", x)

    def strip(self, *a):
        return ("strip",) + a

    def ljust(self, w, *a):
        return ("ljust", w) + a

    def decode(self, *a, **k):
        return ("decode", a, sorted(k.items()))


class Hooks:
    def __getattr__(self, name):
        return lambda *a: ("getattr", name) + a

    @staticmethod
    def get(*a):
        return ("static",) + a

    @classmethod
    def keys(cls):
        return ("class", cls.__name__)

    @property
    def pop(self):
        return lambda *a: ("property",) + a


class Raises:
    def get(self, *a):
        raise ValueError("get body")


def make(v):
    return Box(v)


def call_get0(o):
    return o.get()


def call_get1(o):
    return o.get(1)


def call_get2(o):
    return o.get(1, 2)


def call_get3(o):
    return o.get(1, 2, 3)


def call_keys(o):
    return o.keys()


def call_items(o):
    return o.items()


def call_setdefault(o):
    return o.setdefault("k", 5)


def call_pop0(o):
    return o.pop()


def call_pop1(o):
    return o.pop(1)


def call_append(o):
    return o.append(4)


def stmt_append(o):
    o.append(4)


def call_extend(o):
    return o.extend([4])


def call_count(o):
    return o.count(4)


def call_index(o):
    return o.index(4)


def call_discard(o):
    return o.discard(4)


def call_strip(o):
    return o.strip("x")


def call_ljust(o):
    return o.ljust(3)


def call_decode(o):
    return o.decode("ascii")


def rebind(o):
    o.get = lambda *a: ("late",) + a
    return 9


def call_get_rebinding(o):
    return o.get(rebind(o))


def report(label, fn, *args):
    try:
        print(label, fn(*args))
    except Exception as e:
        print(label, type(e).__name__, e)


box = make(1)
report("get0", call_get0, box)
report("get1", call_get1, box)
report("get2", call_get2, box)
report("get3", call_get3, box)
report("keys", call_keys, box)
report("items", call_items, box)
report("setdefault", call_setdefault, box)
report("pop0", call_pop0, box)
report("pop1", call_pop1, box)
report("append", call_append, box)
stmt_append(box)
report("appended", lambda b: b.v, box)
report("extend", call_extend, box)
report("count", call_count, box)
report("index", call_index, box)
report("discard", call_discard, box)
report("strip", call_strip, box)
report("ljust", call_ljust, box)
report("decode", call_decode, box)

hooks = Hooks()
report("static", call_get1, hooks)
report("classmethod", call_keys, hooks)
report("property", call_pop1, hooks)
report("fallback", call_count, hooks)

shadowed = make(2)
shadowed.get = lambda *a: ("instance",) + a
report("shadowed", call_get1, shadowed)
del shadowed.get
report("unshadowed", call_get1, shadowed)

late = make(3)
report("resolved-first", call_get_rebinding, late)
report("rebound", call_get1, late)

report("raises", call_get1, Raises())
report("missing", call_get1, object())
report("missing-noarg", call_keys, 7)

report("dict-get1", call_get1, {1: "a"})
report("dict-get2", call_get2, {})
report("dict-keys", lambda d: sorted(call_keys(d)), {2: 0, 1: 0})
report("dict-setdefault", call_setdefault, {})
report("dict-pop1", call_pop1, {1: "b"})
report("list-pop0", call_pop0, [5, 6])
report("list-pop1", call_pop1, [5, 6])
report("list-count", call_count, [4, 4, 1])
report("list-index", call_index, [3, 4])
report("set-discard", call_discard, {4, 5})
report("str-strip", call_strip, "xxaxx")
report("str-ljust", call_ljust, "a")
report("str-count", call_count, "4a4")
report("bytes-decode", call_decode, b"hi")
'''


_CALLERS = (
    "call_get0", "call_get1", "call_get2", "call_get3", "call_keys",
    "call_items", "call_setdefault", "call_pop0", "call_pop1",
    "call_append", "stmt_append", "call_extend", "call_count",
    "call_index", "call_discard", "call_strip", "call_ljust", "call_decode",
)


def _function_body(text, module, name):
    match = re.search(
        r"^define [^\n]*@user_%s_%s\(.*?^}" % (module, name), text, re.S | re.M,
    )
    assert match is not None, name
    return match.group(0)


def test_generic_arm_loads_the_method(tmp_path):
    source = tmp_path / "named.py"
    ir_path = tmp_path / "named.ll"
    source.write_text(_PROGRAM, encoding="utf-8")
    pipeline.compile_python(
        str(source), str(ir_path), backend="self", emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    text = ir_path.read_text(encoding="utf-8")
    bound = {}
    for name in _CALLERS:
        body = _function_body(text, "named", name)
        calls = set(re.findall(r"\bcall\b[^\n]*?@(py_obj_[A-Za-z_0-9]+)\(", body))
        if "py_obj_getattr" in calls or "py_obj_load_method" not in calls:
            bound[name] = sorted(calls)
    assert bound == {}


@pytest.mark.integration
def test_generic_arm_semantic_parity(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "named.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    reference = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True,
        timeout=60, check=True,
    )
    output = tmp_path / "named"
    python_program_compiler(
        str(source), str(output), backend="self",
        runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on",
    )
    actual = subprocess.run([str(output)], capture_output=True, text=True, timeout=60)
    assert (actual.returncode, actual.stderr) == (0, "")
    assert actual.stdout.splitlines() == reference.stdout.splitlines()
