"""Projection of typed pcc.i64 functions into the structured IR layer.

See the python-input case in docs/design/pcc-ir-optimization.md.
"""

from dataclasses import replace
import random
from types import SimpleNamespace

import pytest

from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.structured_projection import (
    ProjectionError,
    project_function,
    project_module_function,
)
from pcc.frontends.python.type_infer import infer_module
from pcc.ir.structured.cpu import lower_cpu
from pcc.ir.structured.interpreter import execute, execute_ir
from pcc.ir.structured.model import Edge, Operation
from pcc.ir.structured.passes import run

HEADER = "import pcc\n"
MASK64 = (1 << 64) - 1


def _body(text):
    """A function of one lane whose body is ``text``."""
    return HEADER + "def f(x: pcc.i64) -> pcc.i64:\n" + "".join(
        f"    {line}\n" for line in text.splitlines()
    )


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


def test_worker_consumes_the_same_expression_across_the_codec():
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from pcc.backend.self_backend_verify import verify_parsed_module
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from tests.ir_evolution import _capture, _round_trip

    source = HEADER + "def f(x: pcc.i64, /, y: pcc.i64) -> pcc.i64:\n    return (x + 37) * (x - y)\n"
    with _capture(True):
        typed = infer_module(parse_and_lift(source, "consumer.py", "consumer"))
        worker = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
        assert not worker._generate_initial_module()
        direct = worker.module.direct_indexed_module()
        assert worker.module._direct_indexed_fallback_records == 0
    for graph in (direct, _round_trip(direct)):
        verify_parsed_module(graph)
        fn = next(func for func in graph.functions if func.name == "user_consumer_f")
        kernel = get_indexed_function_kernel(fn)
        operations = [
            op.data for index in range(len(kernel.block_names))
            for op in kernel.diagnostic_block(index).instructions if op.kind == "binop"
        ]
        add, sub, mul = operations
        assert [op[0] for op in operations] == ["add", "sub", "mul"]
        assert add[3:] == ("x", "37") and sub[3:] == ("x", "y")
        assert mul[3:] == (add[1], sub[1])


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


def test_a_loop_carries_only_the_locals_it_assigns():
    function = _project(_body("n: pcc.i64 = 3\nt = x\nwhile n > 0:\n    t = t + x\n    n -= 1\nreturn t"))
    assert [block.edges for block in function.blocks] == [
        (Edge(1, (1, 0)),),            # n and t enter the header, x does not
        (Edge(2), Edge(3)),
        (Edge(1, (8, 6)),),
        (),
    ]
    assert function.operations[2:4] == (Operation("param", "i64"),) * 2
    assert execute(function, (5,)) == 20


def test_a_join_carries_only_the_locals_that_differ():
    function = _project(_body("y = x\nif x > 0:\n    y = 1\nelse:\n    pass\nreturn y + x"))
    join = function.blocks[3]
    assert [edge.arguments for block in function.blocks for edge in block.edges][2:] == [(3,), (0,)]
    assert not join.edges
    assert [execute(function, (x,)) for x in (7, 0)] == [8, 0]


_OPERATORS = "+-*"
_RELATIONS = ("==", "!=", "<", "<=", ">", ">=")


def _random_program(rng):
    """Write a terminating program over i64 locals. Loops count down a private local."""
    lines = ["def f(x: pcc.i64, y: pcc.i64) -> pcc.i64:", "    z = x"]
    counters = 0

    def value():
        return rng.choice(["x", "y", "z", "z", str(rng.choice([0, 1, 3, 1 << 32, (1 << 63) - 1]))])

    def expression():
        left = value()
        # A literal on the left would be typed on its own.
        return f"{left if left in 'xyz' else 'z'} {rng.choice(_OPERATORS)} {value()}"

    def statements(depth, indent):
        nonlocal counters
        pad = "    " * indent
        for _ in range(rng.randint(1, 3)):
            kind = rng.choice(["assign", "augment", "if", "while", "exit"][: 5 if depth else 2])
            name = rng.choice("xyz")
            if kind == "assign":
                lines.append(f"{pad}{name} = {expression()}")
            elif kind == "augment":
                lines.append(f"{pad}{name} {rng.choice(_OPERATORS)}= {value()}")
            elif kind == "while":
                counter = f"n{counters}"
                counters += 1
                lines.append(f"{pad}{counter}: pcc.i64 = {rng.randint(0, 3)}")
                lines.append(f"{pad}while {counter} > 0:")
                lines.append(f"{pad}    {counter} -= 1")
                statements(depth - 1, indent + 1)
            else:
                lines.append(f"{pad}if {rng.choice('xyz')} {rng.choice(_RELATIONS)} {value()}:")
                statements(depth - 1, indent + 1)
                if kind == "exit":
                    lines.append(f"{pad}    return {expression()}")
                elif rng.random() < 0.6:
                    lines.append(f"{pad}else:")
                    statements(depth - 1, indent + 1)

    statements(3, 1)
    lines.append(f"    return {expression()}")
    return "\n".join(lines) + "\n"


