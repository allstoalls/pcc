"""IR operations on wasm64 against their definition, computed here in Python.

References: LLVM Language Reference for the operations, WebAssembly Core 3.0,
4.3 (numerics) for what the engine does. Every value travels as i64 so that no
bit of a narrow result can hide.
"""

import math
import random
import struct

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.wasm64_link import link_wasm64
from tests.wasm64_host import UNAVAILABLE, call_exports

pytestmark = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)

TARGET = "wasm64-unknown-unknown"
WORD = 1 << 64


def signed(value, width):
    value &= (1 << width) - 1
    return value - (1 << width) if value >> (width - 1) else value


def truncated(a, b):
    """C's division, which rounds toward zero."""
    quotient = abs(a) // abs(b)
    return -quotient if (a < 0) != (b < 0) else quotient


def clamp(value, low, high):
    return max(low, min(high, value))


def binary_cases(w):
    mask = (1 << w) - 1

    def s(value):
        return signed(value, w)

    low, high = -(1 << (w - 1)), (1 << (w - 1)) - 1
    plain = {
        "add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
        "and": lambda a, b: a & b, "or": lambda a, b: a | b, "xor": lambda a, b: a ^ b,
        "shl": lambda a, b: a << (b % w), "lshr": lambda a, b: a >> (b % w), "ashr": lambda a, b: s(a) >> (b % w),
        "udiv": lambda a, b: a // (b or 1), "urem": lambda a, b: a % (b or 1),
        "sdiv": lambda a, b: truncated(s(a), s(b) or 1),
        "srem": lambda a, b: s(a) - truncated(s(a), s(b) or 1) * (s(b) or 1),
    }
    calls = {
        "smax": lambda a, b: max(s(a), s(b)), "smin": lambda a, b: min(s(a), s(b)),
        "umax": max, "umin": min,
        "sadd.sat": lambda a, b: clamp(s(a) + s(b), low, high), "ssub.sat": lambda a, b: clamp(s(a) - s(b), low, high),
        "uadd.sat": lambda a, b: clamp(a + b, 0, mask), "usub.sat": lambda a, b: clamp(a - b, 0, mask),
    }
    overflows = {
        "sadd": lambda a, b: low <= s(a) + s(b) <= high, "ssub": lambda a, b: low <= s(a) - s(b) <= high,
        "smul": lambda a, b: low <= s(a) * s(b) <= high, "uadd": lambda a, b: a + b <= mask,
        "usub": lambda a, b: a >= b, "umul": lambda a, b: a * b <= mask,
    }
    compares = {
        "eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "ult": lambda a, b: a < b, "ule": lambda a, b: a <= b,
        "ugt": lambda a, b: a > b, "uge": lambda a, b: a >= b, "slt": lambda a, b: s(a) < s(b),
        "sle": lambda a, b: s(a) <= s(b), "sgt": lambda a, b: s(a) > s(b), "sge": lambda a, b: s(a) >= s(b),
    }
    if w == 128:
        # self_backend_wide_int.py splits these for every target; it has no such calls.
        calls, overflows = {}, {}
    for name, work in plain.items():
        lines = []
        second = "%b"
        if name in ("shl", "lshr", "ashr"):
            lines.append(f"  %n = and i{w} %b, {w - 1}")
            second = "%n"
        elif "div" in name or "rem" in name:
            lines += [f"  %z = icmp eq i{w} %b, 0", f"  %n = select i1 %z, i{w} 1, i{w} %b"]
            second = "%n"
        yield name, lines + [f"  %r = {name} i{w} %a, {second}"], w, work, None
    for name, work in calls.items():
        yield name, [f"  %r = call i{w} @llvm.{name}.i{w}(i{w} %a, i{w} %b)"], w, work, f"i{w} @llvm.{name}.i{w}(i{w}, i{w})"
    for name, fits in overflows.items():
        pair = f"{{ i{w}, i1 }}"
        yield name + ".overflow", [
            f"  %p = call {pair} @llvm.{name}.with.overflow.i{w}(i{w} %a, i{w} %b)", f"  %r = extractvalue {pair} %p, 1",
        ], 1, (lambda a, b, fits=fits: not fits(a, b)), f"{pair} @llvm.{name}.with.overflow.i{w}(i{w}, i{w})"
    for name, work in compares.items():
        yield "icmp " + name, [f"  %r = icmp {name} i{w} %a, %b"], 1, work, None


