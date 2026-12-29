"""Floating numbers and records in typed x64 MIR, run against the same computations in Python."""
import math
import re
import struct

import pytest

from pcc.backend import self_backend_x86_64_linux as x64
from pcc.backend.self_backend_x86_mir import build_x86_mir
from tests.python.test_x86_typed_mir import NATIVE_LINUX_X86_64, TRIPLE, _prepare

NAN = math.nan
NUMBERS = (0.0, -0.0, 1.0, -1.5, 2.25, 1e300, -1e300, 5e-324, math.inf, -math.inf, NAN)
SMALL = (0.0, -0.0, 1.0, -1.5, 2.25, 3e38, -1e-45, math.inf, -math.inf, NAN)
PREDICATES = {
    "oeq": lambda a, b: a == b, "one": lambda a, b: a < b or a > b, "olt": lambda a, b: a < b,
    "ole": lambda a, b: a <= b, "ogt": lambda a, b: a > b, "oge": lambda a, b: a >= b,
    "ord": lambda a, b: a == a and b == b, "uno": lambda a, b: a != a or b != b,
    "ueq": lambda a, b: not (a < b or a > b), "une": lambda a, b: a != b, "ult": lambda a, b: not a >= b,
    "ule": lambda a, b: not a > b, "ugt": lambda a, b: not a <= b, "uge": lambda a, b: not a < b,
}


def _bits(value, width=64):
    number = struct.unpack("<q" if width == 64 else "<i", struct.pack("<d" if width == 64 else "<f", value))[0]
    return number


def _rounded(value, width):
    if width == 64:
        return value
    try:
        return struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError:
        return math.copysign(math.inf, value)


def _computed(op, a, b, width):
    if op == "fdiv" and b == 0.0:
        answer = NAN if a == 0.0 or a != a else math.copysign(math.inf, a) * math.copysign(1.0, b)
    else:
        try:
            answer = {"fadd": a + b, "fsub": a - b, "fmul": a * b}[op] if op != "fdiv" else a / b
        except OverflowError:
            raise AssertionError("no such case") from None
    return _rounded(answer, width)


def _run(functions, cases, tmp_path, monkeypatch, typed, declared=""):
    """Call each function with the arguments of its cases and compare the i64 it gives."""
    from tests.c.test_self_backend_x86_64_aggregate_stores import _run_owned_program

    lines = ["  %s0 = add i64 0, 0"]
    for index, (name, arguments, expected) in enumerate(cases, 1):
        passed = ", ".join(f"{ty} {value}" for ty, value in arguments)
        lines.append(f"  %r{index} = call i64 @{name}({passed})")
        lines.append(f"  %x{index} = icmp ne i64 %r{index}, {expected}")
        lines.append(f"  %s{index} = select i1 %x{index}, i64 {index % 250 + 1}, i64 %s{index - 1}")
    program = (TRIPLE + declared + functions + "define i32 @main() {\nentry:\n" + "\n".join(lines)
               + f"\n  %status = trunc i64 %s{len(cases)} to i32\n  ret i32 %status\n}}\n")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", typed)
    _run_owned_program(program, tmp_path)


def _admitted(text, name):
    """Whether the typed route takes the function ``name``."""
    before, _separator, rest = text.partition(f"@{name}(")
    head = before[before.rindex("define "):]
    func, plan = _prepare(TRIPLE + "".join(line + "\n" for line in text.splitlines() if line.startswith("declare "))
                          + head + f"@{name}(" + rest.split("\n}\n", 1)[0] + "\n}\n")
    return build_x86_mir(func, plan) is not None


