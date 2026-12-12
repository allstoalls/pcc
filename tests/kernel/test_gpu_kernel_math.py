"""``math.sqrt`` and ``math.exp`` in ``@gpu.kernel``: the binary32 oracle,
lowering, Kernel IR validation, Metal shape and the host's status decoding.

Python semantics (Library Reference, ``math``): ``math.sqrt`` raises
``ValueError("expected a nonnegative input, got <x>")`` for a negative x;
``math.exp`` raises ``OverflowError("math range error")`` when a finite x
overflows and returns 0.0 on underflow. A kernel's float is binary32 (IEEE
754): the operand is converted to binary32, the square root is correctly
rounded, and the exponential is the fixed sequence of
``pcc/kernel_ir/binary32.py``, whose error against ``math.exp`` is bounded
here. An exponential that overflows binary32 raises.

The executed counterparts are
``tests/gpu_hardware/test_gpu_kernel_launch.py::test_cli_kernel_math_matches_binary32_python``,
``test_cli_kernel_math_errors_raise_pythons_exceptions`` beside it, and the
every-binary32 square root sweep in
``tests/gpu_hardware/test_metal_device_runtime.py``.
"""

from __future__ import annotations

import ast
import math
import random
import struct
from fractions import Fraction

import pytest

from pcc.kernel_ir import binary32, gpu_host_launch, metal_finalize
from pcc.kernel_ir.entry import (
    GpuKernelError,
    lower_function_to_kernel_ir,
    lower_function_to_launch,
    lower_function_to_metal,
    prepare_gpu_kernels_for_source,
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


PARAMS = "out: gpu.ptr_f32, n: gpu.i32, m: gpu.u32, x: gpu.f32"


def _kernel(body: str) -> ast.FunctionDef:
    lines = "".join("    " + line + "\n" for line in body.strip("\n").splitlines())
    function = ast.parse(f"@gpu.kernel\ndef k({PARAMS}):\n{lines}").body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


def _value(body: str) -> dict:
    """The expression stored by the kernel's last statement."""
    op = lower_function_to_kernel_ir(_kernel(body)).funcs[0].body[-1]
    assert op.op == "indexed_store"
    return op.attrs["value"]


def _bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


def _from_bits(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def _name(name: str) -> dict:
    return {"kind": "name", "name": name}


# --- the binary32 oracle ---------------------------------------------------


def test_exp_constants_are_the_binary32_values_they_name():
    f32 = binary32.f32
    assert binary32.LOG2E == f32(1 / math.log(2))
    assert binary32.LN2_LO == f32(math.log(2) - binary32.LN2_HI)
    assert binary32.EXP_COEFFICIENTS == tuple(
        f32(1 / math.factorial(n)) for n in (7, 6, 5, 4, 3)
    )
    for value in (binary32.LOG2E, binary32.LN2_HI, binary32.LN2_LO, *binary32.EXP_COEFFICIENTS):
        assert f32(value) == value
    # LN2_HI has 9 significant bits, so k * LN2_HI is exact in binary32 for
    # every k the sequence uses (|k| <= 150).
    assert Fraction(binary32.LN2_HI).numerator.bit_length() <= 9
    for k in range(-151, 152):
        assert f32(k * binary32.LN2_HI) == k * binary32.LN2_HI


def _exp_limit_bits() -> int:
    bits = _bits(88.7)
    while True:
        try:
            binary32.exp_f32(_from_bits(bits + 1))
        except OverflowError:
            return bits
        bits += 1


def test_exp_follows_pythons_exceptions_and_specials_in_binary32():
    exp = binary32.exp_f32
    assert math.isnan(exp(math.nan))
    assert exp(math.inf) == math.inf and exp(-math.inf) == 0.0
    assert exp(0.0) == exp(-0.0) == exp(_from_bits(1)) == 1.0
    assert exp(-104.0) == exp(-1e30) == exp(_from_bits(0xFF7FFFFF)) == 0.0
    # The smallest result is the smallest subnormal.
    assert exp(binary32.f32(-103.2789)) == 2.0 ** -149
    limit = _from_bits(_exp_limit_bits())
    assert 88.722 < limit < 88.723 and exp(limit) < math.inf
    for overflowing in (_from_bits(_bits(limit) + 1), 89.0, 89.5, 1e30):
        with pytest.raises(OverflowError) as raised:
            exp(overflowing)
        assert str(raised.value) == "math range error"
    # CPython's own message for the same error in binary64.
    with pytest.raises(OverflowError, match="^math range error$"):
        math.exp(1000.0)


# The largest error of exp_f32 against math.exp, in binary32 steps, over all
# 2,239,849,421 binary32 operands whose result is finite and nonzero, and the
# operands where it occurs. The measurement is recorded in the design
# document; a change to the sequence must measure again.
EXP_WORST_NORMAL = (59.26490020751953, 0.7943)
EXP_WORST_SUBNORMAL = (-87.67211151123047, 0.8019)


def test_exp_error_against_math_exp_stays_within_the_measured_maximum():
    for x, error in (EXP_WORST_NORMAL, EXP_WORST_SUBNORMAL):
        assert binary32.exp_error_ulps(x) == pytest.approx(error, abs=1e-4), x
    assert binary32.exp_f32(EXP_WORST_NORMAL[0]) >= 2.0 ** -126
    assert binary32.exp_f32(EXP_WORST_SUBNORMAL[0]) < 2.0 ** -126
    # A stride through the operands of each sign, and random operands near 0
    # and among the subnormal results, stay within the measured maxima.
    limit = _exp_limit_bits()
    operands = [_from_bits(bits) for bits in range(1, limit, 20011)]
    operands += [_from_bits(bits) for bits in range(0x80000001, _bits(-103.0), 20021)]
    generator = random.Random(20261205)
    operands += [binary32.f32(generator.uniform(-1.0, 1.0)) for _ in range(20000)]
    operands += [binary32.f32(generator.uniform(-103.0, -87.0)) for _ in range(20000)]
    for x in operands:
        y = binary32.exp_f32(x)
        if y == 0.0:
            continue
        bound = EXP_WORST_NORMAL[1] if y >= 2.0 ** -126 else EXP_WORST_SUBNORMAL[1]
        assert binary32.exp_error_ulps(x) < bound + 1e-4, x


def _is_rounded_root(x: float, root: float) -> bool:
    """Whether ``root`` is sqrt(x) correctly rounded, decided exactly."""
    step = Fraction(binary32.ulp_f32(root))
    power_of_two = root == 2.0 ** (math.frexp(root)[1] - 1)
    below = Fraction(root) - (step / 4 if power_of_two else step / 2)
    above = Fraction(root) + step / 2
    return below * below < Fraction(x) < above * above


def test_sqrt_is_correctly_rounded_and_raises_pythons_value_error():
    generator = random.Random(11)
    patterns = [1, 2, 3, 0x7FFFFF, 0x800000, 0x800001, 0x7F7FFFFF, _bits(2.0), _bits(4.0)]
    patterns += [generator.randrange(1, 0x7F800000) for _ in range(3000)]
    for bits in patterns:
        x = _from_bits(bits)
        assert _is_rounded_root(x, binary32.sqrt_f32(x)), hex(bits)
    # The checker rejects a neighbour.
    assert not _is_rounded_root(2.0, _from_bits(_bits(math.sqrt(2.0)) + 1))
    root = binary32.sqrt_f32(-0.0)
    assert root == 0.0 and math.copysign(1.0, root) < 0
    assert binary32.sqrt_f32(math.inf) == math.inf and math.isnan(binary32.sqrt_f32(-math.nan))
    for negative in (-1.0, -math.inf, _from_bits(0x80000001)):
        with pytest.raises(ValueError) as ours:
            binary32.sqrt_f32(negative)
        with pytest.raises(ValueError) as cpython:
            math.sqrt(negative)
        assert str(ours.value) == str(cpython.value) == (
            f"expected a nonnegative input, got {negative!r}"
        )


# --- lowering and Metal ----------------------------------------------------


def test_math_calls_convert_their_operand_to_binary32_and_can_raise():
    assert _value("out[0] = math.sqrt(x)") == {
        "kind": "checked_unary", "op": "sqrt", "dtype": "f32", "value": _name("x"), "site": 1,
    }
    assert _value("out[0] = math.exp(n)") == {
        "kind": "checked_unary", "op": "exp", "dtype": "f32",
        "value": {"kind": "convert", "to": "f32", "from": "i32", "value": _name("n")},
        "site": 1,
    }
    nested = _value("out[0] = math.exp(math.sqrt(m) * 0.5)")
    assert nested["op"] == "exp" and nested["site"] == 2
    assert nested["value"]["left"]["op"] == "sqrt" and nested["value"]["left"]["site"] == 1
    assert _value("out[0] = math.sqrt(n > 0)")["value"]["from"] == "bool"


def test_square_root_keeps_its_operand_for_the_message():
    metal = lower_function_to_metal(_kernel("out[0] = math.sqrt(x)"))
    assert "uint pcc_operand = 0u;" in metal
    assert "pcc_rt::sqrt_f32(x, 16u, pcc_fault, pcc_operand)" in metal
    assert "pcc_rt::report(pcc_status, gid, pcc_fault, pcc_operand); return; }" in metal
    # The exponential's error names no operand: no operand word.
    metal = lower_function_to_metal(_kernel("out[0] = math.exp(n)"))
    assert "pcc_operand" not in metal
    assert "pcc_rt::exp_f32(((float)(n)), 16u, pcc_fault)" in metal
    assert "pcc_rt::report(pcc_status, gid, pcc_fault); return; }" in metal
    # Metal's own sqrt is not correctly rounded; only precise::sqrt is used.
    code = "\n".join(
        line.split("//")[0] for line in metal_finalize.PYTHON_RUNTIME_MSL.splitlines()
    )
    assert "precise::sqrt(" in code and " sqrt(" not in code
    runtime = metal_finalize.PYTHON_RUNTIME_MSL
    for constant in (binary32.LOG2E, binary32.LN2_LO, *binary32.EXP_COEFFICIENTS):
        assert repr(constant) + "f" in runtime


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("out[0] = math.log(x)", r"GPU math.log\(\) is not supported"),
        ("out[0] = math.sqrt(x, x)", r"math.sqrt\(\) takes one positional argument"),
        ("out[0] = math.exp(x=x)", r"math.exp\(\) takes one positional argument"),
        ("math = 2.0\nout[0] = math.sqrt(x)", "unsupported GPU expression"),
    ],
)
def test_other_math_calls_are_refused(body, message):
    with pytest.raises(GpuKernelError, match=message):
        lower_function_to_kernel_ir(_kernel(body))


