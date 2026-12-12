"""E5: group kernels on the owned Metal device.

Contract: pcc/gpu.py (group kernels) and docs/design/pcc-local-model-architecture.md,
section 5, M5 plan, E5. A kernel that reads a group position, declares shared
memory, waits at a barrier or shuffles runs in groups. Its Python meaning, run
here as the oracle: the groups one after another in the order of their index
(x first); in a group, phase by phase (a barrier or a shuffle ends a phase),
each thread in the order of its index in the group. Every value the device
writes equals that run's, bit for bit, and a launch raises the exception of
the first thread to raise in that order, leaving buffers and tensors as they
were. The gates cover two- and three-dimensional positions with lanes that
wrap at 32, shared memory with barriers in a loop over a scalar parameter,
both shuffles of floats and integers, the butterfly reduction the engine uses
(every lane ends with the same bits), the fault order across groups (x
first), phases and threads, an operand named in a message, a lane offset out
of range, the launch shapes ``gpu.launch`` refuses, and the same kernels over
resident tensors.

MSL semantics: Metal Shading Language specification, threadgroup_barrier,
simd_shuffle_xor and simd_shuffle_down, and the kernel attributes for thread
positions.
"""

from __future__ import annotations

import ast
import copy
import math
import random
import struct

from tests.gpu_hardware.test_gpu_kernel_launch import (
    _Array,
    _Binary32Python,
    _I32,
    _U32,
    _assert_all_collectors,
    _b32_abs,
    _b32_binary,
    _b32_int,
    _b32_math,
    _b32_minmax,
    _b32_unary,
    _compile_program,
    _f32,
    pytestmark,
)

SIMD_WIDTH = 32
SHUFFLE_MESSAGE = "gpu shuffle: the lane offset must be in range(32)"

KERNELS = """\
@gpu.kernel
def positions(out: gpu.ptr_u32):
    i = gpu.thread_id_x() + 16 * (gpu.thread_id_y() + 6 * gpu.thread_id_z())
    out[i * 4] = gpu.local_id_x() + 10 * gpu.local_id_y() + 100 * gpu.local_id_z()
    out[i * 4 + 1] = gpu.group_id_x() + 10 * gpu.group_id_y() + 100 * gpu.group_id_z()
    out[i * 4 + 2] = gpu.lane_id()
    out[i * 4 + 3] = gpu.thread_id_x() + 100 * gpu.thread_id_y() + 10000 * gpu.thread_id_z()


@gpu.kernel
def smooth(data: gpu.ptr_f32, out: gpu.ptr_f32, rounds: gpu.u32):
    s = gpu.shared(gpu.f32, 64)
    i = gpu.local_id_x()
    g = gpu.group_id_x()
    s[i] = data[g * 64 + i]
    gpu.barrier()
    for r in range(rounds):
        left = s[(i + 63) % 64]
        right = s[(i + 1) % 64]
        gpu.barrier()
        s[i] = left * 0.25 + right * 0.75
        gpu.barrier()
    out[g * 64 + i] = s[i]


@gpu.kernel
def shuffles(data: gpu.ptr_f32, ints: gpu.ptr_i32, out: gpu.ptr_f32, mask: gpu.u32):
    t = gpu.thread_id_x()
    v = data[t]
    a = gpu.shuffle_xor(v, mask)
    b = gpu.shuffle_down(v, 5)
    k = ints[t]
    c = gpu.shuffle_xor(k, 31)
    d = gpu.shuffle_down(k, 0)
    out[t * 4] = a
    out[t * 4 + 1] = b
    out[t * 4 + 2] = float(c)
    out[t * 4 + 3] = float(d)


@gpu.kernel
def rowsum(m: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32):
    row = gpu.group_id_y()
    lane = gpu.lane_id()
    acc = 0.0
    for j in range(lane, n, 32):
        acc = acc + m[row * n + j]
    other = gpu.shuffle_xor(acc, 16)
    acc = acc + other
    other = gpu.shuffle_xor(acc, 8)
    acc = acc + other
    other = gpu.shuffle_xor(acc, 4)
    acc = acc + other
    other = gpu.shuffle_xor(acc, 2)
    acc = acc + other
    other = gpu.shuffle_xor(acc, 1)
    acc = acc + other
    out[row * 32 + lane] = acc


@gpu.kernel
def faults(out: gpu.ptr_f32, plan: gpu.ptr_i32, d: gpu.i32):
    t = gpu.local_id_x()
    g = gpu.group_id_x() + 2 * gpu.group_id_y()
    p = plan[g * 8 + t]
    if p == 1:
        out[g * 8 + t] = float(100 // (d - d))
    gpu.barrier()
    if p == 2:
        out[100 + t] = 1.0
    gpu.barrier()
    if p == 3:
        out[g * 8 + t] = math.sqrt(-1.0 - float(t))
    out[g * 8 + t] = float(p)
"""

