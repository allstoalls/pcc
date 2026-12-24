"""object.__getattribute__ raises AttributeError for a missing attribute and
leaves the class's __getattr__ to the lookup that called it."""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAM = '''
class A:
    x = 1
    def __init__(self): self.y = 2
    @property
    def p(self): return self.missing
    def __getattr__(self, name):
        print("getattr", name)
        if name == "other": return 5
        return object.__getattribute__(self, name)
class P(A):
    _exposed = ("a",)
    def __getattr__(self, key):
        try: return object.__getattribute__(self, key)
        except AttributeError as e: raise AttributeError(str(e) + "!")
class S(A):
    def __getattr__(self, key): return super().__getattribute__(key)
class G(A):
    def __getattribute__(self, key):
        print("getattribute", key)
        return super().__getattribute__(key)
class Late(A):
    def __init__(self): pass
    def fill(self): self.y = 3
for c in (A, P, S, G, Late):
    o = c()
    for n in ("x", "y", "zz", "p", "other"):
        try: print(c.__name__, n, getattr(o, n))
        except AttributeError as e: print(c.__name__, n, "error", e)
        try: print(object.__getattribute__(o, n))
        except AttributeError as e: print("  error", e)
    print(getattr(o, "_isauto", False), hasattr(o, "q"))
f = object.__getattribute__
try: f(A(), "zz")
except AttributeError as e: print(e)
def call(g, *a):
    try: return g(*a)
    except AttributeError as e: return repr(e)
print(call(object.__getattribute__, A(), "zz"), call(object.__getattribute__, A(), "y"), call(A().__getattribute__, "zz"), call(A.__getattribute__, A(), "zz"))
print(call(type.__getattribute__, A, "zz"), call(object.__getattribute__, 5, "real"), call(object.__getattribute__, A, "__name__"))
late = Late()
print(call(getattr, late, "y"), late.fill(), late.y)
class E(ValueError):
    def __getattr__(self, name): return "hook " + name
print(E().other, call(object.__getattribute__, E(), "other"), call(object.__getattribute__, E("a"), "args"))
class D(dict):
    def __getattr__(self, name): return "hook " + name
print(D().other, call(object.__getattribute__, D(), "other"))
class M:
    __slots__ = ("s",)
    def __getattr__(self, name): return "hook " + name
print(M().s, call(object.__getattribute__, M(), "s"), object.__getattribute__(M(), "__class__").__name__)
'''


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "program.py", tmp_path / "program"
    source.write_text(_PROGRAM, encoding="utf-8")
    want = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert want.returncode == 0, want.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    got = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (got.returncode, got.stdout, got.stderr) == (0, want.stdout, want.stderr)
