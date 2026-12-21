"""Projection of typed pcc.i64 functions into the structured IR layer.

See the python-input case in docs/design/pcc-ir-optimization.md.
"""

from dataclasses import replace

import pytest

from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.structured_projection import (
    ProjectionError,
    project_function,
    project_module_function,
)
from pcc.frontends.python.type_infer import infer_module
from pcc.ir.structured.interpreter import execute
from pcc.ir.structured.model import Operation

HEADER = "import pcc\n"
MASK64 = (1 << 64) - 1


def _project(source, name="f"):
    module = infer_module(parse_and_lift(source, "projection.py", "projection"))
    return project_module_function(module, name)


def test_typed_addition_becomes_wrapping_i64_operations():
    function = _project(HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return x + 1\n")
    assert function.operations == (
        Operation("arg", "i64"),
        Operation("const", "i64", value=1),
        Operation("add", "i64", (0, 1)),
    )
    assert function.result == 2
    # The existing route emits a plain `add i64`: the maximum wraps to -2**63.
    assert execute(function, ((1 << 63) - 1,)) == 1 << 63


def test_operands_follow_evaluation_order_and_reuse_parameters():
    function = _project(
        HEADER + "def f(x: pcc.i64, y: pcc.i64) -> pcc.i64:\n    return x * x - (y - 7)\n"
    )
    assert [op.opcode for op in function.operations] == [
        "arg", "arg", "mul", "const", "sub", "sub",
    ]
    assert [op.operands for op in function.operations[2:]] == [(0, 0), (), (1, 3), (2, 4)]
    for x, y in ((3, 10), (-(1 << 62), 5), ((1 << 32) + 1, -(1 << 63))):
        assert execute(function, (x, y)) == (x * x - (y - 7)) & MASK64


def test_positional_only_separator_does_not_allocate_an_ssa_argument():
    fn = _project(HEADER + "def f(x: pcc.i64, /, y: pcc.i64) -> pcc.i64:\n    return y - x\n")
    assert fn.operations == (
        Operation("arg", "i64"), Operation("arg", "i64"), Operation("sub", "i64", (1, 0)),
    )
    assert execute(fn, (5, 47)) == 42


def test_projection_rejects_duplicate_arguments_in_an_already_typed_definition():
    module = infer_module(parse_and_lift(
        HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return x\n", "duplicate.py", "duplicate",
    ))
    function = module.body[-1]
    with pytest.raises(ProjectionError, match=r"duplicate\.py:2:\d+: .*duplicate parameter 'x'"):
        project_function(replace(function, args=function.args * 2))


@pytest.mark.parametrize(("source", "message"), [
    ("def f(x: int) -> int:\n    return x + 1\n", "arbitrary precision"),
    (HEADER + "def f(x: pcc.u64) -> pcc.u64:\n    return x + 1\n", "unsigned"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return x // 2\n", "operator '//'"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return -x\n", "UnaryOp"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return abs(x)\n", "Call"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    print(x)\n    return x + 1\n",
     "single return"),
    (HEADER + "K: pcc.i64 = 3\ndef f(x: pcc.i64) -> pcc.i64:\n    return x + K\n",
     "not a parameter"),
    (HEADER + "def f(x: pcc.i64 = 1) -> pcc.i64:\n    return x + 1\n", "without a default"),
    (HEADER + "def f(*, x: pcc.i64) -> pcc.i64:\n    return x + 1\n", "positional"),
    (HEADER + "def f(x: pcc.i64):\n    return x + 1\n", "return annotation"),
    (HEADER + 'def f(x: pcc.i64) -> pcc.i64:\n    "doc"\n    return x + 1\n', "single return"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    y: pcc.i64 = x + 1\n    return y\n",
     "single return"),
    (HEADER + "import functools\n@functools.cache\ndef f(x: pcc.i64) -> pcc.i64:\n"
     "    return x + 1\n", "undecorated"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return x\n"
     "def f(x: pcc.i64) -> pcc.i64:\n    return x + 1\n", "found 2"),
    (HEADER + "def g(x: pcc.i64) -> pcc.i64:\n    return x\n", "found 0"),
])
def test_functions_outside_the_fixed_width_subset_are_refused(source, message):
    with pytest.raises(ProjectionError, match=message) as error:
        _project(source)
    assert isinstance(error.value, ValueError)


def test_diagnostics_name_the_source_location():
    with pytest.raises(ProjectionError, match=r"projection\.py:3:\d+: operator '//'"):
        _project(HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return x // 2\n")
    with pytest.raises(ProjectionError, match="typed function"):
        project_function("def f(x): return x")
