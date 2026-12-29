"""Compare a certified lane expression across structured CPU and Metal lowering."""

import pytest

from pcc.ir.eqsat.certificate import check
from pcc.ir.eqsat.optimize import optimize
from pcc.ir.structured.interpreter import execute
from pcc.ir.structured.kernel import lower_map
from pcc.ir.structured.model import Builder
from pcc.kernel_ir.cpu_reference import execute_static_indexed_reference
from pcc.kernel_ir.metal_finalize import MetalFinalizeError, emit_metal_source
from pcc.kernel_ir.tirx_adapter import lower_to_plain_tir
from tests.ir_evolution import _check_cpu_paths


def map_inputs():
    b = Builder()
    x = b.argument("i32")
    a = b.binary("sub", x, b.literal("i32", 11))
    y = b.binary("add", x, b.literal("i32", 7))
    difference = b.binary("sub", b.binary("mul", a, y), b.binary("mul", a, x))
    fn = b.finish(b.binary("add", difference, b.literal("i32", 2147483647)))
    values = (-2147483648, 2147483647, 65537, -65536, *range(-14, 14), -2147483647)
    matrix = tuple(tuple(values[i:i + 11]) for i in range(0, 33, 11))
    return fn, matrix


def test_selected_map_preserves_full_width_arithmetic_and_guard(monkeypatch):
    from pcc.proof import eqsat

    fn, matrix = map_inputs()
    selected = optimize(fn, "metal")
    assert check(fn, selected.function, selected.proof)
    _check_cpu_paths(selected.function)
    module = lower_map(fn, (3, 11))
    plain = lower_to_plain_tir(module)
    source = emit_metal_source(plain)
    assert source == emit_metal_source(module)
    assert source.index("gid >= 33u") < source.index("src[gid]") < source.index("out[gid]")
    assert source.count("as_type<int>(") == 3
    for op in "+-*":
        assert f") {op} as_type<uint>(" in source
    expected = tuple(tuple(execute(fn, (x,)) for x in row) for row in matrix)
    for program in (module, plain):
        output = execute_static_indexed_reference(program, {"src": matrix}).outputs["out"]
        assert tuple(tuple(value & 0xffffffff for value in row) for row in output) == expected
    monkeypatch.setattr(eqsat, "accepts", lambda *args: False)
    assert emit_metal_source(lower_map(fn, (3, 11))).count("as_type<int>(") == 6


@pytest.mark.parametrize("bad", ["dtype", "operand", "op", "result"])
def test_metal_rejects_an_untyped_or_unbound_wrapping_operation(bad):
    fn, _ = map_inputs()
    plain = lower_to_plain_tir(lower_map(fn, (3, 11)))
    ops = plain.funcs[0]["ops"]
    attrs = next(op["attrs"] for op in ops if op["attrs"].get("expr", {}).get("kind") == "wrapping_binary")
    if bad == "dtype":
        attrs["expr"]["dtype"] = "f32"
    elif bad == "operand":
        attrs["expr"]["left"]["name"] = "missing"
    elif bad == "op":
        attrs["expr"]["op"] = "div"
    else:
        attrs["dtype"] = "u32"
    with pytest.raises(MetalFinalizeError, match="wrapping"):
        emit_metal_source(plain)