def _number_functions(width):
    ty, word = ("double", "i64") if width == 64 else ("float", "i32")
    low = f"  %a = bitcast {word} %p to {ty}\n  %b = bitcast {word} %q to {ty}\n"
    wide = "  %out = add i64 %raw, 0\n" if width == 64 else "  %out = sext i32 %raw to i64\n"
    text = ""
    for op in ("fadd", "fsub", "fmul", "fdiv"):
        text += (f"define i64 @{op}{width}({word} %p, {word} %q) {{\nentry:\n{low}  %r = {op} {ty} %a, %b\n"
                 f"  %raw = bitcast {ty} %r to {word}\n{wide}  ret i64 %out\n}}\n")
    for op in PREDICATES:
        text += (f"define i64 @{op}{width}({word} %p, {word} %q) {{\nentry:\n{low}  %c = fcmp {op} {ty} %a, %b\n"
                 f"  %first = zext i1 %c to i64\n  %d = fcmp {op} {ty} %a, %b\n"
                 "  %second = select i1 %d, i64 2, i64 0\n"
                 f"  %some = or i64 %first, %second\n  %e = fcmp {op} {ty} %a, %b\n"
                 "  br i1 %e, label %yes, label %no\nyes:\n  %all = or i64 %some, 4\n  ret i64 %all\n"
                 "no:\n  ret i64 %some\n}\n")
    text += (f"define i64 @fneg{width}({word} %p, {word} %q) {{\nentry:\n{low}  %r = fneg {ty} %a\n"
             f"  %raw = bitcast {ty} %r to {word}\n{wide}  ret i64 %out\n}}\n")
    for op, arguments in (("fabs", f"{ty} %a"), ("copysign", f"{ty} %a, {ty} %b"), ("sqrt", f"{ty} %a")):
        text += (f"define i64 @{op}{width}({word} %p, {word} %q) {{\nentry:\n{low}"
                 f"  %r = call {ty} @llvm.{op}.f{width}({arguments})\n"
                 f"  %raw = bitcast {ty} %r to {word}\n{wide}  ret i64 %out\n}}\n")
    declared = (f"declare {ty} @llvm.fabs.f{width}({ty})\ndeclare {ty} @llvm.sqrt.f{width}({ty})\n"
                f"declare {ty} @llvm.copysign.f{width}({ty}, {ty})\n")
    return declared, text


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("typed", ("1", "0"))
@pytest.mark.parametrize("width", (64, 32))
def test_numbers_are_computed_and_compared_as_python_does(monkeypatch, tmp_path, typed, width):
    declared, text = _number_functions(width)
    word = "i64" if width == 64 else "i32"
    values = NUMBERS if width == 64 else tuple(_rounded(value, 32) for value in SMALL)
    cases = []
    for a in values:
        for b in values:
            passed = ((word, _bits(a, width)), (word, _bits(b, width)))
            for op in ("fadd", "fsub", "fmul", "fdiv"):
                answer = _computed(op, a, b, width)
                if answer == answer:
                    # Which NaN an operation gives is the processor's choice.
                    cases.append((f"{op}{width}", passed, _bits(answer, width)))
            for op, holds in PREDICATES.items():
                cases.append((f"{op}{width}", passed, 7 if holds(a, b) else 0))
            cases.append((f"copysign{width}", passed, _bits(math.copysign(a, b), width)))
        passed = ((word, _bits(a, width)), (word, 0))
        cases.append((f"fneg{width}", passed, _bits(-a, width)))
        cases.append((f"fabs{width}", passed, _bits(math.fabs(a), width)))
        if a >= 0:
            cases.append((f"sqrt{width}", passed, _bits(_rounded(math.sqrt(a), width), width)))
    _run(text, cases, tmp_path, monkeypatch, typed, declared)
    assert all(_admitted(declared + text, f"{op}{width}")
               for op in (*PREDICATES, "fadd", "fsub", "fmul", "fdiv", "fneg", "fabs", "copysign", "sqrt"))


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("typed", ("1", "0"))
def test_numbers_are_converted_as_python_does(monkeypatch, tmp_path, typed):
    text, cases = "", []
    for source in (8, 16, 32, 64):
        for op in ("sitofp", "uitofp"):
            for width, ty, word in ((64, "double", "i64"), (32, "float", "i32")):
                name = f"{op}{source}to{width}"
                wide = "  %out = add i64 %raw, 0\n" if width == 64 else "  %out = sext i32 %raw to i64\n"
                text += (f"define i64 @{name}(i64 %p) {{\nentry:\n  %n = trunc i64 %p to i{source}\n" if source < 64 else
                         f"define i64 @{name}(i64 %p) {{\nentry:\n  %n = add i64 %p, 0\n")
                text += (f"  %r = {op} i{source} %n to {ty}\n  %raw = bitcast {ty} %r to {word}\n{wide}  ret i64 %out\n}}\n")
                for value in (0, 1, -1, 100, -100, 127, -128, 32767, 2147483647, -2147483648, 1 << 62, (1 << 63) - 1):
                    held = value & ((1 << source) - 1)
                    if op == "sitofp" and held >> (source - 1):
                        held -= 1 << source
                    if width == 32 and abs(held) >= 1 << 53:
                        continue  # Python would round twice.
                    cases.append((name, (("i64", value),), _bits(_rounded(float(held), width), width)))
    for width, ty, word in ((64, "double", "i64"), (32, "float", "i32")):
        for op, target in (("fptosi", 64), ("fptosi", 32), ("fptosi", 16), ("fptoui", 32), ("fptoui", 16), ("fptoui", 64)):
            name = f"{op}{width}to{target}"
            wide = "  %out = add i64 %n, 0\n" if target == 64 else f"  %out = zext i{target} %n to i64\n"
            text += (f"define i64 @{name}({word} %p) {{\nentry:\n  %a = bitcast {word} %p to {ty}\n"
                     f"  %n = {op} {ty} %a to i{target}\n{wide}  ret i64 %out\n}}\n")
            for value in (0.0, 1.0, 1.75, -1.75, -3.0, 12345.5, 30000.0, 2147483000.0, 4294966784.0):
                kept = int(value)
                if op == "fptosi" and -(1 << (target - 1)) <= kept < 1 << (target - 1) or op == "fptoui" and 0 <= kept < 1 << target:
                    cases.append((name, ((word, _bits(_rounded(value, width), width)),), int(_rounded(value, width)) & ((1 << target) - 1)
                                  if target < 64 else int(_rounded(value, width))))
    text += ("define i64 @wider(i32 %p) {\nentry:\n  %a = bitcast i32 %p to float\n  %b = fpext float %a to double\n"
             "  %raw = bitcast double %b to i64\n  ret i64 %raw\n}\n"
             "define i64 @narrower(i64 %p) {\nentry:\n  %a = bitcast i64 %p to double\n  %b = fptrunc double %a to float\n"
             "  %raw = bitcast float %b to i32\n  %out = sext i32 %raw to i64\n  ret i64 %out\n}\n")
    for value in (0.0, -0.0, 1.1, -2.5, 1e-40, 3e38, math.inf):
        cases.append(("wider", (("i32", _bits(_rounded(value, 32), 32)),), _bits(_rounded(value, 32))))
        cases.append(("narrower", (("i64", _bits(value)),), _bits(_rounded(value, 32), 32)))
    _run(text, cases, tmp_path, monkeypatch, typed)


