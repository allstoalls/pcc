"""Arithmetic in ``@gpu.kernel`` with Python's meaning: lowering, Kernel IR
validation, Metal shape and the host's status decoding.

Python semantics (The Python Language Reference): section 6.7, binary
arithmetic -- ``/`` is true division, ``//`` floors, ``%`` takes the divisor's
sign, and a zero divisor raises ZeroDivisionError; section 6.10.1, numbers of
different types compare by their mathematical values. Built-in ``float()`` and
``int()`` (Library Reference, "Built-in Functions"): ``int()`` truncates toward
zero and raises ValueError for NaN and OverflowError for infinity. A kernel's
float is binary32 (IEEE 754): every float operation rounds once to binary32,
so the device compiles with safe math and FMA contraction off (Metal Shading
Language specification, the ``fp contract`` pragma and ``MTLMathMode``).

The executed counterpart is
``tests/gpu_hardware/test_gpu_kernel_launch.py::test_cli_kernel_arithmetic_matches_binary32_python``
and the raising gates beside it.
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
from pcc.kernel_ir.gpu_host_launch import COUNT_LIMIT, render_launch_prelude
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


def _func(body: str, params: str = PARAMS) -> KernelFunc:
    return lower_function_to_kernel_ir(_kernel(body, params)).funcs[0]


def _ops(func: KernelFunc) -> list[KernelOp]:
    """The kernel's own ops, after the launch guard and the fault scope that a
    kernel which indexes a buffer has."""
    ops = list(func.body)
    assert ops[0].op == "launch_guard"
    return ops[2:] if ops[1].op == "fault_scope" else ops[1:]


def _value(body: str) -> dict:
    """The expression of the kernel's last statement, ``out[0] = ...``."""
    op = _func(body).body[-1]
    assert op.op == "indexed_store"
    return op.attrs["value"]


def _int_value(body: str) -> dict:
    """The integer expression stored by ``out[0] = ...``, inside the
    conversion a binary32 buffer applies to it."""
    stored = _value(body)
    assert stored["kind"] == "convert" and stored["to"] == "f32"
    return stored["value"]


def _metal(body: str, params: str = PARAMS) -> str:
    return lower_function_to_metal(_kernel(body, params))


def _name(name: str) -> dict:
    return {"kind": "name", "name": name}


def test_true_division_converts_integers_to_binary32_and_can_raise():
    assert _value("out[0] = n / 2") == {
        "kind": "checked_binary",
        "op": "truediv",
        "dtype": "f32",
        "left": {"kind": "convert", "to": "f32", "from": "i32", "value": _name("n")},
        "right": {"kind": "literal", "value": 2.0},
        "site": 1,
    }
    assert _value("out[0] = x / y")["left"] == _name("x")
    func = _func("out[0] = x / y")
    assert [op.op for op in func.body[:2]] == ["launch_guard", "fault_scope"]
    assert [(p.name, p.dtype) for p in func.params[-3:]] == [
        ("pcc_count", ScalarType.U32), ("pcc_status", ScalarType.U32),
        ("pcc_len_out", ScalarType.U32),
    ]
    metal = _metal("q = n / 2\nout[0] = q")
    assert "float q = pcc_rt::truediv_f32(((float)(n)), 2.0f, 16u, pcc_fault);" in metal
    assert (
        "if (pcc_fault != 0xFFFFFFFFu) { pcc_rt::report(pcc_status, gid, pcc_fault); "
        "return; }"
    ) in metal
    assert "#pragma METAL fp contract(off)" in metal


def test_floor_division_and_modulo_are_integer_operations():
    floor = _int_value("out[0] = n // 3")
    assert (floor["op"], floor["dtype"]) == ("floordiv", "i32")
    modulo = _int_value("out[0] = m % 7")
    assert (modulo["op"], modulo["dtype"]) == ("mod", "u32")
    # A literal takes the other operand's type when its value fits.
    assert _int_value("out[0] = 7 // m")["dtype"] == "u32"
    metal = _metal("out[0] = n % -3")
    assert "pcc_rt::mod_i32(n, -3, 16u, pcc_fault)" in metal
    with pytest.raises(GpuKernelError, match=r"GPU // mixes i32 and u32"):
        _func("out[0] = n // m")
    with pytest.raises(GpuKernelError, match=r"GPU % mixes i32 and u32"):
        _func("out[0] = m % -1")
    with pytest.raises(GpuKernelError, match=r"GPU // on f32 values is not supported"):
        _func("out[0] = x // 2")


