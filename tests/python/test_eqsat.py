"""Checked scalar rewrites and the consumers in docs/design/pcc-ir-optimization.md."""

from dataclasses import replace
import random

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.structured_projection import project_module_function
from pcc.frontends.python.type_infer import infer_module
from pcc.ir.eqsat.certificate import certificate, check
from pcc.ir.eqsat.graph import EGraph, Node
from pcc.ir.eqsat.optimize import optimize
from pcc.ir.structured.cpu import lower_cpu
from pcc.ir.structured.interpreter import execute, execute_indexed, execute_ir
from pcc.ir.structured.model import Builder, Function, Operation
from tests.ir_evolution import _capture, _check_cpu_paths, _round_trip
from tests.python.test_ir_metamorph import HOST_TARGET, _link_and_run


SOURCE = """import pcc
def f(x: pcc.i64, y: pcc.i64, z: pcc.i64) -> pcc.i64:
    return x * (y + z) - x * y
"""


def _typed():
    return infer_module(parse_and_lift(SOURCE, "checked.py", "checked"))


def test_certificate_binds_both_expressions_width_and_abi():
    before = project_module_function(_typed(), "f")
    result = optimize(before)
    after = result.function
    assert after.operations == (Operation("arg", "i64"),) * 3 + (Operation("mul", "i64", (0, 2)),)
    cert = result.proof
    assert check(before, after, cert)
    other = Function(after.operations[:3] + (Operation("mul", "i64", (0, 1)),), 3)
    assert not check(other, after, cert)
    assert not check(before, other, cert)
    assert not check(before, replace(after, result=2), cert)
    assert not check(before, replace(after, operations=after.operations + (Operation("const", "i32", value=0),)), cert)
    assert not check(before, after, replace(cert, dtype="i32"))
    assert not check(before, after, replace(cert, arity=2))
    for terms in ((), ((True, (0, 2)),), ((1, (0, -1)),), ((1, (0, 1)),), ((1, (0, 3)),), ((1,),)):
        assert not check(before, after, replace(cert, terms=terms))
    # Returning x from a function of x and y must retain both arguments.
    b = Builder()
    x, y = b.argument("i32"), b.argument("i32")
    two = b.finish(b.binary("sub", b.binary("add", x, y), y))
    assert not check(two, Function((Operation("arg", "i32"),), 0), certificate(two))


def test_two_consumers_can_prefer_different_forms_of_a_shared_expression():
    # The left product already needs x*2, so it can reuse it to make 3*x.
    # The right sum alone prefers a single multiply. Both must agree on
    # one binding, and the unused constant and multiply must disappear.
    source = """import pcc
def f(x: pcc.i64, y: pcc.i64) -> pcc.i64:
    return (x * 2 + x * 1) * (x * 2) + (x * 3 + y)
"""
    typed = infer_module(parse_and_lift(source, "shared.py", "shared"))
    before = project_module_function(typed, "f")
    result = optimize(before)
    assert check(before, result.function, result.proof)
    ops = result.function.operations
    assert [op.value for op in ops if op.opcode == "const"] == [2]
    assert sum(op.opcode == "mul" for op in ops) == 2
    for x, y in ((0, 3), (7, -9), (1 << 62, (1 << 63) - 1), (-1, -1)):
        expected = (6 * x * x + 3 * x + y) % (1 << 64)
        assert execute(before, (x, y)) == execute(result.function, (x, y)) == expected


def test_a_bad_extractor_cannot_publish_an_incorrect_result(monkeypatch):
    source = project_module_function(_typed(), "f")
    monkeypatch.setattr(EGraph, "extract", lambda *args: (Node("arg", "i64", (), 0),))
    result = optimize(source)
    assert result.stop == "rejected" and result.function is source and result.proof is None


