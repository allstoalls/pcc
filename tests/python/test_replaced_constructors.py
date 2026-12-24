"""A class whose constructor is replaced after its body ran is built by the new one."""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

pytestmark = pytest.mark.integration

LIBRARY = '''
def replace_init(cls):
    old = cls.__init__

    def __init__(self, *args):
        print("wrapped", args)
        old(self, *args)

    cls.__init__ = __init__
    return cls


@replace_init
class A:
    def __init__(self, x):
        self.x = x


class Below(A):
    pass


class Hook:
    def __init_subclass__(cls):
        replace_init(cls)
'''

PROGRAM = '''
import functools

import library
from library import A, Below, Hook, replace_init


@functools.total_ordering
class Ordered:
    def __init__(self, x):
        self.x = x

    def __eq__(self, other):
        return self.x == other.x

    def __lt__(self, other):
        return self.x < other.x


@replace_init
class Local:
    def __init__(self, x):
        self.x = x


class C(Hook):
    def __init__(self, y):
        self.y = y


class D(C):
    pass


class Plain:
    def __init__(self):
        self.x = 1


print(A(3).x, library.A(4).x, Below(5).x)
print(Local(6).x, Ordered(1) <= Ordered(2))
print(C(7).y, D(8).y)
Plain.__init__ = object.__init__
print(vars(Plain()))
try:
    Plain(1)
except TypeError as error:
    print(error)
'''


def test_a_replaced_initializer_runs(tmp_path):
    (tmp_path / "library.py").write_text(LIBRARY)
    source = tmp_path / "program.py"
    source.write_text(PROGRAM)
    executable = tmp_path / "program"
    compile_python(str(source), str(executable))
    env = dict(os.environ)
    result = subprocess.run([str(executable)], cwd=tmp_path, capture_output=True, text=True, timeout=30, env=env)
    expected = subprocess.run(
        [sys.executable, "-B", str(source)], cwd=tmp_path, capture_output=True, text=True, timeout=30, env=env,
    )
    assert expected.returncode == 0, expected.stderr
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected.stdout