def test_float_and_int_conversions():
    assert _value("out[0] = float(n)") == {
        "kind": "convert", "to": "f32", "from": "i32", "value": _name("n"),
    }
    assert _value("out[0] = float(x)") == _name("x")
    assert _value("out[0] = float(True)")["from"] == "bool"
    assert _int_value("out[0] = int(x)") == {
        "kind": "checked_convert", "to": "i32", "from": "f32", "value": _name("x"),
        "site": 1,
    }
    assert _int_value("out[0] = int(m)")["from"] == "u32"
    assert _int_value("out[0] = int(n)") == _name("n")
    assert _int_value("out[0] = int(False)") == {
        "kind": "convert", "to": "i32", "from": "bool",
        "value": {"kind": "literal", "value": False},
    }
    metal = _metal("t = int(x) + int(m)\nout[0] = t")
    assert "pcc_rt::int_from_f32(x, 16u, pcc_fault)" in metal
    assert "pcc_rt::int_from_u32(m, 32u, pcc_fault)" in metal
    for call in ("float(x, y)", "int(x, base=2)", "float(*n)"):
        with pytest.raises(GpuKernelError, match="takes one positional argument"):
            _func(f"out[0] = {call}")


def test_comparisons_compare_values_exactly():
    def condition(text: str) -> dict:
        op = _ops(_func(f"if {text}:\n    out[0] = 1.0"))[0]
        assert op.op == "if_begin"
        return op.attrs["condition"]

    wide_n = {"kind": "convert", "to": "i64", "from": "i32", "value": _name("n")}
    wide_m = {"kind": "convert", "to": "i64", "from": "u32", "value": _name("m")}
    # i32 against u32: both widened, so a negative i32 stays below every u32.
    assert condition("n < m") == {
        "kind": "compare", "op": "lt", "left": wide_n, "right": wide_m,
    }
    assert condition("m < 5")["right"] == {"kind": "literal", "value": 5}
    # A binary32 value against an integer that may not be a binary32 value.
    assert condition("n > x") == {
        "kind": "compare_exact", "op": "gt", "left": wide_n, "right": _name("x"),
    }
    assert condition("x <= 3") == {
        "kind": "compare", "op": "le", "dtype": "f32", "left": _name("x"),
        "right": {"kind": "literal", "value": 3.0},
    }
    assert condition("x == 16777217")["kind"] == "compare_exact"
    metal = _metal("if n > x:\n    out[0] = 1.0")
    assert "pcc_rt::cmp_lt(x, ((long)(n)))" in metal
    assert "inline bool cmp_lt(float f, long i)" in metal
    with pytest.raises(GpuKernelError, match="incompatible GPU comparison types"):
        condition("(n < 1) == 1")


def test_a_name_keeps_the_type_of_its_first_value():
    with pytest.raises(GpuKernelError, match=r"scalar 'j' would change from i32 to f32; "
                       r"convert the value with int\(\)"):
        _func("j = 0\nj = j + 0.5\nout[0] = j")
    with pytest.raises(GpuKernelError, match=r"would change from f32 to i32; convert "
                       r"the value with float\(\)"):
        _func("acc = 0.0\nacc = n\nout[0] = acc")
    with pytest.raises(GpuKernelError, match="would change from i32 to u32"):
        _func("j = 0\nj = 3000000000\nout[0] = j")
    # An integer literal whose value the name's type holds is that value.
    reset = _ops(_func("acc = 0.0\nacc = 1\nout[0] = acc"))[1]
    assert reset.attrs["expr"] == {"kind": "literal", "value": 1.0}


def test_integers_stored_into_binary32_buffers_are_converted():
    assert _value("out[0] = n") == {
        "kind": "convert", "to": "f32", "from": "i32", "value": _name("n"),
    }
    assert _value("out[0] = 3") == {"kind": "literal", "value": 3.0}


def test_range_bounds_have_one_integer_type():
    loop = _ops(_func("for i in range(m):\n    out[i] = 1.0"))[0]
    assert loop.attrs["dtype"] == "u32"
    with pytest.raises(GpuKernelError, match=r"GPU range\(\) mixes i32 and u32"):
        _func("for i in range(n, m):\n    out[i] = 1.0")
    with pytest.raises(GpuKernelError, match=r"GPU range\(\) mixes i32 and u32"):
        _func("for i in range(-1, m):\n    out[0] = 1.0")


def test_float_literals_are_binary32_values():
    with pytest.raises(GpuKernelError, match="does not fit binary32"):
        _func("out[0] = 1e39")
    # The binary32 value's shortest decimal with an f suffix: an unsuffixed
    # binary64 decimal could be rounded twice.
    assert "const auto pcc_value = 0.10000000149011612f;" in _metal("out[0] = 0.1")


