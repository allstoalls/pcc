"""A name whose import finds no provider stays an unbound native global.

When an import statement cannot find its module, CPython raises
ModuleNotFoundError where the statement runs and binds nothing (Language
Reference 7.11, "The import statement"). A later read of the name raises
NameError, and a later assignment binds it (4.2.2, "Resolution of
names").

pcc compiles no module that the program does not provide. The import
raises where it runs (_emit_unprovided_import_error), and the name it
would bind is an ordinary module global (_plan_unprovided_import_global).
It used to be planned as a CPython module object. Every function that
read it then became the fail-closed stub, so the call raised
NotImplementedError instead of NameError.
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
    try:
        from no_such_provider import helper
    except ImportError as exc:
        print(type(exc).__name__, exc)


    def call():
        return helper(1)


    try:
        call()
    except NameError as exc:
        print("NameError", exc)
    helper = abs
    print(call())
    print("UNPROVIDED_IMPORT_OK")
''')

EXPECTED = (
    "ModuleNotFoundError No module named 'no_such_provider'\n"
    "NameError name 'helper' is not defined\n"
    "1\n"
    "UNPROVIDED_IMPORT_OK\n"
)

# A module of the pcc tree compiled alone: its sibling has no provider.
_SIBLING_MODULE = "pcc.frontends.java.unprovided_import_probe"
_SIBLING_SOURCE = '''\
from .integer_semantics import wrap_integer


def wrap8(value):
    return wrap_integer(value, 8)
'''


def _functions(text: str) -> dict[str, str]:
    return {
        match.group(1): match.group(2)
        for match in re.finditer(
            r"^define [^\n]*@([\w.$]+)\([^\n]*\{\n(.*?)^\}", text, re.M | re.S,
        )
    }


def _c_strings(text: str) -> list[str]:
    """Decode the c"..." constants; the IR writes each byte as \\XX."""
    return [
        re.sub(r"\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), body)
        for body in re.findall(r'^@[\w.$]+ = [^\n]*c"([^"]*)"', text, re.M)
    ]


def _emit(source: str, path: str, module: str) -> str:
    typed = type_infer.infer_module(parse_and_lift(source, path, module))
    codegen = layer1.L1CodeGen(
        typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="off",
    )
    return str(codegen.generate(typed))


@pytest.mark.parametrize(
    ("source", "path", "module", "function", "missing"),
    (
        (PROGRAM, "unprovided_import.py", "unprovided_import", "call",
         "no_such_provider"),
        (_SIBLING_SOURCE, "unprovided_import_probe.py", _SIBLING_MODULE,
         "wrap8", "pcc.frontends.java.integer_semantics"),
    ),
    ids=("program", "pcc-sibling"),
)
def test_reader_of_an_unprovided_import_stays_native(source, path, module, function, missing):
    text = _emit(source, path, module)
    functions = _functions(text)
    for name, body in functions.items():
        assert "strict.nolib.stub:" not in body, name
        assert not re.search(r"\bcall [^\n]*@py_cpy_", body), (name, body)
    # The runtime makes the message: py_raise_module_not_found.
    assert missing + "\0" in _c_strings(text)
    assert re.search(r"\bcall [^\n]*@py_raise_module_not_found\(", text)
    reader = [
        body for name, body in functions.items()
        if name.endswith("_" + function)
    ]
    assert len(reader) == 1, sorted(functions)


def test_unprovided_import_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_unprovided_import_native(python_program_compiler, request,
                                  explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
