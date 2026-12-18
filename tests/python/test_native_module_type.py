"""types.ModuleType is the class of module objects.

A ModuleType call makes a module with its own namespace, which exec can fill;
a class can derive from ModuleType, also when it is imported from types; and
a missing module attribute says which module it is missing from. The
programs print the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_MODULES = r'''
import types, sys
m = types.ModuleType("zed", "doc")
print(type(m).__name__, m.__name__, m.__doc__)
m.x = 3
d = m.__dict__
print(d["x"], d is m.__dict__, isinstance(m, types.ModuleType))
d["y"] = 4
print(m.y, vars(m) is d)
exec("def f(a):\n    return a + x + y\nclass K:\n    v = f(1)\nz = K.v\n", m.__dict__)
print(m.f(1), m.z, m.K.v, m.f.__module__, m.K.__module__)
m.x = 10
print(m.f(1))
print(m)
for n in ("__spec__", "__loader__", "__package__", "__file__"):
    print(n, getattr(m, n, "missing"))
try: m.nope
except AttributeError as e: print(e)

print(type(types).__name__, isinstance(types, types.ModuleType), isinstance(3, types.ModuleType))
class L(types.ModuleType):
    def __init__(self, name):
        super().__init__(name, "lazy")
        self.n = 0
    def __getattr__(self, a):
        if a.startswith("__"): raise AttributeError(a)
        self.n += 1
        return a * 2
l = L("lz")
print(l.ab, l.n, l.__doc__, isinstance(l, types.ModuleType), type(l).__mro__[1] is types.ModuleType)
for a in ((), (1,), ("a", "b", "c"), (None,)):
    try: types.ModuleType(*a)
    except TypeError as e: print("TypeError")
k = types.ModuleType(name="q"); print(k.__name__, sorted(k.__dict__))
sys.modules["made"] = k; k.v = 5
import importlib
print(importlib.import_module("made").v, sys.modules["made"] is k)
'''

_SUBCLASS = r'''
from types import ModuleType
import decimal, types
class L(ModuleType):
    def __init__(self, name):
        super().__init__(name, "lazy")
        self.n = 0
l = L("lz")
print(l.n, l.__doc__, isinstance(l, ModuleType))
'''

_INIT = r'''
import types
M = types.ModuleType
print("__init__" in M.__dict__)
m = M("zed", "doc")
print(m.__dict__)
m.x = 1
print(m.__dict__)
m.__init__("q")
print(m.__dict__)
'''

_MISSING = r'''
import types, functools
try: getattr(types, "nope")
except AttributeError as e: print(e)
try: types.nope
except AttributeError as e: print(e)
m = functools
try: m.nope
except AttributeError as e: print(e)
'''


def _outputs(tmp_path, name, program):
    """CPython's and the self-backend program's standard output."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_module_objects_and_namespaces(tmp_path):
    expected, native = _outputs(tmp_path, "modules", _MODULES)
    assert native == expected


def test_module_type_imported_from_types(tmp_path):
    expected, native = _outputs(tmp_path, "subclass", _SUBCLASS)
    assert native == expected


def test_module_type_initializer(tmp_path):
    expected, native = _outputs(tmp_path, "init", _INIT)
    assert native == expected


def test_missing_module_attributes(tmp_path):
    expected, native = _outputs(tmp_path, "missing", _MISSING)
    assert native == expected