class _Lane(int):
    """Python's own control flow over a wrapping signed 64-bit value."""

    def __new__(cls, value):
        return super().__new__(cls, (int(value) + (1 << 63)) % (1 << 64) - (1 << 63))

    __add__ = lambda self, other: _Lane(int(self) + int(other))
    __sub__ = lambda self, other: _Lane(int(self) - int(other))
    __mul__ = lambda self, other: _Lane(int(self) * int(other))


@pytest.mark.parametrize("seed", range(40))
def test_generated_control_flow_agrees_with_python(seed):
    text = _random_program(random.Random(seed))
    function = _project(HEADER + text)
    optimized, _ = run(function, ("fold-constants", "identities", "fold-constants"))
    # Lowering is checked by running the emitters' own blocks and edges.
    lowered = [str(lower_cpu(item, "arm64-apple-darwin")) for item in (function, optimized)]
    namespace = {"pcc": SimpleNamespace(i64=_Lane)}
    exec(text, namespace)
    for x, y in ((0, 0), (1, -1), (7, 3), (-5, 1 << 62), ((1 << 63) - 1, -(1 << 63))):
        expected = int(namespace["f"](_Lane(x), _Lane(y))) & MASK64
        assert execute(function, (x, y)) == execute(optimized, (x, y)) == expected, text
        assert [execute_ir(item, (x, y)) for item in lowered] == [expected] * 2, text


@pytest.mark.parametrize(("source", "message"), [
    ("def f(x: int) -> int:\n    return x + 1\n", "arbitrary precision"),
    (HEADER + "def f(x: pcc.u64) -> pcc.u64:\n    return x + 1\n", "unsigned"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return x // 2\n", "operator '//'"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return -x\n", "UnaryOp"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    return abs(x)\n", "Call"),
    (HEADER + "def f(x: pcc.i64) -> pcc.i64:\n    print(x)\n    return x + 1\n",
     "ExprStmt"),
    (HEADER + "K: pcc.i64 = 3\ndef f(x: pcc.i64) -> pcc.i64:\n    return x + K\n",
     "not a parameter"),
    (HEADER + "def f(x: pcc.i64 = 1) -> pcc.i64:\n    return x + 1\n", "without a default"),
    (HEADER + "def f(*, x: pcc.i64) -> pcc.i64:\n    return x + 1\n", "positional"),
    (HEADER + "def f(x: pcc.i64):\n    return x + 1\n", "return annotation"),
    (HEADER + 'def f(x: pcc.i64) -> pcc.i64:\n    "doc"\n    return x + 1\n', "ExprStmt"),
    (_body("if x:\n    return 1\nreturn x"), "Name is not one comparison"),
    (_body("if x > 0 and x < 9:\n    return 1\nreturn x"), "BoolExpr"),
    (_body("if 0 < x < 9:\n    return 1\nreturn x"), "BoolExpr"),
    (_body("while True:\n    x = x + 1\nreturn x"), "BoolLit"),
    (_body("while x > 0:\n    break\nreturn x"), "Break"),
    (_body("while x > 0:\n    x -= 1\nelse:\n    x = 5\nreturn x"), "loop else"),
    (_body("if x > 0:\n    y = x\nreturn y"), "assigned on every path"),
    (_body("while x > 0:\n    y = x\n    x -= 1\nreturn y"), "assigned on every path"),
    (_body("if x > 0:\n    return x"), "every path"),
    (_body("return x\nx = 1"), "unreachable"),
    (_body("y = z = x\nreturn y"), "one target"),
    (_body("y: pcc.i64\nreturn x"), "one target"),
    (_body("y: int = 1\nreturn x"), "arbitrary precision"),
    (_body("x //= 2\nreturn x"), "operator '//'"),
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