def test_a_kernel_calling_math_needs_the_modules_import(tmp_path):
    kernel = (
        "@gpu.kernel\ndef k(out: gpu.ptr_f32, x: gpu.f32):\n"
        "    out[0] = math.sqrt(x)\n"
    )
    source = "from pcc import gpu\n\n" + kernel
    with pytest.raises(GpuKernelError, match="no top-level 'import math'"):
        prepare_gpu_kernels_for_source(
            source, "k.py", backend="metal", artifact_dir=tmp_path / "a",
        )
    host, artifacts = prepare_gpu_kernels_for_source(
        "import math\n" + source, "k.py", backend="metal", artifact_dir=tmp_path / "b",
    )
    assert [artifact.name for artifact in artifacts] == ["k"]
    assert "import math\n" in host


def _module(*body: KernelOp) -> KernelModule:
    params = (
        BufferParam("out", ScalarType.F32, rank=1),
        ScalarParam("x", ScalarType.F32),
        ScalarParam("n", ScalarType.I32),
        ScalarParam("count", ScalarType.U32),
        BufferParam("status", ScalarType.U32, rank=1),
    )
    return KernelModule(
        "math", funcs=(KernelFunc("math", params=params, body=body, grid=(1,), threads=256),),
    )


_GUARD = KernelOp("launch_guard", ("count",))
_SCOPE = KernelOp("fault_scope", ("status",))
_ROOT = {"kind": "checked_unary", "op": "sqrt", "dtype": "f32", "value": _name("x"), "site": 1}