def test_checked_result_reaches_the_worker_and_a_rejected_one_does_not(monkeypatch):
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from pcc.backend.self_backend_verify import verify_parsed_module
    from pcc.proof import eqsat

    for reject in (False, True):
        if reject:
            monkeypatch.setattr(eqsat, "accepts", lambda *args: False)
        with _capture(True):
            typed = _typed()
            host = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
            assert not host._generate_initial_module()
            direct = host.module.direct_indexed_module()
            assert host.module._direct_indexed_fallback_records == 0
        for graph in (direct, _round_trip(direct)):
            verify_parsed_module(graph)
            function = next(f for f in graph.functions if f.name == "user_checked_f")
            kernel = get_indexed_function_kernel(function)
            ops = [op.data for i in range(len(kernel.block_names))
                   for op in kernel.diagnostic_block(i).instructions if op.kind == "binop"]
            assert [op[0] for op in ops] == (["add", "mul", "mul", "sub"] if reject else ["mul"])
            if not reject:
                assert ops[0][3:] == ("x", "z")


def test_the_expansion_budget_counts_shared_subtrees_and_products_of_sums():
    for square in (True, False):
        b = Builder()
        x, y = b.argument("i64"), b.argument("i64")
        value = x
        for _ in range(8):
            if square:
                value = b.binary("mul", value, value)
            else:
                value = b.binary("mul", value, b.binary("add", x, y))
        source = b.finish(value)
        assert optimize(source).function is source
        with pytest.raises(ValueError, match="outside"):
            certificate(source)


@pytest.mark.parametrize("dtype", ["i8", "i16", "i32", "i64"])
def test_factoring_matches_reference_text_direct_and_decoded(dtype):
    b = Builder()
    x, y, z = [b.argument(dtype) for _ in range(3)]
    source = b.finish(b.binary("add", b.binary("mul", y, x), b.binary("mul", x, z)))
    result = optimize(source)
    fn = result.function
    assert check(source, fn, result.proof)
    assert len(fn.operations) == 5
    text = _check_cpu_paths(fn)
    with _capture(True):
        direct = lower_cpu(fn, "arm64-apple-darwin").direct_indexed_module()
        decoded = _round_trip(direct)
    mask = (1 << int(dtype[1:])) - 1
    for args in ((0, 0, 1), (3, 5, 7), (mask, mask, mask), (-1, mask >> 1, -3)):
        a, c, d = args
        expected = (c * a + a * d) & mask
        assert execute(source, args) == execute(fn, args) == execute_ir(text, args) == expected
        assert execute_indexed(direct, args) == execute_indexed(decoded, args) == expected


def test_generated_shared_expressions_agree_with_fixed_width_execution():
    rng = random.Random(390)
    accepted = 0
    for _ in range(80):
        b = Builder()
        values = [b.argument("i8"), b.argument("i8")]
        values += [b.literal("i8", n) for n in (0, 1, -1)]
        for _ in range(7):
            op = rng.choice(("add", "mul", "sub"))
            values.append(b.binary(op, rng.choice(values), rng.choice(values)))
        source = b.finish(values[-1])
        result = optimize(source)
        if result.proof is not None:
            assert check(source, result.function, result.proof)
            accepted += 1
        for args in ((0, 0), (255, 255), (128, 127), (rng.randrange(256), rng.randrange(256))):
            assert execute(source, args) == execute(result.function, args)
    assert accepted > 40


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
def test_checked_expression_executes_as_owned_machine_code(tmp_path, monkeypatch):
    source = project_module_function(_typed(), "f")
    result = optimize(source)
    assert result.proof is not None
    text = str(lower_cpu(result.function, HOST_TARGET)) + """
define i64 @pcc_meta_entry() {
entry:
  %value = call i64 @evaluate(i64 -3, i64 9223372036854775807, i64 7)
  ret i64 %value
}
"""
    expected = execute(source, (-3, (1 << 63) - 1, 7))
    assert _link_and_run(text, tmp_path, "eqsat", monkeypatch) == expected == (1 << 64) - 21
