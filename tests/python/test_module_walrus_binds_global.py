"""A ``:=`` in a module-level statement binds a module global.

An assignment expression binds its target in the scope that contains it;
in a comprehension, in the scope that contains the comprehension (PEP 572,
Language Reference 6.12 "Assignment expressions"). At module level that is
the module's namespace, so a function reads the name as a global.

pcc declared module globals for the targets of assignment statements only.
A walrus target in an if or while test, a list display, a call argument or a
comprehension became a local of the synthetic module main: a function could
not read it, and a call of it (``f(2, 3)`` after ``f := lambda ...``) failed
to compile with "slot-call name has no authoritative registered root".
"""
from __future__ import annotations

import re
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen import layer1
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


PROGRAM = textwrap.dedent('''\
    if (g := 7) > 3:
        print("in", g)


    def read_g():
        return g


    print(read_g())
    print([y := 10, y])


    def read_y():
        return y


    print(read_y())
    if (f := lambda a, b: "walrus " + str(a)):
        print(f(2, 3))
    values = [1, 2, 3]
    picked = [last := v * 2 for v in values]


    def read_last():
        return last


    print(picked, last, read_last())
    n = 0
    while (n := n + 1) < 3:
        pass
    print(n)
    (i64 := int)


    def scale(x: i64) -> i64:
        return x * 4


    print(scale(1 << 62))
    print("MODULE_WALRUS_OK")
''')

EXPECTED = (
    "in 7\n7\n[10, 10]\n10\nwalrus 2\n[2, 4, 6] 6 6\n3\n18446744073709551616\nMODULE_WALRUS_OK\n"
)


def test_module_walrus_targets_are_module_globals():
    typed = type_infer.infer_module(
        parse_and_lift(PROGRAM, "module_walrus.py", "module_walrus"),
    )
    codegen = layer1.L1CodeGen(
        typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on",
    )
    text = str(codegen.generate(typed))
    for name in ("g", "y", "f", "last", "n"):
        # A module global is a .modvar.<module>.<name> global variable.
        assert re.search(r"^@\.modvar\.module_walrus\." + name + r" = global ", text, re.M), name


def test_module_walrus_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_module_walrus_native(python_program_compiler, request,
                              explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
