"""Host launch generation for ``@gpu.kernel``: no device needed.

The generated launcher is checked as text and as Python; its execution on a
device is covered by ``tests/gpu_hardware/test_gpu_kernel_launch.py``.
"""

from __future__ import annotations

import ast
import ctypes
import importlib.util
import random
import re
import struct

import pytest

from pcc.frontends.python import pipeline
from pcc.gpu_runtime import metal_device as abi
from pcc.kernel_ir import gpu_host_launch
from pcc.kernel_ir.entry import (
    GpuKernelError,
    host_source_launches_gpu,
    lower_function_to_kernel_ir,
    lower_function_to_launch,
    prepare_gpu_kernels_for_source,
    rewrite_gpu_host_launch_calls,
)
from pcc.kernel_ir.gpu_host_launch import (
    GpuHostLaunchError,
    GpuKernelLaunch,
    GpuLaunchBinding,
    render_launch_prelude,
)
from pcc.kernel_ir.metal_finalize import metal_kernel_bindings


ADD_KERNEL = """\
@gpu.kernel
def add(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = a[i] + b[i]
"""

SAXPY_KERNEL = """\
@gpu.kernel
def saxpy(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32, alpha: gpu.f32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = a[i] * alpha + b[i]
"""


def _launch(kernel_source: str) -> GpuKernelLaunch:
    return lower_function_to_launch(ast.parse(kernel_source).body[0])


def _emitted_f32_bits(tmp_path):
    """Import the emitted conversion text as the module source it is."""
    path = tmp_path / "emitted_f32_bits.py"
    path.write_text(gpu_host_launch.F32_BITS_SOURCE)
    spec = importlib.util.spec_from_file_location("emitted_f32_bits", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, "_pcc_gpu_f32_bits")


def _c_float_bits(bits: int) -> int:
    value = struct.unpack("<d", struct.pack("<Q", bits))[0]
    return struct.unpack("<I", struct.pack("<f", ctypes.c_float(value).value))[0]


def test_emitted_float_conversion_equals_the_c_conversion(tmp_path):
    convert = _emitted_f32_bits(tmp_path)
    cases = [
        0, 1 << 63, 1, 0x000FFFFFFFFFFFFF,
        0x7FF0000000000000, 0xFFF0000000000000,
    ]
    mantissas = (
        0, 1, 0x8000000000000, 0x7FFFFFFFFFFFF, 0xFFFFFFFFFFFFF,
        0x10000000, 0x30000000, 0x1FFFFFFF, 0x20000000, 0xFFFFFE0000000,
        0xFFFFFF0000000, 0xFFFFFF0000001,
    )
    # Every exponent around both ends of the binary32 range, with mantissas on
    # and beside the rounding boundaries.
    for power in list(range(-160, -120)) + list(range(120, 135)) + [-1, 0, 1]:
        for mantissa in mantissas:
            for sign in (0, 1):
                cases.append((sign << 63) | ((power + 1023) << 52) | mantissa)
    generator = random.Random(20261112)
    cases += [generator.getrandbits(64) for _ in range(20000)]
    for bits in cases:
        value = struct.unpack("<d", struct.pack("<Q", bits))[0]
        got = convert(bits)
        if value != value:
            assert got & 0x7F800000 == 0x7F800000 and got & 0x7FFFFF != 0, hex(bits)
        else:
            assert got == _c_float_bits(bits), hex(bits)
    assert convert(struct.unpack("<Q", struct.pack("<d", 2.5))[0]) == 0x40200000
    # f64_bits hands the pattern over as a signed lane.
    assert convert(-(1 << 63)) == 0x80000000


