"""bf16 buffers in ``@gpu.kernel``: read-only bfloat16 elements, each read
widened to binary32.

A bfloat16 value is the high 16 bits of a binary32 value, so the widening is
exact: a subnormal value, an infinity and a NaN's payload are kept. A
``ptr_bf16`` buffer is only read. ``gpu.bf16`` tensors and tensors over a
mapped file hold two-byte elements, so a mapped one starts at an even
offset.

The executed counterpart is
``tests/gpu_hardware/test_gpu_kernel_launch.py::test_cli_kernel_reads_bf16_exactly``.
"""

from __future__ import annotations

import ast
import struct

import pytest

from pcc import gpu
from pcc.kernel_ir.entry import (
    GpuKernelError,
    lower_function_to_kernel_ir,
    lower_function_to_launch,
    prepare_gpu_kernels_for_source,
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


WIDEN = """\
@gpu.kernel
def widen(w: gpu.ptr_bf16, x: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = w[i] * x[i]
"""


def _function(source: str) -> ast.FunctionDef:
    function = ast.parse(source).body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


def test_a_bf16_read_is_a_widening_to_f32():
    assert repr(gpu.ptr_bf16) == "gpu.ptr_bf16" and repr(gpu.bf16) == "gpu.bf16"
    func = lower_function_to_kernel_ir(_function(WIDEN)).funcs[0]
    assert func.params[0] == BufferParam("w", ScalarType.BF16, rank=1)
    text = repr(func.body)
    assert "'kind': 'convert', 'from': 'bf16', 'to': 'f32', 'value': {'kind': 'load', 'buffer': 'w'" in text
    launch = lower_function_to_launch(_function(WIDEN))
    binding = launch.bindings[0]
    assert (binding.name, binding.kind, binding.dtype, binding.written) == ("w", "buffer", "bf16", False)
    # The device holds the element's 16 bits and puts them in the high half.
    assert "const device ushort* w [[buffer(0)]]" in launch.source
    assert "inline float widen_bf16(ushort h) { return as_type<float>(uint(h) << 16); }" in launch.source
    assert "pcc_rt::mul_f32(pcc_rt::widen_bf16(w[pcc_rt::item(" in launch.source


def test_the_widening_is_exact_for_every_bf16_value():
    # The meaning the device helper has: bits h become bits h << 16. Every
    # binary32 with a zero low half is reached once, so the map is exact.
    widened = {struct.unpack("<I", struct.pack("<HH", 0, h))[0] for h in range(1 << 16)}
    assert widened == {h << 16 for h in range(1 << 16)}


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("@gpu.kernel\ndef store(w: gpu.ptr_bf16, n: gpu.u32):\n"
         "    i = gpu.thread_id_x()\n    w[i] = 1.0\n",
         "store: gpu.ptr_bf16 buffer 'w' is read-only"),
        ("@gpu.kernel\ndef shared(w: gpu.ptr_bf16, out: gpu.ptr_f32):\n"
         "    s = gpu.shared(gpu.bf16, 32)\n    out[gpu.local_id_x()] = w[0]\n",
         r"gpu.shared\(\) takes gpu.f32, gpu.i32 or gpu.u32"),
        ("@gpu.kernel\ndef scalar(w: gpu.bf16, out: gpu.ptr_f32):\n"
         "    out[0] = 1.0\n",
         "parameter 'w': a bf16 value is only an element of a gpu.ptr_bf16 buffer"),
    ],
)
def test_bf16_is_only_a_read_only_buffer_element(source, message):
    with pytest.raises(GpuKernelError, match=message):
        lower_function_to_launch(_function(source))


def _module(*body: KernelOp, scalar: ScalarType = ScalarType.U32) -> KernelModule:
    params = (
        BufferParam("w", ScalarType.BF16, rank=1),
        BufferParam("out", ScalarType.F32, rank=1),
        ScalarParam("n", scalar),
    )
    return KernelModule(
        "bf16", funcs=(KernelFunc("bf16", params=params, body=body, grid=(1,), threads=256),),
    )


