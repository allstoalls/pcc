"""Public @gpu.kernel / gpu.launch execution through the owned Metal host.

The host compiler is pcc0/self; the emitted executable runs on Darwin arm64.
These gates require actual GPU readback, not an unavailable-device result.
They do not certify pcc1 or asynchronous resource lifetime. One gate links the
device runtime into a threaded program and proves that a collection does not
wait for a thread blocked on the device once the context's wait hooks are the
runtime's blocking enter/leave. Another compiles a kernel program that imports
the standard library and a local module (a multi-module compile) and launches
from a worker thread while the main thread collects. The loop gate runs for,
while, break and continue against the same kernel executed as Python. The
arithmetic gates run division, floor division, modulo, conversions and exact
comparisons against the kernel executed as Python with every float operation
rounded to binary32, and check that each raising operation reaches the caller
as the exception Python raises, with the caller's buffers unchanged. The
operator gates do the same for negation, and/or/not, abs(), min() and max(),
and for integer results outside their type. The buffer gates run f32, i32 and
u32 buffers against the kernel executed with ``array.array`` buffers: negative
indexes, element stores that convert or check the element type, and
IndexError/OverflowError with CPython's messages. The math gates run
math.sqrt and math.exp against the kernel executed as Python with
pcc/kernel_ir/binary32.py, bit for bit, and check that a negative square root
raises ValueError naming the first failing thread's operand and that an
exponential overflowing binary32 raises OverflowError. The resident-tensor
gates (E2a) run a chain of launches over device tensors against the kernels
executed as Python, count the bytes copied between host and device, and check
that a release during a launch on another thread waits for that launch and
that a released tensor cannot be used. The mapped-file gates (E2b) run the
same kind of chain over read-only tensors in a mapped file, with no host
copies, and check that the mapping stays mapped until it and every tensor
over it are released and no launch uses them. The bf16 gate reads every
bfloat16 value from bytes, a tensor and a file mapped at an offset that is
not a multiple of 4, and checks each one widened to binary32 bit for bit and
used in arithmetic against the kernel executed as binary32 Python.

Contract: pcc/gpu.py and docs/design/pcc-local-model-architecture.md, L0/L1.
MSL semantics: Metal Shading Language specification, kernel functions and
thread_position_in_grid. The arithmetic oracle is ordinary host Python.
"""

from __future__ import annotations

import array
import ast
import ctypes
import math
import operator
import os
import random
import struct
import subprocess
import sys

import pytest

from pcc.kernel_ir import binary32
from scripts.verify_nolibpython import linked_libraries


_IS_ARM64_DARWIN = (
    hasattr(os, "uname")
    and os.uname().sysname == "Darwin"
    and os.uname().machine == "arm64"
)
pytestmark = [
    pytest.mark.integration,
    pytest.mark.pcc_gate(
        unavailable=None if _IS_ARM64_DARWIN else "needs Darwin arm64 Metal"
    ),
    pytest.mark.xdist_group(name="owned_gpu_kernel_launch"),
]


SAXPY = """\
from pcc import gpu

@gpu.kernel
def saxpy(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32, alpha: gpu.f32):
    i = gpu.thread_id_x()
    if i < n:
        value = a[i] * alpha + b[i]
        if value > 0.0:
            out[i] = value
        else:
            out[i] = b[i] - alpha


def main():
    a = {left!r}
    b = bytearray({right!r})
    out = bytearray({initial!r})
    result = gpu.launch(saxpy, a, b, out, {count}, {alpha!r}, count={count})
    assert result is None
    assert bytes(b) == {right!r}
    print(out.hex())

main()
"""


_GC_REPORT = '''
from pcc.extern import c_int64, extern
observed_gc_backend = extern("pcc_gc_backend", (), c_int64)
print("GC", observed_gc_backend())
'''


def _compile_program(tmp_path, name, text, pcc_runtime_archive):
    source = tmp_path / (name + ".py")
    source.write_text(text + _GC_REPORT)
    binary = tmp_path / name
    env = dict(
        os.environ,
        PCC_NO_AUTO_PCC1="1",
        PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
    )
    compiled = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "--gpu-backend=metal",
         str(source), "-o", str(binary)],
        capture_output=True, text=True, timeout=90, env=env,
    )
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
    libraries = linked_libraries(binary.read_bytes())
    assert libraries
    assert not any("libpython" in name.lower() or "llvm" in name.lower() for name in libraries)
    return binary, env


def _assert_all_collectors(binary, env, expected):
    # This proves synchronous execution under each observed collector, not
    # asynchronous resource lifetime, relocation stress or bootstrap parity.
    for collector in (0,):
        result = subprocess.run(
            [str(binary)], capture_output=True, text=True, timeout=30,
            env=dict(env, PCC_GC_BACKEND=str(collector)),
        )
        detail = f"GC{collector}: " + result.stdout + result.stderr
        assert result.returncode == 0, detail
        assert result.stderr == "", detail
        assert result.stdout == expected + f"\nGC {collector}\n", detail
        print(f"{binary.name}: GC{collector} result and runtime identity matched")


def test_cli_kernel_executes_saxpy_and_writes_back(tmp_path, pcc_runtime_archive):
    # A partial final 256-thread group, both branches, immutable and mutable
    # inputs, a scalar f32, and a tail canary that no thread may overwrite.
    count = 257
    left = [float(i % 9 - 4) for i in range(count)]
    right = [float(i % 7 - 3) for i in range(count)]
    alpha = 2.5
    expected = [
        a * alpha + b if a * alpha + b > 0.0 else b - alpha
        for a, b in zip(left, right)
    ]
    canary = b"\x5a\xa5\x5a\xa5" * 3
    text = SAXPY.format(
        left=struct.pack(f"<{count}f", *left),
        right=struct.pack(f"<{count}f", *right),
        initial=bytes(count * 4) + canary,
        count=count,
        alpha=alpha,
    )
    binary, env = _compile_program(tmp_path, "saxpy", text, pcc_runtime_archive)
    artifacts = tmp_path / "saxpy.gpu"
    assert (artifacts / "saxpy.metal").is_file()
    assert (artifacts / "metal_device.o").is_file()
    assert not list(tmp_path.rglob("*.metallib"))
    assert not list(tmp_path.rglob("*.air"))
    assert not list(tmp_path.rglob("*.m"))
    # The executable carries its source. No generated build sidecar is read
    # by the application, including the device runtime's object/IR files.
    artifacts.rename(tmp_path / "hidden-build-artifacts")
    _assert_all_collectors(
        binary, env, (struct.pack(f"<{count}f", *expected) + canary).hex(),
    )


LOOP_KERNEL = """\
@gpu.kernel
def loops(m: gpu.ptr_f32, out: gpu.ptr_f32, rows: gpu.u32, cols: gpu.i32):
    r = int(gpu.thread_id_x())
    if r < rows:
        acc = 0.0
        for k in range(cols):
            value = m[r * cols + k]
            if value < 0.0:
                continue
            acc = acc + value
        first = 0
        while first < cols:
            if m[r * cols + first] > 6.0:
                break
            first = first + 1
        back = 0.0
        for t in range(cols - 1, -1, -2):
            back = back * 2.0 + m[r * cols + t]
        limit = cols
        count = 0
        for q in range(limit):
            limit = limit - 1
            count = count + 1
        wide = 0
        for w in range(2147483640, 2147483647, 4):
            wide = wide + 1
        pairs = 0
        for a in range(3):
            for b in range(a, 3):
                if b == 2:
                    continue
                pairs = pairs + 1
        out[r * 6] = acc
        out[r * 6 + 1] = first
        out[r * 6 + 2] = back
        out[r * 6 + 3] = count
        out[r * 6 + 4] = wide
        out[r * 6 + 5] = pairs
"""

LOOPS = """\
from pcc import gpu

{kernel}

def main():
    m = {matrix!r}
    out = bytearray({initial!r})
    gpu.launch(loops, m, out, {rows}, {cols}, count={rows})
    print(out.hex())

main()
"""


class _PythonGpu:
    """The ``gpu`` names the loop kernel uses, for running it as Python."""

    thread = 0

    @staticmethod
    def kernel(function):
        return function

    def thread_id_x(self):
        return self.thread


def test_cli_kernel_loops_match_python(tmp_path, pcc_runtime_archive):
    # The kernel is also executed as ordinary Python, one call per thread:
    # that is the oracle (every value is exact in binary32). It covers
    # continue and break, a backward range with a negative literal stop, a
    # stop evaluated once although the body lowers it, a range whose last
    # step passes the i32 maximum, nested ranges starting at the outer
    # variable, and a partial second 256-thread group with a tail canary.
    rows, cols = 300, 9
    matrix = [
        float((row * 7 + col * 3) % 17 - 4) for row in range(rows) for col in range(cols)
    ]
    python_gpu = _PythonGpu()
    namespace = {"gpu": python_gpu}
    exec(
        LOOP_KERNEL.replace("gpu.ptr_f32", "object")
        .replace("gpu.u32", "int")
        .replace("gpu.i32", "int"),
        namespace,
    )
    expected = [0.0] * (rows * 6)
    for thread in range(rows):
        python_gpu.thread = thread
        namespace["loops"](matrix, expected, rows, cols)
    assert expected[3] == cols and expected[4] == 2 and expected[5] == 3
    canary = b"\x5a\xa5\x5a\xa5" * 2
    text = LOOPS.format(
        kernel=LOOP_KERNEL,
        matrix=struct.pack(f"<{rows * cols}f", *matrix),
        initial=bytes(rows * 6 * 4) + canary,
        rows=rows,
        cols=cols,
    )
    binary, env = _compile_program(tmp_path, "loops", text, pcc_runtime_archive)
    metal = (tmp_path / "loops.gpu" / "loops.metal").read_text()
    assert metal.count("for (long ") == 6
    assert "while (" in metal and "break;" in metal and "continue;" in metal
    _assert_all_collectors(
        binary, env, (struct.pack(f"<{rows * 6}f", *expected) + canary).hex(),
    )


def _f32(value: float) -> float:
    # binary32 rounding; a result beyond the largest binary32 value becomes
    # an infinity, as Python's float arithmetic gives one without raising.
    return binary32.f32(value)


class _F32Buffer(list):
    """A binary32 buffer: a stored integer or float is rounded to binary32."""

    def __setitem__(self, index, value):
        super().__setitem__(index, _f32(float(value)))


_ARITHMETIC = {
    "Add": operator.add, "Sub": operator.sub, "Mult": operator.mul,
}


class _Int(int):
    """A kernel integer of one fixed type. Python's integer operations are
    exact; a result outside the type raises OverflowError, as on the device."""

    LOW = HIGH = 0
    NAME = ""

    @classmethod
    def of(cls, value):
        if not cls.LOW <= value <= cls.HIGH:
            raise OverflowError(f"integer result does not fit gpu.{cls.NAME}")
        return cls(value)


class _I32(_Int):
    LOW, HIGH, NAME = -(1 << 31), (1 << 31) - 1, "i32"


class _U32(_Int):
    LOW, HIGH, NAME = 0, (1 << 32) - 1, "u32"


def _int_class(*values):
    """The kernel type of an integer operation: the typed operand's, or for
    literals alone i32 when every value fits it (the kernel's literal rule)."""
    kinds = {type(value) for value in values if isinstance(value, _Int)}
    assert len(kinds) <= 1, "the kernel refuses i32 and u32 operands together"
    if kinds:
        return kinds.pop()
    return _I32 if all(_I32.LOW <= value <= _I32.HIGH for value in values) else _U32


def _b32_binary(op: str, left, right):
    if op == "Div":
        # True division of the operands as binary32 values, rounded once.
        return _f32(_f32(float(left)) / _f32(float(right)))
    if isinstance(left, float) or isinstance(right, float):
        return _f32(_ARITHMETIC[op](_f32(float(left)), _f32(float(right))))
    kind = _int_class(left, right)
    if op == "FloorDiv":
        return kind.of(int(left) // int(right))
    if op == "Mod":
        return kind.of(int(left) % int(right))
    return kind.of(_ARITHMETIC[op](int(left), int(right)))


def _b32_unary(op: str, value):
    if isinstance(value, float):
        return -value if op == "USub" else value
    return _int_class(value).of(-int(value) if op == "USub" else int(value))


def _b32_abs(value):
    if isinstance(value, float):
        return abs(value)
    return _int_class(value).of(abs(int(value)))


def _b32_minmax(name: str, *values):
    """Python's min()/max(); the result has the type the kernel gives it."""
    result = (min if name == "min" else max)(values)
    if any(isinstance(value, float) for value in values):
        return float(result)
    kinds = {type(value) for value in values if isinstance(value, _Int)}
    return kinds.pop()(result) if kinds else result


def _b32_math(name: str, value):
    """math.sqrt or math.exp of the operand converted to binary32, as the
    kernel computes them (binary32.py), with CPython's exceptions."""
    functions = {"sqrt": binary32.sqrt_f32, "exp": binary32.exp_f32}
    return functions[name](_f32(float(value)))


def _b32_int(value):
    result = int(value)
    if not -(1 << 31) <= result < (1 << 31):
        raise OverflowError("int() result does not fit gpu.i32")
    return _I32(result)


class _TypedPythonGpu(_PythonGpu):
    def thread_id_x(self):
        return _U32(self.thread)


class _Binary32Python(ast.NodeTransformer):
    """Kernel source as Python whose float operations round to binary32.

    Integers stay Python integers; comparisons stay Python's exact ones."""

    def visit_FunctionDef(self, node):
        # A typed integer parameter enters the kernel as a typed integer.
        self.generic_visit(node)
        typed = [
            ast.Assign(
                [ast.Name(arg.arg, ast.Store())],
                ast.Call(
                    ast.Attribute(ast.Name(arg.annotation.id, ast.Load()), "of", ast.Load()),
                    [ast.Name(arg.arg, ast.Load())], [],
                ),
            )
            for arg in node.args.args
            if isinstance(arg.annotation, ast.Name) and arg.annotation.id in {"_I32", "_U32"}
        ]
        node.body = typed + node.body
        return node

    def visit_BinOp(self, node):
        self.generic_visit(node)
        return ast.Call(
            ast.Name("_b32_binary", ast.Load()),
            [ast.Constant(type(node.op).__name__), node.left, node.right], [],
        )

    def visit_UnaryOp(self, node):
        if (
            isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Constant)
            and type(node.operand.value) in {int, float}
        ):
            # A negative literal is a literal, as in the kernel.
            return self.visit_Constant(ast.Constant(-node.operand.value))
        self.generic_visit(node)
        if isinstance(node.op, (ast.USub, ast.UAdd)):
            return ast.Call(
                ast.Name("_b32_unary", ast.Load()),
                [ast.Constant(type(node.op).__name__), node.operand], [],
            )
        return node

    def visit_Constant(self, node):
        if isinstance(node.value, float):
            return ast.Call(ast.Name("_f32", ast.Load()), [node], [])
        return node

    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id in {"float", "int"}:
            name = "_b32_float" if node.func.id == "float" else "_b32_int"
            return ast.Call(ast.Name(name, ast.Load()), node.args, [])
        if isinstance(node.func, ast.Name) and node.func.id == "abs":
            return ast.Call(ast.Name("_b32_abs", ast.Load()), node.args, [])
        if isinstance(node.func, ast.Name) and node.func.id in {"min", "max"}:
            return ast.Call(
                ast.Name("_b32_minmax", ast.Load()),
                [ast.Constant(node.func.id), *node.args], [],
            )
        if (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "math"
        ):
            return ast.Call(
                ast.Name("_b32_math", ast.Load()),
                [ast.Constant(node.func.attr), *node.args], [],
            )
        return node


