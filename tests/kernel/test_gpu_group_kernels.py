"""Group kernels in ``@gpu.kernel``: lowering, Kernel IR validation, Metal shape
and the launch rewrite (E5). No device needed.

Contract: pcc/gpu.py, the paragraphs on group kernels. A kernel that reads a
group position, declares ``gpu.shared`` memory, calls ``gpu.barrier()`` or
shuffles is a group kernel: it is launched with ``count=`` and ``group=``,
reports through one status record per group, and runs every barrier and
shuffle in every thread of its group, so these appear only at the top level
or in ``for`` loops over ranges whose bounds are the same in every thread and
that no ``break`` or ``continue`` leaves. Metal Shading Language
specification: threadgroup_barrier, simd_shuffle_xor, simd_shuffle_down.

The executed counterpart is ``tests/gpu_hardware/test_gpu_group_kernels.py``.
"""

from __future__ import annotations

import ast

import pytest

from pcc.kernel_ir.entry import (
    GpuKernelError,
    lower_function_to_kernel_ir,
    lower_function_to_launch,
    rewrite_gpu_host_launch_calls,
)
from pcc.kernel_ir.ir import (
    BufferParam,
    KernelFunc,
    KernelIRError,
    KernelModule,
    KernelOp,
    ScalarType,
    validate_kernel,
)
from pcc.kernel_ir.metal_finalize import emit_metal_source

PARAMS = "out: gpu.ptr_f32, data: gpu.ptr_f32, sizes: gpu.ptr_u32, n: gpu.u32"


def _kernel(body: str, params: str = PARAMS, name: str = "k"):
    lines = "".join("    " + line + "\n" for line in body.strip("\n").splitlines())
    function = ast.parse(f"@gpu.kernel\ndef {name}({params}):\n{lines}").body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


REVERSE = """
s = gpu.shared(gpu.f32, 64)
t = gpu.shared(gpu.i32, 3)
i = gpu.local_id_x()
s[i] = data[gpu.group_id_x() * 64 + i]
gpu.barrier()
out[gpu.thread_id_x()] = s[63 - i]
"""

BUTTERFLY = """
acc = data[gpu.thread_id_x()]
for r in range(n):
    other = gpu.shuffle_xor(acc, 1)
    acc = acc + other
out[gpu.thread_id_x()] = acc
"""


def test_group_kernel_starts_with_its_status_scope_and_shared_arrays():
    func = lower_function_to_kernel_ir(_kernel(REVERSE)).funcs[0]
    ops = list(func.body)
    assert ops[0].op == "group_scope"
    status = ops[0].args[0]
    assert [param.name for param in func.params if isinstance(param, BufferParam)][-1] == status
    assert [(op.attrs["name"], op.attrs["dtype"], op.attrs["size"]) for op in ops[1:3]] == [
        ("s", "f32", 64), ("t", "i32", 3),
    ]
    assert "group_barrier" in [op.op for op in ops]
    assert not any(op.op in {"launch_guard", "fault_scope"} for op in ops)
    launch = lower_function_to_launch(_kernel(REVERSE))
    assert launch.group and not launch.simd
    roles = [binding.role for binding in launch.bindings]
    assert "count" not in roles and roles.count("status") == 1


def test_a_shuffle_in_a_uniform_loop_needs_whole_simd_groups():
    func = lower_function_to_kernel_ir(_kernel(BUTTERFLY)).funcs[0]
    loop = next(op for op in func.body if op.op == "for_begin")
    assert loop.attrs.get("uniform") is True
    launch = lower_function_to_launch(_kernel(BUTTERFLY))
    assert launch.group and launch.simd


def test_a_kernel_of_thread_ids_alone_is_not_a_group_kernel():
    func = lower_function_to_kernel_ir(_kernel("out[gpu.thread_id_x()] = 1.0")).funcs[0]
    assert func.body[0].op == "launch_guard"
    assert not lower_function_to_launch(_kernel("out[gpu.thread_id_x()] = 1.0")).group


def test_group_metal_keeps_every_thread_to_the_end():
    source = emit_metal_source(lower_function_to_kernel_ir(_kernel(BUTTERFLY)))
    # No thread returns early: a dead thread still reaches every barrier.
    body = source[source.index("kernel void k("):]
    assert "return;" not in body
    assert "simd_shuffle_xor" in body and "threadgroup atomic_uint" in body
    assert "[[thread_index_in_simdgroup]]" in body