def _store(value: dict, name: str = "x") -> KernelOp:
    return KernelOp(
        "indexed_store", ("out", name),
        {"index": {"kind": "literal", "value": 0}, "value": value},
    )


def test_validator_checks_math_records():
    validate_kernel(_module(_GUARD, _SCOPE, _store(_ROOT)))
    validate_kernel(_module(_GUARD, _SCOPE, _store(dict(_ROOT, op="exp"))))
    with pytest.raises(KernelIRError, match="can raise but no fault_scope precedes it"):
        validate_kernel(_module(_GUARD, _store(_ROOT)))
    with pytest.raises(KernelIRError, match="unsupported checked_unary 'sqrt' on 'i32'"):
        validate_kernel(
            _module(_GUARD, _SCOPE, _store(dict(_ROOT, dtype="i32", value=_name("n")), "n"))
        )
    with pytest.raises(KernelIRError, match="unsupported checked_unary 'log' on 'f32'"):
        validate_kernel(_module(_GUARD, _SCOPE, _store(dict(_ROOT, op="log"))))


# --- the host's status decoding --------------------------------------------


def _emitted(name: str, source: str):
    namespace: dict = {}
    exec(compile(source, f"<{name}>", "exec"), namespace)
    return namespace[name]


def test_emitted_widening_equals_binary32_to_binary64():
    widen = _emitted("_pcc_gpu_f64_bits_of_f32", gpu_host_launch.F32_WIDEN_SOURCE)
    patterns = [0, 0x80000000, 0x7F800000, 0xFF800000, 0x7FC00000, 0xFFC12345, 0x7F800001,
                0x7F7FFFFF, 0x00800000, 0x807FFFFF]
    patterns += list(range(1, 4096)) + [0x80000000 | bits for bits in range(1, 4096)]
    patterns += [1 << shift for shift in range(32)]
    generator = random.Random(20261205)
    patterns += [generator.getrandbits(32) for _ in range(20000)]
    for bits in patterns:
        wide = struct.unpack("<Q", struct.pack("<d", _from_bits(bits)))[0]
        if bits & 0x7F800000 == 0x7F800000 and bits & 0x7FFFFF:
            # A NaN keeps its sign and payload; struct's conversion may set
            # the quiet bit.
            assert widen(bits) | (1 << 51) == wide | (1 << 51), hex(bits)
        else:
            assert widen(bits) == wide, hex(bits)