def _binary32_kernels(source: str) -> tuple[dict, _PythonGpu]:
    tree = ast.fix_missing_locations(_Binary32Python().visit(ast.parse(
        source.replace("gpu.ptr_f32", "object").replace("gpu.ptr_i32", "object")
        .replace("gpu.ptr_u32", "object").replace("gpu.ptr_bf16", "object")
        .replace("gpu.u32", "_U32")
        .replace("gpu.i32", "_I32").replace("gpu.f32", "float")
    )))
    python_gpu = _TypedPythonGpu()
    namespace = {
        "gpu": python_gpu, "_f32": _f32, "_b32_binary": _b32_binary,
        "_b32_float": lambda value: _f32(float(value)), "_b32_int": _b32_int,
        "_b32_unary": _b32_unary, "_b32_abs": _b32_abs, "_b32_minmax": _b32_minmax,
        "_b32_math": _b32_math,
        "_I32": _I32, "_U32": _U32,
    }
    exec(compile(tree, "<binary32 kernel>", "exec"), namespace)
    return namespace, python_gpu


def _run_python_launch(namespace, python_gpu, name, args, count):
    """Run ``count`` threads in order; the first exception ends the launch and
    leaves every buffer as it was, as the device launch does."""
    buffers = [_F32Buffer(arg) if isinstance(arg, list) else arg for arg in args]
    for thread in range(count):
        python_gpu.thread = thread
        try:
            namespace[name](*buffers)
        except (ZeroDivisionError, ValueError, OverflowError, IndexError) as error:
            return type(error).__name__, str(error)
    return buffers


class _Array(array.array):
    """A kernel buffer as Python sees it: ``array.array`` with type code 'f',
    'i' or 'I', whose index meaning and item assignment are CPython's own. A
    loaded integer has the buffer's kernel type."""

    def __getitem__(self, index):
        value = super().__getitem__(index)
        if self.typecode == "i":
            return _I32(value)
        if self.typecode == "I":
            return _U32(value)
        return value


