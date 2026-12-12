"""Binary32 subnormals in @gpu.kernel arithmetic and comparisons.

The device's float arithmetic and comparisons read a subnormal operand as
zero and flush a subnormal result to zero, under every math mode (measured on
Apple7 and Apple8). The maintainer chose to keep Python's binary32 meaning
(2026-12-05): kernel +, -, *, /, the comparisons, min() and max() of binary32
values lower to pcc_rt helpers that keep subnormals. These tests pin the
lowering, the IR contract and the literal spelling; the helpers' values are
checked on the device by tests/gpu_hardware/test_metal_device_runtime.py and
tests/gpu_hardware/test_gpu_kernel_launch.py.
"""

from __future__ import annotations

import ast

import pytest

from pcc.kernel_ir import metal_finalize
from pcc.kernel_ir.entry import lower_function_to_kernel_ir, lower_function_to_metal
from pcc.kernel_ir.ir import (
    BufferParam,
    KernelFunc,
    KernelIRError,
    KernelModule,
    KernelOp,
    ScalarParam,
    ScalarType,
    validate_kernel,
)

PARAMS = "out: gpu.ptr_f32, n: gpu.i32, m: gpu.u32, x: gpu.f32, y: gpu.f32"


def _kernel(body: str) -> ast.FunctionDef:
    lines = "".join("    " + line + "\n" for line in body.strip("\n").splitlines())
    function = ast.parse(f"@gpu.kernel\ndef k({PARAMS}):\n{lines}").body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


def _stored(body: str) -> dict:
    op = lower_function_to_kernel_ir(_kernel(body)).funcs[0].body[-1]
    assert op.op == "indexed_store"
    return op.attrs["value"]


def _condition(body: str) -> dict:
    func = lower_function_to_kernel_ir(_kernel(body)).funcs[0]
    return next(op for op in func.body if op.op == "if_begin").attrs["condition"]


def _metal(body: str) -> str:
    return lower_function_to_metal(_kernel(body))


def _name(name: str) -> dict:
    return {"kind": "name", "name": name}


def test_binary32_arithmetic_and_comparisons_lower_to_the_helpers():
    assert _stored("out[0] = x + y") == {
        "kind": "binary", "op": "add", "dtype": "f32", "left": _name("x"), "right": _name("y"),
    }
    assert _stored("out[0] = x - n")["dtype"] == "f32"
    assert _condition("if x < y:\n    out[0] = 1.0") == {
        "kind": "compare", "op": "lt", "dtype": "f32", "left": _name("x"), "right": _name("y"),
    }
    # A literal that is a binary32 value compares as one, exactly.
    assert _condition("if 0 >= x:\n    out[0] = 1.0") == {
        "kind": "compare", "op": "ge", "dtype": "f32",
        "left": {"kind": "literal", "value": 0.0}, "right": _name("x"),
    }
    metal = _metal(
        "out[0] = x + y\nout[1] = x - y\nout[2] = x * y\nout[3] = x / y\n"
        "out[4] = min(x, y)\nout[5] = max(x, y)\nif x != 0:\n    out[6] = 1.0"
    )
    for call in (
        "pcc_rt::add_f32(x, y)", "pcc_rt::sub_f32(x, y)", "pcc_rt::mul_f32(x, y)",
        "pcc_rt::truediv_f32(x, y, ", "pcc_rt::min_f32(x, y)", "pcc_rt::max_f32(x, y)",
        "pcc_rt::ne_f32(x, 0.0f)",
    ):
        assert call in metal, call
    # Integer arithmetic and comparisons are the device's own, as before.
    assert "pcc_rt::add_i32(n, 1, 16u, pcc_fault)" in _metal("out[0] = n + 1")
    assert "(n > 0)" in _metal("if n > 0:\n    out[0] = 1.0")
    assert _condition("if n > 0:\n    out[0] = 1.0").keys() == {"kind", "op", "left", "right"}
    # Negation and abs() change only the sign bit, which the device keeps.
    assert "(-(x))" in _metal("out[0] = -x")
    assert "fabs(x)" in _metal("out[0] = abs(x)")


def test_a_subnormal_literal_is_written_as_its_bits():
    literal = metal_finalize._f32_literal
    assert literal(1e-40) == "as_type<float>(0x000116c2u)"
    assert literal(-(2.0 ** -149)) == "as_type<float>(0x80000001u)"
    assert literal(2.0 ** -126) == "1.1754943508222875e-38f"
    assert literal(0.0) == "0.0f" and literal(-0.0) == "-0.0f"
    assert "pcc_rt::mul_f32(x, as_type<float>(0x000116c2u))" in _metal("out[0] = x * 1e-40")


def test_the_runtime_uses_no_device_float_comparison_for_python_meaning():
    runtime = metal_finalize.PYTHON_RUNTIME_MSL
    # Only a zero divisor raises; a subnormal one is compared by its bits.
    assert "if (ay == 0u) { fault_at(fault, site | 1u); return 0.0f; }" in runtime
    assert "b == 0.0f" not in runtime
    # A binary32 against an integer compares through the exact helpers.
    assert "g != f" not in runtime
    assert (
        "inline bool cmp_lt(float f, long i) { float g = (float)i; "
        "return ne_f32(g, f) ? lt_f32(f, g) : (long)f < i; }"
    ) in runtime


def _module(value: dict) -> KernelModule:
    params = (
        BufferParam("out", ScalarType.F32, rank=1),
        ScalarParam("x", ScalarType.F32),
        ScalarParam("y", ScalarType.F32),
        ScalarParam("count", ScalarType.U32),
    )
    store = KernelOp(
        "indexed_store", ("out", "x", "y"),
        {"index": {"kind": "literal", "value": 0}, "value": value},
    )
    return KernelModule(
        "tiny",
        funcs=(KernelFunc(
            "tiny", params=params, body=(KernelOp("launch_guard", ("count",)), store),
            grid=(1,), threads=256,
        ),),
    )


def _compare_value(op: str, **extra) -> dict:
    # A binary32 store of a comparison: 1.0 or 0.0 through a conversion.
    return {
        "kind": "convert", "to": "f32", "from": "bool",
        "value": {"kind": "compare", "op": op, "left": _name("x"), "right": _name("y"), **extra},
    }


def test_the_validator_accepts_dtype_f32_only_where_a_helper_exists():
    binary = {"kind": "binary", "op": "add", "left": _name("x"), "right": _name("y")}
    validate_kernel(_module(binary))
    validate_kernel(_module(dict(binary, dtype="f32")))
    validate_kernel(_module(dict(binary, op="mul", dtype="f32")))
    with pytest.raises(KernelIRError, match="unsupported binary 'add' on 'i32'"):
        validate_kernel(_module(dict(binary, dtype="i32")))
    with pytest.raises(KernelIRError, match="unsupported binary 'div' on 'f32'"):
        validate_kernel(_module(dict(binary, op="div", dtype="f32")))
    validate_kernel(_module(_compare_value("lt")))
    validate_kernel(_module(_compare_value("lt", dtype="f32")))
    with pytest.raises(KernelIRError, match="unsupported compare on 'u32'"):
        validate_kernel(_module(_compare_value("lt", dtype="u32")))
    with pytest.raises(KernelIRError, match="has unexpected fields"):
        validate_kernel(_module(dict(binary, site=1)))