PASSED = """define double @weigh(double %a, i64 %n, double %b, double %c, double %d, double %e, double %f, double %g, double %h, double %i, float %j) {
entry:
  %k = sitofp i64 %n to double
  %s0 = fmul double %a, %k
  %s1 = fsub double %s0, %b
  %s2 = fdiv double %s1, %c
  %s3 = fadd double %s2, %d
  %s4 = fsub double %s3, %e
  %s5 = fmul double %s4, %f
  %s6 = fadd double %s5, %g
  %s7 = fsub double %s6, %h
  %s8 = fmul double %s7, %i
  %w = fpext float %j to double
  %s9 = fadd double %s8, %w
  ret double %s9
}
define double @half(double %x) {
entry:
  %y = fmul double %x, 5.000000e-01
  ret double %y
}
define i64 @series(i64 %n, i64 %seed) {
entry:
  %a = bitcast i64 %seed to double
  %cell = alloca double
  store double 1.0, ptr %cell
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %j, %next ]
  %x = phi double [ %a, %entry ], [ %z, %next ]
  %total = phi double [ 0.0, %entry ], [ %sum, %next ]
  %half = call double @half(double %x)
  %old = load double, ptr %cell
  %big = fcmp ogt double %half, %old
  %most = select i1 %big, double %half, double %old
  store double %most, ptr %cell
  %y = fadd double %half, 0x3FF0000000000000
  %weighed = call double @weigh(double %y, i64 %i, double %x, double 3.0, double %half, double -0.0, double 2.0, double %most, double %total, double 1.5, float 2.5)
  %sum = fadd double %total, %weighed
  %z = fsub double %y, %total
  %j = add i64 %i, 1
  %more = icmp slt i64 %j, %n
  br i1 %more, label %next, label %done
next:
  br label %loop
done:
  %raw = bitcast double %sum to i64
  ret i64 %raw
}
"""


