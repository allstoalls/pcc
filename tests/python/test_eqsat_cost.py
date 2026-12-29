"""Compare the score with the owned emitter, including target ties."""

import pytest

from pcc.backend.target_objects import emit_indexed_assembly
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from pcc.ir.eqsat.cost import cost
from pcc.ir.eqsat.optimize import optimize
from pcc.ir.structured.cpu import lower_cpu
from pcc.ir.structured.model import Builder
from tests.ir_evolution import _capture


ARM = "arm64-apple-darwin"


@pytest.mark.parametrize("target,fused", [
    (ARM, True),
    ("aarch64-unknown-linux-gnu", True),
    ("x86_64-unknown-linux-gnu", False),
    ("x86_64-pc-windows-msvc", False),
])
def test_target_selects_between_factored_and_fused_products(target, fused):
    b = Builder()
    x, y, z = [b.argument("i64") for _ in range(3)]
    source = b.finish(b.binary("add", b.binary("mul", x, y), b.binary("mul", x, z)))
    result = optimize(source, target)
    assert (result.function is source) == fused
    assert (result.proof is None) == fused
    assert cost(source, target) == (2 if fused else 3)
    assert cost(result.function, target) == 2
    with _capture(True):
        module = lower_cpu(result.function, target)
        assembly = emit_indexed_assembly(module.direct_indexed_module(), optimize=True)
        assert module._direct_indexed_fallback_records == 0
    assert assembly.count("  madd ") == int(fused)
    if not fused:
        assert assembly.count("  imul ") == 1

    # Code generation must use the consumer's triple even when cross compiling.
    with _capture(False):
        source_text = "import pcc\ndef f(x: pcc.i64, y: pcc.i64, z: pcc.i64) -> pcc.i64:\n    return x*y + x*z\n"
        typed = infer_module(parse_and_lift(source_text, "factor.py", "factor"))
        worker = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
        worker.module.triple = target
        text = str(worker.generate(typed))
    body = text.split("define external i64 @user_factor_f(", 1)[1].split("\n}", 1)[0]
    assert body.count(" = mul i64 ") == (2 if fused else 1)


@pytest.mark.parametrize("dtype,side,shared,expected", [
    ("i64", "left", False, 2),
    ("i64", "right", False, 1),
    ("i64", "right", True, 2),
    ("i32", "right", False, 2),
])
def test_msub_requires_a_single_use_i64_product_on_the_right(dtype, side, shared, expected):
    b = Builder()
    x, y = b.argument(dtype), b.argument(dtype)
    product = b.binary("mul", x, y)
    other = product if shared else x
    operands = (product, other) if side == "left" else (other, product)
    assert cost(b.finish(b.binary("sub", *operands)), ARM) == expected