REFUSED = [
    ("if gpu.local_id_x() < 4:\n    gpu.barrier()", "runs in every thread of a group together"),
    ("for j in range(gpu.local_id_x()):\n    gpu.barrier()", "runs in every thread of a group together"),
    ("while n > 3:\n    gpu.barrier()", "runs in every thread of a group together"),
    ("for j in range(n):\n    gpu.barrier()\n    if j > 2:\n        break",
     "runs in every thread of a group together"),
    ("for j in range(sizes[0]):\n    gpu.barrier()", "runs in every thread of a group together"),
    ("x = gpu.shuffle_xor(1.0, gpu.lane_id())", "lane offset must be the same in every thread"),
    ("x = gpu.shuffle_down(1.0, 2.0)", "lane offset must be i32/u32"),
    ("x = 1.0 + gpu.shuffle_xor(1.0, 1)", "must be the whole value of an assignment"),
    ("x = gpu.barrier()", "is not a value"),
    ("i = gpu.local_id_x()\ns = gpu.shared(gpu.f32, 4)", "declared first in the kernel body"),
    ("s = gpu.shared(gpu.f32, n)", "an integer literal size"),
    ("s = gpu.shared(gpu.f32, 0)", "needs at least one element"),
    ("s = gpu.shared(gpu.f32, 4096)\nt = gpu.shared(gpu.u32, 4093)",
     "shared arrays take 32756 bytes; a group has 32752"),
    ("s = gpu.shared(gpu.f32, 4)\ns = gpu.shared(gpu.f32, 4)", "must be a new name"),
    ("gpu.barrier(1)", "takes no arguments"),
]


@pytest.mark.parametrize(("body", "message"), REFUSED)
def test_collectives_outside_uniform_control_are_refused(body, message):
    with pytest.raises(GpuKernelError, match=message):
        lower_function_to_kernel_ir(_kernel(body))


def _module(*ops: KernelOp, params=None) -> KernelModule:
    params = params or (
        BufferParam("out", ScalarType.F32, rank=1),
        BufferParam("status", ScalarType.U32, rank=1),
    )
    return KernelModule("k", funcs=(KernelFunc(name="k", params=tuple(params), body=tuple(ops)),))


INVALID = [
    ((KernelOp("group_barrier"),), "group_barrier must run in every thread"),
    ((
        KernelOp("group_scope", ("status",)),
        KernelOp("group_barrier"),
        KernelOp("shared_array", (), {"name": "s", "dtype": "f32", "size": 4, "length": "s_len"}),
    ), "shared arrays are declared right after group_scope"),
    ((
        KernelOp("group_scope", ("status",)),
        KernelOp("shared_array", (), {"name": "s", "dtype": "f32", "size": 8000, "length": "s_len"}),
        KernelOp("shared_array", (), {"name": "t", "dtype": "f32", "size": 189, "length": "t_len"}),
    ), "hold more than 8188 elements"),
    ((
        KernelOp("group_scope", ("out",)),
    ), "group_scope must be op 0 and name a u32 buffer"),
]


@pytest.mark.parametrize(("ops", "message"), INVALID)
def test_kernel_ir_refuses_misplaced_group_ops(ops, message):
    with pytest.raises(KernelIRError, match=message):
        validate_kernel(_module(*ops))


HOST = """\
from pcc import gpu

def main(out, data):
    gpu.launch({kernel}, out, data, data, 64, {keywords})
"""


@pytest.mark.parametrize(("body", "keywords", "message"), [
    (REVERSE, "count=64", "runs in groups; pass the keywords count=... and group=..."),
    (REVERSE, "count=64, grid=2", "runs in groups"),
    ("out[gpu.thread_id_x()] = 1.0", "count=64, group=32", "reads no group position, so it takes no group"),
])
def test_launch_shape_keywords_follow_the_kernel(body, keywords, message):
    kernel = lower_function_to_launch(_kernel(body))
    with pytest.raises(GpuKernelError, match=message):
        rewrite_gpu_host_launch_calls(HOST.format(kernel="k", keywords=keywords), [kernel])


def test_a_group_launcher_takes_count_and_group():
    kernel = lower_function_to_launch(_kernel(REVERSE))
    rewritten = rewrite_gpu_host_launch_calls(
        HOST.format(kernel="k", keywords="group=(64,), count=(128,)"), [kernel],
    )
    assert "def _pcc_gpu_launch_k(__pcc_a0, __pcc_a1, __pcc_a2, __pcc_a3, count, group) -> None:" in rewritten
    assert "_pcc_gpu_group_shape(count, group, False)" in rewritten
    assert "_pcc_gpu_group_status(__pcc_shape)" in rewritten
    ast.parse(rewritten)