def test_kernel_bindings_follow_the_emitted_buffer_table():
    add = ast.parse(ADD_KERNEL).body[0]
    module = lower_function_to_kernel_ir(add)
    records = metal_kernel_bindings(module, "add")
    assert [
        (r["name"], r["kind"], r["dtype"], r["index"], r["written"]) for r in records
    ] == [
        ("a", "buffer", "f32", 0, False),
        ("b", "buffer", "f32", 1, False),
        ("out", "buffer", "f32", 2, True),
        ("n", "scalar", "u32", 3, False),
        # The launch supplies the thread count after the kernel's parameters,
        # then the status word and each indexed buffer's element count.
        ("pcc_count", "scalar", "u32", 4, False),
        ("pcc_status", "buffer", "u32", 5, True),
        ("pcc_len_a", "scalar", "u32", 6, False),
        ("pcc_len_b", "scalar", "u32", 7, False),
        ("pcc_len_out", "scalar", "u32", 8, False),
    ]
    launch = _launch(SAXPY_KERNEL)
    assert launch.entry == "saxpy"
    assert launch.threads == 256
    assert [(b.dtype, b.role) for b in launch.bindings] == [
        ("f32", "argument"), ("f32", "argument"), ("f32", "argument"),
        ("u32", "argument"), ("f32", "argument"), ("u32", "count"),
        ("u32", "status"), ("u32", "length:a"), ("u32", "length:b"),
        ("u32", "length:out"),
    ]
    assert "constant float& alpha [[buffer(4)]]" in launch.source
    assert "if (gid >= pcc_count) { return; }" in launch.source
    for record in launch.bindings:
        assert f"[[buffer({record.index})]]" in launch.source


def test_prelude_is_python_with_runtime_offsets_and_one_launcher_per_kernel():
    prelude = render_launch_prelude([_launch(ADD_KERNEL), _launch(SAXPY_KERNEL)])
    module = ast.parse(prelude)
    functions = {
        node.name: node for node in module.body if isinstance(node, ast.FunctionDef)
    }
    assert {
        "_pcc_gpu_f32_bits", "_pcc_gpu_launch",
        "_pcc_gpu_launch_add", "_pcc_gpu_launch_saxpy",
    } <= set(functions)
    assert "_pcc_gpu_run_add_f32_demo" not in functions
    assert [a.arg for a in functions["_pcc_gpu_launch_saxpy"].args.args] == [
        "__pcc_a0", "__pcc_a1", "__pcc_a2", "__pcc_a3", "__pcc_a4", "count",
    ]
    assert re.search(r"@[A-Z_]+@", prelude) is None
    assert f"store_i64(packet, {abi.PACKET_MAGIC_AT}, {abi.PACKET_MAGIC})" in prelude
    assert f"load_i64(result, {abi.RESULT_STAGE})" in prelude
    assert f"cursor = {abi.RESULT_FIXED_BYTES}" in prelude
    # Raw addresses are declared as raw: an object-pointer parameter would
    # hand the runtime a boxed integer instead of the packet.
    assert "(c_rawptr, c_int64, c_rawptr, c_int64)" in prelude
    assert "c_ptr" not in prelude
    imported = {
        node.module for node in module.body if isinstance(node, ast.ImportFrom)
    }
    assert imported == {"pcc.extern", "pcc.unsafe"}
    assert not any(isinstance(node, ast.Import) for node in module.body)
    add = ast.unparse(functions["_pcc_gpu_launch_add"])
    assert "isinstance(__pcc_a2, bytearray)" in add
    assert "isinstance(__pcc_a0, bytearray)" not in add
    # Read-back flags: only ``out`` among the arguments, the count, the
    # status word, and the three element counts.
    assert "[0, 0, 1, 0, 0, 1, 0, 0, 0]" in add
    assert "_pcc_gpu_u32_bytes(__pcc_a3)" in add
    assert "_pcc_gpu_u32_bytes(__pcc_count)" in add
    # Each buffer's element count comes from the argument itself.
    assert "_pcc_gpu_u32_bytes(len(__pcc_a2) // 4)" in add
    # Indexing can raise IndexError, so the launch goes through the helper
    # that checks the status word: the count is payload 4, and the status is
    # read-back 1. Its payload is the no-fault key and an empty operand word.
    assert "_pcc_gpu_run(" in add and "_pcc_gpu_launch(" not in add
    assert "__pcc_count, 4, 1)" in add
    assert repr(b"\xff\xff\xff\xff\x00\x00\x00\x00") in add
    assert "_pcc_gpu_check_status(outputs[status_at])" in prelude
    assert "_pcc_gpu_f32_bytes(__pcc_a4)" in ast.unparse(
        functions["_pcc_gpu_launch_saxpy"]
    )


def test_add_demo_needs_a_matching_add_kernel():
    prelude = render_launch_prelude([_launch(ADD_KERNEL)], add_demo=True)
    assert "def _pcc_gpu_run_add_f32_demo() -> int:" in prelude
    assert "OK Metal add kernel via owned device runtime" in prelude
    expected = struct.pack("<4f", 11.0, 22.0, 33.0, 44.0)
    assert repr(expected) in prelude
    with pytest.raises(GpuHostLaunchError, match="kernel named 'add'"):
        render_launch_prelude([_launch(SAXPY_KERNEL)], add_demo=True)
    renamed = SAXPY_KERNEL.replace("def saxpy", "def add")
    with pytest.raises(GpuHostLaunchError, match="reads two ptr_f32 buffers"):
        render_launch_prelude([_launch(renamed)], add_demo=True)


