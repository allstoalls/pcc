"""A class base that is the name of a function: what a decorator put there, or a function, which is no base.

https://docs.python.org/3.15/reference/datamodel.html#resolving-mro-entries: a base that is no class answers
``__mro_entries__``. Without one, the class is made by the base's type, https://docs.python.org/3.15/reference/datamodel.html#determining-the-appropriate-metaclass.
"""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_exports import module_function_names
from pcc.frontends.python.py_lift import parse_and_lift

FORMS = """
class Form:
    def __init__(self, function):
        self.function = function

    def __mro_entries__(self, bases):
        print("asked", self.function.__name__)
        return (dict,)


@Form
def Only(self):
    pass


def plain():
    pass


Assigned = Form(plain)
"""
CASES = """

class A(Only):
    pass


class B(forms.Only):
    pass


class C(Assigned):
    pass


def local():
    class D(Only):
        size = 3
    return D


print(A.__mro__, B.__mro__, C.__mro__, local().__mro__, local()(a=1), local().size)
print(A.__orig_bases__[0] is Only, C.__orig_bases__[0] is Assigned)


def named():
    class E(plain):
        pass


def qualified():
    class E(forms.plain):
        pass


for make in (named, qualified):
    try:
        make()
    except TypeError as error:
        print(error)
kind = type(plain)
for arguments, keywords in (((), {}), ((5,), {}), (("E", (), {}), {}), ((None, {}), {}), ((), {"code": 5, "globals": {}}),
                            ((), {"globals": {}}), ((1, 2, 3, 4, 5, 6, 7), {}), ((1, 2, 3, 4, 5, 6, 7, 8, 9, 10), {"name": 1})):
    try:
        kind(*arguments, **keywords)
    except TypeError as error:
        print(error)
"""
ONE_FILE = "import sys\nforms = sys.modules[__name__]\n" + FORMS + CASES
TWO_FILES = "import forms\nfrom forms import Assigned, Only, plain\n" + CASES
OUTPUT = """\
asked Only
asked Only
asked plain
asked Only
asked Only
asked Only
(<class '__main__.A'>, <class 'dict'>, <class 'object'>) (<class '__main__.B'>, <class 'dict'>, <class 'object'>) (<class '__main__.C'>, <class 'dict'>, <class 'object'>) (<class '__main__.local.<locals>.D'>, <class 'dict'>, <class 'object'>) {'a': 1} 3
True True
function() argument 'code' must be code, not str
function() argument 'code' must be code, not str
function() missing required argument 'code' (pos 1)
function() missing required argument 'globals' (pos 2)
function() argument 'code' must be code, not str
function() argument 'code' must be code, not None
function() argument 'code' must be code, not int
function() missing required argument 'code' (pos 1)
function() takes at most 6 arguments (7 given)
function() takes at most 6 arguments (11 given)
"""
CONSTRUCTOR = """\
import inspect
from types import FunctionType


def add(a, b=2):
    return a + b


def outer():
    held = 1

    def inner():
        return held
    return inner


def attempt(*arguments, **keywords):
    try:
        print(FunctionType(*arguments, **keywords).__name__)
    except (TypeError, ValueError) as error:
        print(error)


code, names, inner = add.__code__, globals(), outer()
attempt()
attempt(code)
attempt(5, {})
attempt(None, {})
attempt(globals={})
attempt(1, 2, 3, 4, 5, 6, 7)
attempt(1, 2, 3, 4, 5, 6, 7, code=1)
attempt(code=1, globals=2, name=3, argdefs=4, closure=5, kwdefaults=6, zzz=7)
attempt(code, zzz=1)
attempt(code, 5, zzz=1)
attempt(code, names, code=1)
attempt(code, names, "g", name="h")
attempt(code, names, 5)
attempt(code, names, "n", 5)
attempt(code, names, "n", None, 5)
attempt(code, names, "n", None, None, 5)
attempt(code, names, name="q", closure=None)
attempt(inner.__code__, names)
attempt(inner.__code__, names, "n", None, ())
attempt(inner.__code__, names, "n", None, (1,))
attempt(inner.__code__, names, "n", None, inner.__closure__)
attempt(code, names, "n", None, inner.__closure__)
for kind in (int, 5):
    try:
        FunctionType.__new__(kind, code, names)
    except TypeError as error:
        print(error)
print(FunctionType.__new__(FunctionType, code, names, None, (5,))(3), inspect.signature(FunctionType))
"""
CONSTRUCTOR_OUTPUT = """\
function() missing required argument 'code' (pos 1)
function() missing required argument 'globals' (pos 2)
function() argument 'code' must be code, not int
function() argument 'code' must be code, not None
function() missing required argument 'code' (pos 1)
function() takes at most 6 arguments (7 given)
function() takes at most 6 arguments (8 given)
function() takes at most 6 keyword arguments (7 given)
function() missing required argument 'globals' (pos 2)
function() got an unexpected keyword argument 'zzz'
argument for function() given by name ('code') and position (1)
argument for function() given by name ('name') and position (3)
arg 3 (name) must be None or string
arg 4 (defaults) must be None or tuple
arg 5 (closure) must be None or tuple
arg 6 (kwdefaults) must be None or dict
q
arg 5 (closure) must be tuple
inner requires closure of length 1, not 0
arg 5 (closure) expected cell, found int
n
add requires closure of length 0, not 1
function.__new__(int): int is not a subtype of function
function.__new__(X): X is not a type object (int)
8 (code, globals, name=None, argdefs=None, closure=None, kwdefaults=None)
"""
PROGRAMS = pytest.mark.parametrize("program,expected", (
    (ONE_FILE, OUTPUT), (TWO_FILES, OUTPUT), (CONSTRUCTOR, CONSTRUCTOR_OUTPUT),
), ids=("one-file", "two-files", "constructor"))


def write(tmp_path, program):
    (tmp_path / "forms.py").write_text(FORMS)
    source = tmp_path / "main.py"
    source.write_text(program)
    return source


def run(command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    return result.returncode, result.stdout, result.stderr


@PROGRAMS
def test_cpython_reference(tmp_path, program, expected):
    assert run([sys.executable, str(write(tmp_path, program))]) == (0, expected, "")


@pytest.mark.integration
@PROGRAMS
def test_native_program(tmp_path, program, expected, pcc_runtime_archive):
    source = write(tmp_path, program)
    binary = tmp_path / "main"
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    assert run([str(binary)]) == (0, expected, "")


def test_functions_of_a_module():
    module = parse_and_lift(FORMS + "if Only:\n    def inner(): pass\nasync def later(): pass\n", "forms.py", "forms")
    assert module_function_names(module.body) == {"Only", "plain", "inner", "later"}
