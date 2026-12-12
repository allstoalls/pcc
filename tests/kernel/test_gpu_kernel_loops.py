"""Loops in ``@gpu.kernel``: lowering, Kernel IR validation and Metal shape.

Python semantics (The Python Language Reference): section 8.3, the ``for``
statement, evaluates the iterable once and assigns each item to the target in
turn; section 8.2, the ``while`` statement; sections 7.9 and 7.10, ``break``
and ``continue``. Built-in ``range`` (Library Reference, "Ranges") computes its
items from ``start``, ``stop`` and a nonzero ``step``. Metal Shading Language
specification, section 1.4 (C++14 statements): ``for``, ``while``, ``break``
and ``continue`` are those of C++.

The executed counterpart is
``tests/gpu_hardware/test_gpu_kernel_launch.py::test_cli_kernel_loops_match_python``.
"""

from __future__ import annotations

import ast

import pytest

from pcc.kernel_ir.entry import (
    GpuKernelError,
    lower_function_to_kernel_ir,
    lower_function_to_metal,
)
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


def _kernel(body: str, params: str = "out: gpu.ptr_f32, n: gpu.i32, m: gpu.u32"):
    lines = "".join("    " + line + "\n" for line in body.strip("\n").splitlines())
    source = f"@gpu.kernel\ndef k({params}):\n{lines}"
    function = ast.parse(source).body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


def _ops(body: str) -> list[KernelOp]:
    """The kernel's own ops, after the launch guard every kernel starts with
    and the fault scope of a kernel that can raise."""
    ops = list(lower_function_to_kernel_ir(_kernel(body)).funcs[0].body)
    assert ops[0].op == "launch_guard"
    return ops[2:] if ops[1].op == "fault_scope" else ops[1:]


def test_for_range_lowers_to_a_bounded_loop_with_a_read_only_variable():
    ops = _ops("""
acc = 0.0
for i in range(n):
    acc = acc + out[i]
out[0] = acc
""")
    assert [op.op for op in ops] == [
        "scalar_assign", "for_begin", "scalar_assign", "for_end", "indexed_store",
    ]
    loop = ops[1]
    assert loop.attrs == {
        "var": "i",
        "dtype": "i32",
        "start": {"kind": "literal", "value": 0},
        "stop": {"kind": "name", "name": "n"},
        "step": 1,
    }
    assert loop.args == ("n",)
    metal = lower_function_to_metal(_kernel("""
acc = 0.0
for i in range(n):
    acc = acc + out[i]
out[0] = acc
"""))
    # The stop is evaluated once into the loop's own name and the counter is
    # 64-bit, so neither a later change of n nor the last step can change
    # the iteration.
    assert (
        "for (long pcc_for0_at = (long)(0), pcc_for0_stop = (long)(n); "
        "pcc_for0_at < pcc_for0_stop; pcc_for0_at += 1) {"
    ) in metal
    assert "const int i = (int)pcc_for0_at;" in metal


def test_range_forms_and_loop_variable_type():
    one = _ops("for i in range(m):\n    out[i] = 1.0")[0]
    assert (one.attrs["dtype"], one.attrs["step"]) == ("u32", 1)
    two = _ops("for i in range(2, n):\n    out[i] = 1.0")[0]
    assert two.attrs["start"] == {"kind": "literal", "value": 2}
    backwards = _ops("for i in range(n - 1, -1, -2):\n    out[i] = 1.0")[0]
    assert backwards.attrs["stop"] == {"kind": "literal", "value": -1}
    assert backwards.attrs["step"] == -2
    metal = lower_function_to_metal(
        _kernel("for i in range(n - 1, -1, -2):\n    out[i] = 1.0")
    )
    assert "pcc_for0_at > pcc_for0_stop; pcc_for0_at += -2) {" in metal


def test_while_break_and_continue_lower_inside_loops():
    ops = _ops("""
j = 0
while j < n:
    j = j + 1
    if out[j] < 0.0:
        continue
    if out[j] > 9.0:
        break
for i in range(n):
    for t in range(i, n):
        if t > 4:
            break
        out[t] = 2.0
""")
    assert [op.op for op in ops] == [
        "scalar_assign", "while_begin", "scalar_assign", "if_begin", "continue",
        "if_end", "if_begin", "break", "if_end", "while_end", "for_begin",
        "for_begin", "if_begin", "break", "if_end", "indexed_store", "for_end",
        "for_end",
    ]
    metal = lower_function_to_metal(_kernel("""
j = 0
while j < n:
    j = j + 1
    if out[j] > 9.0:
        break
    continue
"""))
    assert "while ((j < n)) {" in metal
    assert "break;" in metal and "continue;" in metal


