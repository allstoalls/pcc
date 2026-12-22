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
    ("def compile(pattern): return pattern", False),
    ("def   compile( pattern ): return pattern", False),
    ("class P:\n    def eval(self): pass", False),
    ("async def exec(value): return value", False),
    ("f = compile\ndef compile(v): return v", True),
    ("def compile(v=compile): return v", True),
    ("def compile(v): return v\ndel compile\nf = compile", True),
    ("def compile(v): return v\nf = builtins.compile", True),
    ("def compile(v): return v\nprint(f'{eval(v)}')", True),
    ("print(F'{compile}')", True),
    ("print(fr'{builtins.exec}')", True),
    ("print(f'{item} compile unrelated')", False),
    ("print(f'compile {item}')", False),
    ("print(f'''line\n{eval(value)}\nend''')", True),
    ("print(rF'''line\n{compile}\nend''')", True),
    ("print(f'''line\nno builtin\nend''')\ndef eval(x): pass", False),
    ("print(f'{item:{eval(width)}}')", True),
    ("print(f'{item} {'a' or eval(value)}')", True),
    ("print(t'{exec}')", True),
    ("print(tr'{eval(code)}')", True),
    ("print('''line\n{eval(x)}\nend''')\ndef eval(x): pass", False),
    ("print(f'{item}')\n# compile()\ndef compile(src): pass", False),
])
def test_compile_adds_the_parser_only_for_a_builtin_reference(text, uses_parser):
    from pcc.frontends.python.pipeline_dependency_closure import (
        _source_absolute_imports_for_discovery_with_field_state,
    )

    imports = _source_absolute_imports_for_discovery_with_field_state(text)
    assert imports.count("_pcc_eval") == int(uses_parser)


@pytest.mark.parametrize("name", ("eval", "exec", "compile", "input"))
@pytest.mark.parametrize("use", ("", "before", "after", "delete", "default"))
def test_only_real_reads_of_wrapper_only_names_inject_the_wrapper(name, use):
    from pcc.frontends.python.builtin_function_values import BUILTIN_VALUE_PREFIX
    from pcc.frontends.python.py_ast import FuncDef
    from pcc.frontends.python.py_lift import parse_and_lift
    default = "=" + name if use == "default" else ""
    source = f"def {name}(value{default}): return value\n"
    if use == "before":
        source = f"f = {name}\n" + source
    if use == "after":
        source += f"f = {name}\n"
    if use == "delete":
        source += f"del {name}\nf = {name}\n"
    module = parse_and_lift(source, "bindings.py", "bindings")
    definitions = [stmt.name for stmt in module.body if isinstance(stmt, FuncDef)]
    assert name in definitions
    assert definitions.count(BUILTIN_VALUE_PREFIX + name) == int(bool(use))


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
