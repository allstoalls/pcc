"""Functions of a class body that have no receiver parameter."""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

pytestmark = pytest.mark.integration

PROGRAM = '''
class A:
    def f(): return 1
    def g(*a): return len(a)
    def h(*, k=1): return k
print(A.f(), A.g(), A.h(), A.h(k=3), A().g())
try: A().f()
except TypeError as e: print(e)

class A:
    @staticmethod
    def f(): return 1
    k = staticmethod(lambda: 4)
    def inner(): return 2
    v = inner()
print(A.f(), A.k(), A.v, A.inner.__name__, type(A.__dict__["f"]).__name__)

class A:
    def g(*a): return len(a)
    def gg(*a, **k): return len(a), sorted(k)
print(A.g(), A().g(), A().g(1), A.gg(1, z=2), A().gg(1, z=2))

class A:
    def h(*, k=1): return k
print(A.h(), A.h(k=3))
try: A().h()
except TypeError as e: print(e)

class A:
    def h(**k): return k
print(A.h(), A.h(k=3))
try: A().h()
except TypeError as e: print(e)

class A:
    @staticmethod
    def f(): return 1
    g = f.__func__
    @staticmethod
    def f2(x, *, k=1): return x, k
    g2 = f2.__func__
    @staticmethod
    def f3(*, k=1): return k
    g3 = f3.__func__
print(A.g(), A.g.__name__, A().g2(k=4)[1], type(A.g), type(A().g))
print(A.g3(k=2), A.g3())
try: A().g()
except TypeError as e: print(e)

class Meta(type):
    def __prepare__(name, bases): return {}
    def __call__(cls, *a): return ("called", a)
class B(metaclass=Meta):
    def __new__(*args): return args
    def __init__(*args, **kw): pass
print(B(1, 2))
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


def test_functions_without_a_receiver(tmp_path):
    run(tmp_path, PROGRAM)
