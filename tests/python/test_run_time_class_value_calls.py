"""Explicit dunder calls through a class only the executing program knows.

``Base.__init__(self, x)`` evaluates ``Base``, looks ``__init__`` up on its
value and calls it with every argument evaluated (Language Reference 6.3.1
"Attribute references" and 6.3.4 "Calls"). pcc returned None for
``X.__init__(...)`` and ``X.__new__(...)`` without evaluating the call when
``X`` was a module global with no compile-time class, such as a value an
import binds. A name bound to a class object (``Alias = Fallback``, a local
``cls = Fallback``) was called as an instance of that class, so
``Alias.__init__(obj, 7, k=2)`` passed one argument too many.

An import that finds no provider binds nothing (7.11 "The import
statement"); a handler can bind the name, here through ``globals()``. A
class that names it as a base builds its class when the class statement
runs, and ``super()`` follows that class's MRO. Constructing that class
calls the ``__new__`` it inherits from the base's value (3.3.1 "Basic
customization").
"""
from __future__ import annotations

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


PROGRAM = '''\
class Fallback:
    def __new__(cls, *args, **kwargs):
        print("Fallback.__new__", cls.__name__)
        return object.__new__(cls)

    def __init__(self, x, k=0):
        print("Fallback.__init__", x, k)
        self.x = x + k


def note(value):
    print("note", value)
    return value


try:
    from no_such_provider import Base
except ImportError as exc:
    print(type(exc).__name__, exc)
    globals()["Base"] = Fallback


class Derived(Base):
    def __init__(self, x):
        super().__init__(x, k=1)
        Base.__init__(self, note(x * 10))


Alias = Fallback
d = Derived(2)
print(type(d).__name__, d.x, [c.__name__ for c in type(d).__mro__])
obj = Alias.__new__(Alias, 7)
print(type(obj).__name__, hasattr(obj, "x"))
Alias.__init__(obj, 7, k=2)
print(obj.x)


def reinit(target):
    cls = Fallback
    cls.__init__(target, 1, k=1)
    return target.x


print(reinit(obj))
print("RUN_TIME_CLASS_VALUE_OK")
'''

EXPECTED = (
    "ModuleNotFoundError No module named 'no_such_provider'\n"
    "Fallback.__new__ Derived\n"
    "Fallback.__init__ 2 1\n"
    "note 20\n"
    "Fallback.__init__ 20 0\n"
    "Derived 20 ['Derived', 'Fallback', 'object']\n"
    "Fallback.__new__ Fallback\n"
    "Fallback False\n"
    "Fallback.__init__ 7 2\n"
    "9\n"
    "Fallback.__init__ 1 1\n"
    "2\n"
    "RUN_TIME_CLASS_VALUE_OK\n"
)


def test_run_time_class_value_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_run_time_class_value_native(python_program_compiler, request,
                                     explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