def _series(count, x):
    total, most = 0.0, 1.0
    for index in range(count):
        half = x * 0.5
        most = half if half > most else most
        y = half + 1.0
        total_before = total
        total = total_before + ((((y * index - x) / 3.0 + half - -0.0) * 2.0 + most - total_before) * 1.5 + 2.5)
        x = y - total_before
    return total


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("typed", ["1", "0"])
def test_a_number_without_a_register_is_converted_where_it_is(monkeypatch, tmp_path, typed):
    # All of the numbers are live until the last line, more than registers.
    count = 20
    whole = "".join(f"  %n{i} = mul i64 %p, {i + 3}\n" for i in range(count))
    whole += "".join(f"  %d{i} = sitofp i64 %n{i} to double\n" for i in range(count))
    whole += "  %s0 = fadd double %d0, 0.0\n  %t0 = add i64 %n0, 0\n"
    whole += "".join(f"  %s{i} = fadd double %s{i - 1}, %d{i}\n  %t{i} = xor i64 %t{i - 1}, %n{i}\n" for i in range(1, count))
    real = "".join(f"  %d{i} = fmul double %p, {i + 3}.0\n" for i in range(count))
    real += "".join(f"  %n{i} = fptosi double %d{i} to i64\n" for i in range(count))
    real += "  %s0 = fadd double %d0, 0.0\n  %t0 = add i64 %n0, 0\n"
    real += "".join(f"  %s{i} = fadd double %s{i - 1}, %d{i}\n  %t{i} = xor i64 %t{i - 1}, %n{i}\n" for i in range(1, count))
    end = f"  %raw = bitcast double %s{count - 1} to i64\n  %out = xor i64 %raw, %t{count - 1}\n  ret i64 %out\n}}\n"
    text = ("define i64 @whole(i64 %p) {\nentry:\n" + whole + end
            + "define i64 @real(double %p) {\nentry:\n" + real + end)
    if typed == "1":
        assert _admitted(text, "whole") and _admitted(text, "real")

    def expected(factor):
        numbers, total, joined = [factor * (i + 3) for i in range(count)], 0.0, 0
        for number in numbers:
            total += float(number)
            joined ^= int(number)
        return _bits(total) ^ joined

    cases = [("whole", [("i64", factor)], expected(factor)) for factor in (-5, 1 << 40)]
    cases += [("real", [("double", str(factor))], expected(factor)) for factor in (-2.5, 1099511627776.25)]
    _run(text, cases, tmp_path, monkeypatch, typed)


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("typed", ("1", "0"))
def test_numbers_pass_through_calls_loops_and_memory(monkeypatch, tmp_path, typed):
    cases = [("series", (("i64", count), ("i64", _bits(seed))), _bits(_series(count, seed)))
             for count in (1, 2, 3, 7, 40) for seed in (0.0, -3.5, 1e10)]
    _run(PASSED, cases, tmp_path, monkeypatch, typed)
    assert all(_admitted(PASSED, name) for name in ("weigh", "half")) and _admitted(
        "declare double @half(double)\ndeclare double @weigh(double, i64, double, double, double, double, double, double, double, double, float)\n"
        + PASSED[PASSED.index("define i64 @series"):], "series")


