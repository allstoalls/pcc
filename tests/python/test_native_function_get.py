"""Function and method descriptors, CPython 3.15 Objects/{funcobject,classobject,typeobject}.c.

The C pass visitor registry stores unbound functions and explicitly calls
their __get__. Binding must preserve both identities even after a collection.
"""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROGRAM = '''
import gc

class Base:
    def visit_Item(self, value, extra=1):
        return self.start + value + extra

class Visitor(Base):
    def __init__(self, start):
        self.start = start

def exercise(fn, receiver):
    owner = type(receiver)
    bind = fn.__get__
    print(bind.__self__ is fn, bind(None, owner) is fn)
    first = bind(receiver)
    second = fn.__get__(receiver, owner)
    gc.collect()
    print(first is second, first.__func__ is fn, first.__self__ is receiver)
    print(first(1), second(2, extra=3))
    print(first.__get__(Visitor(99), owner) is first)
    print(first.__get__(None, owner) is first)
    print(hasattr(len, "__get__"))
    try:
        bind(None)
    except TypeError as exc:
        print(exc.args[0])
    try:
        bind(None, None)
    except TypeError as exc:
        print(exc.args[0])
    try:
        bind()
    except TypeError:
        print("missing")
    try:
        bind(receiver, owner, None)
    except TypeError:
        print("excess")

def dispatch(obj):
    for klass in type(obj).__mro__:
        for name, fn in klass.__dict__.items():
            if name.startswith("visit_") and callable(fn):
                return fn.__get__(obj, type(obj))(7)
    raise LookupError("visitor")

visitor = Visitor(40)
exercise(Base.__dict__["visit_Item"], visitor)
print(dispatch(visitor))
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_function_get_matches_cpython(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    reference = subprocess.run([sys.executable, "-I", "-c", PROGRAM], capture_output=True,
                               text=True, check=True, timeout=10)
    assert not reference.stderr
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, reference.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
