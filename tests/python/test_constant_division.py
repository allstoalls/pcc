"""``//`` and ``%`` with a divisor that is known: the emitted code, and compiled programs."""

from __future__ import annotations

import operator
import re

import pytest

from pcc.backend.self_backend_dispatch import emit_self_asm
from pcc.frontends.python.codegen.expr_helper_lowering import (
    emit_python_floordiv_i64_unchecked,
    emit_python_mod_i64_unchecked,
)
from pcc.ir.compat import ir
from tests.python.cpython_comparison import run_both

I64 = ir.IntType(64)
LEAST = -(1 << 63)
DIVISORS = (1, 2, 3, 5, 7, 8, 10, 60, 64, 641, 1000, 1 << 31, (1 << 62) + 1, 1 << 62, -LEAST - 1, -1, -2, -3, -7, LEAST)
DIVIDENDS = (0, 1, 2, 3, 6, 7, 8, 59, 999, 10 ** 18, -LEAST - 1, -LEAST - 2)
OPERATIONS = {"//": (emit_python_floordiv_i64_unchecked, operator.floordiv), "%": (emit_python_mod_i64_unchecked, operator.mod)}


def _emitted(emit, divisor=None):
    module = ir.Module(name="division")
    function = ir.Function(module, ir.FunctionType(I64, [I64, I64]), name="f")
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    a, b = function.args
    builder.ret(emit(builder, a, b if divisor is None else ir.Constant(I64, divisor), "r"))
    return str(module)


def _signed(number):
    return ((number - LEAST) & ((1 << 64) - 1)) + LEAST


def _towards_zero(a, b):
    return abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)


def _run(text, a, b):
    head, _, body = text.partition("{")
    values = dict(zip(re.findall(r'%"?([\w.]+)"?(?=[,)])', head), (a, b)))

    def read(word):
        return values[word[1:]] if word.startswith("%") else int(word)

    steps = {
        "add": operator.add, "sub": operator.sub, "mul": operator.mul, "and": operator.and_, "xor": operator.xor,
        "ashr": operator.rshift, "sdiv": _towards_zero, "srem": lambda x, y: x - y * _towards_zero(x, y),
        "udiv": lambda x, y: x % (1 << 64) // y,
    }
    for line in body.replace('"', "").splitlines():
        found = re.match(r"\s*(?:%([\w.]+) = )?(\w+) (.*)", line)
        if not found:
            continue
        name, step, rest = found.groups()
        words = re.findall(r"%[\w.]+|(?<![\w.])-?\d+(?![\w.])", rest)
        if step == "ret":
            return read(words[-1])
        if step == "icmp":
            values[name] = int({"ne": operator.ne, "slt": operator.lt}[rest.split()[0]](*map(read, words[-2:])))
        elif step == "select":
            values[name] = read(words[1] if read(words[0]) else words[2])
        else:
            values[name] = _signed(steps[step](*map(read, words[-2:])))
    raise AssertionError("no answer")


@pytest.mark.parametrize("op", OPERATIONS)
def test_the_emitted_code_is_pythons(op):
    emit, python = OPERATIONS[op]
    unknown = _emitted(emit)
    for divisor in DIVISORS:
        text = _emitted(emit, divisor)
        for size in DIVIDENDS:
            for dividend in (size, ~size, -size):
                expected = _signed(python(dividend, divisor))
                assert _run(text, dividend, 12345) == expected, (dividend, op, divisor)
                assert _run(unknown, dividend, divisor) == expected, (dividend, op, divisor)


@pytest.mark.parametrize("op", OPERATIONS)
def test_a_known_divisor_takes_no_division(op):
    emit = OPERATIONS[op][0]
    assert not re.search(r"\b[su](div|rem)\b", _emitted(emit, 1 << 20))
    assert re.findall(r"\b[su](?:div|rem)\b", _emitted(emit, 10)) == ["udiv"]
    # Two of them take twice as long.
    assert len(re.findall(r"\b[su](?:div|rem)\b", _emitted(emit))) == 1


@pytest.mark.parametrize("operation", ["udiv", "sdiv", "urem", "srem"])
@pytest.mark.parametrize("divisor", [1, 3, 7, 8, -3, 1 << 40])
def test_no_division_by_a_constant_reaches_x86(operation, divisor):
    text = f"""
target triple = "x86_64-unknown-linux-gnu"
define i64 @f(i64 %a, i64 %b) {{
entry:
  %q = {operation} i64 %a, {divisor}
  %r = {operation} i64 %b, {divisor}
  %s = xor i64 %q, %r
  %t = add i64 %s, %a
  ret i64 %t
}}
"""
    assert not re.search(r"\bi?div\b", emit_self_asm(text))


NUMBERS = """
def numbers():
    for size in (0, 1, 2, 3, 6, 7, 8, 9, 10, 59, 60, 999, 1000, 641, 10 ** 9 + 7, 1 << 32, (1 << 61) - 1, 1 << 61,
                 (1 << 62) - 1, 1 << 62, (1 << 63) - 1, 1 << 63, 1 << 64, 10 ** 30):
        yield from (size, ~size, -size)
"""


def test_programs_divide_as_cpython(tmp_path, pcc_runtime_archive):
    divisors = [divisor for divisor in DIVISORS if divisor != 641] + [10 ** 25]
    lines = [NUMBERS]
    for place, divisor in enumerate(divisors):
        lines += [
            f"def known{place}(x: int): return x // ({divisor}), x % ({divisor}), divmod(x, {divisor})",
            f"def any{place}(x): return x // ({divisor}), x % ({divisor}), {divisor} // (x or 1), {divisor} % (x or 1)",
        ]
    functions = ", ".join(f"known{place}, any{place}" for place in range(len(divisors)))
    lines.append(f"for f in ({functions}):\n    print(f.__name__)\n    for n in numbers():\n        print(n, f(n))")
    lines.append("print([k // 7 * 7 + k % 7 == k for k in range(-20, 20)].count(True), sum(k // 3 + k % 10 for k in range(-999, 1000)))")
    run_both(tmp_path, pcc_runtime_archive, "\n".join(lines))