def test_fault_sites_follow_python_evaluation_order():
    # The value is evaluated before the target's index; within it, operands
    # before the operation that uses them.
    store = _func("out[int(x)] = float(n // m) + x / y", "out: gpu.ptr_f32, n: gpu.u32, "
                  "m: gpu.u32, x: gpu.f32, y: gpu.f32").body[-1]
    value, index = store.attrs["value"], store.attrs["index"]
    assert value["left"]["value"]["site"] == 1
    assert value["right"]["site"] == 2
    # The index is evaluated, then checked against the buffer.
    assert index["index"]["site"] == 3
    assert index["kind"] == "checked_index" and index["site"] == 4


def test_launch_supplied_names_avoid_kernel_names():
    func = _func("pcc_count = 1\npcc_status = 2\npcc_len_out = 3\nout[0] = n / pcc_count")
    assert [p.name for p in func.params[-3:]] == ["_pcc_count", "_pcc_status", "_pcc_len_out"]
    # A kernel that neither indexes a buffer nor raises has no status word.
    quiet = _func("z = x + y")
    assert [p.name for p in quiet.params[-1:]] == ["pcc_count"]
    assert [op.op for op in quiet.body] == ["launch_guard", "scalar_assign"]


def test_statements_that_can_raise_check_before_their_effect():
    store = _metal("out[int(x)] = y / x")
    assert (
        "        const auto pcc_value = pcc_rt::truediv_f32(y, x, 16u, pcc_fault);\n"
        "        const auto pcc_index = pcc_rt::item((long)(pcc_rt::int_from_f32(x, 32u, "
        "pcc_fault)), pcc_len_out, 56u, pcc_fault);\n"
        "        if (pcc_fault != 0xFFFFFFFFu) { pcc_rt::report(pcc_status, gid, "
        "pcc_fault); return; }\n"
        "        out[pcc_index] = pcc_value;"
    ) in store
    branch = _metal("if n // 2 > 1:\n    out[0] = 1.0")
    assert "const bool pcc_condition = (pcc_rt::floordiv_i32(n, 2, 16u, pcc_fault) > 1);" in branch
    assert "if (pcc_condition) {" in branch
    loop = _metal("j = 0\nwhile j < n // 2:\n    j = j + 1\nout[0] = j")
    assert "while (true) {" in loop
    assert "if (!pcc_condition) { break; }" in loop
    bounded = _metal("for i in range(n // 2):\n    out[i] = 1.0")
    assert "const long pcc_for0_last = (long)(pcc_rt::floordiv_i32(n, 2, 16u, pcc_fault));" in bounded
    assert (
        "for (long pcc_for0_at = (long)(pcc_for0_first), pcc_for0_stop = "
        "(long)(pcc_for0_last);"
    ) in bounded


def _module(*body: KernelOp, extra: tuple = ()) -> KernelModule:
    params = (
        BufferParam("out", ScalarType.F32, rank=1),
        ScalarParam("n", ScalarType.I32),
        ScalarParam("count", ScalarType.U32),
        BufferParam("status", ScalarType.U32, rank=1),
        *extra,
    )
    return KernelModule(
        "arith",
        funcs=(KernelFunc("arith", params=params, body=body, grid=(1,), threads=256),),
    )


_GUARD = KernelOp("launch_guard", ("count",))
_SCOPE = KernelOp("fault_scope", ("status",))


def _store(value: dict) -> KernelOp:
    return KernelOp(
        "indexed_store", ("out", "n"),
        {"index": {"kind": "literal", "value": 0}, "value": value},
    )


_DIVIDE = {
    "kind": "checked_binary", "op": "floordiv", "dtype": "i32",
    "left": _name("n"), "right": {"kind": "literal", "value": 2}, "site": 1,
}