def _sqrt_launch():
    source = "@gpu.kernel\ndef k(out: gpu.ptr_f32, x: gpu.f32):\n    out[0] = math.sqrt(x)\n"
    return lower_function_to_launch(ast.parse(source).body[0])


def _host_helpers(launches: list[dict]) -> tuple[dict, list[tuple[int, bytes]]]:
    """The run helpers executed as CPython over a fake device: each launch
    returns the next status in ``launches`` and records its count."""
    prelude = ast.parse(gpu_host_launch.render_launch_prelude([_sqrt_launch()]))
    wanted = {
        "_pcc_gpu_word", "_pcc_gpu_word_bytes", "_pcc_gpu_u32_bytes",
        "_pcc_gpu_check_status", "_pcc_gpu_status", "_pcc_gpu_run",
    }
    nodes = [n for n in prelude.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    assert {n.name for n in nodes} == wanted
    calls: list[tuple[int, bytes]] = []
    widen = _emitted("_pcc_gpu_f64_bits_of_f32", gpu_host_launch.F32_WIDEN_SOURCE)
    pending = list(launches)

    def launch(source, entry, kinds, indexes, payloads, readbacks, threads, count):
        calls.append((count, bytes(payloads[2])))
        status = pending.pop(0)
        return [b"out", struct.pack("<II", status["key"], status.get("operand", 0))]

    namespace = {
        "_pcc_gpu_launch": launch,
        "_pcc_gpu_f32_value": lambda bits: struct.unpack(
            "<d", struct.pack("<Q", widen(bits)))[0],
    }
    exec(compile(ast.Module(nodes, []), "<prelude>", "exec"), namespace)
    return namespace, calls


_SQRT = metal_finalize.FAULT_SQRT_DOMAIN


def _run(namespace, count: int = 64):
    payloads = [b"", b"", struct.pack("<I", count), b""]
    return namespace["_pcc_gpu_run"](
        b"", b"", [], [], payloads, [], 256, count, 2, 1,
    )


def test_an_operand_error_is_reported_from_a_launch_up_to_its_thread():
    # The first launch's operand word is whichever failing thread wrote last;
    # the launch up to thread 5 makes thread 5 the only failing thread.
    namespace, calls = _host_helpers([
        {"key": (5 << 4) | _SQRT, "operand": _bits(-2.0)},
        {"key": (5 << 4) | _SQRT, "operand": _bits(-0.1)},
    ])
    with pytest.raises(ValueError) as raised:
        _run(namespace)
    assert str(raised.value) == f"expected a nonnegative input, got {binary32.f32(-0.1)!r}"
    assert calls == [(64, struct.pack("<I", 64)), (6, struct.pack("<I", 6))]
    # A lower thread failing in the repeated launch is repeated again.
    namespace, calls = _host_helpers([
        {"key": (40 << 4) | _SQRT}, {"key": (2 << 4) | _SQRT},
        {"key": (2 << 4) | _SQRT, "operand": _bits(-math.inf)},
    ])
    with pytest.raises(ValueError, match="got -inf$"):
        _run(namespace)
    assert [count for count, _ in calls] == [64, 41, 3]


def test_other_outcomes_need_one_launch():
    cases = [
        ({"key": 0xFFFFFFFF}, None),
        ({"key": (5 << 4) | metal_finalize.FAULT_ZERO_DIVISION}, ZeroDivisionError),
        ({"key": (5 << 4) | metal_finalize.FAULT_MATH_RANGE}, OverflowError),
        # The last thread fails alone: its operand is already exact.
        ({"key": (63 << 4) | _SQRT, "operand": _bits(-3.0)}, ValueError),
    ]
    for status, error in cases:
        namespace, calls = _host_helpers([status])
        if error is None:
            assert _run(namespace)[0] == b"out"
        else:
            with pytest.raises(error) as raised:
                _run(namespace)
            if error is OverflowError:
                assert str(raised.value) == "math range error"
            if error is ValueError:
                assert str(raised.value) == "expected a nonnegative input, got -3.0"
        assert [count for count, _ in calls] == [64]


def test_a_failure_that_does_not_recur_is_an_error():
    namespace, calls = _host_helpers([{"key": (9 << 4) | _SQRT}, {"key": 0xFFFFFFFF}])
    with pytest.raises(RuntimeError, match="thread 9 did not raise again"):
        _run(namespace)
    assert [count for count, _ in calls] == [64, 10]


def test_the_status_buffer_has_room_for_the_operand():
    prelude = gpu_host_launch.render_launch_prelude([_sqrt_launch()])
    assert repr(b"\xff\xff\xff\xff\x00\x00\x00\x00") in prelude
    assert f"(word & 15) in ({_SQRT},)" in prelude
    assert "load_f64(cell, 0)" in prelude