RECORDS = """%pair = type { i64, i64 }
define { i64, i64 } @both(i64 %a, i64 %b) {
entry:
  %one = insertvalue { i64, i64 } undef, i64 %a, 0
  %two = insertvalue { i64, i64 } %one, i64 %b, 1
  ret { i64, i64 } %two
}
define { i64, i64 } @nothing() {
entry:
  ret { i64, i64 } zeroinitializer
}
define { i64, i64, i64 } @three(i64 %a, { i64, i64 } %p) {
entry:
  %x = extractvalue { i64, i64 } %p, 0
  %y = extractvalue { i64, i64 } %p, 1
  %cell = alloca { i64, i64, i64 }
  %f0 = getelementptr inbounds { i64, i64, i64 }, ptr %cell, i32 0, i32 0
  %f1 = getelementptr inbounds { i64, i64, i64 }, ptr %cell, i32 0, i32 1
  %f2 = getelementptr inbounds { i64, i64, i64 }, ptr %cell, i32 0, i32 2
  store i64 %y, ptr %f0
  store i64 %a, ptr %f1
  store i64 %x, ptr %f2
  %all = load { i64, i64, i64 }, ptr %cell
  ret { i64, i64, i64 } %all
}
define { double, i64 } @mixed({ double, i64 } %m, double %by) {
entry:
  %d = extractvalue { double, i64 } %m, 0
  %n = extractvalue { double, i64 } %m, 1
  %e = fmul double %d, %by
  %k = add i64 %n, 1
  %r = insertvalue { double, i64 } %m, double %e, 0
  %s = insertvalue { double, i64 } %r, i64 %k, 1
  ret { double, i64 } %s
}
define i64 @crowded(i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, { i64, i64 } %p, i64 %f, { i64, i64, i64 } %q) {
entry:
  %p0 = extractvalue { i64, i64 } %p, 0
  %p1 = extractvalue { i64, i64 } %p, 1
  %q0 = extractvalue { i64, i64, i64 } %q, 0
  %q1 = extractvalue { i64, i64, i64 } %q, 1
  %q2 = extractvalue { i64, i64, i64 } %q, 2
  %m0 = mul i64 %a, 3
  %m1 = add i64 %m0, %b
  %m2 = mul i64 %m1, 3
  %m3 = add i64 %m2, %c
  %m4 = mul i64 %m3, 3
  %m5 = add i64 %m4, %d
  %m6 = mul i64 %m5, 3
  %m7 = add i64 %m6, %e
  %m8 = mul i64 %m7, 3
  %m9 = add i64 %m8, %p0
  %n0 = mul i64 %m9, 3
  %n1 = add i64 %n0, %p1
  %n2 = mul i64 %n1, 3
  %n3 = add i64 %n2, %f
  %n4 = mul i64 %n3, 3
  %n5 = add i64 %n4, %q0
  %n6 = mul i64 %n5, 3
  %n7 = add i64 %n6, %q1
  %n8 = mul i64 %n7, 3
  %n9 = add i64 %n8, %q2
  ret i64 %n9
}
define i64 @use(i64 %a, i64 %b) {
entry:
  %rows = alloca [4 x { i64, i64 }]
  %p = call { i64, i64 } @both(i64 %a, i64 %b)
  %z = call { i64, i64 } @nothing()
  %at = and i64 %a, 3
  %row = getelementptr inbounds [4 x { i64, i64 }], ptr %rows, i64 0, i64 %at
  store { i64, i64 } %p, ptr %row
  %next = add i64 %at, 1
  %other = and i64 %next, 3
  %second = getelementptr inbounds [4 x { i64, i64 }], ptr %rows, i64 0, i64 %other
  store { i64, i64 } zeroinitializer, ptr %second
  %back = load { i64, i64 }, ptr %row
  %gone = load { i64, i64 }, ptr %second
  %g0 = extractvalue { i64, i64 } %gone, 0
  %z1 = extractvalue { i64, i64 } %z, 1
  %t = call { i64, i64, i64 } @three(i64 %a, { i64, i64 } %back)
  %real = sitofp i64 %b to double
  %m0 = insertvalue { double, i64 } zeroinitializer, double %real, 0
  %m1 = insertvalue { double, i64 } %m0, i64 %a, 1
  %m = call { double, i64 } @mixed({ double, i64 } %m1, double 2.0)
  %md = extractvalue { double, i64 } %m, 0
  %mi = fptosi double %md to i64
  %mn = extractvalue { double, i64 } %m, 1
  %c = call i64 @crowded(i64 %mi, i64 %mn, i64 %g0, i64 %z1, i64 %b, { i64, i64 } %back, i64 7, { i64, i64, i64 } %t)
  ret i64 %c
}
"""


def _crowded(numbers):
    total = numbers[0]
    for number in numbers[1:]:
        total = total * 3 + number
    return (total + (1 << 63)) % (1 << 64) - (1 << 63)


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("typed", ("1", "0"))
def test_records_pass_through_calls_registers_stack_and_memory(monkeypatch, tmp_path, typed):
    text = RECORDS.split("\n", 1)[1]
    cases = [("use", (("i64", a), ("i64", b)), _crowded([2 * b, a + 1, 0, 0, b, a, b, 7, b, a, a]))
             for a in (0, 1, 2, 3, -5, 1 << 40) for b in (0, -9, 123456789)]
    _run(text, cases, tmp_path, monkeypatch, typed)
    declared = ("declare { i64, i64 } @both(i64, i64)\ndeclare { i64, i64 } @nothing()\n"
                "declare { i64, i64, i64 } @three(i64, { i64, i64 })\ndeclare { double, i64 } @mixed({ double, i64 }, double)\n"
                "declare i64 @crowded(i64, i64, i64, i64, i64, { i64, i64 }, i64, { i64, i64, i64 })\n")
    assert all(_admitted(text, name) for name in ("both", "nothing", "three", "mixed", "crowded"))
    assert _admitted(declared + text[text.index("define i64 @use"):], "use")