def test_unsupported_launch_shapes_fail_closed():
    def launch(binding: GpuLaunchBinding, threads: int = 256) -> GpuKernelLaunch:
        return GpuKernelLaunch("k", "k", "kernel void k() {}", (binding,), threads)

    with pytest.raises(GpuHostLaunchError, match="unsupported element type"):
        render_launch_prelude([launch(GpuLaunchBinding("a", "buffer", "f16", 0))])
    with pytest.raises(GpuHostLaunchError, match="unsupported type"):
        render_launch_prelude([launch(GpuLaunchBinding("a", "scalar", "f64", 0))])
    with pytest.raises(GpuHostLaunchError, match="unsupported kind"):
        render_launch_prelude([launch(GpuLaunchBinding("a", "texture", "f32", 0))])
    with pytest.raises(GpuHostLaunchError, match="threads must be positive"):
        render_launch_prelude(
            [launch(GpuLaunchBinding("a", "buffer", "f32", 0), threads=0)]
        )
    twice = _launch(ADD_KERNEL)
    with pytest.raises(GpuHostLaunchError, match="must be unique"):
        render_launch_prelude([twice, twice])


HOST = """\
from pcc import gpu

{kernel}
def main():
    out = bytearray(16)
    gpu.launch(
        add,
        A, B, out, 4,
        count=4,
    )
    print(out.hex())

main()
"""


def test_launch_calls_become_launcher_calls_and_keep_their_lines(tmp_path):
    source = HOST.format(kernel=ADD_KERNEL)
    host, artifacts = prepare_gpu_kernels_for_source(
        source, "host.py", backend="metal", artifact_dir=tmp_path / "gpu",
    )
    assert [artifact.name for artifact in artifacts] == ["add"]
    assert artifacts[0].metal_path.read_text() == artifacts[0].launch.source
    assert len(artifacts[0].source_sha256) == 64
    assert host_source_launches_gpu(host)
    module = ast.parse(host)
    assert not any(
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "gpu"
        and node.attr in {"launch", "kernel"}
        for node in ast.walk(module)
    )
    assert "from pcc import gpu" not in host
    tail = host.split("# --- end of generated GPU host launch ---\n", 1)[1]
    removed = len(ADD_KERNEL.splitlines()) + 1
    # Only the kernel and the import were removed; the launch call still spans
    # the same lines.
    assert len(tail.splitlines()) == len(source.splitlines()) - removed
    assert (
        "_pcc_gpu_launch_add(\n\n        A, B, out, 4,\n        count=4,\n    )"
        in tail
    )


def test_host_source_without_launches_gets_no_prelude(tmp_path):
    source = "from pcc import gpu\n\n" + ADD_KERNEL + "\ndef main():\n    print(0)\n"
    host, artifacts = prepare_gpu_kernels_for_source(
        source, "host.py", backend="metal", artifact_dir=tmp_path / "gpu",
    )
    assert len(artifacts) == 1
    assert not host_source_launches_gpu(host)
    assert "pcc.extern" not in host
    assert host.strip() == "def main():\n    print(0)"
    untouched, none = prepare_gpu_kernels_for_source(
        source, "host.py", backend="none", artifact_dir=tmp_path / "unused",
    )
    assert untouched == source and none == []
    assert not (tmp_path / "unused").exists()


@pytest.mark.parametrize("call,message", [
    ("gpu.launch(missing, A, B, out, 4, count=4)", "is not a @gpu.kernel function"),
    ("gpu.launch(add, A, B, out, 4)", "only keyword, count="),
    ("gpu.launch(add, A, B, out, 4, count=4, threads=8)", "only keyword, count="),
    ("gpu.launch(add, A, B, out, count=4)", "takes 4 arguments, 3 were given"),
    ("gpu.launch(add, *values, count=4)", "starred arguments"),
    ("gpu.launch(kernels[0], A, B, out, 4, count=4)", "must name a @gpu.kernel"),
    ("gpu.launch(count=4)", "must name a @gpu.kernel"),
], ids=["unknown", "no-count", "extra-keyword", "arity", "starred", "expression", "empty"])
def test_malformed_launch_calls_are_compile_errors(call, message):
    host = "def main():\n    " + call + "\n"
    with pytest.raises(GpuKernelError, match=message):
        rewrite_gpu_host_launch_calls(host, [_launch(ADD_KERNEL)])