PROGRAM = """\
import math
from pcc import gpu

{kernels}

def main() -> None:
    out = bytearray({positions_bytes})
    gpu.launch(positions, out, count=(16, 6, 2), group=(8, 6, 1))
    print(out.hex())

    data = {smooth_data!r}
    out = bytearray({smooth_bytes})
    gpu.launch(smooth, data, out, {rounds}, count=192, group=64)
    print(out.hex())

    out = bytearray({shuffle_bytes})
    gpu.launch(shuffles, {shuffle_data!r}, {shuffle_ints!r}, out, {mask}, count=128, group=(64,))
    print(out.hex())

    out = bytearray({rowsum_bytes})
    gpu.launch(rowsum, {matrix!r}, out, {cols}, count=(32, {rows}), group=(32, 1))
    print(out.hex())

    for plan in {plans!r}:
        out = bytearray(4 * 40)
        try:
            gpu.launch(faults, out, plan, 3, count=(16, 2), group=(8, 1))
            print("faults ok")
        except (ValueError, ZeroDivisionError, IndexError) as error:
            print("faults", type(error).__name__, str(error))
        print(out.hex())

    out = bytearray({shuffle_bytes})
    try:
        gpu.launch(shuffles, {shuffle_data!r}, {shuffle_ints!r}, out, 32, count=128, group=64)
    except ValueError as error:
        print("lane", type(error).__name__, str(error), out == bytearray({shuffle_bytes}))

    small = bytearray(4 * 4 * 16 * 6 * 2)
    shapes = [
        ((100,), (64,)), ((2048,), (2048,)), ((96,), (48,)),
        ((1, 2, 3, 4), (1,)), ((64,), (0,)), (1 << 21, 1),
    ]
    for count, group in shapes:
        try:
            if count == (96,):
                gpu.launch(shuffles, {shuffle_data!r}, {shuffle_ints!r}, small, 1, count=count, group=group)
            else:
                gpu.launch(positions, small, count=count, group=group)
            print("shape ok")
        except ValueError as error:
            print("shape", str(error))

    x = gpu.tensor(gpu.f32, data)
    y = gpu.zeros(gpu.f32, 192)
    gpu.launch(smooth, x, y, {rounds}, count=192, group=64)
    print(y.read().hex())
    z = gpu.zeros(gpu.f32, 40)
    try:
        gpu.launch(faults, z, {plans!r}[1], 3, count=(16, 2), group=(8, 1))
    except ZeroDivisionError as error:
        print("tensor", type(error).__name__, str(error), z.read() == bytes(4 * 40))
    gpu.launch(faults, z, {plans!r}[3], 3, count=(16, 2), group=(8, 1))
    print(z.read().hex())


main()
"""


