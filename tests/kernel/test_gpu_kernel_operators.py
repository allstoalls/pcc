"""Unary, Boolean and built-in operators in ``@gpu.kernel`` with Python's
meaning, and integer results checked against their type.

Python semantics (The Python Language Reference): section 6.6, unary ``-``
and ``+``; section 6.7, ``+``, ``-`` and ``*`` of integers are exact; section
6.11, ``and`` and ``or`` evaluate their right operand only when the left one
does not decide the result, and ``not`` negates a truth value. Built-in
``abs()``, ``min()`` and ``max()`` (Library Reference, "Built-in Functions"):
``min``/``max`` return the first of several minimal (maximal) items, so a
later item replaces the current one only if it compares less (greater).

A kernel's integers have a fixed type, i32 or u32. Python's integers have no
width, so a result outside the type raises OverflowError instead of wrapping.

The executed counterparts are
``tests/gpu_hardware/test_gpu_kernel_launch.py::test_cli_kernel_operators_match_binary32_python``
and the raising gate beside it.
"""

from __future__ import annotations

import ast
import struct

import pytest

from pcc.kernel_ir import metal_finalize
from pcc.kernel_ir.entry import (
    GpuKernelError,
    lower_function_to_kernel_ir,
    lower_function_to_launch,
    lower_function_to_metal,
)
from pcc.kernel_ir.gpu_host_launch import render_launch_prelude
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


def _kernel(body: str, params: str = PARAMS) -> ast.FunctionDef:
    lines = "".join("    " + line + "\n" for line in body.strip("\n").splitlines())
    function = ast.parse(f"@gpu.kernel\ndef k({params}):\n{lines}").body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


def _func(body: str) -> KernelFunc:
    return lower_function_to_kernel_ir(_kernel(body)).funcs[0]


def _stored(body: str) -> dict:
    """The value of the kernel's last statement, ``out[0] = ...``, inside the
    conversion a binary32 buffer applies to an integer."""
    op = _func(body).body[-1]
    assert op.op == "indexed_store"
    value = op.attrs["value"]
    if value["kind"] == "convert" and value["to"] == "f32":
        return value["value"]
    return value


def _condition(body: str) -> dict:
    op = next(op for op in _func(body).body if op.op == "if_begin")
    return op.attrs["condition"]


def _metal(body: str) -> str:
    return lower_function_to_metal(_kernel(body))


def _name(name: str) -> dict:
    return {"kind": "name", "name": name}


def _literal(value) -> dict:
    return {"kind": "literal", "value": value}


def test_integer_add_sub_and_mul_are_checked_in_their_type():
    assert _stored("out[0] = n + 1") == {
        "kind": "checked_binary", "op": "add", "dtype": "i32",
        "left": _name("n"), "right": _literal(1), "site": 1,
    }
    assert _stored("out[0] = m - 1")["dtype"] == "u32"
    assert _stored("out[0] = 3000000000 * m")["dtype"] == "u32"
    with pytest.raises(GpuKernelError, match=r"GPU \* mixes i32 and u32 values"):
        _func("out[0] = n * m")
    with pytest.raises(GpuKernelError, match=r"GPU - mixes i32 and u32 values"):
        _func("out[0] = n - m")
    assert "pcc_rt::add_i32(n, 1, 16u, pcc_fault)" in _metal("out[0] = n + 1")
    # -2**31 // -1 does not fit i32 either.
    assert "return fit_i32(q, site, fault);" in metal_finalize.PYTHON_RUNTIME_MSL


def test_float_arithmetic_converts_an_integer_operand_first():
    assert _stored("out[0] = x + n") == {
        "kind": "binary", "op": "add", "dtype": "f32",
        "left": _name("x"),
        "right": {"kind": "convert", "to": "f32", "from": "i32", "value": _name("n")},
    }
    assert _stored("out[0] = x * 2")["right"] == _literal(2.0)
    assert "pcc_rt::mul_f32(x, 2.0f)" in _metal("out[0] = x * 2")


def test_negation_and_unary_plus():
    assert _stored("out[0] = -x") == {
        "kind": "unary", "op": "neg", "dtype": "f32", "value": _name("x"),
    }
    assert _stored("out[0] = -n") == {
        "kind": "checked_unary", "op": "neg", "dtype": "i32", "value": _name("n"),
        "site": 1,
    }
    assert _stored("out[0] = +n") == _name("n")
    # A negated negative literal stays one Metal expression.
    assert "(-(-1.5f))" in _metal("out[0] = -(-1.5)")
    assert "pcc_rt::neg_i32(n, 16u, pcc_fault)" in _metal("out[0] = -n")
    with pytest.raises(GpuKernelError, match="negation of a u32 value"):
        _func("out[0] = -m")
    with pytest.raises(GpuKernelError, match="takes an i32/u32/f32 value, got bool"):
        _func("out[0] = -(n > 1)")
    with pytest.raises(GpuKernelError, match="unary operator Invert is not supported"):
        _func("out[0] = ~n")