def test_validator_accepts_the_launch_prefix_and_checked_operations():
    validate_kernel(_module(_GUARD, _SCOPE, _store(_DIVIDE)))
    validate_kernel(_module(_GUARD, _store({
        "kind": "compare_exact", "op": "lt", "left": {"kind": "literal", "value": 1.0},
        "right": {"kind": "convert", "to": "i64", "from": "i32", "value": _name("n")},
    })))


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ((_GUARD, _store(_DIVIDE)), "can raise but no fault_scope precedes it"),
        ((_SCOPE, _GUARD), "fault_scope must be op 1"),
        ((_GUARD, KernelOp("launch_guard", ("count",))), "launch_guard must be op 0"),
        ((KernelOp("launch_guard", ("n",)),), "must name a u32 scalar parameter"),
        ((_GUARD, KernelOp("fault_scope", ("out",))), "must name a u32 buffer parameter"),
        ((KernelOp("launch_guard", ("count",), {"x": 1}),), "takes one parameter name"),
        ((_GUARD, _SCOPE, _store(dict(_DIVIDE, site=0))), "bad fault site 0"),
        ((_GUARD, _SCOPE, _store(dict(_DIVIDE, dtype="f32"))),
         "unsupported checked binary 'floordiv' on 'f32'"),
        ((_GUARD, _SCOPE, _store(dict(_DIVIDE, op="truediv"))),
         "unsupported checked binary 'truediv' on 'i32'"),
        ((_GUARD, _store({"kind": "convert", "to": "i32", "from": "f32",
                          "value": _name("n")})), "unsupported conversion 'f32' -> 'i32'"),
        ((_GUARD, _SCOPE, _store({"kind": "checked_convert", "to": "u32", "from": "f32",
                                  "value": _name("n"), "site": 1})),
         "unsupported checked conversion"),
        ((_GUARD, _store({"kind": "compare_exact", "op": "lt", "left": _name("n"),
                          "right": _name("n")})), "one integer side converted to i64"),
    ],
)
def test_validator_refuses_malformed_arithmetic(body, message):
    with pytest.raises(KernelIRError, match=message):
        validate_kernel(_module(*body))


def _helpers(kernel_source: str) -> dict:
    """The launch helpers that decode a launch, executed as CPython."""
    launch = lower_function_to_launch(ast.parse(kernel_source).body[0])
    prelude = ast.parse(render_launch_prelude([launch]))
    wanted = [
        node for node in prelude.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"_pcc_gpu_check_status", "_pcc_gpu_count", "_pcc_gpu_word_bytes",
                          "_pcc_gpu_u32_bytes"}
    ]
    namespace: dict = {}
    exec(compile(ast.Module(wanted, []), "<prelude>", "exec"), namespace)
    return namespace


RAISING = """\
@gpu.kernel
def k(out: gpu.ptr_f32, d: gpu.i32):
    out[0] = 1.0 / d
"""


def test_the_launch_raises_the_recorded_exception_and_leaves_buffers_unchanged():
    helpers = _helpers(RAISING)
    check = helpers["_pcc_gpu_check_status"]
    assert check(b"\xff\xff\xff\xff") is None
    cases = {
        metal_finalize.FAULT_ZERO_DIVISION: (ZeroDivisionError, "division by zero"),
        metal_finalize.FAULT_INT_NAN: (ValueError, "cannot convert float NaN to integer"),
        metal_finalize.FAULT_INT_INFINITY: (
            OverflowError, "cannot convert float infinity to integer"),
        metal_finalize.FAULT_INT_RANGE: (OverflowError, "int() result does not fit gpu.i32"),
    }
    for code, (error, message) in cases.items():
        word = (37 << 4) | code
        with pytest.raises(error) as raised:
            check(struct.pack("<I", word))
        assert str(raised.value) == message
    # Python raises these same messages for the same operations.
    for text, (error, message) in {
        "1 / 0": cases[metal_finalize.FAULT_ZERO_DIVISION],
        "int(float('nan'))": cases[metal_finalize.FAULT_INT_NAN],
        "int(float('inf'))": cases[metal_finalize.FAULT_INT_INFINITY],
    }.items():
        with pytest.raises(error, match=message):
            eval(text)

    launch = lower_function_to_launch(ast.parse(RAISING).body[0])
    assert [(b.name, b.role) for b in launch.bindings] == [
        ("out", "argument"), ("d", "argument"), ("pcc_count", "count"),
        ("pcc_status", "status"), ("pcc_len_out", "length:out"),
    ]
    launcher = ast.unparse(next(
        node for node in ast.parse(render_launch_prelude([launch])).body
        if isinstance(node, ast.FunctionDef) and node.name == "_pcc_gpu_launch_k"
    ))
    assert "b'\\xff\\xff\\xff\\xff\\x00\\x00\\x00\\x00'" in launcher
    assert "[1, 0, 0, 1, 0]" in launcher
    # The status is checked, by _pcc_gpu_run, before any caller buffer is
    # written back.
    assert launcher.index("_pcc_gpu_run(") < launcher.index(
        "__pcc_a0[0:len(__pcc_data0)] = __pcc_data0"
    )


def test_the_thread_count_is_bounded_by_the_fault_key():
    count = _helpers(RAISING)["_pcc_gpu_count"]
    assert count(COUNT_LIMIT) == COUNT_LIMIT == 1 << 28
    with pytest.raises(ValueError, match="count must be at most 268435456"):
        count(COUNT_LIMIT + 1)
    with pytest.raises(ValueError, match="count must be at least 1"):
        count(0)