def test_generated_loop_names_avoid_kernel_names():
    metal = lower_function_to_metal(_kernel("""
pcc_for0_at = 1
for i in range(n):
    out[i] = pcc_for0_at
"""))
    assert "for (long _pcc_for0_at = (long)(0)" in metal


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("for i in range(n):\n    out[i] = 1.0\nelse:\n    out[0] = 0.0",
         "for-else is not supported"),
        ("j = 0\nwhile j < n:\n    j = j + 1\nelse:\n    out[0] = 0.0",
         "while-else is not supported"),
        ("for i in n:\n    out[0] = 1.0", r"iterate over range\(...\) only"),
        ("for i in range(n, step=2):\n    out[0] = 1.0", "1 to 3 positional"),
        ("for i in range(0, n, n):\n    out[0] = 1.0",
         "step must be a nonzero integer literal"),
        ("for i in range(0, n, 0):\n    out[0] = 1.0",
         "step must be a nonzero integer literal"),
        ("for i in range(out[0]):\n    out[0] = 1.0", "bounds must be i32/u32"),
        ("for i in range(n):\n    i = i + 1", "assignment to loop variable 'i'"),
        ("i = 0\nfor i in range(n):\n    out[i] = 1.0", "must be a new name"),
        ("for n in range(3):\n    out[0] = 1.0", "is a GPU parameter"),
        ("for i in range(n):\n    out[i] = 1.0\nout[i] = 2.0",
         "unknown GPU scalar name 'i'"),
        ("for i, j in range(n):\n    out[0] = 1.0", "for target must be one name"),
        ("break", "break outside a loop"),
        ("if n > 0:\n    continue", "continue outside a loop"),
        ("while n:\n    break", "while condition must be bool"),
        ("x = ~n", "unary operator Invert is not supported"),
    ],
)
def test_loop_forms_outside_python_semantics_are_refused(body, message):
    with pytest.raises(GpuKernelError, match=message):
        lower_function_to_kernel_ir(_kernel(body))


def _module(*body: KernelOp) -> KernelModule:
    return KernelModule(
        "loops",
        funcs=(
            KernelFunc(
                name="loops",
                params=(
                    BufferParam("out", ScalarType.F32, rank=1),
                    ScalarParam("n", ScalarType.I32),
                ),
                body=body,
                grid=(1,),
                threads=256,
            ),
        ),
    )


_ZERO = {"kind": "literal", "value": 0}
_N = {"kind": "name", "name": "n"}


def _for(var: str = "i", step: object = 1, **extra) -> KernelOp:
    attrs = {"var": var, "dtype": "i32", "start": _ZERO, "stop": _N, "step": step}
    attrs.update(extra)
    return KernelOp("for_begin", ("n",), attrs)


def _store(index: str) -> KernelOp:
    return KernelOp(
        "indexed_store",
        ("out", index),
        {"index": {"kind": "name", "name": index}, "value": {"kind": "literal", "value": 1.0}},
    )


def test_validator_accepts_nested_loops_and_scopes_the_variable():
    validate_kernel(_module(
        _for("i"), _for("j"), _store("j"), KernelOp("break"), KernelOp("for_end"),
        KernelOp("continue"), KernelOp("for_end"),
        KernelOp("while_begin", ("n",), {"condition": {
            "kind": "compare", "op": "gt", "left": _N, "right": _ZERO}}),
        KernelOp("break"), KernelOp("while_end"),
    ))
    with pytest.raises(KernelIRError, match="unknown symbol"):
        validate_kernel(_module(_for("i"), KernelOp("for_end"), _store("i")))


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ((_for("i"),), "unterminated for_begin marker"),
        ((KernelOp("for_end"),), "for_end without for_begin"),
        ((_for("i"), KernelOp("if_end")), "if_end without if_begin"),
        ((_for("i"), KernelOp("else")), "else without unmatched if_begin"),
        ((KernelOp("break"),), "break outside a loop"),
        ((_for("i", step=0), KernelOp("for_end")), "nonzero i32 literal"),
        ((_for("i", step=True), KernelOp("for_end")), "nonzero i32 literal"),
        ((_for("n"), KernelOp("for_end")), "is not a new name"),
        ((_for("i", dtype="f32"), KernelOp("for_end")), "must be i32 or u32"),
        (
            (
                _for("i"),
                KernelOp("scalar_assign", (), {
                    "target": "i", "dtype": "i32", "declare": False, "expr": _ZERO,
                }),
                KernelOp("for_end"),
            ),
            "assignment to loop variable 'i'",
        ),
        ((KernelOp("continue", ("n",)),), "must carry no args/attrs"),
    ],
)
def test_validator_refuses_malformed_loops(body, message):
    with pytest.raises(KernelIRError, match=message):
        validate_kernel(_module(*body))