def test_and_or_not_take_bool_values_and_short_circuit():
    condition = _condition("if n > 0 and 10 // n > 1:\n    out[0] = 1.0")
    assert condition["kind"] == "logical" and condition["op"] == "and"
    assert condition["right"]["left"]["kind"] == "checked_binary"
    # && evaluates the division only when n > 0, as Python's and does.
    assert (
        "const bool pcc_condition = ((n > 0) && "
        "(pcc_rt::floordiv_i32(10, n, 16u, pcc_fault) > 1));"
    ) in _metal("if n > 0 and 10 // n > 1:\n    out[0] = 1.0")
    chained = _condition("if n > 0 or m > 1 or x > y:\n    out[0] = 1.0")
    assert chained["op"] == "or" and chained["left"]["op"] == "or"
    assert chained["right"] == {
        "kind": "compare", "op": "gt", "dtype": "f32", "left": _name("x"), "right": _name("y"),
    }
    assert _condition("if not n > 0:\n    out[0] = 1.0") == {
        "kind": "not",
        "value": {"kind": "compare", "op": "gt", "left": _name("n"), "right": _literal(0)},
    }
    assert "(!((n > 0)))" in _metal("if not n > 0:\n    out[0] = 1.0")
    with pytest.raises(GpuKernelError, match="GPU and takes bool values, got i32"):
        _func("if n and m > 1:\n    out[0] = 1.0")
    with pytest.raises(GpuKernelError, match="GPU not takes a bool value, got f32"):
        _func("if not x:\n    out[0] = 1.0")


def test_abs_is_exact_for_floats_and_checked_for_i32():
    assert _stored("out[0] = abs(x)") == {
        "kind": "unary", "op": "abs", "dtype": "f32", "value": _name("x"),
    }
    assert "fabs(x)" in _metal("out[0] = abs(x)")
    assert _stored("out[0] = abs(n)")["kind"] == "checked_unary"
    assert "pcc_rt::abs_i32(n, 16u, pcc_fault)" in _metal("out[0] = abs(n)")
    assert _stored("out[0] = abs(m)") == _name("m")
    with pytest.raises(GpuKernelError, match="abs\\(\\) takes an i32/u32/f32 value"):
        _func("out[0] = abs(n > 0)")
    with pytest.raises(GpuKernelError, match="abs\\(\\) takes one positional argument"):
        _func("out[0] = abs(x, y)")


def test_min_and_max_keep_the_first_of_equal_or_unordered_values():
    assert _stored("out[0] = min(x, y)") == {
        "kind": "minmax", "op": "min", "dtype": "f32",
        "left": _name("x"), "right": _name("y"),
    }
    assert "pcc_rt::min_f32(x, y)" in _metal("out[0] = min(x, y)")
    # Three arguments fold from the left; a literal takes the others' type.
    assert _stored("out[0] = max(n, 0, 5)") == {
        "kind": "minmax", "op": "max", "dtype": "i32",
        "left": {
            "kind": "minmax", "op": "max", "dtype": "i32",
            "left": _name("n"), "right": _literal(0),
        },
        "right": _literal(5),
    }
    assert _stored("out[0] = min(m, 5)")["dtype"] == "u32"
    assert _stored("out[0] = max(x, 0)")["right"] == _literal(0.0)
    assert "pcc_rt::py_min<uint>(m, 5)" in _metal("out[0] = min(m, 5)")
    runtime = metal_finalize.PYTHON_RUNTIME_MSL
    assert "inline T py_min(T a, T b) { return b < a ? b : a; }" in runtime
    assert "inline T py_max(T a, T b) { return b > a ? b : a; }" in runtime
    assert "inline float min_f32(float a, float b) { return lt_f32(b, a) ? b : a; }" in runtime
    assert "inline float max_f32(float a, float b) { return gt_f32(b, a) ? b : a; }" in runtime


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("out[0] = min(n, m)", r"min\(\) mixes i32 and u32 values"),
        ("out[0] = max(x, n)", r"max\(\) mixes f32 and i32 values"),
        ("out[0] = min(m, -1)", r"min\(\) argument -1 does not fit u32"),
        ("out[0] = max(x, 16777217)", r"max\(\) argument 16777217 does not fit f32"),
        ("out[0] = min(x)", r"min\(\) takes two or more positional arguments"),
        ("out[0] = max(x, y, key=None)", r"max\(\) takes positional arguments only"),
        ("out[0] = min(n > 0, n > 1)", r"min\(\) takes i32/u32/f32 values"),
    ],
)
def test_min_and_max_refuse_values_without_one_type(body, message):
    with pytest.raises(GpuKernelError, match=message):
        _func(body)


def test_fault_sites_follow_python_evaluation_order():
    value = _stored("out[0] = -n + abs(n) * 2")
    assert value["site"] == 4
    assert value["left"]["site"] == 1
    assert value["right"]["left"]["site"] == 2
    assert value["right"]["site"] == 3


