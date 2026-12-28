"""The builtin sentinel, and abc's functions as values."""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

pytestmark = pytest.mark.integration

PROGRAM = '''
M = sentinel("MISSING")
print(M, type(M), bool(M), M.__module__, M.__name__, M == M, M != 3, hash(M) == hash(M))
import copy
import weakref
print(sentinel.__module__, sentinel.__name__, object.__getattribute__(M, "__module__"))
name_arg = "MISSING"
other = sentinel(name_arg)
print(other is M, other.__name__ is name_arg)
class Text(str): pass
def exercise(cls, name):
    obj = cls(name)
    again = cls(*(name,))
    print(type(obj) is cls, obj is not again, obj.__name__ is name, repr(obj) is name,
          obj.__module__, again.__module__)
exercise(sentinel, "".join(["M", "ISSING"]))
exercise(sentinel, Text("CUSTOM"))
def shadow():
    class sentinel:
        def __new__(cls, name):
            return ("shadow", name)
    print(sentinel("other"))
shadow()
marker = []
M.__module__ = marker
print(M.__module__ is marker, other.__module__, sentinel.__module__, M.__reduce__())
del M.__module__
print(hasattr(M, "__module__"), getattr(M, "__module__", 8))
M.__module__ = None
print(M.__module__ is None)
M.__module__ = "__main__"
try: M.__name__ = "changed"
except AttributeError as e: print(e)
try: del M.__name__
except AttributeError as e: print(e)
try: weakref.ref(M)
except TypeError as e: print(e)
print(copy.copy(M) is M, copy.deepcopy([M])[0] is M, M | int, int | M)
print(sentinel("Q", repr="<q>"))
for a in [(), (1,), ("a", "b")]:
    try: print(sentinel(*a))
    except TypeError as e: print(e)
for args, kw in (((), {"name": "missing"}), ((), {"x": 1, "y": 2, "z": 3}),
                 (("a", "b"), {"repr": None}), (("a",), {"other": "x", "repr": "X"}),
                 ((None,), {}), (("a",), {"repr": 1}), (("a",), {"repr": None})):
    try: print(sentinel(*args, **kw))
    except TypeError as e: print(e)
try:
    class Q(sentinel): pass
except TypeError as e: print(e)
try: M.x = 1
except AttributeError as e: print(e)
def f(sentinel): return sentinel
print(f(3))
from abc import ABC, abstractmethod, update_abstractmethods
class A(ABC):
    @abstractmethod
    def f(self): ...
class B(A): pass
def fix(c):
    c.f = lambda self: 3
    return update_abstractmethods(c)
try: B()
except TypeError as e: print(e)
print(fix(B)().f())
class P: pass
print(update_abstractmethods(P) is P, hasattr(P, "__abstractmethods__"))
def fix(c):
    from abc import update_abstractmethods
    return update_abstractmethods(c)
class P: pass
print(fix(P) is P)
'''


def run(tmp_path, program, returncode=0):
    source = tmp_path / "program.py"
    source.write_text(program)
    executable = tmp_path / "program"
    compile_python(str(source), str(executable))
    expected = subprocess.run(
        [sys.executable, "-B", str(source)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    result = subprocess.run([str(executable)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert expected.returncode == returncode, expected.stderr
    assert result.returncode == returncode, result.stderr
    assert result.stdout == expected.stdout


def test_sentinel_and_abc_functions(tmp_path):
    run(tmp_path, PROGRAM)
