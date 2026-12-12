"""A module def named like a builtin binds its name only when it executes.

Until the def runs, the module has no binding for the name, so a global
lookup of it reads the builtin. Once the def has run, every global lookup
reads the module function (Language Reference 4.2.2, "Resolution of names";
8.7, "Function definitions").

pcc read such a name through the module's live binding and raised
AttributeError ("object has no attribute len") before the def had bound it.
The native adapters of the builtin's value helper and of the module function
also shared one symbol, so a call reached the wrong function.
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
    def early_len():
        return len([1, 2, 3])


    def early_len_value():
        measure = len
        return measure("abcd")


    print(early_len(), early_len_value())


    def len(value):
        return 42


    print(early_len(), early_len_value(), len("ab"))
    print([len(x) for x in ("a", "bc")])
    print("BUILTIN_NAMED_DEF_OK")
''')

EXPECTED = (
    "3 4\n"
    "42 42 42\n"
    "[42, 42]\n"
    "BUILTIN_NAMED_DEF_OK\n"
)


def test_builtin_named_def_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_builtin_named_def_native(python_program_compiler, request,
                                  explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