def test_compiler_reports_a_malformed_launch_before_linking(tmp_path, host_compiler):
    source = tmp_path / "bad_launch.py"
    source.write_text(
        "from pcc import gpu\n\n" + ADD_KERNEL
        + "\ndef main():\n    gpu.launch(add, b'', b'', bytearray(4), count=1)\n"
    )
    with pytest.raises(pipeline.PyPipelineError, match="takes 4 arguments, 3 were given"):
        pipeline.compile_python(
            str(source), str(tmp_path / "bad_launch.ll"), emit_llvm_only=True,
            gpu_backend="metal",
        )


TENSOR_HOST = """\
from pcc import gpu

{kernel}
def main():
    x = gpu.tensor(gpu.f32, A)
    y = gpu.zeros(
        gpu.u32, 4)
    gpu.launch(add, x, x, x, 4, count=4)
    print(gpu.i32, y.read())

main()
"""


def _functions(source: str) -> dict[str, ast.FunctionDef]:
    return {
        node.name: node for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef)
    }


def test_tensor_calls_select_the_resident_runtime_and_keep_their_lines(tmp_path):
    # E2: gpu.tensor and gpu.zeros become the resident runtime's helpers and
    # the element types their names; every host line keeps its number.
    source = TENSOR_HOST.format(kernel=ADD_KERNEL)
    host, _ = prepare_gpu_kernels_for_source(
        source, "host.py", backend="metal", artifact_dir=tmp_path / "gpu",
    )
    module = ast.parse(host)
    assert not any(
        isinstance(node, ast.Name) and node.id == "gpu" for node in ast.walk(module)
    )
    prelude, tail = host.split("# --- end of generated GPU host launch ---\n", 1)
    removed = len(ADD_KERNEL.splitlines()) + 1
    assert len(tail.splitlines()) == len(source.splitlines()) - removed
    assert "    x = _pcc_gpu_tensor('f32', A)\n" in tail
    assert "    y = _pcc_gpu_zeros(\n        'u32', 4)\n" in tail
    assert "    print('i32', y.read())\n" in tail
    assert [node.name for node in module.body if isinstance(node, ast.ClassDef)] == [
        "_PccGpuTensor", "_PccGpuMapping",
    ]
    for symbol in (
        "pcc_metal_device_copy_sync", "pcc_metal_device_dispatch_sync",
        "pcc_metal_device_external_release_function",
        "pcc_gc_external_resource_register", "pcc_gc_external_resource_retain",
        "pcc_gc_external_resource_release_after_fence",
        "pcc_gc_external_resource_mark_fence_complete", "pcc_gc_external_resource_poll",
    ):
        assert f'"{symbol}"' in prelude, symbol
    assert re.search(r"@[A-Z_]+@", prelude) is None
    # The device state: context, lock word, copy counter and one pipeline.
    assert "ptr_to_int(calloc(1, 32))" in prelude
    launcher = ast.unparse(_functions(host)["_pcc_gpu_launch_add"])
    # A tensor may be passed for a written buffer and aliased; bytes-like
    # arguments keep the copying launch's checks.
    assert "isinstance(__pcc_a2, bytearray)" not in launcher
    assert "_pcc_gpu_buffer_value(__pcc_a2, 'f32', 'out', 'add', 1)" in launcher
    assert "_pcc_gpu_length(__pcc_a0, 4)" in launcher
    assert (
        "if __pcc_a0 is __pcc_a2 and (not isinstance(__pcc_a0, _PccGpuTensor)):"
        in launcher
    )
    # With a tensor among the arguments the launch binds it in place;
    # otherwise it is the copying launch, as without tensors.
    assert "if _pcc_gpu_any_tensor(__pcc_values):" in launcher
    assert "_pcc_gpu_resident(0, __pcc_source, __pcc_entry," in launcher
    assert "_pcc_gpu_run(__pcc_source, __pcc_entry," in launcher