def _f32_list(data: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(data) // 4}f", data))


ARITH_KERNEL = """\
@gpu.kernel
def arith(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32, k: gpu.i32, big: gpu.i32):
    r = gpu.thread_id_x()
    x = a[r]
    y = b[r]
    s = int(r) - 150
    base = int(r) * 10
    out[base] = x / y
    out[base + 1] = s / 7
    out[base + 2] = s // k
    out[base + 3] = s % k
    out[base + 4] = int(x * 1000.0)
    wide = big + s
    near = float(wide)
    out[base + 5] = near
    if near < wide:
        out[base + 6] = 1.0
    elif wide >= near:
        out[base + 6] = 2.0
    else:
        out[base + 6] = 3.0
    if s * 3 < r // 2:
        out[base + 7] = 1.0
    else:
        out[base + 7] = 2.0
    product = x * y
    out[base + 8] = x * y - product
    flags = 0
    if near < wide:
        flags = flags + 1
    if near <= wide:
        flags = flags + 2
    if near > wide:
        flags = flags + 4
    if near >= wide:
        flags = flags + 8
    if near == wide:
        flags = flags + 16
    if near != wide:
        flags = flags + 32
    out[base + 9] = flags
"""

ARITH = """\
from pcc import gpu

{kernel}

def main():
    a = {a!r}
    b = {b!r}
    out = bytearray({initial!r})
    gpu.launch(arith, a, b, out, -7, 16777216, count={count})
    print(out.hex())

main()
"""


def test_cli_kernel_arithmetic_matches_binary32_python(tmp_path, pcc_runtime_archive):
    # Each thread divides two binary32 values (a fast-math reciprocal is not
    # correctly rounded), divides integers truly and with floor and modulo by
    # a negative divisor, and truncates a negative product with int(). It
    # converts integers above 2**24 to binary32 and compares the rounded value
    # with the integer exactly, from both sides and with all six operators.
    # It compares an i32 that is negative for the first rows with a u32 (as
    # u32 it would be huge). It subtracts a rounded product from the same
    # product, which is zero only when the product is rounded before the
    # subtraction (no fused multiply-add). The kernel has no bound check of
    # its own: the launch runs exactly 300 threads, so the canary after the
    # last row is intact.
    count = 300
    generator = random.Random(20261204)
    a = [_f32(generator.uniform(-50.0, 50.0)) for _ in range(count)]
    b = [
        _f32(generator.choice((-1.0, 1.0)) * generator.uniform(0.25, 9.0))
        for _ in range(count)
    ]
    namespace, python_gpu = _binary32_kernels(ARITH_KERNEL)
    expected = _run_python_launch(
        namespace, python_gpu, "arith",
        [a, b, [0.0] * (count * 10), -7, 16777216], count,
    )
    out = expected[2]
    assert set(out[6::10]) == {1.0, 2.0, 3.0}
    assert set(out[7::10]) == {1.0, 2.0}
    assert set(out[8::10]) == {0.0}
    # All six comparisons for an integer equal to, above and below its
    # binary32 rounding.
    assert set(out[9::10]) == {2.0 + 8 + 16, 1.0 + 2 + 32, 4.0 + 8 + 32}
    # Floor division has both signs; modulo by -7 is never positive, while C's
    # truncating remainder is positive for every positive dividend.
    assert min(out[2::10]) < 0 < max(out[2::10])
    assert min(out[3::10]) < 0 and max(out[3::10]) <= 0
    canary = b"\x5a\xa5\x5a\xa5" * 2
    text = ARITH.format(
        kernel=ARITH_KERNEL,
        a=struct.pack(f"<{count}f", *a),
        b=struct.pack(f"<{count}f", *b),
        initial=bytes(count * 10 * 4) + canary,
        count=count,
    )
    binary, env = _compile_program(tmp_path, "arith", text, pcc_runtime_archive)
    metal = (tmp_path / "arith.gpu" / "arith.metal").read_text()
    assert "#pragma METAL fp contract(off)" in metal
    assert "if (gid >= pcc_count) { return; }" in metal
    _assert_all_collectors(
        binary, env, (struct.pack(f"<{count * 10}f", *out) + canary).hex(),
    )


RAISING_KERNELS = """\
@gpu.kernel
def floor_zero(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = 100 // (d - j)


@gpu.kernel
def divide(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = a[j] / b[j]


@gpu.kernel
def truncate(a: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = int(a[j])


@gpu.kernel
def narrow(out: gpu.ptr_f32, m: gpu.u32):
    j = gpu.thread_id_x()
    out[j] = int(m + j)


@gpu.kernel
def first(a: gpu.ptr_f32, out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = int(a[j]) + 100 // (d - j)
"""

RAISING = """\
from pcc import gpu

{kernel}

def report(label, error, out, initial):
    print(label, type(error).__name__, str(error), bytes(out) == initial)


def main():
    initial = {initial!r}
    out = bytearray(initial)
    try:
        gpu.launch(floor_zero, out, 37, count=64)
        print("floor-zero", out.hex())
    except ZeroDivisionError as error:
        report("floor-zero", error, out, initial)
    out = bytearray(initial)
    gpu.launch(floor_zero, out, -1, count=64)
    print("floor-ok", out.hex())
    out = bytearray(initial)
    try:
        gpu.launch(divide, {ones!r}, {divisors!r}, out, count=64)
        print("divide", out.hex())
    except ZeroDivisionError as error:
        report("divide", error, out, initial)
    out = bytearray(initial)
    try:
        gpu.launch(truncate, {nan_then_inf!r}, out, count=64)
        print("nan", out.hex())
    except ValueError as error:
        report("nan", error, out, initial)
    out = bytearray(initial)
    try:
        gpu.launch(truncate, {negative_inf!r}, out, count=64)
        print("infinity", out.hex())
    except OverflowError as error:
        report("infinity", error, out, initial)
    out = bytearray(initial)
    try:
        gpu.launch(truncate, {too_large!r}, out, count=64)
        print("range", out.hex())
    except OverflowError as error:
        report("range", error, out, initial)
    out = bytearray(initial)
    try:
        gpu.launch(narrow, out, 2147483640, count=64)
        print("narrow", out.hex())
    except OverflowError as error:
        report("narrow", error, out, initial)
    out = bytearray(initial)
    try:
        gpu.launch(first, {nan_at_four!r}, out, 4, count=64)
        print("first", out.hex())
    except ValueError as error:
        report("first", error, out, initial)
    except ZeroDivisionError as error:
        report("first", error, out, initial)

main()
"""


def test_cli_kernel_raises_python_exceptions_and_keeps_buffers(tmp_path, pcc_runtime_archive):
    # Every case is also run through the binary32 Python executor; the device
    # result must name the same exception, with Python's message, and leave
    # the caller's buffer as it was. "nan" has a NaN at thread 5 and an
    # infinity at thread 9: the lowest thread's exception is the one raised.
    # "first" fails twice in one statement of thread 4: int(NaN) is evaluated
    # before the floor division by zero, so ValueError, not ZeroDivisionError.
    count = 64
    initial = [7.0] * count
    ones = [1.5] * count
    divisors = [float(index + 1) for index in range(count)]
    divisors[7] = -0.0
    nan_then_inf = [float(index) - 20.5 for index in range(count)]
    nan_then_inf[5] = math.nan
    nan_then_inf[9] = math.inf
    negative_inf = [float(index) for index in range(count)]
    negative_inf[3] = -math.inf
    too_large = [float(index) for index in range(count)]
    too_large[2] = 3.0e9
    nan_at_four = [float(index) for index in range(count)]
    nan_at_four[4] = math.nan
    namespace, python_gpu = _binary32_kernels(RAISING_KERNELS)

    def python(name, *args):
        return _run_python_launch(namespace, python_gpu, name, list(args), count)

    def raised(label, outcome):
        assert isinstance(outcome, tuple), (label, outcome)
        error, message = outcome
        return f"{label} {error} {message} True"

    floor_ok = python("floor_zero", list(initial), -1)[0]
    lines = [
        raised("floor-zero", python("floor_zero", list(initial), 37)),
        "floor-ok " + struct.pack(f"<{count}f", *floor_ok).hex(),
        raised("divide", python("divide", ones, divisors, list(initial))),
        raised("nan", python("truncate", nan_then_inf, list(initial))),
        raised("infinity", python("truncate", negative_inf, list(initial))),
        raised("range", python("truncate", too_large, list(initial))),
        raised("narrow", python("narrow", list(initial), 2147483640)),
        raised("first", python("first", nan_at_four, list(initial), 4)),
    ]
    assert lines[0] == "floor-zero ZeroDivisionError division by zero True"
    assert lines[3] == "nan ValueError cannot convert float NaN to integer True"
    assert lines[7] == "first ValueError cannot convert float NaN to integer True"

    def packed(values):
        return struct.pack(f"<{count}f", *values)

    text = RAISING.format(
        kernel=RAISING_KERNELS,
        initial=packed(initial),
        ones=packed(ones),
        divisors=packed(divisors),
        nan_then_inf=packed(nan_then_inf),
        negative_inf=packed(negative_inf),
        too_large=packed(too_large),
        nan_at_four=packed(nan_at_four),
    )
    binary, env = _compile_program(tmp_path, "raising", text, pcc_runtime_archive)
    _assert_all_collectors(binary, env, "\n".join(lines))


OPERATORS_KERNEL = """\
@gpu.kernel
def ops(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32, d: gpu.i32, m: gpu.u32):
    r = gpu.thread_id_x()
    x = a[r]
    y = b[r]
    s = int(r) - 150
    base = int(r) * 10
    out[base] = -x
    out[base + 1] = abs(y)
    out[base + 2] = -s * 3 + abs(s)
    out[base + 3] = min(x, y)
    out[base + 4] = max(y, x, 0)
    out[base + 5] = min(s, d, 7)
    t = 0
    if s != 0 and 1000 // s > 20 or not s < 100:
        t = 1
    out[base + 6] = t
    out[base + 7] = min(m - r, 200)
    out[base + 8] = -abs(x)
    out[base + 9] = +s * -3
"""

OPERATORS = """\
from pcc import gpu

{kernel}

def main():
    a = {a!r}
    b = {b!r}
    out = bytearray({initial!r})
    gpu.launch(ops, a, b, out, -20, 400, count={count})
    print(out.hex())

main()
"""


def _f32_bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


def test_cli_kernel_operators_match_binary32_python(tmp_path, pcc_runtime_archive):
    # Negation, abs(), min() and max() of binary32 values with NaN, +0.0 and
    # -0.0 in either position, where Python keeps the first of equal or
    # unordered values and Metal's min/max would not. Checked i32/u32
    # arithmetic stays in range, and `and` short-circuits a floor division by
    # zero at the row where s is 0.
    count = 300
    generator = random.Random(20261205)
    a = [_f32(generator.uniform(-50.0, 50.0)) for _ in range(count)]
    b = [_f32(generator.uniform(-50.0, 50.0)) for _ in range(count)]
    for row in range(count):
        if row % 17 == 3:
            a[row] = math.nan
        if row % 19 == 5:
            b[row] = math.nan
        if row % 23 == 0:
            a[row], b[row] = 0.0, -0.0
        if row % 29 == 1:
            a[row], b[row] = -0.0, 0.0
        if row % 31 == 2:
            b[row] = a[row]
    namespace, python_gpu = _binary32_kernels(OPERATORS_KERNEL)
    expected = _run_python_launch(
        namespace, python_gpu, "ops", [a, b, [0.0] * (count * 10), -20, 400], count,
    )
    out = expected[2]
    minimum = [_f32_bits(value) for value in out[3::10]]
    assert 0x00000000 in minimum and 0x80000000 in minimum
    assert any(math.isnan(out[row * 10 + 3]) for row in range(count) if math.isnan(a[row]))
    assert any(
        not math.isnan(out[row * 10 + 3]) for row in range(count) if math.isnan(b[row])
    )
    assert set(out[6::10]) == {0.0, 1.0}
    assert len(set(out[5::10])) > 2 and len(set(out[7::10])) > 2
    canary = b"\xa5\x5a\xc3\x3c"
    text = OPERATORS.format(
        kernel=OPERATORS_KERNEL,
        a=struct.pack(f"<{count}f", *a),
        b=struct.pack(f"<{count}f", *b),
        initial=bytes(count * 10 * 4) + canary,
        count=count,
    )
    binary, env = _compile_program(tmp_path, "ops", text, pcc_runtime_archive)
    source = (tmp_path / "ops.gpu" / "ops.metal").read_text()
    assert "pcc_rt::min_f32(x, y)" in source
    assert "pcc_rt::sub_u32(m, r, " in source
    _assert_all_collectors(
        binary, env, (struct.pack(f"<{count * 10}f", *out) + canary).hex(),
    )


OVERFLOW_KERNELS = """\
@gpu.kernel
def add_over(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = d + j


@gpu.kernel
def sub_under(out: gpu.ptr_f32, m: gpu.u32):
    j = gpu.thread_id_x()
    out[j] = m - j


@gpu.kernel
def negate(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = -(d + j)


@gpu.kernel
def absolute(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = abs(d + j)


@gpu.kernel
def floor_min(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = (d + j) // -1


@gpu.kernel
def mul_over(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = (d + j) * (d + j)


@gpu.kernel
def umul_over(out: gpu.ptr_f32, m: gpu.u32):
    j = gpu.thread_id_x()
    out[j] = m * (j + 1)


@gpu.kernel
def first_overflow(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = -(d - j) + 10 // (j - 3)
"""

# (label, kernel, scalar argument). Each raising case fails first at the
# thread named in its comment, and only in the operation it names, so a
# missing check is not hidden by a later thread failing elsewhere with the
# same message. "fits" raises nowhere.
OVERFLOW_CASES = [
    ("add", "add_over", 2147483640),  # thread 8: 2**31
    ("sub", "sub_under", 5),  # thread 6: -1 as u32
    ("negate", "negate", -2147483648),  # thread 0: -(-2**31)
    ("abs", "absolute", -2147483648),  # thread 0: abs(-2**31)
    ("floor", "floor_min", -2147483648),  # thread 0: -2**31 // -1
    ("mul", "mul_over", 46340),  # thread 1: 46341 ** 2
    ("umul", "umul_over", 2147483648),  # thread 1: 2**32
    # Thread 3 overflows in -(d - j) before it divides by zero; Python raises
    # the overflow. Later threads overflow in d - j itself.
    ("first", "first_overflow", -2147483645),
    ("fits", "add_over", 0),
]


def test_cli_kernel_integer_results_outside_their_type_raise(tmp_path, pcc_runtime_archive):
    count = 64
    initial = [7.0] * count
    namespace, python_gpu = _binary32_kernels(OVERFLOW_KERNELS)
    lines = []
    for label, kernel, argument in OVERFLOW_CASES:
        outcome = _run_python_launch(
            namespace, python_gpu, kernel, [list(initial), argument], count,
        )
        if isinstance(outcome, tuple):
            lines.append(f"{label} {outcome[0]} {outcome[1]} True")
        else:
            lines.append(f"{label} " + struct.pack(f"<{count}f", *outcome[0]).hex())
    assert lines[0] == "add OverflowError integer result does not fit gpu.i32 True"
    assert lines[1] == "sub OverflowError integer result does not fit gpu.u32 True"
    assert lines[6] == "umul OverflowError integer result does not fit gpu.u32 True"
    assert lines[7] == "first OverflowError integer result does not fit gpu.i32 True"
    assert all(line.endswith(" True") for line in lines[:-1])
    program = [
        "from pcc import gpu",
        "",
        OVERFLOW_KERNELS,
        "def main():",
        f"    initial = {struct.pack(f'<{count}f', *initial)!r}",
    ]
    for label, kernel, argument in OVERFLOW_CASES:
        program += [
            "    out = bytearray(initial)",
            "    try:",
            f"        gpu.launch({kernel}, out, {argument}, count={count})",
            f"        print({label!r}, out.hex())",
            "    except (OverflowError, ZeroDivisionError) as error:",
            f"        print({label!r}, type(error).__name__, str(error), bytes(out) == initial)",
        ]
    program.append("main()")
    binary, env = _compile_program(
        tmp_path, "overflow", "\n".join(program) + "\n", pcc_runtime_archive,
    )
    _assert_all_collectors(binary, env, "\n".join(lines))


BUFFERS_KERNEL = """\
@gpu.kernel
def buffers(src: gpu.ptr_f32, ints: gpu.ptr_i32, words: gpu.ptr_u32, out: gpu.ptr_f32,
            counts: gpu.ptr_i32, flags: gpu.ptr_u32, n: gpu.i32, d: gpu.i32):
    r = int(gpu.thread_id_x())
    base = r * 5
    out[base] = src[-1 - r]
    out[base + 1] = ints[r - n]
    out[base + 2] = words[-1 - r] // 3
    out[base + 3] = ints[-(r % 7) - 1] * d
    out[base + 4] = ints[r] > 0
    counts[r - n] = words[r] // 2
    v = ints[r]
    if v >= 0:
        flags[gpu.thread_id_x()] = v
    else:
        flags[gpu.thread_id_x()] = v < -500
"""

BUFFERS = """\
from pcc import gpu

{kernel}

def main():
    out = bytearray({out!r})
    counts = bytearray({counts!r})
    flags = bytearray({flags!r})
    gpu.launch(buffers, {src!r}, {ints!r}, {words!r}, out, counts, flags, {count}, -3,
               count={count})
    print(out.hex())
    print(counts.hex())
    print(flags.hex())

main()
"""


def test_cli_kernel_buffers_match_array_python(tmp_path, pcc_runtime_archive):
    # f32, i32 and u32 buffers of six different lengths. A negative index
    # counts from the end of its own buffer, so src[-1 - r] and ints[r - n]
    # reach the right elements only with each buffer's element count (not the
    # thread count, another buffer's count or a byte count). A u32 element
    # floor-divided and stored into binary32 is rounded once; a u32 stored
    # into an i32 buffer and an i32 into a u32 buffer are checked and fit; a
    # bool stores 0 or 1. counts' first element, flags' last two and the two
    # words after out are never written.
    count = 300
    generator = random.Random(20261206)
    src = _Array("f", [_f32(generator.uniform(-50.0, 50.0)) for _ in range(count + 3)])
    ints = _Array("i", [generator.randint(-1000, 1000) for _ in range(count + 5)])
    words = _Array("I", [generator.getrandbits(32) for _ in range(count + 7)])
    canary = b"\x5a\xa5\x5a\xa5" * 2
    out = _Array("f")
    out.frombytes(bytes(count * 5 * 4) + canary)
    counts = _Array("i", [-7] * (count + 1))
    flags = _Array("I", [0xA5A5A5A5] * (count + 2))
    text = BUFFERS.format(
        kernel=BUFFERS_KERNEL,
        src=src.tobytes(),
        ints=ints.tobytes(),
        words=words.tobytes(),
        out=out.tobytes(),
        counts=counts.tobytes(),
        flags=flags.tobytes(),
        count=count,
    )
    namespace, python_gpu = _binary32_kernels(BUFFERS_KERNEL)
    expected = _run_python_launch(
        namespace, python_gpu, "buffers", [src, ints, words, out, counts, flags, count, -3],
        count,
    )
    assert expected[3] is out
    # Both branches of the flags store, and u32 quotients that binary32 rounds.
    assert {int(flags[r]) for r in range(count) if ints[r] < 0} == {0, 1}
    assert any(_f32(words[r] // 3) != words[r] // 3 for r in range(7, count + 7))
    assert counts[0] == -7 and list(flags)[-2:] == [0xA5A5A5A5] * 2
    binary, env = _compile_program(tmp_path, "buffers", text, pcc_runtime_archive)
    metal = (tmp_path / "buffers.gpu" / "buffers.metal").read_text()
    assert "device int* counts" in metal and "const device uint* words" in metal
    assert "pcc_rt::narrow_i32(" in metal and "pcc_rt::narrow_u32(" in metal
    _assert_all_collectors(
        binary, env, "\n".join(buffer.tobytes().hex() for buffer in (out, counts, flags)),
    )


BUFFER_RAISING_KERNELS = """\
@gpu.kernel
def load_past(src: gpu.ptr_f32, out: gpu.ptr_f32, k: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = src[j + k]


@gpu.kernel
def load_before(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = int(gpu.thread_id_x())
    out[j] = src[-2 * j]


@gpu.kernel
def store_past(out: gpu.ptr_f32, k: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j + k] = 1.0


@gpu.kernel
def store_negative(words: gpu.ptr_u32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    words[j] = d - j


@gpu.kernel
def store_large(ints: gpu.ptr_i32, m: gpu.u32):
    j = gpu.thread_id_x()
    ints[j] = m + j


@gpu.kernel
def index_first(words: gpu.ptr_u32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    words[j + 54] = d - j


@gpu.kernel
def value_first(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = int(gpu.thread_id_x())
    out[j + 54] = src[j + 54]


@gpu.kernel
def load_at(src: gpu.ptr_f32, out: gpu.ptr_f32, k: gpu.i32):
    j = gpu.thread_id_x()
    out[j] = src[k]


@gpu.kernel
def store_at(out: gpu.ptr_f32, k: gpu.i32):
    out[k] = 2.0
"""

# The 64-element buffers a raising case names: (type code, elements).
_RAISING_BUFFERS = {
    "src": ("f", [index + 0.5 for index in range(64)]),
    "out": ("f", [7.0] * 64),
    "words": ("I", [0xA5A5A5A5] * 64),
    "ints": ("i", [-7] * 64),
}

# (label, kernel, arguments, count); a string argument names a buffer. Each
# raising case fails first at the thread its comment names, and only in the
# operation it names. The "fits" cases raise nowhere.
BUFFER_RAISING_CASES = [
    ("load-past", "load_past", ("src", "out", 10), 64),  # thread 54: src[64]
    ("load-before", "load_before", ("src", "out"), 64),  # thread 33: src[-66]
    ("store-past", "store_past", ("out", 3), 64),  # thread 61: out[64]
    ("negative", "store_negative", ("words", 9), 64),  # thread 10: -1 into u32
    ("large", "store_large", ("ints", 2147483638), 64),  # thread 10: 2**31 into i32
    # Thread 10 stores -1 at index 64; array.__setitem__ checks the index
    # before it converts the value.
    ("index-first", "index_first", ("words", 9), 64),
    # Thread 10 loads and stores at index 64; the value is evaluated first.
    ("value-first", "value_first", ("src", "out"), 64),
    # The index check is the statement's only operation that can raise.
    ("load-at", "load_at", ("src", "out", 64), 64),  # thread 0: src[64]
    ("store-at", "store_at", ("out", -65), 64),  # thread 0: out[-65]
    ("fits", "store_negative", ("words", 63), 64),
    ("fits-before", "load_before", ("src", "out"), 33),
]


def test_cli_kernel_buffer_errors_raise_arrays_exceptions(tmp_path, pcc_runtime_archive):
    namespace, python_gpu = _binary32_kernels(BUFFER_RAISING_KERNELS)
    initial = {
        name: _Array(code, values).tobytes() for name, (code, values) in _RAISING_BUFFERS.items()
    }
    lines = []
    for label, kernel, arguments, count in BUFFER_RAISING_CASES:
        buffers = {
            name: _Array(code, values) for name, (code, values) in _RAISING_BUFFERS.items()
        }
        outcome = _run_python_launch(
            namespace, python_gpu, kernel,
            [buffers[a] if isinstance(a, str) else a for a in arguments], count,
        )
        if isinstance(outcome, tuple):
            lines.append(f"{label} {outcome[0]} {outcome[1]} True")
        else:
            lines.append(" ".join(
                [label] + [buffers[a].tobytes().hex() for a in arguments if isinstance(a, str)]
            ))
    assert lines[:9] == [
        "load-past IndexError array index out of range True",
        "load-before IndexError array index out of range True",
        "store-past IndexError array assignment index out of range True",
        "negative OverflowError can't convert negative value to unsigned int True",
        "large OverflowError signed integer is greater than maximum True",
        "index-first IndexError array assignment index out of range True",
        "value-first IndexError array index out of range True",
        "load-at IndexError array index out of range True",
        "store-at IndexError array assignment index out of range True",
    ]
    program = ["from pcc import gpu", "", BUFFER_RAISING_KERNELS, "def main():"]
    program += [f"    {name}_initial = {data!r}" for name, data in initial.items()]
    unchanged = " and ".join(f"bytes({name}) == {name}_initial" for name in initial)
    for label, kernel, arguments, count in BUFFER_RAISING_CASES:
        shown = "".join(f", {a}.hex()" for a in arguments if isinstance(a, str))
        program += [f"    {name} = bytearray({name}_initial)" for name in initial]
        program += [
            "    try:",
            f"        gpu.launch({kernel}, {', '.join(map(str, arguments))}, count={count})",
            f"        print({label!r}{shown})",
            "    except (IndexError, OverflowError) as error:",
            f"        print({label!r}, type(error).__name__, str(error), {unchanged})",
        ]
    program.append("main()")
    binary, env = _compile_program(
        tmp_path, "buffer_errors", "\n".join(program) + "\n", pcc_runtime_archive,
    )
    _assert_all_collectors(binary, env, "\n".join(lines))


MATH_KERNELS = """\
@gpu.kernel
def roots(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = math.sqrt(src[j])


@gpu.kernel
def powers(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = math.exp(src[j])


@gpu.kernel
def integers(out: gpu.ptr_f32, m: gpu.u32, k: gpu.i32):
    j = gpu.thread_id_x()
    base = int(j) * 3
    out[base] = math.sqrt(m + j)
    out[base + 1] = math.exp(k + int(j))
    out[base + 2] = math.sqrt(j > 3) + math.exp(0.5 * math.sqrt(float(j)))
"""

# The host program builds each input from (first bits, step, count) segments,
# so a large sample needs no large literal.
MATH = """\
import math
from pcc import gpu

{kernels}

ROOT_SEGMENTS = {roots!r}
POWER_SEGMENTS = {powers!r}


def strided(segments):
    total = 0
    for segment in segments:
        total = total + segment[2]
    data = bytearray(total * 4)
    at = 0
    for segment in segments:
        first = segment[0]
        step = segment[1]
        k = 0
        while k < segment[2]:
            value = (first + k * step) & 4294967295
            data[at] = value & 255
            data[at + 1] = (value >> 8) & 255
            data[at + 2] = (value >> 16) & 255
            data[at + 3] = (value >> 24) & 255
            at = at + 4
            k = k + 1
    return bytes(data)


def main():
    src = strided(ROOT_SEGMENTS)
    out = bytearray(len(src))
    gpu.launch(roots, src, out, count=len(src) // 4)
    print(out.hex())
    src = strided(POWER_SEGMENTS)
    out = bytearray(len(src))
    gpu.launch(powers, src, out, count=len(src) // 4)
    print(out.hex())
    out = bytearray(64 * 3 * 4)
    gpu.launch(integers, out, 4294967200, -110, count=64)
    print(out.hex())

main()
"""


def _from_bits(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def _exp_finite_limit() -> int:
    """Bits of the largest binary32 x whose exp_f32(x) is finite."""
    bits = _f32_bits(88.7)
    while True:
        try:
            binary32.exp_f32(_from_bits(bits + 1))
        except OverflowError:
            return bits
        bits += 1


def _strided(segments) -> list[float]:
    return [
        _from_bits((first + k * step) & 0xFFFFFFFF)
        for first, step, count in segments for k in range(count)
    ]


def _window(value: float, half: int = 2048) -> tuple[int, int, int]:
    return (_f32_bits(value) - half, 1, 2 * half)


def test_cli_kernel_math_matches_binary32_python(tmp_path, pcc_runtime_archive):
    # math.sqrt over a stride through every positive binary32, dense windows
    # at zero, at the subnormal boundary and at the top, and the specials
    # (-0.0, both infinities' roots, quiet NaNs of either sign). math.exp over
    # strides through both signs up to the largest operand whose result is
    # finite, and dense windows where k changes, where results become
    # subnormal, where they round to zero and where they overflow. Every
    # output is compared bit for bit with the kernel executed as Python, whose
    # sqrt is CPython's rounded to binary32 and whose exp is binary32.py's
    # sequence. integers() converts u32 above 2**24 and i32 operands, takes a
    # bool and nests the calls.
    limit = _exp_finite_limit()
    assert 88.72 < _from_bits(limit) < 88.73
    root_segments = [
        (0, 1, 4096), (0x007FF000, 1, 8192), (1, 32633, 65536),
        (0x7F7FF000, 1, 4096), (0x7F800000, 1, 1), (0x7FC00000, 1, 1),
        (0x7FC12345, 1, 1), (0xFFC00000, 1, 1), (0x80000000, 1, 1),
    ]
    power_segments = [
        (0, 1, 4096), (0x80000000, 1, 4096),
        (1, 8535, 131072), (0x80000001, 8557, 131072),
        (limit - 4095, 1, 4096), _window(0.34657359), _window(-0.34657359),
        _window(-86.99), _window(-87.336544), _window(-103.27893),
        _window(-103.97208), _window(-104.0), _window(1.0), _window(-1.0),
        (0x7F800000, 1, 1), (0xFF800000, 1, 1), (0x7FC00000, 1, 1),
        (0xFFC00000, 1, 1), (0xFF7FFFFF, 1, 1),
    ]
    assert power_segments[3][0] + power_segments[3][1] * 131071 < _f32_bits(-110.0)
    assert power_segments[2][0] + power_segments[2][1] * 131071 <= limit
    namespace, python_gpu = _binary32_kernels(MATH_KERNELS)
    lines = []
    for name, segments in (("roots", root_segments), ("powers", power_segments)):
        values = _strided(segments)
        out = _run_python_launch(
            namespace, python_gpu, name, [values, [0.0] * len(values)], len(values),
        )[1]
        lines.append(struct.pack(f"<{len(out)}f", *out).hex())
    out = _run_python_launch(
        namespace, python_gpu, "integers", [[0.0] * 192, 4294967200, -110], 64,
    )[0]
    lines.append(struct.pack("<192f", *out).hex())
    # A u32 operand above 2**24 rounds on conversion; exp(k) runs from zero
    # through subnormal results.
    assert out[0] == math.sqrt(_f32(4294967200.0)) == 65536.0 and out[1] == 0.0
    assert 0.0 < out[22 * 3 + 1] < 2.0 ** -126 < out[23 * 3 + 1]
    text = MATH.format(kernels=MATH_KERNELS, roots=root_segments, powers=power_segments)
    binary, env = _compile_program(tmp_path, "math_values", text, pcc_runtime_archive)
    metal = (tmp_path / "math_values.gpu" / "roots.metal").read_text()
    assert "pcc_rt::sqrt_f32(" in metal and "pcc_operand" in metal
    _assert_all_collectors(binary, env, "\n".join(lines))


MATH_RAISING_KERNELS = """\
@gpu.kernel
def root(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = math.sqrt(src[j])


@gpu.kernel
def power(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = math.exp(src[j])


@gpu.kernel
def int_root(out: gpu.ptr_f32, d: gpu.i32):
    j = int(gpu.thread_id_x())
    out[j] = math.sqrt(d - j)


@gpu.kernel
def exp_then_root(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = math.exp(src[j]) + math.sqrt(-src[j])


@gpu.kernel
def root_then_exp(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = math.sqrt(-src[j]) + math.exp(src[j])


@gpu.kernel
def two_roots(src: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = math.sqrt(src[j]) - math.sqrt(src[j] - 1.0)
"""


def _math_raising_buffers(limit: int) -> dict[str, list[float]]:
    count = 1024
    negatives = [float(j) + 0.5 for j in range(5)] + [
        -(j + 0.1) - 1.0 / (j + 3) for j in range(5, count)
    ]
    tiny = [j * 1e-3 for j in range(700)] + [-1.5e-43] + [-float(j) for j in range(701, count)]
    last = [float(j) for j in range(count - 1)] + [-math.inf]
    specials = [-0.0, math.nan, -math.nan, math.inf, 1e-45, 1e-40, 0.0, 2.0] * 8
    hot = [1.0] * 64
    hot[3], hot[7], hot[9] = math.inf, 88.8, 1e30
    huge = [-1.0] * 64
    huge[11] = 1e30
    edge = [_from_bits(limit)] * 64
    edge[20] = _from_bits(limit + 1)
    both = [-float(j) - 1.0 for j in range(64)]
    both[17], both[40] = 89.5, 90.0
    mixed = [float(j) + 1.5 for j in range(64)]
    mixed[12] = -3.0
    return {
        "negatives": negatives, "tiny": tiny, "last": last, "specials": specials,
        "hot": hot, "huge": huge, "edge": edge, "both": both, "mixed": mixed,
        "out": [7.0] * count,
    }


# (label, kernel, arguments, count); a string argument names a buffer.
MATH_RAISING_CASES = [
    # Threads 5 .. 1023 all fail with different operands; thread 5's is named.
    ("negative", "root", ("negatives", "out"), 1024),
    # Thread 700's operand is subnormal.
    ("subnormal", "root", ("tiny", "out"), 1024),
    # Only the last thread fails, with -inf.
    ("last", "root", ("last", "out"), 1024),
    ("specials", "root", ("specials", "out"), 64),
    # Thread 4: the integer -1 converted to binary32.
    ("int", "int_root", ("out", 3), 64),
    # Thread 0: -16777217 converted to binary32 is -16777216.0.
    ("int-wide", "int_root", ("out", -16777217), 64),
    # exp(inf) is inf; thread 7's 88.8 overflows.
    ("overflow", "power", ("hot", "out"), 64),
    # Above the cutoff at 89 the result is not computed.
    ("huge", "power", ("huge", "out"), 64),
    # The largest operand with a finite result, and at thread 20 the next.
    ("edge", "power", ("edge", "out"), 64),
    # Thread 17 fails in both calls; the first one evaluated is raised.
    ("exp-first", "exp_then_root", ("both", "out"), 64),
    ("root-first", "root_then_exp", ("both", "out"), 64),
    # Thread 12 fails in both square roots; the first one's operand is named.
    ("two-roots", "two_roots", ("mixed", "out"), 64),
]


def test_cli_kernel_math_errors_raise_pythons_exceptions(tmp_path, pcc_runtime_archive):
    # Each case also runs as Python with array.array('f') buffers. A
    # ValueError names the operand of the lowest failing thread's first
    # failing call: on the device every failing thread stores its operand, so
    # the launch is repeated up to that thread. The caller's buffers stay
    # unchanged.
    buffers = _math_raising_buffers(_exp_finite_limit())
    initial = {name: _Array("f", values).tobytes() for name, values in buffers.items()}
    namespace, python_gpu = _binary32_kernels(MATH_RAISING_KERNELS)
    lines = []
    for label, kernel, arguments, count in MATH_RAISING_CASES:
        arrays = {name: _Array("f", values) for name, values in buffers.items()}
        outcome = _run_python_launch(
            namespace, python_gpu, kernel,
            [arrays[a] if isinstance(a, str) else a for a in arguments], count,
        )
        if isinstance(outcome, tuple):
            lines.append(f"{label} {outcome[0]} {outcome[1]} True")
        else:
            lines.append(" ".join(
                [label] + [arrays[a].tobytes().hex() for a in arguments if isinstance(a, str)]
            ))
    tiny = repr(_f32(-1.5e-43))
    assert lines[:3] == [
        f"negative ValueError expected a nonnegative input, got {_f32(-5.1 - 1 / 8)!r} True",
        f"subnormal ValueError expected a nonnegative input, got {tiny} True",
        "last ValueError expected a nonnegative input, got -inf True",
    ]
    assert lines[4:] == [
        "int ValueError expected a nonnegative input, got -1.0 True",
        "int-wide ValueError expected a nonnegative input, got -16777216.0 True",
        "overflow OverflowError math range error True",
        "huge OverflowError math range error True",
        "edge OverflowError math range error True",
        "exp-first OverflowError math range error True",
        "root-first ValueError expected a nonnegative input, got -89.5 True",
        "two-roots ValueError expected a nonnegative input, got -3.0 True",
    ]
    program = ["import math", "from pcc import gpu", "", MATH_RAISING_KERNELS, "def main():"]
    program += [f"    {name}_initial = {data!r}" for name, data in initial.items()]
    for label, kernel, arguments, count in MATH_RAISING_CASES:
        named = [a for a in arguments if isinstance(a, str)]
        shown = "".join(f", {a}.hex()" for a in named)
        unchanged = " and ".join(f"bytes({a}) == {a}_initial" for a in named)
        program += [f"    {a} = bytearray({a}_initial)" for a in named]
        program += [
            "    try:",
            f"        gpu.launch({kernel}, {', '.join(map(str, arguments))}, count={count})",
            f"        print({label!r}{shown})",
            "    except (ValueError, OverflowError) as error:",
            f"        print({label!r}, type(error).__name__, str(error), {unchanged})",
        ]
    program.append("main()")
    binary, env = _compile_program(
        tmp_path, "math_errors", "\n".join(program) + "\n", pcc_runtime_archive,
    )
    _assert_all_collectors(binary, env, "\n".join(lines))


def test_cli_rejects_aliased_writable_buffers_before_dispatch(tmp_path, pcc_runtime_archive):
    # Two independent packet buffers would return 1, while true aliasing
    # returns 8. Until launch packets represent aliasing, reject this shape.
    text = '''from pcc import gpu

@gpu.kernel
def update(a: gpu.ptr_f32, b: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        a[i] = 7.0
        b[i] = b[i] + 1.0


def main():
    data = bytearray(4)
    try:
        gpu.launch(update, data, data, 1, count=1)
    except ValueError as error:
        assert "aliased" in str(error)
        assert "a" in str(error) and "b" in str(error)
    else:
        raise AssertionError("aliased writable buffers were silently copied")
    assert data == bytearray(4)
    left = bytearray(4)
    right = bytearray(4)
    gpu.launch(update, left, right, 1, count=1)
    print(left.hex(), right.hex())

main()
'''
    binary, env = _compile_program(tmp_path, "alias", text, pcc_runtime_archive)
    _assert_all_collectors(
        binary, env,
        struct.pack("<f", 7.0).hex() + " " + struct.pack("<f", 1.0).hex(),
    )


def test_cli_rejects_invalid_arguments_then_accepts_readonly_aliases(
    tmp_path, pcc_runtime_archive,
):
    cases = [
        ("[0, 0, 128, 63], a, out, 1, 2.5, count=1", "TypeError", "bytes or bytearray"),
        ("a, a, a, 1, 2.5, count=1", "TypeError", "pass a bytearray"),
        ("b'', a, out, 1, 2.5, count=1", "ValueError", "is empty"),
        ("b'x', a, out, 1, 2.5, count=1", "ValueError", "whole number of elements"),
        ("a, a, out, -1, 2.5, count=1", "ValueError", "u32 argument is out of range"),
        ("a, a, out, 4294967296, 2.5, count=1", "ValueError", "u32 argument is out of range"),
        ("a, a, out, 1, 2.5, count=0", "ValueError", "count must be at least 1"),
        ("a, a, out, 1, 2.5, count=-1", "ValueError", "count must be at least 1"),
        ("out, a, out, 1, 2.5, count=1", "ValueError", "aliased buffers 'a' and 'out'"),
        ("a, out, out, 1, 2.5, count=1", "ValueError", "aliased buffers 'b' and 'out'"),
    ]
    lines = [
        SAXPY.split("\ndef main():", 1)[0],
        "def main():",
        f"    a = {struct.pack('<f', 1.0)!r}",
        "    out = bytearray(4)",
    ]
    for arguments, error, message in cases:
        lines += [
            "    try:",
            f"        gpu.launch(saxpy, {arguments})",
            f"    except {error} as error:",
            f"        assert {message!r} in str(error), str(error)",
            "    else:",
            f"        raise AssertionError({('accepted invalid arguments: ' + arguments)!r})",
            "    assert out == bytearray(4)",
        ]
    lines += [
        "    gpu.launch(saxpy, a, a, out, 1, 2.5, count=1)",
        "    print(out.hex())",
        "main()",
    ]
    binary, env = _compile_program(
        tmp_path, "arguments", "\n".join(lines) + "\n", pcc_runtime_archive,
    )
    _assert_all_collectors(binary, env, struct.pack("<f", 3.5).hex())


def test_owned_compile_and_link_do_not_invoke_external_tools(
    tmp_path, pcc_runtime_archive, monkeypatch, host_compiler,
):
    from pcc.frontends.python import pipeline

    text = SAXPY.format(
        left=struct.pack("<f", 1.0), right=struct.pack("<f", 2.0),
        initial=bytes(4), count=1, alpha=2.5,
    )
    source = tmp_path / "no_tools.py"
    source.write_text(text + _GC_REPORT)
    binary = tmp_path / "no_tools"

    def refuse_subprocess(*args, **kwargs):
        raise AssertionError(f"GPU host compilation invoked a subprocess: {args!r}")

    with monkeypatch.context() as denied:
        # Deny even absolute tool paths. This is the real public compilation
        # pipeline with a verified prebuilt runtime, not fake tool results.
        denied.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
        denied.setattr(subprocess, "Popen", refuse_subprocess)
        pipeline.compile_python(
            str(source), str(binary), backend="self", gpu_backend="metal",
        )
    libraries = linked_libraries(binary.read_bytes())
    assert libraries
    assert not any("libpython" in name.lower() or "llvm" in name.lower() for name in libraries)
    _assert_all_collectors(binary, os.environ, struct.pack("<f", 4.5).hex())


def test_generated_float_packing_executes_binary32_rounding_in_native_code(
    tmp_path, pcc_runtime_archive,
):
    from pcc.kernel_ir.gpu_host_launch import F32_BITS_SOURCE

    # IEEE 754 binary64 -> binary32 round-to-nearest-even, including signed
    # zero, overflow, normal/subnormal boundaries and halfway cases. The
    # reference is the host C float conversion, not the emitted algorithm.
    values = [
        0.0, -0.0, 1.0, -2.5, float("inf"), -float("inf"),
        2.0 ** -150, 2.0 ** -149, 3.0 * 2.0 ** -150,
        2.0 ** -126 - 2.0 ** -150, 2.0 ** -126,
        1.0 + 2.0 ** -24, 1.0 + 3.0 * 2.0 ** -24,
        2.0 ** 128 - 2.0 ** 104, 2.0 ** 128 - 2.0 ** 103, 2.0 ** 128,
    ]
    words = [struct.unpack("<q", struct.pack("<d", value))[0] for value in values]
    expected = [
        struct.unpack("<I", struct.pack("<f", ctypes.c_float(value).value))[0]
        for value in values
    ]
    statements = ["def main():"] + [
        f"    print(_pcc_gpu_f32_bits({word}))" for word in words
    ] + ["main()"]
    binary, env = _compile_program(
        tmp_path, "float_packing", F32_BITS_SOURCE + "\n".join(statements) + "\n",
        pcc_runtime_archive,
    )
    _assert_all_collectors(binary, env, "\n".join(str(word) for word in expected))


# One thread blocks on a shared event nobody has signaled yet; the main thread
# then collects, which stops the world. With the runtime's blocking hooks the
# collection completes while the wait is still pending, the main thread
# signals and the wait succeeds. Without them the collection waits for the
# blocked thread until its device wait times out (STATUS_EVENT_TIMEOUT), which
# the second arm checks so that the first cannot pass vacuously.
DEVICE_WAIT_GC = """
import gc
import sys
import threading
import time
from pcc.extern import c_int64, c_rawptr, extern
from pcc.unsafe import calloc, global_addr, int_to_ptr, load_ptr, ptr_to_int

device_open = extern("pcc_metal_device_open", (c_rawptr,), c_int64)
device_close = extern("pcc_metal_device_close", (c_rawptr,), c_int64)
set_wait_hooks = extern(
    "pcc_metal_device_set_wait_hooks", (c_rawptr, c_rawptr, c_rawptr), c_int64
)
event_create = extern("pcc_metal_device_event_create", (c_rawptr, c_rawptr), c_int64)
event_release = extern("pcc_metal_device_event_release", (c_rawptr, c_rawptr), c_int64)
event_wait = extern(
    "pcc_metal_device_event_wait", (c_rawptr, c_rawptr, c_int64, c_int64), c_int64
)
event_signal = extern(
    "pcc_metal_device_event_signal", (c_rawptr, c_rawptr, c_int64), c_int64
)

# [waiting, wait status]; -1 while the wait has not returned.
state = [0, -1]


def waiter(context_address: int, gate_address: int) -> None:
    state[0] = 1
    state[1] = event_wait(
        int_to_ptr(context_address), int_to_ptr(gate_address), 1, 3000
    )


def main() -> None:
    slot = calloc(1, 8)
    status = device_open(slot)
    if status != 0:
        print("open", status)
        return
    context = load_ptr(slot, 0)
    if sys.argv[1] == "hooks":
        print("hooks", set_wait_hooks(
            context,
            global_addr("pcc_thread_blocking_enter"),
            global_addr("pcc_thread_blocking_leave"),
        ))
    event_create(context, slot)
    gate = load_ptr(slot, 0)
    thread = threading.Thread(
        target=waiter, args=(ptr_to_int(context), ptr_to_int(gate))
    )
    thread.start()
    while state[0] == 0:
        time.sleep(0.01)
    time.sleep(0.3)
    gc.collect()
    print("collected-while-waiting", 1 if state[1] == -1 else 0)
    print("signal", event_signal(context, gate, 1))
    thread.join()
    print("wait-status", state[1])
    event_release(context, gate)
    device_close(context)


main()
"""


def test_collection_completes_while_a_thread_waits_on_the_device(
    tmp_path, pcc_runtime_archive,
):
    from pcc.gpu_runtime import metal_device as abi
    from pcc.gpu_runtime.metal_host import build_device_runtime_object

    device = build_device_runtime_object(tmp_path / "device")
    source = tmp_path / "device_wait_gc.py"
    source.write_text(DEVICE_WAIT_GC + _GC_REPORT)
    binary = tmp_path / "device_wait_gc"
    env = dict(
        os.environ,
        PCC_NO_AUTO_PCC1="1",
        PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
    )
    compiled = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", str(source),
         f"--link-arg={device}", "-o", str(binary)],
        capture_output=True, text=True, timeout=180, env=env,
    )
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
    libraries = linked_libraries(binary.read_bytes())
    assert not any("libpython" in name.lower() or "llvm" in name.lower() for name in libraries)
    arms = (
        ("hooks", ["hooks 0", "collected-while-waiting 1", "signal 0", "wait-status 0"]),
        ("none", [
            "collected-while-waiting 0", "signal 0",
            f"wait-status {abi.STATUS_EVENT_TIMEOUT}",
        ]),
    )
    for arm, lines in arms:
        ran = subprocess.run(
            [str(binary), arm], capture_output=True, text=True, timeout=60, env=env,
        )
        detail = f"{arm}: " + ran.stdout + ran.stderr
        assert ran.returncode == 0, detail
        if ran.stdout.startswith("open "):
            if os.environ.get("PCC_GPU_HARDWARE_STRICT") == "1":
                pytest.fail("PCC_GPU_HARDWARE_STRICT=1 requires a Metal device; " + detail)
            print("SKIPPED_WITH_REASON: " + detail)
            return
        assert ran.stderr == "", detail
        assert ran.stdout == "\n".join(lines + ["GC 0"]) + "\n", detail


# A kernel program that imports the standard library and a local module is a
# multi-module compile: the entry's kernels are lowered from its rewritten
# source and the device runtime joins the link as an object input.
THREADED_KERNEL_MAIN = """
import gc
import threading

from pcc import gpu

import scale_helper


@gpu.kernel
def scale(src: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32, factor: gpu.f32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = src[i] * factor + 1.0


# [readback, launch returned, launch started]
results = [b"", 0, 0]


def worker(source: bytes, count: int) -> None:
    out = bytearray(count * 4)
    results[2] = 1
    gpu.launch(scale, source, out, count, scale_helper.FACTOR, count=count)
    results[0] = bytes(out)
    results[1] = 1


def main() -> None:
    count = {count}
    source = scale_helper.ramp(count)
    thread = threading.Thread(target=worker, args=(source, count))
    thread.start()
    while results[2] == 0:
        pass
    gc.collect()
    while results[1] == 0:
        gc.collect()
    thread.join()
    print(results[0].hex())


main()
"""

SCALE_HELPER = """
import struct

FACTOR = 2.5


def ramp(count: int) -> bytes:
    return struct.pack("<%df" % count, *[float(i % 11) - 5.0 for i in range(count)])
"""


def test_kernel_program_with_stdlib_imports_launches_from_a_thread(
    tmp_path, pcc_runtime_archive,
):
    # This proves the multi-module compile and a correct launch from a worker
    # thread while the main thread keeps collecting. It does not prove that a
    # collection completes during the native launch: the observable window
    # also covers the helper's own Python work, where collections proceed
    # either way.
    count = 300
    (tmp_path / "scale_helper.py").write_text(SCALE_HELPER)
    binary, env = _compile_program(
        tmp_path, "threaded_kernel", THREADED_KERNEL_MAIN.format(count=count),
        pcc_runtime_archive,
    )
    artifacts = tmp_path / "threaded_kernel.gpu"
    host = (artifacts / "threaded_kernel.py").read_text()
    assert "\n@gpu.kernel\n" not in host
    assert "\ndef scale(" not in host
    # The launch helper is the program's GPU host module's.
    assert "from _pcc_gpu_host import (\n" in host
    assert "pcc_metal_device_launch_packet" not in host
    assert "pcc_metal_device_launch_packet" in (artifacts / "_pcc_gpu_host.py").read_text()
    assert (artifacts / "scale.metal").is_file()
    assert (artifacts / "metal_device.o").is_file()
    assert not list(tmp_path.rglob("*.metallib"))
    assert not list(tmp_path.rglob("*.air"))
    assert not list(tmp_path.rglob("*.m"))
    artifacts.rename(tmp_path / "hidden-build-artifacts")
    expected = [
        struct.unpack("<f", struct.pack("<f", float(i % 11) - 5.0))[0] * 2.5 + 1.0
        for i in range(count)
    ]
    _assert_all_collectors(binary, env, struct.pack(f"<{count}f", *expected).hex())


SUBNORMAL_KERNEL = """\
@gpu.kernel
def tiny(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32, flags: gpu.ptr_i32, k: gpu.i32):
    r = gpu.thread_id_x()
    x = a[r]
    y = b[r]
    base = int(r) * 8
    out[base] = x + y
    out[base + 1] = x - y
    out[base + 2] = x * y
    out[base + 3] = x / y
    out[base + 4] = min(x, y, 1e-39)
    out[base + 5] = max(x, y) * 1e-40
    out[base + 6] = x
    out[base + 7] = -x + 0
    f = 0
    if x < y:
        f = f + 1
    if x <= y:
        f = f + 2
    if x > 0:
        f = f + 4
    if x == 0:
        f = f + 8
    if y != 0.0:
        f = f + 16
    if x < k:
        f = f + 32
    if x >= k:
        f = f + 64
    flags[r] = f
"""

SUBNORMAL = """\
from pcc import gpu

{kernel}

def main():
    out = bytearray({out!r})
    flags = bytearray({flags!r})
    gpu.launch(tiny, {a!r}, {b!r}, out, flags, 0, count={count})
    print(out.hex())
    print(flags.hex())

main()
"""


def _subnormal_operands(generator: random.Random, count: int) -> tuple[list, list]:
    """Operand pairs among subnormals and the normals next to them, with a
    few zeros and infinities in ``a``; ``b`` is never zero. There is no NaN:
    the bits of a NaN result are the platform's, not Python's (the helpers'
    NaN results are checked by test_metal_device_runtime.py).

    One kind is directed at the division's rounding: ``a / b`` is
    ``(m + 1/B) * 2**-150`` for an odd ``m`` of at least 2**18 and the odd
    significand ``B`` of ``b``, just above the midpoint ``m * 2**-150`` of a
    result below 2**-125. The quotient's 40 extra bits cannot tell it from
    the midpoint; only the remainder rounds it up."""

    def bits(sign, field, fraction):
        return struct.unpack("<f", struct.pack("<I", sign << 31 | field << 23 | fraction))[0]

    def tiny(top_field):
        return bits(
            generator.getrandbits(1), generator.randint(0, top_field),
            generator.getrandbits(23),
        )

    def above_midpoint():
        while True:
            significand = generator.randrange(1 << 23, 1 << 24) | 1
            m = -pow(significand, -1, 1 << 25) % (1 << 25)
            if m >= 1 << 18:
                break
        # significand * m + 1 is a multiple of 2**25 by the choice of m.
        exponent = generator.randint(-24, 30)
        x = ((significand * m + 1) >> 25) * 2.0 ** (exponent - 125)
        y = significand * 2.0 ** exponent
        return (-x if generator.getrandbits(1) else x), (-y if generator.getrandbits(1) else y)

    a, b = [], []
    for r in range(count):
        kind = r % 7
        if kind == 0:
            x, y = tiny(0), tiny(0)
        elif kind == 1:
            x, y = tiny(0), tiny(24)
        elif kind == 2:
            x = tiny(3)
            y = -x if generator.getrandbits(1) else _f32(x * (1 + 2.0 ** -20))
        elif kind == 3:
            x = bits(generator.getrandbits(1), generator.randint(100, 160), generator.getrandbits(23))
            y = tiny(0)
        elif kind == 4:
            field = generator.randint(1, 253)
            x = bits(generator.getrandbits(1), field, generator.getrandbits(23))
            y = bits(generator.getrandbits(1), max(1, min(254, 128 - field + generator.randint(-3, 3))),
                     generator.getrandbits(23))
        elif kind == 5:
            x = (0.0, -0.0, math.inf, -math.inf, 2.0 ** -149, -(2.0 ** -126))[r // 7 % 6]
            y = tiny(2)
        else:
            x, y = above_midpoint()
        if y == 0.0:
            y = 2.0 ** -149
        a.append(x)
        b.append(y)
    return a, b


def test_cli_kernel_subnormals_match_binary32_python(tmp_path, pcc_runtime_archive):
    # The device's float arithmetic and comparisons read a subnormal as zero
    # and flush a subnormal result to zero; the kernel's +, -, *, /, min(),
    # max(), the comparisons with each other, with a literal and with an i32
    # must keep subnormals as Python's binary32 does. A subnormal divisor does
    # not raise, a quotient beyond binary32 is an infinity, a subnormal
    # literal is kept, and a subnormal is stored and negated unchanged.
    count = 600
    a, b = _subnormal_operands(random.Random(20261207), count)
    canary = b"\x5a\xa5\x5a\xa5" * 2
    out = _Array("f")
    out.frombytes(bytes(count * 8 * 4) + canary)
    flags = _Array("i", [-1] * count)
    namespace, python_gpu = _binary32_kernels(SUBNORMAL_KERNEL)
    expected = _run_python_launch(
        namespace, python_gpu, "tiny",
        [_Array("f", a), _Array("f", b), out, flags, _I32(0)], count,
    )
    assert expected[2] is out
    values = list(out)[: count * 8]
    subnormal = [value for value in values if 0.0 < abs(value) < 2.0 ** -126]
    assert len(subnormal) > count, len(subnormal)
    assert math.inf in values and all(value == value for value in values)
    # Each comparison but y != 0.0 is true for some thread and false for another.
    assert all(0 < sum(1 for f in flags if f & bit) < count for bit in (1, 2, 4, 8, 32, 64))
    text = SUBNORMAL.format(
        kernel=SUBNORMAL_KERNEL,
        a=struct.pack(f"<{count}f", *a),
        b=struct.pack(f"<{count}f", *b),
        out=bytes(count * 8 * 4) + canary,
        flags=struct.pack(f"<{count}i", *([-1] * count)),
        count=count,
    )
    binary, env = _compile_program(tmp_path, "tiny", text, pcc_runtime_archive)
    metal = (tmp_path / "tiny.gpu" / "tiny.metal").read_text()
    for helper in ("add_f32(", "sub_f32(", "mul_f32(", "truediv_f32(", "min_f32(",
                   "max_f32(", "lt_f32(", "gt_f32(", "eq_f32(", "ne_f32(", "cmp_lt("):
        assert "pcc_rt::" + helper in metal, helper
    assert "as_type<float>(0x000116c2u)" in metal
    _assert_all_collectors(
        binary, env, "\n".join(buffer.tobytes().hex() for buffer in (out, flags)),
    )


RESIDENT_KERNELS = """\
@gpu.kernel
def scale(x: gpu.ptr_f32, y: gpu.ptr_f32, n: gpu.u32, alpha: gpu.f32):
    i = gpu.thread_id_x()
    if i < n:
        y[i] = x[i] * alpha + 0.25


@gpu.kernel
def mix(a: gpu.ptr_f32, out: gpu.ptr_f32, b: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = out[i] * 0.5 + a[i] - b[n - 1 - i]


@gpu.kernel
def divide(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = out[j] + a[j] / b[j]


@gpu.kernel
def settle(y: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    y[j] = y[j] - 10.0
    out[j] = math.sqrt(y[j])


@gpu.kernel
def drain(t: gpu.ptr_f32, out: gpu.ptr_f32):
    j = gpu.thread_id_x()
    out[j] = out[j] - 10.0
    t[j] = math.sqrt(out[j])


@gpu.kernel
def tally(c: gpu.ptr_i32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        c[i] = c[i] * 3 - int(i)
"""

RESIDENT = """\
import math

from pcc import gpu

{kernel}

def show(label, tensor):
    print(label, tensor.read().hex())


def main():
    n = 64
    x = gpu.tensor(gpu.f32, {x!r})
    y = gpu.zeros(gpu.f32, n)
    print("tensors", len(x), x.dtype, len(y), y.dtype, _pcc_gpu_host_copy_bytes())
    before = _pcc_gpu_host_copy_bytes()
    gpu.launch(scale, x, y, n, 1.5, count=n)
    gpu.launch(mix, y, y, x, n, count=n)
    gpu.launch(scale, y, x, n, -0.75, count=n)
    gpu.launch(mix, x, y, x, n, count=n)
    print("chain-copies", _pcc_gpu_host_copy_bytes() - before)
    show("x", x)
    show("y", y)
    out = bytearray({out!r})
    before = _pcc_gpu_host_copy_bytes()
    gpu.launch(mix, x, out, {w!r}, n, count=n)
    print("mixed", out.hex(), _pcc_gpu_host_copy_bytes() - before)
    d = gpu.tensor(gpu.f32, {d!r})
    kept = y.read()
    try:
        gpu.launch(divide, x, d, y, count=n)
        show("divide", y)
    except ZeroDivisionError as error:
        print("divide", type(error).__name__, str(error), y.read() == kept)
    s = gpu.tensor(gpu.f32, {s!r})
    sbytes = s.read()
    out = bytearray({out!r})
    try:
        gpu.launch(settle, s, out, count=n)
        show("settle", s)
    except ValueError as error:
        print("settle", type(error).__name__, str(error), s.read() == sbytes,
              bytes(out) == {out!r})
    try:
        gpu.launch(settle, x, x, count=n)
        show("settle-alias", x)
    except ValueError as error:
        print("settle-alias", type(error).__name__, str(error))
    t = gpu.zeros(gpu.f32, n)
    out = bytearray({s!r})
    try:
        gpu.launch(drain, t, out, count=n)
        show("drain", t)
    except ValueError as error:
        print("drain", type(error).__name__, str(error), t.read() == bytes(n * 4),
              bytes(out) == {s!r})
    c = gpu.tensor(gpu.i32, {c!r})
    gpu.launch(tally, c, n, count=n)
    show("tally", c)
    try:
        gpu.launch(tally, x, n, count=n)
    except TypeError as error:
        print("dtype", str(error))
    try:
        gpu.launch(scale, c, y, n, 1.0, count=n)
    except TypeError as error:
        print("dtype", str(error))
    show("x", x)
    show("y", y)

main()
"""


def _resident_run(namespace, python_gpu, name, args, count):
    """One launch as Python: on an exception every buffer is put back."""
    saved = {id(arg): arg.tobytes() for arg in args if isinstance(arg, _Array)}
    outcome = _run_python_launch(namespace, python_gpu, name, args, count)
    if isinstance(outcome, tuple):
        for arg in args:
            if isinstance(arg, _Array):
                arg[:] = _Array(arg.typecode, saved[id(arg)])
    return outcome


def test_cli_kernel_chain_over_resident_tensors_matches_python(tmp_path, pcc_runtime_archive):
    # E2: tensors stay on the device between launches. A chain of four
    # launches over tensors, one of them reading and writing the same tensor
    # through two parameters, copies nothing between host and device; the
    # result equals the kernels executed as binary32 Python over persistent
    # array.array buffers. A launch mixing a tensor with bytes and a
    # bytearray copies only those. A raising kernel leaves its tensors as
    # they were; a square root fault repeated up to the lowest failing thread
    # names that thread's operand from the restored tensor, so the stores
    # before the fault are undone in between, and from the caller's data for
    # a bytearray the kernel reads and writes. An element type mismatch is a
    # TypeError.
    n = 64
    x0 = [float(index % 13) - 6.5 for index in range(n)]
    w = [0.5 * index - 3.0 for index in range(n)]
    out0 = [7.0] * n
    d = [float(index + 1) for index in range(n)]
    d[7] = -0.0
    s = [20.0 + index for index in range(5)] + [5.0 - index for index in range(5, n)]
    c = [index * 5 - 100 for index in range(n)]
    namespace, python_gpu = _binary32_kernels(RESIDENT_KERNELS)

    def run(name, *args, count=n):
        return _resident_run(namespace, python_gpu, name, list(args), count)

    x, y = _Array("f", x0), _Array("f", [0.0] * n)
    lines = [f"tensors {n} f32 {n} f32 {n * 4}"]
    run("scale", x, y, n, 1.5)
    run("mix", y, y, x, n)
    run("scale", y, x, n, -0.75)
    run("mix", x, y, x, n)
    lines += ["chain-copies 0", "x " + x.tobytes().hex(), "y " + y.tobytes().hex()]
    out = _Array("f", out0)
    run("mix", x, out, _Array("f", w), n)
    lines.append(f"mixed {out.tobytes().hex()} {3 * n * 4}")
    outcome = run("divide", x, _Array("f", d), y)
    assert isinstance(outcome, tuple) and outcome[0] == "ZeroDivisionError"
    lines.append(f"divide ZeroDivisionError {outcome[1]} True")
    outcome = run("settle", _Array("f", s), _Array("f", out0))
    assert outcome == ("ValueError", "expected a nonnegative input, got -10.0")
    lines.append(f"settle ValueError {outcome[1]} True True")
    alias = _Array("f", x)
    outcome = run("settle", alias, alias)
    assert isinstance(outcome, tuple) and outcome[0] == "ValueError"
    lines.append(f"settle-alias ValueError {outcome[1]}")
    # The kernel reads and writes the bytearray: the repeated launch starts
    # from the caller's data again, so thread 5's operand is 0 - 10.
    outcome = run("drain", _Array("f", [0.0] * n), _Array("f", s))
    assert outcome == ("ValueError", "expected a nonnegative input, got -10.0")
    lines.append(f"drain ValueError {outcome[1]} True True")
    counts = _Array("i", c)
    run("tally", counts, n)
    lines += [
        "tally " + counts.tobytes().hex(),
        "dtype gpu.launch: buffer 'c' takes gpu.i32 elements, not gpu.f32",
        "dtype gpu.launch: buffer 'x' takes gpu.f32 elements, not gpu.i32",
        "x " + x.tobytes().hex(),
        "y " + y.tobytes().hex(),
    ]

    def packed(values, code="f"):
        return _Array(code, values).tobytes()

    text = RESIDENT.format(
        kernel=RESIDENT_KERNELS, x=packed(x0), out=packed(out0), w=packed(w),
        d=packed(d), s=packed(s), c=packed(c, "i"),
    )
    binary, env = _compile_program(tmp_path, "resident", text, pcc_runtime_archive)
    # The resident runtime is the program's GPU host module's.
    assert "from _pcc_gpu_host import (\n" in (tmp_path / "resident.gpu" / "resident.py").read_text()
    host = (tmp_path / "resident.gpu" / "_pcc_gpu_host.py").read_text()
    assert "pcc_metal_device_copy_sync" in host
    assert "pcc_gc_external_resource_register" in host
    _assert_all_collectors(binary, env, "\n".join(lines))


RELEASE_KERNEL = """\
@gpu.kernel
def spin(x: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32, rounds: gpu.i32):
    i = gpu.thread_id_x()
    if i < n:
        v = x[i]
        k = 0
        while k < rounds:
            v = v * 0.5 + 1.0
            k = k + 1
        out[i] = v
"""

RELEASE = """\
import threading
import time

from pcc import gpu
from pcc.extern import c_int64, extern

released = extern("pcc_gc_external_resource_release_count", (), c_int64)
pending = extern("pcc_gc_external_resource_pending_count", (), c_int64)
active = extern("pcc_gc_external_resource_active_count", (), c_int64)
failures = extern("pcc_gc_external_resource_release_failure_count", (), c_int64)

{kernel}

# [launch started, launch returned]
state = [0, 0]


def worker(x, out, n, rounds):
    state[0] = 1
    gpu.launch(spin, x, out, n, rounds, count=n)
    state[1] = 1


def dropped(n):
    t = gpu.zeros(gpu.f32, n)
    return len(t)


def main():
    n = {count}
    base = released()
    base_active = active()
    u = gpu.zeros(gpu.f32, 4)
    v = gpu.zeros(gpu.f32, 4)
    gpu.launch(spin, u, v, 4, 1, count=4)
    print("warm", v.read().hex(), active() - base_active)
    u.release()
    u.release()
    print("released", released() - base, pending(), active() - base_active)
    try:
        gpu.launch(spin, u, v, 4, 1, count=4)
    except ValueError as error:
        print("launch", error)
    try:
        u.read()
    except ValueError as error:
        print("read", error)
    print("dropped", dropped(8), released() - base, active() - base_active)
    x = gpu.tensor(gpu.f32, {data!r})
    out = gpu.zeros(gpu.f32, n)
    before = released()
    thread = threading.Thread(target=worker, args=(x, out, n, {rounds}))
    thread.start()
    while state[0] == 0:
        time.sleep(0.01)
    time.sleep(0.2)
    x.release()
    x.release()
    during = released() - before
    print("in-flight", state[1] == 0, during, pending())
    thread.join()
    print("after", released() - before, pending(), failures())
    print("result", out.read() == {expected!r})
    try:
        gpu.launch(spin, x, out, n, 1, count=n)
    except ValueError as error:
        print("launch", error)

main()
"""


def test_cli_tensor_release_waits_for_the_launch_and_use_after_release_raises(
    tmp_path, pcc_runtime_archive,
):
    # E2: release() and collection give a tensor's device buffer back
    # through the runtime's external-resource registry, the seam
    # pcc/gpu_gc/ uses. A release while a launch on another thread still
    # uses the tensor leaves the buffer allocated (no release is counted and
    # nothing is pending, since the launch holds a reference) until the
    # launch has completed; then exactly one release runs, without failure.
    # A launch or read() with a released tensor raises ValueError, and
    # release() twice is one release, during a launch too.
    # 20,000,000 rounds take about 1.4 s on Apple7 (0.28 s per 4,000,000);
    # the release comes 0.2 s after the worker starts the launch.
    count, rounds = 1024, 20_000_000
    data = [float(index % 97) - 48.0 for index in range(count)]
    namespace, python_gpu = _binary32_kernels(RELEASE_KERNEL)
    out = _Array("f", [0.0] * count)
    # Every element reaches the fixed point 2.0 well within 200 rounds.
    _run_python_launch(namespace, python_gpu, "spin", [_Array("f", data), out, count, 200], count)
    assert set(out) == {2.0}
    text = RELEASE.format(
        kernel=RELEASE_KERNEL, count=count, rounds=rounds,
        data=_Array("f", data).tobytes(), expected=out.tobytes(),
    )
    binary, env = _compile_program(tmp_path, "release", text, pcc_runtime_archive)
    lines = [
        "warm " + _Array("f", [1.0] * 4).tobytes().hex() + " 2",
        "released 1 0 1",
        "launch gpu.launch: tensor argument 'x' is released",
        "read gpu tensor is released",
        "dropped 8 2 1",
        "in-flight True 0 0",
        "after 1 0 0",
        "result True",
        "launch gpu.launch: tensor argument 'x' is released",
    ]
    _assert_all_collectors(binary, env, "\n".join(lines))


MAPPED_KERNELS = """\
@gpu.kernel
def scale(w: gpu.ptr_f32, x: gpu.ptr_f32, y: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        y[i] = w[i] * x[i] + 1.0


@gpu.kernel
def gather(idx: gpu.ptr_i32, src: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = src[idx[i]] - out[i]
"""

MAPPED = """\
from pcc import gpu

{kernel}

def show(label, tensor):
    print(label, tensor.read().hex())


def main():
    path = {path!r}
    n = {n}
    m = gpu.map_file(path, chunk_bytes={chunk})
    print("size", len(m))
    w0 = m.tensor(gpu.f32, {w0}, n)
    w1 = m.tensor(gpu.f32, {w1}, n)
    w2 = m.tensor(gpu.f32, {w2}, n)
    idx = m.tensor(gpu.i32, {idx}, n)
    print("views", len(w0), w0.dtype, len(idx), idx.dtype)
    x = gpu.tensor(gpu.f32, {x!r})
    y = gpu.zeros(gpu.f32, n)
    out = gpu.zeros(gpu.f32, n)
    before = _pcc_gpu_host_copy_bytes()
    gpu.launch(scale, w1, x, y, n, count=n)
    gpu.launch(scale, w2, y, y, n, count=n)
    gpu.launch(gather, idx, y, out, n, count=n)
    gpu.launch(scale, w0, out, out, n, count=n)
    print("chain-copies", _pcc_gpu_host_copy_bytes() - before)
    show("y", y)
    show("out", out)
    with open(path, "r+b") as handle:
        handle.seek({w0})
        original = handle.read(n * 4)
        handle.seek({w0})
        handle.write({w0_new!r})
    show("w0-after-write", w0)
    gpu.launch(scale, w0, x, y, n, count=n)
    show("y-after-write", y)
    with open(path, "r+b") as handle:
        handle.seek({w0})
        handle.write(original)
    whole = gpu.map_file(path)
    show("whole", whole.tensor(gpu.f32, {w1}, n))
    try:
        gpu.launch(scale, x, x, w0, n, count=n)
    except TypeError as error:
        print("written", error)
    try:
        gpu.launch(scale, idx, x, y, n, count=n)
    except TypeError as error:
        print("dtype", error)
    try:
        m.tensor(gpu.f32, {w0} + 2, 1)
    except ValueError as error:
        print("unaligned", error)
    try:
        m.tensor(gpu.f32, {past}, 10)
    except ValueError as error:
        print("past-end", error)
    try:
        m.tensor(gpu.f32, {straddle}, {straddle_count})
    except ValueError as error:
        print("no-chunk", error)
    try:
        gpu.map_file(path, chunk_bytes={chunk} + 4)
    except ValueError as error:
        head, limit = str(error).rsplit(" ", 1)
        print("chunk-bytes", head, int(limit) >= {chunk} and int(limit) % {page} == 0)
    try:
        gpu.map_file({empty!r})
    except ValueError as error:
        print("empty", error)
    try:
        gpu.map_file({missing!r})
    except FileNotFoundError as error:
        print("missing", error)

main()
"""


def test_cli_kernel_chain_over_mapped_file_tensors_matches_python(tmp_path, pcc_runtime_archive):
    # E2b: tensors over a file mapped read-only and covered by no-copy device
    # chunks. With 32 KiB chunks that share 16 KiB, one f32 tensor starts at
    # byte 12 (not a multiple of 16), one crosses the start of the second
    # chunk and lies in the first, one crosses the end of the first chunk and
    # so lies only in the second, and an i32 tensor past 64 KiB indexes a
    # gather. A chain of four launches copies nothing
    # between host and device and equals the kernels executed as binary32
    # Python over the file's values. A write to the file reaches the next
    # read and launch. The default chunking maps the file whole. A kernel
    # that writes a mapped tensor, a tensor of the wrong element type, an
    # unaligned offset, a range past the end of the file, a range no chunk
    # holds, a chunk size that is not whole pages and an empty file are
    # refused; a missing file raises open()'s exception.
    n, chunk, page = 64, 32768, 16384
    w0, w1, w2, idx_at = 12, page - 4, chunk - 100, 2 * chunk + 100
    size = idx_at + n * 4 + 37
    past = idx_at + n * 4
    # 30000 lies in the first two chunks, [0, 32768) and [16384, 49152); a
    # range ending past 49152 lies in neither, and the third starts at 32768.
    straddle = 30000
    straddle_count = (chunk + page - straddle) // 4 + 1
    generator = random.Random(20261205)
    data = bytearray(generator.getrandbits(8) for _ in range(size))
    values = {
        offset: [_f32(generator.uniform(-2.0, 2.0)) for _ in range(n)]
        for offset in (w0, w1, w2)
    }
    for offset, items in values.items():
        data[offset:offset + n * 4] = _Array("f", items).tobytes()
    indexes = [generator.randrange(n) for _ in range(n)]
    data[idx_at:idx_at + n * 4] = _Array("i", indexes).tobytes()
    weights = tmp_path / "weights.bin"
    weights.write_bytes(bytes(data))
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    missing = tmp_path / "missing.bin"
    with pytest.raises(FileNotFoundError) as caught:
        open(missing, "rb")
    x0 = [_f32(generator.uniform(-3.0, 3.0)) for _ in range(n)]
    w0_new = [0.5 * index - 7.25 for index in range(n)]
    namespace, python_gpu = _binary32_kernels(MAPPED_KERNELS)

    def run(name, *args):
        outcome = _run_python_launch(namespace, python_gpu, name, list(args), n)
        assert not isinstance(outcome, tuple), outcome

    w = {offset: _Array("f", items) for offset, items in values.items()}
    x, y, out = _Array("f", x0), _Array("f", [0.0] * n), _Array("f", [0.0] * n)
    run("scale", w[w1], x, y, n)
    run("scale", w[w2], y, y, n)
    run("gather", _Array("i", indexes), y, out, n)
    run("scale", w[w0], out, out, n)
    lines = [
        f"size {size}", f"views {n} f32 {n} i32", "chain-copies 0",
        "y " + y.tobytes().hex(), "out " + out.tobytes().hex(),
    ]
    run("scale", _Array("f", w0_new), x, y, n)
    lines += [
        "w0-after-write " + _Array("f", w0_new).tobytes().hex(),
        "y-after-write " + y.tobytes().hex(),
        "whole " + w[w1].tobytes().hex(),
        "written gpu.launch: kernel 'scale' writes buffer 'y'; "
        "a tensor mapped from a file is read-only",
        "dtype gpu.launch: buffer 'w' takes gpu.f32 elements, not gpu.i32",
        "unaligned gpu.map_file tensor: the offset must be a nonnegative multiple of 4",
        f"past-end gpu.map_file tensor: 40 bytes at offset {past} "
        f"end past the file's {size} bytes",
        f"no-chunk gpu.map_file tensor: {straddle_count * 4} bytes at offset "
        f"{straddle} do not lie in one chunk of {chunk} bytes; map the file with a "
        "larger chunk_bytes",
        "chunk-bytes gpu.map_file: chunk_bytes must be a multiple of the page size "
        f"{page} from {page} to True",
        "empty gpu.map_file: the file is empty",
        f"missing {caught.value}",
    ]
    text = MAPPED.format(
        kernel=MAPPED_KERNELS, path=str(weights), n=n, chunk=chunk, page=page, w0=w0,
        w1=w1, w2=w2, idx=idx_at, x=_Array("f", x0).tobytes(),
        w0_new=_Array("f", w0_new).tobytes(), past=past, straddle=straddle,
        straddle_count=straddle_count, empty=str(empty), missing=str(missing),
    )
    binary, env = _compile_program(tmp_path, "mapped", text, pcc_runtime_archive)
    _assert_all_collectors(binary, env, "\n".join(lines))
    # Each run puts the file's bytes back after the write.
    assert weights.read_bytes() == bytes(data)


BF16_KERNELS = """\
@gpu.kernel
def copy(w: gpu.ptr_bf16, out: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = w[i]


@gpu.kernel
def axpy(w: gpu.ptr_bf16, x: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = w[i] * x[i] + w[-1 - int(i)]
"""

BF16 = """\
from pcc import gpu

{kernel}

def every_bf16() -> bytes:
    data = bytearray(131072)
    h = 0
    while h < 65536:
        data[2 * h] = h & 255
        data[2 * h + 1] = h >> 8
        h = h + 1
    return bytes(data)


def main():
    n = {n}
    w_bytes = {w!r}
    x = gpu.tensor(gpu.f32, {x!r})
    every = every_bf16()
    out_all = bytearray(4 * 65536)
    gpu.launch(copy, every, out_all, 65536, count=65536)
    print("copy-all", out_all.hex())
    out = bytearray(4 * n)
    gpu.launch(axpy, w_bytes, bytes(x.read()), out, n, count=n)
    print("bytes", out.hex())
    t = gpu.tensor(gpu.bf16, w_bytes)
    print("tensor", len(t), t.dtype, t.read() == w_bytes)
    y = gpu.zeros(gpu.f32, n)
    gpu.launch(axpy, t, x, y, n, count=n)
    print("resident", y.read().hex())
    m = gpu.map_file({path!r})
    v = m.tensor(gpu.bf16, {offset}, n)
    print("view", len(v), v.dtype)
    z = gpu.zeros(gpu.f32, n)
    before = _pcc_gpu_host_copy_bytes()
    gpu.launch(copy, v, z, n, count=n)
    gpu.launch(axpy, v, x, y, n, count=n)
    print("mapped-copies", _pcc_gpu_host_copy_bytes() - before)
    print("mapped-copy", z.read().hex())
    print("mapped", y.read().hex())
    zeros = gpu.zeros(gpu.bf16, 3)
    print("zeros", len(zeros), zeros.dtype, zeros.read().hex())
    try:
        m.tensor(gpu.bf16, {offset} + 1, 1)
    except ValueError as error:
        print("odd-offset", error)
    try:
        m.tensor(gpu.f32, {offset}, 1)
    except ValueError as error:
        print("f32-offset", error)
    try:
        gpu.launch(axpy, t, t, y, n, count=n)
    except TypeError as error:
        print("x-dtype", error)
    try:
        gpu.launch(axpy, x, x, y, n, count=n)
    except TypeError as error:
        print("w-dtype", error)
    try:
        gpu.launch(copy, w_bytes[1:], out, n, count=n)
    except ValueError as error:
        print("odd-bytes", error)
    try:
        gpu.tensor(gpu.bf16, b"abc")
    except ValueError as error:
        print("odd-tensor", error)
    kept = bytes(out)
    try:
        gpu.launch(copy, w_bytes[:4], out, n, count=n)
    except IndexError as error:
        print("index", error, bytes(out) == kept)

main()
"""


class _Bf16Buffer:
    """A ptr_bf16 buffer as the kernel reads it: array.array's index meaning,
    each element the binary32 value whose high half it is."""

    def __init__(self, data: bytes):
        self.bits = struct.unpack(f"<{len(data) // 2}H", data)

    def __getitem__(self, index):
        k = index + len(self.bits) if index < 0 else index
        if not 0 <= k < len(self.bits):
            raise IndexError("array index out of range")
        return struct.unpack("<f", struct.pack("<I", self.bits[k] << 16))[0]


def _bf16_operands(generator: random.Random, n: int) -> list[int]:
    """bf16 bits with no NaN: normal values of moderate size, subnormal ones,
    both zeros, and one infinity of each sign whose partner w[-1 - i] is
    finite, so no sum is inf - inf."""
    bits = []
    for i in range(n):
        sign = generator.getrandbits(1) << 15
        if i % 4 == 1:
            bits.append(sign | generator.randrange(1, 0x80))
        else:
            bits.append(sign | generator.randrange(100, 150) << 7 | generator.getrandbits(7))
    bits[5], bits[6] = 0x0000, 0x8000
    bits[3], bits[10] = 0x7F80, 0xFF80
    return bits


def test_cli_kernel_reads_bf16_exactly(tmp_path, pcc_runtime_archive):
    # B5 prerequisite: bf16 weights used as they are. Every one of the 65536
    # bf16 values, NaN payloads included, reads as the binary32 value whose
    # high half it is, bit for bit. Arithmetic over bf16 elements from bytes,
    # a tensor and a file mapped at an offset that is not a multiple of 4
    # equals the kernel executed as binary32 Python, with array.array's index
    # meaning, and the mapped launches copy nothing. A wrong element type, an
    # odd offset or byte count and an index out of range are refused as the
    # other element types are.
    n, offset = 64, 6
    generator = random.Random(20261218)
    w_bits = _bf16_operands(generator, n)
    w = struct.pack(f"<{n}H", *w_bits)
    x_values = [_f32(generator.choice((-1, 1)) * generator.uniform(0.25, 4.0)) for _ in range(n)]
    x = struct.pack(f"<{n}f", *x_values)
    weights = tmp_path / "weights.bf16"
    weights.write_bytes(bytes(generator.getrandbits(8) for _ in range(offset)) + w + b"\x01\x02\x03")
    namespace, python_gpu = _binary32_kernels(BF16_KERNELS)
    out = [0.0] * n
    outcome = _run_python_launch(namespace, python_gpu, "axpy", [_Bf16Buffer(w), x_values, out, n], n)
    assert not isinstance(outcome, tuple), outcome
    expected = _Array("f", outcome[2]).tobytes().hex()
    assert not any(math.isnan(value) for value in outcome[2])
    copied = struct.pack(f"<{n}I", *(h << 16 for h in w_bits)).hex()
    every = struct.pack("<65536I", *(h << 16 for h in range(65536))).hex()
    lines = [
        "copy-all " + every,
        "bytes " + expected,
        f"tensor {n} bf16 True",
        "resident " + expected,
        f"view {n} bf16",
        "mapped-copies 0",
        "mapped-copy " + copied,
        "mapped " + expected,
        "zeros 3 bf16 000000000000",
        "odd-offset gpu.map_file tensor: the offset must be a nonnegative multiple of 2",
        "f32-offset gpu.map_file tensor: the offset must be a nonnegative multiple of 4",
        "x-dtype gpu.launch: buffer 'x' takes gpu.f32 elements, not gpu.bf16",
        "w-dtype gpu.launch: buffer 'w' takes gpu.bf16 elements, not gpu.f32",
        "odd-bytes gpu.launch: buffer 'w' is not a whole number of elements",
        "odd-tensor gpu.tensor: data is not a whole number of elements",
        "index array index out of range True",
    ]
    text = BF16.format(kernel=BF16_KERNELS, n=n, w=w, x=x, path=str(weights), offset=offset)
    binary, env = _compile_program(tmp_path, "bf16", text, pcc_runtime_archive)
    _assert_all_collectors(binary, env, "\n".join(lines))


MAPPING_RELEASE = """\
import threading
import time

from pcc import gpu
from pcc.extern import c_int64, c_rawptr, extern
from pcc.unsafe import int_to_ptr, load_ptr, ptr_to_int

released = extern("pcc_gc_external_resource_release_count", (), c_int64)
pending = extern("pcc_gc_external_resource_pending_count", (), c_int64)
failures = extern("pcc_gc_external_resource_release_failure_count", (), c_int64)
msync = extern("msync", (c_rawptr, c_int64, c_int64), c_int64)

{kernel}

# [launch started, launch returned]
state = [0, 0]


def worker(w, out, n, rounds):
    state[0] = 1
    gpu.launch(spin, w, out, n, rounds, count=n)
    state[1] = 1


def pages_of(mapping):
    # The mapping record's first word is the address of the mapped pages.
    return ptr_to_int(load_ptr(int_to_ptr(mapping._record), 0))


def mapped(pages):
    # msync (MS_ASYNC) of pages that are not mapped fails with ENOMEM.
    return msync(int_to_ptr(pages), 16384, 1) == 0


def dropped(path):
    m = gpu.map_file(path)
    t = m.tensor(gpu.f32, 0, 4)
    return len(t)


def main():
    path = {path!r}
    n = {count}
    base = released()
    m = gpu.map_file(path, chunk_bytes=32768)
    pages = pages_of(m)
    w = m.tensor(gpu.f32, 4, n)
    m.release()
    m.release()
    print("mapping-released", released() - base, pending(), mapped(pages))
    print("view", w.read() == {expected_view!r})
    try:
        m.tensor(gpu.f32, 0, 1)
    except ValueError as error:
        print("tensor", error)
    w.release()
    print("view-released", released() - base, pending(), mapped(pages))
    try:
        w.read()
    except ValueError as error:
        print("read", error)
    print("dropped", dropped(path), released() - base)
    m = gpu.map_file(path)
    pages = pages_of(m)
    w = m.tensor(gpu.f32, 4, n)
    out = gpu.zeros(gpu.f32, n)
    gpu.launch(spin, w, out, n, 1, count=n)
    before = released()
    thread = threading.Thread(target=worker, args=(w, out, n, {rounds}))
    thread.start()
    while state[0] == 0:
        time.sleep(0.01)
    time.sleep(0.2)
    w.release()
    m.release()
    print("in-flight", state[1] == 0, released() - before, pending(), mapped(pages))
    thread.join()
    print("after", released() - before, pending(), failures(), mapped(pages))
    print("result", out.read() == {expected!r})

main()
"""


def test_cli_mapping_release_waits_for_its_tensors_and_launches(tmp_path, pcc_runtime_archive):
    # E2b: a file mapping and every tensor made from it each hold the
    # mapping in the external-resource registry. Releasing the mapping,
    # twice, while a tensor over it is alive releases nothing, the file
    # stays mapped and the tensor still reads; the mapping makes no more
    # tensors. The tensor's release unmaps the file (msync of its pages
    # fails). A mapping and a tensor dropped by their function are released.
    # Releasing a tensor and its mapping while a launch on another thread
    # uses the tensor releases nothing until the launch has returned; then
    # the mapping is released once, without failure, and unmapped. The
    # timing is the E2a release gate's.
    count, rounds = 1024, 20_000_000
    data = [float(index % 97) - 48.0 for index in range(count)]
    view = _Array("f", data).tobytes()
    weights = tmp_path / "weights.bin"
    weights.write_bytes(struct.pack("<f", 9.0) + view + bytes(100))
    namespace, python_gpu = _binary32_kernels(RELEASE_KERNEL)
    out = _Array("f", [0.0] * count)
    _run_python_launch(namespace, python_gpu, "spin", [_Array("f", data), out, count, 200], count)
    assert set(out) == {2.0}
    text = MAPPING_RELEASE.format(
        kernel=RELEASE_KERNEL, path=str(weights), count=count, rounds=rounds,
        expected_view=view, expected=out.tobytes(),
    )
    binary, env = _compile_program(tmp_path, "mapping_release", text, pcc_runtime_archive)
    lines = [
        "mapping-released 0 0 True",
        "view True",
        "tensor gpu mapping is released",
        "view-released 1 0 False",
        "read gpu tensor is released",
        "dropped 4 2",
        "in-flight True 0 0 True",
        "after 1 0 0 False",
        "result True",
    ]
    _assert_all_collectors(binary, env, "\n".join(lines))


IMPORTED_KERNEL_A = """\
from pcc import gpu


@gpu.kernel
def fill(out: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = float(i) * 0.5


def run(n: int) -> bytes:
    out = bytearray(n * 4)
    gpu.launch(fill, out, n, count=n)
    return bytes(out)
"""


IMPORTED_KERNEL_B = """\
import math

from pcc import gpu


@gpu.kernel
def fill(out: gpu.ptr_f32, n: gpu.u32):
    i = gpu.thread_id_x()
    if i < n:
        out[i] = math.sqrt(float(i))


def run(n: int) -> bytes:
    out = gpu.zeros(gpu.f32, n)
    gpu.launch(fill, out, n, count=n)
    data = out.read()
    out.release()
    return data
"""


def test_kernels_in_imported_modules_run_from_their_modules(tmp_path, pcc_runtime_archive):
    # Two imported modules, one in a package, each define a kernel named
    # fill and launch it, through a bytearray and through a tensor. Each
    # module's kernels are lowered in that module, so the two do not collide,
    # and their Metal sources go to a directory named after the module.
    (tmp_path / "kernels_a.py").write_text(IMPORTED_KERNEL_A)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "kernels_b.py").write_text(IMPORTED_KERNEL_B)
    text = (
        "import kernels_a\n"
        "from pkg import kernels_b\n\n\n"
        "def main():\n"
        "    print(kernels_a.run(7).hex())\n"
        "    print(kernels_b.run(7).hex())\n\n\n"
        "main()\n"
    )
    binary, env = _compile_program(tmp_path, "main_prog", text, pcc_runtime_archive)
    halves = struct.pack("<7f", *[float(i) * 0.5 for i in range(7)])
    roots = struct.pack("<7f", *[binary32.sqrt_f32(float(i)) for i in range(7)])
    _assert_all_collectors(binary, env, halves.hex() + "\n" + roots.hex())
    artifacts = tmp_path / "main_prog.gpu"
    assert (artifacts / "kernels_a" / "fill.metal").is_file()
    assert (artifacts / "pkg.kernels_b" / "fill.metal").is_file()
    host = (artifacts / "pkg.kernels_b" / "kernels_b.py").read_text()
    assert "generated by pcc: host launch" in host and "def fill(" not in host


MAKER_MODULE = """\
from pcc import gpu


@gpu.kernel
def scale(x: gpu.ptr_f32, out: gpu.ptr_f32, k: gpu.f32):
    i = gpu.thread_id_x()
    out[i] = x[i] * k


def make(data):
    return gpu.tensor(gpu.f32, data)


def zeros(n: int):
    return gpu.zeros(gpu.f32, n)


def mapped(path: str):
    return gpu.map_file(path)


def weights(mapping, n: int):
    return mapping.tensor(gpu.f32, 4, n)


def run_scale(x, out, k: float, n: int) -> None:
    gpu.launch(scale, x, out, k, count=n)
"""

USER_MODULE = """\
from pcc import gpu


@gpu.kernel
def add_one(x: gpu.ptr_f32, out: gpu.ptr_f32):
    i = gpu.thread_id_x()
    out[i] = x[i] + 1.0


@gpu.kernel
def lane_sum(x: gpu.ptr_f32, out: gpu.ptr_f32):
    lane = gpu.lane_id()
    v = x[gpu.thread_id_x()]
    other = gpu.shuffle_xor(v, 1)
    out[gpu.thread_id_x()] = v + other


def run(x, out, n: int) -> None:
    gpu.launch(add_one, x, out, count=n)


def run_pairs(x, out) -> None:
    gpu.launch(lane_sum, x, out, count=32, group=32)
"""


def test_tensors_and_mappings_work_with_every_modules_launches(tmp_path, pcc_runtime_archive):
    # One module makes tensors, a mapping and a tensor over it; another
    # module's kernels, a plain one and a group kernel, read and write them,
    # and the first module's kernel reads what the second wrote. The program
    # has one device context and one tensor type, in its GPU host module.
    (tmp_path / "maker.py").write_text(MAKER_MODULE)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "user.py").write_text(USER_MODULE)
    values = [float(i) * 0.75 - 3.0 for i in range(32)]
    weights = tmp_path / "weights.bin"
    weights.write_bytes(b"skip" + struct.pack("<32f", *values[::-1]))
    text = (
        "import maker\n"
        "from pkg import user\n\n\n"
        "def main():\n"
        f"    x = maker.make({struct.pack('<32f', *values)!r})\n"
        "    y = maker.zeros(32)\n"
        "    user.run(x, y, 32)\n"
        "    maker.run_scale(y, x, 2.0, 32)\n"
        "    print(x.read().hex())\n"
        f"    m = maker.mapped({str(weights)!r})\n"
        "    w = maker.weights(m, 32)\n"
        "    user.run_pairs(w, y)\n"
        "    print(y.read().hex())\n"
        "    for t in (x, y, w, m):\n"
        "        t.release()\n\n\n"
        "main()\n"
    )
    binary, env = _compile_program(tmp_path, "main_prog", text, pcc_runtime_archive)
    scaled = [(value + 1.0) * 2.0 for value in values]
    mapped = values[::-1]
    pairs = [mapped[i] + mapped[i ^ 1] for i in range(32)]
    _assert_all_collectors(
        binary, env,
        struct.pack("<32f", *scaled).hex() + "\n" + struct.pack("<32f", *pairs).hex(),
    )
    artifacts = tmp_path / "main_prog.gpu"
    host = (artifacts / "_pcc_gpu_host.py").read_text()
    assert host.count("class _PccGpuTensor") == 1
    for module in (artifacts / "maker" / "maker.py", artifacts / "pkg.user" / "user.py"):
        text = module.read_text()
        assert "from _pcc_gpu_host import" in text and "class _PccGpuTensor" not in text


@pytest.mark.parametrize(
    "use",
    [
        "import kernels_mod\n\nprint(kernels_mod.ones)\n",
        "import kernels_mod as km\n\nprint(km.ones)\n",
        "from kernels_mod import ones\n\nprint(ones)\n",
        "from kernels_mod import *\n\nprint(ones)\n",
    ],
)
def test_kernel_used_outside_its_module_is_refused_by_name(tmp_path, use):
    # A kernel is lowered inside its module and is not a host function, so
    # another module that names it is refused when it is compiled.
    (tmp_path / "kernels_mod.py").write_text(
        "from pcc import gpu\n\n\n"
        "@gpu.kernel\n"
        "def ones(out: gpu.ptr_f32, n: gpu.u32):\n"
        "    i = gpu.thread_id_x()\n"
        "    if i < n:\n"
        "        out[i] = 1.0\n"
    )
    source = tmp_path / "main_prog.py"
    source.write_text(use)
    compiled = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "--gpu-backend=metal",
         str(source), "-o", str(tmp_path / "main_prog")],
        capture_output=True, text=True, timeout=90,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1"),
    )
    assert compiled.returncode != 0
    detail = compiled.stdout + compiled.stderr
    used = "kernels_mod.*" if "*" in use else "kernels_mod.ones"
    assert (
        "--gpu-backend=metal lowers a @gpu.kernel inside its own module; "
        "main_prog (" + str(source) + ") uses " + used
    ) in detail, detail
    assert not (tmp_path / "main_prog").exists()


