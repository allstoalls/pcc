"""The checked common-base law reaches ordinary Python return lowering."""

import pytest

from pcc.backend.target_objects import emit_indexed_assembly
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.structured_projection import project_module_function
from pcc.frontends.python.type_infer import infer_module
from pcc.ir.eqsat.certificate import check
from pcc.ir.eqsat.optimize import optimize
from pcc.ir.structured.cpu import lower_cpu
from pcc.ir.structured.interpreter import execute
from scripts import pcc_expression_trials as grid
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_rules as proposals
from tests.ir_evolution import _capture


PREFIX = """import pcc
def delta(base: pcc.i64, i: pcc.i64, j: pcc.i64, stride: pcc.i64) -> pcc.i64:
    return """


def typed(expression):
    return infer_module(parse_and_lift(PREFIX + expression + "\n", "grid.py", "grid"))


@pytest.mark.parametrize("left", ["base+i*stride", "stride*i+base"])
@pytest.mark.parametrize("right", ["base+stride*j", "j*stride+base"])
def test_shared_addend_preserves_subtraction_order(left, right):
    source = project_module_function(typed(f"({left}) - ({right})"), "delta")
    result = optimize(source, "arm64-apple-darwin")
    assert check(source, result.function, result.proof)
    assert [op.opcode for op in result.function.operations][4:] == ["sub", "mul"]
    for args in [(5, 4, 7, 9), (0, 0, 0, -1), ((1 << 63) - 1, -(1 << 63), 7, -3)]:
        _, i, j, stride = args
        expected = (i - j) * stride % (1 << 64)
        assert execute(source, args) == execute(result.function, args) == expected


def test_different_bases_do_not_cancel():
    source = project_module_function(typed("(base + i * stride) - (j + j * stride)"), "delta")
    result = optimize(source)
    assert result.function == source
    assert result.proof is None


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_ordinary_search_reproduces_the_selected_native_program():
    source = proposals.project(proposals.EXAMPLE.read_text(), "delta")
    report, winner = proposals.search(source, proposals.read_rules(proposals.RULES))
    default = optimize(source, plan.TARGET)
    assert report["selected"] == 1
    assert check(source, default.function, default.proof)
    # The two paths may order the inputs of a commutative product differently.
    # Compare the full sums to the independent CPython sweep minus the spans.
    for fn in (winner, default.function):
        _, image = plan._emit(grid.program(fn, grid.GRID, 47972352 - 256 * 2048))
        assert plan._execute(image)["returncode"] == 0


@pytest.mark.parametrize("target", [
    "arm64-apple-darwin", "aarch64-unknown-linux-gnu",
    "x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
])
def test_checked_delta_reaches_codegen(target):
    module = typed("(base + i * stride) - (base + j * stride)")
    with _capture(False):
        worker = L1CodeGen(module, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
        worker.module.triple = target
        text = str(worker.generate(module))
    body = text.split("define external i64 @user_grid_delta(", 1)[1].split("\n}", 1)[0]
    assert body.count(" mul i64 ") == body.count(" sub i64 ") == 1
    assert " add i64 " not in body
    result = optimize(project_module_function(module, "delta"), target)
    with _capture(True):
        lowered = lower_cpu(result.function, target)
        assembly = emit_indexed_assembly(lowered.direct_indexed_module(), optimize=True)
        assert lowered._direct_indexed_fallback_records == 0
    assert assembly.count("  sub ") == 1
    assert assembly.count("  mul ") + assembly.count("  imul ") == 1