def unary_cases(w):
    def reverse(value):
        return int.from_bytes(value.to_bytes(w // 8, "little"), "big")

    def leading(value):
        return w - value.bit_length()

    yield "ctpop", lambda a: a.bit_count(), ""
    yield "ctlz", leading, ", i1 false"
    yield "cttz", lambda a: (a & -a).bit_length() - 1 if a else w, ", i1 false"
    yield "abs", lambda a: abs(signed(a, w)), ", i1 false"
    if w >= 16:
        yield "bswap", reverse, ""


def function(name, w, lines, result, parameters="ab"):
    """A function of i64 values around code on iw ones; i128 joins two of them."""
    out = ["define i64 @" + name + "(" + ", ".join(f"i64 %{p}{half}" for p in parameters for half in "lh") + ") {"]
    for p in parameters:
        if w == 128:
            out += [f"  %{p}x = zext i64 %{p}l to i128", f"  %{p}y = zext i64 %{p}h to i128",
                    f"  %{p}z = shl i128 %{p}y, 64", f"  %{p} = or i128 %{p}x, %{p}z"]
        elif w == 64:
            out.append(f"  %{p} = add i64 %{p}l, 0")
        else:
            out.append(f"  %{p} = trunc i64 %{p}l to i{w}")
    out += lines
    if result == 128:
        # Both halves have to be right; the odd factor keeps them apart.
        out += ["  %lo = trunc i128 %r to i64", "  %hs = lshr i128 %r, 64", "  %hi = trunc i128 %hs to i64",
                "  %hm = mul i64 %hi, 1000003", "  %o = add i64 %lo, %hm"]
    elif result == 64:
        out.append("  %o = add i64 %r, 0")
    else:
        out.append(f"  %o = zext i{result} %r to i64")
    return out + ["  ret i64 %o", "}"]


def folded(value, result):
    value = int(value) & ((1 << result) - 1)
    return (value % WORD + (value >> 64) * 1000003) % WORD if result == 128 else value


def operands(source, w):
    edges = [0, 1, 2, (1 << w) - 1, 1 << (w - 1), (1 << (w - 1)) - 1, w - 1, w // 2]
    pairs = [(a, b) for a in edges[:6] for b in edges]
    for _ in range(40):
        pairs.append((source.getrandbits(source.randrange(1, w + 1)), source.getrandbits(source.randrange(1, w + 1))))
    return pairs


def run_checks(functions, declarations, checks, tmp_path):
    text = [f'target triple = "{TARGET}"', *("declare " + line for line in sorted(set(declarations)))]
    for lines in functions:
        text += lines
    module = link_wasm64([("test", emit_owned_object("\n".join(text) + "\n", TARGET))],
                         sorted({name for name, _, _, _ in checks}))
    answers = call_exports(module, [(name, values) for name, values, _, _ in checks], tmp_path)
    wrong = [(label, values, answer, wanted) for (_, values, wanted, label), answer in zip(checks, answers)
             if isinstance(answer, str) or answer % WORD != wanted]
    assert not wrong, f"{len(wrong)} of {len(checks)}: {wrong[:12]}"


@pytest.mark.parametrize("width", [8, 16, 32, 64, 128])
def test_integer_operations(width, tmp_path):
    source = random.Random(width)
    functions, declarations, checks = [], [], []
    pairs = operands(source, width)
    for number, (label, lines, result, work, declaration) in enumerate(binary_cases(width)):
        functions.append(function(f"b{number}", width, lines, result))
        if declaration:
            declarations.append(declaration)
        for a, b in pairs:
            if label == "sdiv" and signed(a, width) == -(1 << (width - 1)) and signed(b, width) == -1:
                continue  # Undefined in the IR; i32.div_s and i64.div_s trap.
            checks.append((f"b{number}", [a % WORD, a >> 64, b % WORD, b >> 64], folded(work(a, b), result), label))
    for number, (label, work, tail) in enumerate(unary_cases(width) if width < 128 else ()):
        functions.append(function(f"u{number}", width, [
            f"  %r = call i{width} @llvm.{label}.i{width}(i{width} %a{tail})"], width, "a"))
        declarations.append(f"i{width} @llvm.{label}.i{width}(i{width}" + (", i1)" if tail else ")"))
        for a, _ in pairs:
            checks.append((f"u{number}", [a % WORD, a >> 64], folded(work(a), width), label))
    run_checks(functions, declarations, checks, tmp_path)


@pytest.mark.parametrize("width", [8, 16, 32, 64])
def test_funnel_shifts(width, tmp_path):
    source = random.Random(width)
    functions, declarations, checks = [], [], []
    for number, name in enumerate(("fshl", "fshr")):
        functions.append(function(f"f{number}", width, [
            f"  %r = call i{width} @llvm.{name}.i{width}(i{width} %a, i{width} %b, i{width} %c)"], width, "abc"))
        declarations.append(f"i{width} @llvm.{name}.i{width}(i{width}, i{width}, i{width})")
        for a, b in operands(source, width):
            for count in (0, 1, width - 1, width, source.randrange(1 << min(width, 16))):
                joined, by = a << width | b, count % width
                value = joined << by >> width if name == "fshl" else joined >> by
                checks.append((f"f{number}", [a, 0, b, 0, count % (1 << width), 0], folded(value, width), name))
    run_checks(functions, declarations, checks, tmp_path)


def bits(value):
    return struct.unpack("<Q", struct.pack("<d", value))[0]


FLOATS = [0.0, -0.0, 1.0, -1.0, 0.5, 1.5, 2.5, -2.5, 1e300, -1e-300, 5e-324, math.inf, -math.inf, 3.7, -3.7,
          2.0**31, 2.0**53 + 2, 1e18, math.nan]


def ieee_divide(a, b):
    if math.isnan(a) or math.isnan(b) or a == b == 0 or math.isinf(a) and math.isinf(b):
        return math.nan
    if b == 0:
        return math.copysign(math.inf, a) * math.copysign(1, b)
    return a / b


def guarded(work):
    """The IEEE answer where Python raises, which is always an invalid operation."""
    def run(*values):
        try:
            return work(*values)
        except (ValueError, OverflowError):
            return math.nan if any(map(math.isnan, values)) or not any(map(math.isinf, values)) else values[0]
    return run


def test_double_operations(tmp_path):
    binary = {
        "fadd": lambda a, b: a + b, "fsub": lambda a, b: a - b, "fmul": lambda a, b: a * b, "fdiv": ieee_divide,
    }
    functions, checks, declarations = [], [], []

    def add(name, lines, count, work, result="bits"):
        names = "ab"[:count]
        body = ["define i64 @" + name + "(" + ", ".join(f"i64 %{p}i" for p in names) + ") {"]
        body += [f"  %{p} = bitcast i64 %{p}i to double" for p in names] + lines
        if result == "bits":
            # Which NaN an operation returns is open, so every NaN counts as one.
            body += ["  %nan = fcmp uno double %r, %r", "  %raw = bitcast double %r to i64",
                     f"  %o = select i1 %nan, i64 {bits(math.nan)}, i64 %raw"]
        functions.append(body + ["  ret i64 %o", "}"])
        for a in FLOATS:
            for b in FLOATS if count == 2 else (0.0,):
                wanted = work(a, b) if count == 2 else work(a)
                if result == "bits":
                    wanted = bits(math.nan if math.isnan(wanted) else wanted)
                checks.append((name, [bits(a), bits(b)][:count], int(wanted) % WORD, f"{name}({a}, {b})"))

    for name, work in binary.items():
        add(name, [f"  %r = {name} double %a, %b"], 2, work)
    for name, work in {
        "llvm.fabs.f64": abs, "llvm.sqrt.f64": lambda a: math.sqrt(a) if a >= 0 else math.nan,
        "llvm.floor.f64": guarded(lambda a: math.copysign(math.floor(a), a)),
        "llvm.ceil.f64": guarded(lambda a: math.copysign(math.ceil(a), a)),
        "llvm.trunc.f64": guarded(lambda a: math.copysign(math.trunc(a), a)),
        "llvm.rint.f64": guarded(lambda a: math.copysign(round(a), a)),
        "llvm.roundeven.f64": guarded(lambda a: math.copysign(round(a), a)),
    }.items():
        declarations.append(f"double @{name}(double)")
        add(name.replace(".", "_"), [f"  %r = call double @{name}(double %a)"], 1, work)
    for name, work in {
        "llvm.copysign.f64": math.copysign,
        "llvm.minnum.f64": lambda a, b: b if math.isnan(a) else a if math.isnan(b) else min(a, b),
        "llvm.maxnum.f64": lambda a, b: b if math.isnan(a) else a if math.isnan(b) else max(a, b),
    }.items():
        declarations.append(f"double @{name}(double, double)")
        # The sign of the zero that minnum(0.0, -0.0) returns is open.
        lines = [f"  %r = call double @{name}(double %a, double %b)"]
        if "num" in name:
            lines = [f"  %v = call double @{name}(double %a, double %b)", "  %r = fadd double %v, 0.0"]
            work = (lambda a, b, work=work: work(a, b) + 0.0)
        add(name.replace(".", "_"), lines, 2, work)
    for name, work in {
        "oeq": lambda a, b: a == b, "one": lambda a, b: a < b or a > b, "olt": lambda a, b: a < b,
        "ole": lambda a, b: a <= b, "ogt": lambda a, b: a > b, "oge": lambda a, b: a >= b,
        "ueq": lambda a, b: not (a < b or a > b), "une": lambda a, b: a != b, "ult": lambda a, b: not a >= b,
        "ule": lambda a, b: not a > b, "ugt": lambda a, b: not a <= b, "uge": lambda a, b: not a < b,
        "ord": lambda a, b: a == a and b == b, "uno": lambda a, b: a != a or b != b,
    }.items():
        add("fcmp_" + name, [f"  %c = fcmp {name} double %a, %b", "  %o = zext i1 %c to i64"], 2, work, "integer")
    for width in (32, 64):
        low, high = -(1 << (width - 1)), (1 << (width - 1)) - 1
        for sign, least, most in (("s", low, high), ("u", 0, (1 << width) - 1)):
            def work(a, least=least, most=most, width=width):
                if math.isnan(a):
                    return 0
                value = most if a == math.inf else least if a == -math.inf else clamp(math.trunc(a), least, most)
                return value & ((1 << width) - 1)
            name = f"llvm.fpto{sign}i.sat.i{width}.f64"
            declarations.append(f"i{width} @{name}(double)")
            tail = "  %o = zext i32 %r to i64" if width == 32 else "  %o = add i64 %r, 0"
            add(name.replace(".", "_"), [f"  %r = call i{width} @{name}(double %a)", tail], 1, work, "integer")
    run_checks(functions, declarations, checks, tmp_path)


def test_integers_become_the_nearest_double(tmp_path):
    source = random.Random(9)
    functions, checks = [], []
    for number, (op, w) in enumerate((op, w) for op in ("sitofp", "uitofp") for w in (8, 16, 32, 64)):
        functions.append(function(f"c{number}", w, [f"  %d = {op} i{w} %a to double", "  %r = bitcast double %d to i64"], 64, "a"))
        for a, _ in operands(source, w):
            value = signed(a, w) if op == "sitofp" else a
            checks.append((f"c{number}", [a, 0], bits(float(value)), f"{op} i{w} {a}"))
    run_checks(functions, [], checks, tmp_path)
