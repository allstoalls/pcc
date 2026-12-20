"""Source compilation via builtin objects, code reuse and namespace binding."""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


@pytest.mark.parametrize(("text", "uses_parser"), [
    ("compile('pass', 'f', 'exec')", True),
    ("def f():\n    return compile\n", True),
    ("operation = builtins.compile", True),
    ("import re\npattern = re.compile('compile')\n", False),
    ("# compile the source\nmessage = 'compile(1)'", False),
    ("compiled = recompile(source)", False),
])
def test_compile_adds_the_parser_only_for_a_builtin_reference(text, uses_parser):
    from pcc.frontends.python.pipeline_dependency_closure import (
        _source_absolute_imports_for_discovery_with_field_state,
    )

    imports = _source_absolute_imports_for_discovery_with_field_state(text)
    assert imports.count("_pcc_eval") == int(uses_parser)


PROGRAM = r'''
import builtins

class Path:
    def __fspath__(self):
        return b"filename.py"

def shadow(compile):
    return compile(7)

make = compile
print(make is builtins.compile, shadow(lambda x: x + 1))
expr = make(mode="eval", source="x + y", filename=Path(), dont_inherit=True)
print(expr.co_filename, expr.co_name, expr.co_firstlineno)
for a in (1, 8):
    print(eval(expr, {"x": a}, {"y": 3}))
assign = compile(b"# coding: latin1\nword = 'caf\xe9'\nx += 1", "latin.py", "exec")
ns = {"x": 3}
print(eval(assign, ns), ns["x"], ns["word"])
print(exec(assign, ns), ns["x"])
print(eval("eval(compile('x * 2', 'nested', 'eval'))", ns))
for text in ("x, b += 3", "[x] += 3", "f() += 2"):
    try:
        make(text, "bad.py", "exec")
    except SyntaxError as error:
        print(type(error).__name__, error.filename, error.lineno, error.msg)
for args in (("1", "x", "bad"), ("1", "x", "exec", 1), (1, "x", "eval")):
    try:
        make(*args)
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_native_builtin_compile(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    reference = subprocess.run(
        [sys.executable, "-I", "-c", PROGRAM], check=True, timeout=15,
        text=True, capture_output=True,
    )
    assert reference.stderr == ""
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, reference.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
