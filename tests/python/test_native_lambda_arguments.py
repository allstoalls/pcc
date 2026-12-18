"""A lambda binds its call's arguments as a ``def`` does.

Language Reference 6.14 and 6.3.4: a lambda has the parameter list of a
function, so defaults, keywords, ``*args``, ``**kwargs``, keyword-only and
positional-only parameters, and the errors for calls that do not fit, are
those of any function. The program prints the same in CPython and compiled
with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_ARGUMENTS = '''\
def show(call):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, error)

def deco(fn): return fn
table = {
    "var": lambda *a: (len(a), a),
    "kw": lambda **k: sorted(k.items()),
    "both": lambda a, *b, c=3, **d: (a, b, c, d),
    "konly": lambda *, k: k,
    "ponly": lambda a, /, b=2: (a, b),
    "five": lambda a, b, c, d, e: a + b + c + d + e,
    "two": lambda a, b: (a, b),
    "default": lambda a, b=[1]: (a, b),
    "none": lambda: 7,
}
def calls():
    show(lambda: table["var"]())
    show(lambda: table["var"](1, 2))
    show(lambda: table["kw"](x=1, y=2))
    show(lambda: table["both"](1))
    show(lambda: table["both"](1, 2, 3, c=4, e=5))
    show(lambda: table["konly"](k=5))
    show(lambda: table["konly"](5))
    show(lambda: table["konly"]())
    show(lambda: table["ponly"](1))
    show(lambda: table["ponly"](1, b=4))
    show(lambda: table["ponly"](a=1))
    show(lambda: table["five"](1, 2, 3, 4, 5))
    show(lambda: table["five"](1, 2, 3, 4))
    show(lambda: table["two"](1))
    show(lambda: table["two"](1, 2, 3))
    show(lambda: table["two"](b=1, a=2))
    show(lambda: table["two"](1, a=2))
    show(lambda: table["two"](1, 2, c=2))
    show(lambda: table["default"](1))
    show(lambda: table["default"](b=1))
    show(lambda: table["none"]())
    show(lambda: table["none"](1))
    args = (1, 2); kw = {"b": 9}
    show(lambda: table["two"](*args))
    show(lambda: table["two"](1, **kw))
calls()
def closures(n):
    fs = [(lambda *a, i=i, **k: (n, i, a, k)) for i in range(3)]
    n += 1
    return fs
for f in closures(10):
    show(lambda: f(1, z=2)); show(lambda: f(i=5))
f = table["default"]
f(1)[1].append(5)
print(f(0), f.__defaults__, f.__name__)
class C:
    m = lambda self, *a: (type(self).__name__, a)
    s = staticmethod(lambda *a: a)
    size = 4
    g = lambda self, s=size: s
print(C().m(1, 2), C().s(3), C.s(), C().g())
print(sorted([3, 1, 2], key=lambda *a: -a[0]), list(map(lambda *a: a, [1, 2], [3, 4])))
D = type("D", (dict,), {"__len__": lambda *a: len(a), "hi": lambda *a, **k: (len(a), k)})
d = D()
print(len(d), d.hi(1, x=2))
print((lambda *a: a)(1, 2), (lambda a, b, c, d: d)(1, 2, 3, 4), (lambda x, *, y: (x, y))(1, y=2))
print((lambda a=1, *b: (a, b))(*[4, 5, 6]))
import functools
print(functools.partial(lambda *a, **k: (a, k), 1, z=3)(2, y=4))
print(functools.reduce(lambda *p: p[0] + p[1], [1, 2, 3]))
rec = lambda *n: 1 if n[0] == 0 else n[0] * rec(n[0] - 1)
print(rec(5))
'''

_NAMES = '''\
def outer():
    f = lambda x: x
    def g():
        return lambda: 1
    return f, g(), g
class K:
    m = lambda self: 2
    def n(self):
        return lambda: 3
f, h, g = outer()
for v in (f, h, g, K.m, K().n(), lambda: 0):
    print(v.__name__, v.__qualname__, v.__module__)
'''


def _native_output(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_lambda_arguments_bind_as_in_cpython(tmp_path):
    expected, native = _native_output(tmp_path, "lambda_arguments", _ARGUMENTS)
    assert native == expected


def test_lambda_names_match_cpython(tmp_path):
    expected, native = _native_output(tmp_path, "lambda_names", _NAMES)
    assert native == expected