class _Collectives(ast.NodeTransformer):
    """Each barrier and shuffle of a kernel as a ``yield`` to the oracle's
    scheduler, which resumes the group's threads phase by phase."""

    def visit_Expr(self, node):
        if _gpu_call(node.value) == "barrier":
            return ast.Expr(ast.Yield(ast.Tuple([ast.Constant("barrier")], ast.Load())))
        return node

    def visit_Assign(self, node):
        name = _gpu_call(node.value)
        if name in {"shuffle_xor", "shuffle_down"}:
            value, offset = node.value.args
            node.value = ast.Yield(
                ast.Tuple([ast.Constant(name), value, offset], ast.Load())
            )
        return node


def _gpu_call(node) -> str | None:
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "gpu"
    ):
        return node.func.attr
    return None


class _GroupGpu:
    """The ``gpu`` names of a group kernel run as Python: the positions of the
    thread the scheduler is running, and the group's shared arrays."""

    POSITIONS = frozenset({
        "thread_id_x", "thread_id_y", "thread_id_z", "local_id_x", "local_id_y",
        "local_id_z", "group_id_x", "group_id_y", "group_id_z", "lane_id",
    })

    def __init__(self):
        self.at = {}
        self.arrays = []
        self.declared = 0

    @staticmethod
    def kernel(function):
        return function

    def __getattr__(self, name):
        if name in _GroupGpu.POSITIONS:
            return lambda: _U32(self.at[name])
        raise AttributeError(name)

    def shared(self, dtype, size):
        code = {float: "f", _I32: "i", _U32: "I"}[dtype]
        if self.declared == len(self.arrays):
            self.arrays.append(_Array(code, [0] * size))
        array = self.arrays[self.declared]
        self.declared += 1
        return array


def _group_kernels(source: str):
    """The kernels as Python generators, with binary32 float operations, in a
    namespace whose ``gpu`` is a _GroupGpu."""
    tree = ast.parse(
        source.replace("gpu.ptr_f32", "object").replace("gpu.ptr_i32", "object")
        .replace("gpu.ptr_u32", "object").replace("gpu.u32", "_U32")
        .replace("gpu.i32", "_I32").replace("gpu.f32", "float")
    )
    tree = ast.fix_missing_locations(_Binary32Python().visit(_Collectives().visit(tree)))
    python_gpu = _GroupGpu()
    namespace = {
        "gpu": python_gpu, "math": math, "_f32": _f32, "_b32_binary": _b32_binary,
        "_b32_float": lambda value: _f32(float(value)), "_b32_int": _b32_int,
        "_b32_unary": _b32_unary, "_b32_abs": _b32_abs, "_b32_minmax": _b32_minmax,
        "_b32_math": _b32_math, "_I32": _I32, "_U32": _U32,
    }
    code = compile(tree, "<group kernel>", "exec")
    exec(code, namespace)  # the test's own kernel source, as Python
    return namespace, python_gpu


def _dims(value) -> list[int]:
    dims = list(value) if isinstance(value, tuple) else [value]
    return dims + [1] * (3 - len(dims))


def _buffer(value):
    if isinstance(value, bytes):
        return _Array("f", struct.unpack(f"<{len(value) // 4}f", value))
    return copy.deepcopy(value)