MAPPED_HOST = """\
from pcc import gpu

{kernel}
def main():
    m = gpu.map_file(PATH,
        chunk_bytes=32768)
    w = m.tensor(gpu.f32, 12, 4)
    gpu.launch(add, w, w, OUT, 4, count=4)

main()
"""


def test_map_file_selects_the_resident_runtime_and_binds_views_at_their_offset(tmp_path):
    # E2b: gpu.map_file alone selects the resident runtime. A mapped tensor
    # binds its chunk at its offset in the chunk, a kernel that writes one is
    # refused, and the mapping record and location words are the device
    # runtime's layout.
    source = MAPPED_HOST.format(kernel=ADD_KERNEL)
    host, _ = prepare_gpu_kernels_for_source(
        source, "host.py", backend="metal", artifact_dir=tmp_path / "gpu",
    )
    prelude, tail = host.split("# --- end of generated GPU host launch ---\n", 1)
    removed = len(ADD_KERNEL.splitlines()) + 1
    assert len(tail.splitlines()) == len(source.splitlines()) - removed
    assert "    m = _pcc_gpu_map_file(PATH,\n        chunk_bytes=32768)\n" in tail
    assert "    w = m.tensor('f32', 12, 4)\n" in tail
    for symbol in (
        "pcc_metal_device_page_bytes", "pcc_metal_device_buffer_max_length",
        "pcc_metal_device_mapping_create", "pcc_metal_device_mapping_locate",
        "pcc_metal_device_mapping_release",
        "pcc_metal_device_external_release_mapping_function",
    ):
        assert f'"{symbol}"' in prelude, symbol
    assert re.search(r"@[A-Z_]+@", prelude) is None
    functions = _functions(host)
    resident = ast.unparse(functions["_pcc_gpu_resident_run"])
    assert f"store_i64(record, {abi.BINDING_EXTENT}, value._offset)" in resident
    value = ast.unparse(functions["_pcc_gpu_buffer_value"])
    assert "if written == 1 and (not value._writable):" in value
    view = ast.unparse(functions["_pcc_gpu_mapping_tensor"])
    assert f"load_i64(location, {abi.LOCATION_CHUNK})" in view
    assert f"load_i64(location, {abi.LOCATION_OFFSET})" in view
    assert f"{abi.MAPPING_BUFFERS} + chunk * 8" in view
    assert "_pcc_gpu_resource_retain(mapping._resource)" in view


def test_launches_without_tensors_get_no_resident_runtime():
    kernels = [_launch(ADD_KERNEL), _launch(SAXPY_KERNEL)]
    plain = render_launch_prelude(kernels)
    for word in ("_PccGpuTensor", "pcc_gc_external_resource", "copy_sync", "calloc"):
        assert word not in plain, word
    plain_add = ast.unparse(_functions(plain)["_pcc_gpu_launch_add"])
    assert "isinstance(__pcc_a2, bytearray)" in plain_add
    assert "_pcc_gpu_any_tensor" not in plain_add
    resident = render_launch_prelude(kernels, resident=True)
    ast.parse(resident)
    # Each kernel has its own pipeline slot in the device state.
    assert "ptr_to_int(calloc(1, 40))" in resident
    saxpy = ast.unparse(_functions(resident)["_pcc_gpu_launch_saxpy"])
    assert "_pcc_gpu_resident(1, __pcc_source, __pcc_entry," in saxpy
    host = "def main():\n    print(gpu.f32)\n"
    assert rewrite_gpu_host_launch_calls(host, kernels) == host


@pytest.mark.parametrize("host_template", [HOST, TENSOR_HOST], ids=["launch", "resident"])
def test_prelude_follows_the_docstring_and_future_imports(tmp_path, host_template):
    # A from __future__ import after other code is a SyntaxError, and a
    # docstring after other code is not the module's __doc__.
    header = '"""The module\'s docs."""\n\nfrom __future__ import annotations\n'
    source = header + host_template.format(kernel=ADD_KERNEL)
    host, _ = prepare_gpu_kernels_for_source(
        source, "host.py", backend="metal", artifact_dir=tmp_path / "gpu",
    )
    assert host.startswith(header)
    compile(host, "host.py", "exec", dont_inherit=True)
    assert ast.get_docstring(ast.parse(host)) == "The module's docs."
    tail = host.split("# --- end of generated GPU host launch ---\n", 1)[1]
    removed = len(ADD_KERNEL.splitlines()) + 1
    assert len(tail.splitlines()) == len(source.splitlines()) - removed - len(header.splitlines())