@pytest.mark.parametrize(
    "gpu_import",
    ["from pcc import gpu\n", "import pcc.gpu as gpu\n", "from pcc.gpu import zeros\n"],
)
def test_gpu_import_without_a_kernel_is_refused_by_name(tmp_path, gpu_import):
    # pcc.gpu exists only in a module whose kernels are lowered. A module
    # that imports it for a tensor and defines no kernel is refused when it
    # is compiled, not with ModuleNotFoundError when the program runs.
    helper = tmp_path / "maker.py"
    helper.write_text(gpu_import + "\n\ndef make():\n    return 1\n")
    source = tmp_path / "main_prog.py"
    source.write_text(
        "from pcc import gpu\n"
        "import maker\n\n\n"
        "@gpu.kernel\n"
        "def ones(out: gpu.ptr_f32, n: gpu.u32):\n"
        "    i = gpu.thread_id_x()\n"
        "    if i < n:\n"
        "        out[i] = 1.0\n\n\n"
        "print(maker.make())\n"
    )
    compiled = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "--gpu-backend=metal",
         str(source), "-o", str(tmp_path / "main_prog")],
        capture_output=True, text=True, timeout=90,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1"),
    )
    assert compiled.returncode != 0
    detail = compiled.stdout + compiled.stderr
    assert (
        "--gpu-backend=metal provides pcc.gpu only to a module that defines a "
        "@gpu.kernel; maker (" + str(helper) + ") imports it and defines none"
    ) in detail, detail
    assert not (tmp_path / "main_prog").exists()
