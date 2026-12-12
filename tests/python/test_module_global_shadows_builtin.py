"""A module global named like a builtin is the name's value while it is bound.

Python resolves a free name in the module's global namespace and then in
the builtins namespace (Language Reference 4.2.2, "Resolution of names").
A builtin type, an exception class, NotImplemented and super are ordinary
names: ``tuple = Base`` makes ``class Child(tuple)`` derive from Base, and
``del list`` restores the builtin for every later read.
"""
from __future__ import annotations

import textwrap

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


PROGRAM = textwrap.dedent('''\
    class Base:
        pass


    def show():
        return list("ab")


    tuple = 1
    try:
        class Bad(tuple):
            pass
    except TypeError as exc:
        print(type(exc).__name__)

    tuple = Base


    class Child(tuple):
        pass


    print(Child.__mro__[1].__name__)
    list = lambda value: "shadowed " + value
    print(show())
    del list
    print(show())
    ValueError = KeyError
    try:
        raise ValueError("k")
    except KeyError as exc:
        print("caught", type(exc).__name__)
    del ValueError
    NotImplemented = 5
    print(NotImplemented)
    del NotImplemented
    print(NotImplemented)
    print("MODULE_GLOBAL_SHADOW_OK")
''')

EXPECTED = (
    "TypeError\nBase\nshadowed ab\n['a', 'b']\ncaught KeyError\n5\n"
    "NotImplemented\nMODULE_GLOBAL_SHADOW_OK\n"
)


def test_module_global_shadows_builtin_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_module_global_shadows_builtin_native(python_program_compiler, request,
                                              explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
