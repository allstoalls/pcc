"""A lambda reads names its module does not bind, and may yield.

Both stopped the compile: a name without a compile-time binding counted as a
free variable, and only a ``def`` had a generator's body. The program runs
natively in test_binding_programs_match_cpython.py.
"""

from pathlib import Path

import pytest

from pcc.frontends.python import py_ast, type_infer
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift

PROGRAM = Path(__file__).resolve().parents[1] / "fixtures" / "native" / "lambda_globals_and_yields.py"


def _lift(source):
    return parse_and_lift(source, "m.py", "m")


def test_program_compiles():
    module = type_infer.infer_module(_lift(PROGRAM.read_text(encoding="utf-8")))
    text = L1CodeGen(module, ir_scaffold_mode="on").generate(module)
    assert "strict.nolib.stub" not in text


def test_a_yielding_lambda_is_a_function_before_its_statement():
    body = _lift("value = call(lambda k, step=2: (yield k + step))\n").body
    assert [type(statement) for statement in body] == [py_ast.FuncDef, py_ast.Assign]
    assert body[0].source_name == "<lambda>"
    assert body[1].value.args[0].ident == body[0].name


@pytest.mark.parametrize("source", [
    # The default runs at the lambda's place in the statement.
    "value = call(first(), lambda k=second(): (yield k))\n",
    # The class body would gain a member.
    "class Holder:\n    make = lambda self: (yield self)\n",
])
def test_a_yielding_lambda_stays_where_moving_it_would_show(source):
    assert not any(isinstance(statement, py_ast.FuncDef) for statement in _lift(source).body)


def test_a_yielding_lambda_in_a_lambda_is_a_function_of_the_outer_one():
    # The inner lambda belongs to each call of the outer one, which becomes a
    # function to hold it.
    body = _lift("value = lambda k: lambda: (yield k)\n").body
    assert [type(statement) for statement in body] == [py_ast.FuncDef, py_ast.Assign]
    outer = body[0]
    assert [type(statement) for statement in outer.body] == [py_ast.FuncDef, py_ast.Return]
    assert outer.body[1].value.ident == outer.body[0].name