def _run_group_launch(namespace, python_gpu, name, args, count, group):
    """Python's meaning of a group launch. Returns the buffers, or the first
    exception as (type name, message) with the buffers left as they were."""
    buffers = [_buffer(arg) for arg in args]
    grid, shape = _dims(count), _dims(group)
    groups = [grid[axis] // shape[axis] for axis in range(3)]
    for gz in range(groups[2]):
        for gy in range(groups[1]):
            for gx in range(groups[0]):
                failure = _run_group(
                    namespace[name], python_gpu, buffers, shape, (gx, gy, gz),
                )
                if failure is not None:
                    return failure
    return buffers


def _run_group(kernel, python_gpu, buffers, shape, group_at):
    python_gpu.arrays = []
    threads = []
    for lz in range(shape[2]):
        for ly in range(shape[1]):
            for lx in range(shape[0]):
                index = lx + shape[0] * (ly + shape[1] * lz)
                at = {
                    "local_id_x": lx, "local_id_y": ly, "local_id_z": lz,
                    "lane_id": index % SIMD_WIDTH,
                }
                for axis, letter in enumerate("xyz"):
                    at["group_id_" + letter] = group_at[axis]
                    at["thread_id_" + letter] = group_at[axis] * shape[axis] + (lx, ly, lz)[axis]
                threads.append([at, None])
    sends = [None] * len(threads)
    first = True
    while True:
        requests = []
        for index, thread in enumerate(threads):
            python_gpu.at = thread[0]
            python_gpu.declared = 0
            try:
                if first:
                    thread[1] = kernel(*buffers)
                    if not hasattr(thread[1], "send"):
                        requests.append(None)
                        continue
                    request = thread[1].send(None)
                else:
                    request = thread[1].send(sends[index])
            except StopIteration:
                request = None
            except (ZeroDivisionError, ValueError, OverflowError, IndexError) as error:
                return type(error).__name__, str(error)
            if request is not None and request[0] != "barrier":
                if not 0 <= int(request[2]) < SIMD_WIDTH:
                    return "ValueError", SHUFFLE_MESSAGE
            requests.append(request)
        first = False
        kinds = {request[0] if request else None for request in requests}
        assert len(kinds) == 1, f"the threads of a group parted: {kinds}"
        if requests[0] is None:
            return None
        if requests[0][0] == "barrier":
            sends = [None] * len(threads)
        else:
            sends = _shuffled(requests)


def _shuffled(requests):
    values = [request[1] for request in requests]
    received = []
    for index, request in enumerate(requests):
        offset = int(request[2])
        lane = index % SIMD_WIDTH
        if request[0] == "shuffle_xor":
            source = index - lane + (lane ^ offset)
        else:
            source = index + offset if lane + offset < SIMD_WIDTH else index
        received.append(values[source])
    return received


def _f32_bytes(values) -> bytes:
    return struct.pack(f"<{len(values)}f", *values)


def test_group_kernels_match_their_python_meaning(tmp_path, pcc_runtime_archive):
    namespace, python_gpu = _group_kernels(KERNELS)
    lines = []

    positions = _run_group_launch(
        namespace, python_gpu, "positions", [_Array("I", [0] * (16 * 6 * 2 * 4))],
        (16, 6, 2), (8, 6, 1),
    )
    words = list(positions[0])
    # Lanes wrap at 32 in a group of 48; every thread wrote its own slot.
    assert sorted(set(words[2::4])) == list(range(SIMD_WIDTH))
    assert len(set(words[3::4])) == 16 * 6 * 2
    lines.append(positions[0].tobytes().hex())

    generator = random.Random(20261206)
    smooth_data = _f32_bytes([_f32(generator.uniform(-4.0, 4.0)) for _ in range(192)])
    rounds = 7
    smoothed = _run_group_launch(
        namespace, python_gpu, "smooth", [smooth_data, bytes(192 * 4), rounds], 192, 64,
    )[1]
    assert smoothed.tobytes() != smooth_data
    lines.append(smoothed.tobytes().hex())

    shuffle_data = _f32_bytes([_f32(generator.uniform(-1.0, 1.0)) for _ in range(128)])
    shuffle_ints = _Array("i", [generator.randrange(-1000, 1000) for _ in range(128)])
    mask = 13
    shuffled = _run_group_launch(
        namespace, python_gpu, "shuffles",
        [shuffle_data, shuffle_ints, bytes(128 * 16), mask], 128, (64,),
    )[2]
    lines.append(shuffled.tobytes().hex())

    rows, cols = 5, 77
    matrix = _f32_bytes([_f32(generator.uniform(-3.0, 3.0)) for _ in range(rows * cols)])
    summed = _run_group_launch(
        namespace, python_gpu, "rowsum", [matrix, bytes(rows * 32 * 4), cols],
        (32, rows), (32, 1),
    )[1]
    for row in range(rows):
        lanes = summed.tobytes()[row * 128:(row + 1) * 128]
        assert lanes == lanes[:4] * 32, "the butterfly gives every lane the same bits"
    lines.append(summed.tobytes().hex())

    plans = [[0] * 32 for _ in range(5)]
    # The first group in order (x first: group (1, 0) is 1, (0, 1) is 2)
    # raises first, although a later group raises in an earlier phase.
    plans[0][1 * 8 + 5] = 2
    plans[0][2 * 8 + 0] = 1
    # In one group, an earlier phase beats a lower thread index.
    plans[1][0 * 8 + 6] = 1
    plans[1][0 * 8 + 2] = 2
    # In one phase, the lower thread index; its operand is the one named.
    plans[2][3 * 8 + 7] = 3
    plans[2][3 * 8 + 4] = 3
    # No thread raises; each writes its plan's value.
    plans[3] = [(index * 5) % 11 for index in range(32)]
    plans[3] = [value if value not in {1, 2, 3} else value + 10 for value in plans[3]]
    # A later group and a later phase lose to an earlier group's later phase.
    plans[4][2 * 8 + 1] = 2
    plans[4][3 * 8 + 0] = 1
    expected_faults = []
    for plan in plans:
        result = _run_group_launch(
            namespace, python_gpu, "faults",
            [bytes(4 * 40), _Array("i", plan), 3], (16, 2), (8, 1),
        )
        if isinstance(result, tuple):
            expected_faults.append(result)
            lines.append(f"faults {result[0]} {result[1]}")
            lines.append(bytes(4 * 40).hex())
        else:
            expected_faults.append(None)
            lines.append("faults ok")
            lines.append(result[0].tobytes().hex())
    assert expected_faults == [
        ("IndexError", "array assignment index out of range"),
        ("ZeroDivisionError", "division by zero"),
        ("ValueError", "expected a nonnegative input, got -5.0"),
        None,
        ("IndexError", "array assignment index out of range"),
    ]
    lane = _run_group_launch(
        namespace, python_gpu, "shuffles",
        [shuffle_data, shuffle_ints, bytes(128 * 16), 32], 128, 64,
    )
    assert lane == ("ValueError", SHUFFLE_MESSAGE)
    lines.append(f"lane ValueError {SHUFFLE_MESSAGE} True")
    lines += [
        "shape gpu.launch: count must be a multiple of group in each dimension",
        "shape gpu.launch: a group has at most 1024 threads",
        "shape gpu.launch: the kernel shuffles, so its group's thread count must be "
        "a multiple of 32",
        "shape gpu.launch: count must have one to three dimensions",
        "shape gpu.launch: each dimension of group must be at least 1",
        "shape gpu.launch: a launch has at most 1048576 groups",
    ]
    lines.append(smoothed.tobytes().hex())
    lines.append(f"tensor {expected_faults[1][0]} {expected_faults[1][1]} True")
    lines.append(lines[lines.index("faults ok") + 1])

    text = PROGRAM.format(
        kernels=KERNELS,
        positions_bytes=16 * 6 * 2 * 4 * 4,
        smooth_data=smooth_data, smooth_bytes=192 * 4, rounds=rounds,
        shuffle_data=shuffle_data, shuffle_ints=shuffle_ints.tobytes(),
        shuffle_bytes=128 * 16, mask=mask,
        matrix=matrix, rows=rows, cols=cols, rowsum_bytes=rows * 32 * 4,
        plans=[_Array("i", plan).tobytes() for plan in plans],
    )
    binary, env = _compile_program(tmp_path, "group_kernels", text, pcc_runtime_archive)
    artifacts = tmp_path / "group_kernels.gpu"
    assert "simd_shuffle_xor" in (artifacts / "rowsum.metal").read_text()
    assert "threadgroup_barrier" in (artifacts / "smooth.metal").read_text()
    _assert_all_collectors(binary, env, "\n".join(lines))