ZEROED = {"{ i8 }": 1, "{ i8, i1 }": 2, "[3 x i8]": 3, "{ i32 }": 4, "[7 x i8]": 7, "{ i64 }": 8, "{ i32, i32, i32 }": 12,
          "[15 x i8]": 15, "[4 x i32]": 16}


def _zeroing_functions():
    """Each writes ones to 32 bytes, zeros to a record from the ninth on, and gives the words mixed into one."""
    text = "%whole = type { { i8, i8 }, [2 x i8], i32 }\ndefine [5 x i32] @none() {\nentry:\n  ret [5 x i32] zeroinitializer\n}\n"
    bodies = [(size, f"  store {ty} zeroinitializer, ptr %at\n") for ty, size in ZEROED.items()]
    bodies.append((20, "  %got = call [5 x i32] @none()\n  store [5 x i32] %got, ptr %at\n"))
    bodies.append((2, "  %old = load %whole, ptr %at\n  %new = insertvalue %whole %old, { i8, i8 } zeroinitializer, 0\n"
                      "  store %whole %new, ptr %at\n"))
    cases = []
    for number, (size, body) in enumerate(bodies):
        text += (f"define i64 @zero{number}() {{\nentry:\n  %room = alloca [4 x i64]\n"
                 + "".join(f"  %p{word} = getelementptr i8, ptr %room, i64 {8 * word}\n  store i64 -1, ptr %p{word}\n"
                           for word in range(4))
                 + "  %at = getelementptr i8, ptr %room, i64 8\n" + body + "  %s0 = load i64, ptr %p0\n"
                 + "".join(f"  %w{word} = load i64, ptr %p{word}\n  %m{word} = mul i64 %s{word - 1}, 3\n"
                           f"  %s{word} = add i64 %m{word}, %w{word}\n" for word in range(1, 4))
                 + "  ret i64 %s3\n}\n")
        room = b"\xff" * 8 + bytes(size) + b"\xff" * (24 - size)
        cases.append((f"zero{number}", (), _crowded(struct.unpack("<4q", room))))
    return text, cases


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("typed", ("1", "0"))
def test_zeros_fill_a_record_of_any_size_and_nothing_else(monkeypatch, tmp_path, typed):
    text, cases = _zeroing_functions()
    _run(text, cases, tmp_path, monkeypatch, typed)


@pytest.mark.parametrize("ty", ZEROED)
def test_the_stores_of_zeros_have_the_size_of_the_record(monkeypatch, ty):
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    function = f"define void @f(ptr %p) {{\nentry:\n  store {ty} zeroinitializer, ptr %p\n  ret void\n}}\n"
    assert _admitted(function, "f")
    stores = re.findall(r"mov (BYTE|WORD|DWORD|QWORD) PTR \[r\w+(?: \+ (\d+))?\], 0", x64.emit_x86_64_linux_asm(TRIPLE + function))
    covered = [byte for width, offset in stores
               for byte in range(int(offset or 0), int(offset or 0) + {"BYTE": 1, "WORD": 2, "DWORD": 4, "QWORD": 8}[width])]
    assert covered == list(range(ZEROED[ty]))


@pytest.mark.parametrize("function", (
    "define x86_fp80 @f(x86_fp80 %a) {\nentry:\n  ret x86_fp80 %a\n}\n",
    "define i64 @f(double %a) {\nentry:\n  %n = fptoui double %a to i64\n  ret i64 %n\n}\n",
))
def test_what_the_typed_route_does_not_compute_takes_the_other_route_whole(monkeypatch, function):
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "0")
    other = x64.emit_x86_64_linux_asm(TRIPLE + function)
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    assert x64.emit_x86_64_linux_asm(TRIPLE + function) == other