def _load(buffer: str) -> dict:
    return {"kind": "load", "buffer": buffer, "index": {"kind": "name", "name": "n"}}


def _store(target: str, value: dict) -> KernelOp:
    refs = sorted({"n"} | ({value["value"]["buffer"]} if value["kind"] == "convert" else {value["buffer"]}))
    return KernelOp(
        "indexed_store", (target, *[name for name in refs if name != target]),
        {"index": {"kind": "name", "name": "n"}, "value": value},
    )


def _widen(buffer: str) -> dict:
    return {"kind": "convert", "from": "bf16", "to": "f32", "value": _load(buffer)}


def test_the_validator_accepts_a_widened_read():
    validate_kernel(_module(_store("out", _widen("w"))))


@pytest.mark.parametrize(
    ("module", "message"),
    [
        (_module(_store("out", _load("w"))),
         "bf16 buffer 'w' is read only through a conversion to f32"),
        (_module(_store("out", _widen("out"))), "a bf16 conversion must read a bf16 buffer"),
        (_module(_store("w", _load("out"))), "bf16 buffer 'w' is read-only"),
        (_module(scalar=ScalarType.BF16), "bad scalar dtype"),
    ],
)
def test_the_validator_keeps_bf16_buffers_read_only(module, message):
    with pytest.raises(KernelIRError, match=message):
        validate_kernel(module)


def test_the_host_counts_bf16_elements_in_two_bytes():
    launcher = render_launch_prelude([lower_function_to_launch(_function(WIDEN))])
    assert "_pcc_gpu_buffer_bytes(__pcc_a0, 2, 'w')" in launcher
    assert "_pcc_gpu_u32_bytes(len(__pcc_a0) // 2)" in launcher
    assert "_pcc_gpu_buffer_bytes(__pcc_a1, 4, 'x')" in launcher


RESIDENT = """\
from pcc import gpu

{kernel}
def main():
    m = gpu.map_file(PATH)
    w = m.tensor(gpu.bf16, 2, 4)
    x = gpu.tensor(gpu.f32, X)
    gpu.launch(widen, w, x, OUT, 4, count=4)

main()
"""


def _functions(source: str) -> dict[str, ast.FunctionDef]:
    return {
        node.name: node for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef)
    }


def test_resident_tensors_and_mappings_size_bf16_elements(tmp_path):
    host, _ = prepare_gpu_kernels_for_source(
        RESIDENT.format(kernel=WIDEN), "host.py", backend="metal", artifact_dir=tmp_path / "gpu",
    )
    assert "    w = m.tensor('bf16', 2, 4)\n" in host
    functions = _functions(host)
    namespace: dict = {}
    exec(compile(ast.Module([
        functions["_pcc_gpu_element_type"], functions["_pcc_gpu_element_bytes"],
    ], []), "<prelude>", "exec"), namespace)
    assert [namespace["_pcc_gpu_element_bytes"](d) for d in ("bf16", "f32", "i32", "u32")] == [2, 4, 4, 4]
    namespace["_pcc_gpu_element_type"]("bf16", "gpu.tensor")
    with pytest.raises(TypeError, match="gpu.f32, gpu.i32, gpu.u32 or gpu.bf16"):
        namespace["_pcc_gpu_element_type"]("f16", "gpu.tensor")
    for name in (
        "_pcc_gpu_new_tensor", "_pcc_gpu_tensor", "_pcc_gpu_zeros", "_pcc_gpu_tensor_read",
        "_pcc_gpu_mapping_tensor", "_pcc_gpu_buffer_value",
    ):
        assert "_pcc_gpu_element_bytes(" in ast.unparse(functions[name]), name
    view = ast.unparse(functions["_pcc_gpu_mapping_tensor"])
    assert "if offset < 0 or offset % element != 0:" in view
    assert "nbytes: int = count * element" in view