def _module(*body: KernelOp) -> KernelModule:
    params = (
        BufferParam("out", ScalarType.F32, rank=1),
        ScalarParam("n", ScalarType.I32),
        ScalarParam("count", ScalarType.U32),
        BufferParam("status", ScalarType.U32, rank=1),
    )
    return KernelModule(
        "ops",
        funcs=(KernelFunc("ops", params=params, body=body, grid=(1,), threads=256),),
    )


_GUARD = KernelOp("launch_guard", ("count",))
_SCOPE = KernelOp("fault_scope", ("status",))
_COMPARE = {"kind": "compare", "op": "gt", "left": _name("n"), "right": _literal(0)}


def _names(record) -> set[str]:
    if not isinstance(record, dict):
        return set()
    found = {record["name"]} if record.get("kind") == "name" else set()
    return found.union(*(_names(value) for value in record.values()))


def _store(value: dict) -> KernelOp:
    """``out[0] = value``; a store lists the buffer and the names it reads."""
    args = ("out", *sorted(_names(value)))
    return KernelOp("indexed_store", args, {"index": _literal(0), "value": value})


_NEGATE = {"kind": "checked_unary", "op": "neg", "dtype": "i32", "value": _name("n"),
           "site": 1}
_ADD = {"kind": "checked_binary", "op": "add", "dtype": "i32", "left": _name("n"),
        "right": _literal(1), "site": 1}
_MIN = {"kind": "minmax", "op": "min", "dtype": "i32", "left": _name("n"),
        "right": _literal(1)}
_HALF = {"kind": "unary", "op": "abs", "dtype": "f32", "value": _literal(-0.5)}


def test_validator_accepts_the_operator_records():
    validate_kernel(_module(
        _GUARD, _SCOPE, _store(_NEGATE), _store(_ADD), _store(_MIN), _store(_HALF),
        KernelOp("if_begin", ("n",), {"condition": {
            "kind": "logical", "op": "or", "left": {"kind": "not", "value": _COMPARE},
            "right": _COMPARE,
        }}),
        KernelOp("if_end"),
    ))


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ((_GUARD, _store(_NEGATE)), "can raise but no fault_scope precedes it"),
        ((_GUARD, _store(_ADD)), "can raise but no fault_scope precedes it"),
        ((_GUARD, _SCOPE, _store(dict(_ADD, dtype="f32"))),
         "unsupported checked binary 'add' on 'f32'"),
        ((_GUARD, _SCOPE, _store(dict(_NEGATE, dtype="f32"))),
         "unsupported checked_unary 'neg' on 'f32'"),
        ((_GUARD, _store(dict(_HALF, dtype="i32"))), "unsupported unary 'abs' on 'i32'"),
        ((_GUARD, _store(dict(_HALF, site=1))), "unary expression has unexpected fields"),
        ((_GUARD, _SCOPE, _store({k: v for k, v in _NEGATE.items() if k != "site"})),
         "checked_unary expression has unexpected fields"),
        ((_GUARD, _store(dict(_MIN, dtype="bool"))), "unsupported minmax dtype 'bool'"),
        ((_GUARD, _store(dict(_MIN, op="sum"))), "unsupported minmax op 'sum'"),
        ((_GUARD, _store({k: v for k, v in _MIN.items() if k != "dtype"})),
         "minmax expression has unexpected fields"),
        ((_GUARD, _store({"kind": "logical", "op": "xor", "left": _COMPARE,
                          "right": _COMPARE})), "unsupported logical op 'xor'"),
        ((_GUARD, _store({"kind": "not", "value": _COMPARE, "op": "not"})),
         "not expression has unexpected fields"),
    ],
)
def test_validator_refuses_malformed_operator_records(body, message):
    with pytest.raises(KernelIRError, match=message):
        validate_kernel(_module(*body))


def test_the_launch_raises_overflow_for_integer_results_outside_their_type():
    launch = lower_function_to_launch(ast.parse(
        "@gpu.kernel\ndef k(out: gpu.ptr_f32, d: gpu.i32):\n    out[0] = d + 1\n"
    ).body[0])
    prelude = ast.parse(render_launch_prelude([launch]))
    check = next(
        node for node in prelude.body
        if isinstance(node, ast.FunctionDef) and node.name == "_pcc_gpu_check_status"
    )
    namespace: dict = {}
    exec(compile(ast.Module([check], []), "<prelude>", "exec"), namespace)
    for code, message in {
        metal_finalize.FAULT_I32_RANGE: "integer result does not fit gpu.i32",
        metal_finalize.FAULT_U32_RANGE: "integer result does not fit gpu.u32",
    }.items():
        with pytest.raises(OverflowError) as raised:
            namespace["_pcc_gpu_check_status"](struct.pack("<I", (3 << 4) | code))
        assert str(raised.value) == message
