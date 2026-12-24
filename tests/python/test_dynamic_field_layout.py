"""Classes whose instances store their fields by name.

A class body that reads its own namespace (``dir()``, ``vars()``,
``locals()``), one that sets ``__qualname__`` and a class statement with
keywords for ``__init_subclass__`` create the class at run time. Its instances
have no field table, so ``self.x = ...`` stores into the instance dictionary;
an indexed store there was lost.
"""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = """
class Named:
    __qualname__ = "Q"

    def __init__(self):
        self.b = 5


class Counted:
    size = len(dir())

    def __init__(self):
        self.b = 5


class Shadowed:
    names = vars()
    b = 3

    def __init__(self):
        self.b = 5

    def get(self):
        return self.b


class Derived(Shadowed):
    def more(self):
        return self.b + 1


class Base:
    def __init_subclass__(cls, tag=None):
        cls.tag = tag

    def __init__(self):
        self.a = 1


class Tagged(Base, tag="t"):
    def __init__(self):
        super().__init__()
        self.b = 5

    def total(self):
        return self.a + self.b


class Last(Tagged):
    def __init__(self):
        super().__init__()
        self.c = 6

    def all(self):
        return self.total() + self.c


print(Named().b, Named.__qualname__)
print(Counted().b, Counted().__dict__)
shadowed = Shadowed()
print(shadowed.get(), shadowed.__dict__)
shadowed.b = 7
print(shadowed.get(), Shadowed.b, Derived().more())
last = Last()
print(Tagged.tag, Last.tag, Tagged().total(), last.all(), last.__dict__, last.a, last.b, last.c)
"""


@pytest.mark.integration
def test_fields_match_cpython(tmp_path):
    source = tmp_path / "fields.py"
    source.write_text(PROGRAM)
    output = tmp_path / "fields"
    compile_python(str(source), str(output))
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, PCC_PY_NO_CPYTHON="1"))
    assert expected.returncode == 0, expected.stderr
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, "")
