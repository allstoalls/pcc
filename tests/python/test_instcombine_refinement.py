"""InstCombine results must refine the function they replace.

Combining ``(x + a) + (x + b)`` rewrote the definition of an operand in place.
Another user of that operand read a different value, and an operand that was
itself the common base became ``%v = shl %v, 1``, which overflowed the stack.
Combined operations also kept wrap flags that hold only for the original
operands, a scale of 2**N became a shift by N, and replacing ``%v`` damaged
``%v.neg``. The passes run in the runtime archive's default list.
"""

import random
import re

import pytest

from pcc.ir.optimization.instcombine import instcombine_text
from pcc.ir.optimization.instsimplify import simplify_module_text
from pcc.ir.optimization.integer_fold_contract import (
    FOLD_CONSTANT, FOLD_POISON, fold_llvm_integer_binary, unsigned_value,
)
from tests.owned_ir_validation import verify_ir_text

_LINE = re.compile(r"  %([\w.$-]+) = (\w+)((?: (?:nsw|nuw|disjoint))*) i(\d+) ([^,]+), (\S+)")


def _function(width, body):
    lines = "".join(f"  {line}\n" for line in body)
    return f"define i{width} @f(i{width} %x, i{width} %y) {{\nentry:\n{lines}}}\n"


def _evaluate(text, width, x, y):
    """The returned bits, or None for poison."""
    values = {"%x": x, "%y": y}

    def read(token):
        return values[token] if token.startswith("%") else unsigned_value(int(token), width)

    for line in text.split("entry:\n")[1].splitlines():
        if line.startswith("  ret "):
            return read(line.split()[2])
        match = _LINE.fullmatch(line)
        assert match is not None, text
        name, op, flags, _width, lhs, rhs = match.groups()
        lhs, rhs = read(lhs), read(rhs)
        value = None
        if lhs is not None and rhs is not None:
            flags = flags.split()
            overlap = "disjoint" in flags and lhs & rhs
            wraps = tuple(flag for flag in flags if flag != "disjoint")
            status, value = fold_llvm_integer_binary(op, width, lhs, rhs, wraps)
            assert status in (FOLD_CONSTANT, FOLD_POISON), line
            if overlap or status == FOLD_POISON:
                value = None
        values["%" + name] = value
    raise AssertionError(text)


def _assert_refines(source, width, inputs):
    for rewrite in (instcombine_text, simplify_module_text):
        result, _changed = rewrite(source)
        for x, y in inputs:
            expected = _evaluate(source, width, x, y)
            if expected is not None:
                assert _evaluate(result, width, x, y) == expected, (x, y, source, result)


@pytest.mark.parametrize("body", [
    # The operand rewritten in place had another user.
    ["%v = add i8 %x, 3", "%w = add i8 %x, %v", "%r = xor i8 %w, %v", "ret i8 %r"],
    ["%v = sub i8 %x, 3", "%n = xor i8 %x, -1", "%w = sub i8 %v, %n", "%r = xor i8 %w, %v", "ret i8 %r"],
    # The operand rewritten in place was the common base.
    ["%v = add i8 %x, %x", "%w = add i8 %v, 4", "%r = add i8 %w, %v", "ret i8 %r"],
    ["%v = sub i8 %x, %y", "%w = add i8 %v, 3", "%r = add i8 %w, %v", "ret i8 %r"],
    # Flags that the new operands do not satisfy.
    ["%r = sub nuw i8 %x, -2", "ret i8 %r"],
    ["%r = mul nuw nsw i8 %x, 128", "ret i8 %r"],
    # Factors whose sum is a multiple of 2**8.
    ["%v = mul i8 %x, 255", "%r = add i8 %x, %v", "ret i8 %r"],
    ["%v = mul i8 %x, 254", "%w = shl i8 %x, 1", "%r = add i8 %v, %w", "ret i8 %r"],
    # A replaced name that is a prefix of another name.
    ["%v = sub i8 %x, %x", "%v.neg = shl i8 %y, 3", "%r = add i8 %v, %v.neg", "ret i8 %r"],
])
def test_combined_function_matches_every_input(body):
    source = _function(8, body)
    verify_ir_text(instcombine_text(source)[0])
    _assert_refines(source, 8, [(x, y) for x in range(256) for y in (0, 1, 127, 128, 255)])


@pytest.mark.parametrize("width", [8, 32, 64])
def test_generated_arithmetic_refines_its_source(width):
    rng = random.Random(width)
    top = 1 << (width - 1)
    edges = [0, 1, 2, 3, width - 1, top - 1, top, 2 * top - 2, 2 * top - 1]
    for _ in range(600):
        values, body = ["%x", "%y"], []
        for index in range(rng.randint(2, 4)):
            op = rng.choice(("add", "add", "sub", "sub", "mul", "shl", "xor", "and", "or", "lshr"))
            flags = rng.choice(("", "", " nsw", " nuw")) if op in ("add", "sub", "mul", "shl") else ""
            lhs, rhs = rng.choice(values[-3:]), rng.choice(values[-3:])
            if op in ("shl", "lshr"):
                rhs = str(rng.randrange(width))
            elif rng.random() < 0.5:
                rhs = str(rng.choice(edges + [-1, -2, -top]))
            elif rng.random() < 0.2:
                lhs = "0"
            body.append(f"%v{index} = {op}{flags} i{width} {lhs}, {rhs}")
            values.append(f"%v{index}")
        source = _function(width, body + [f"ret i{width} {values[-1]}"])
        inputs = [(rng.choice(edges), rng.choice(edges)) for _ in range(8)]
        inputs += [(rng.getrandbits(width), rng.getrandbits(width)) for _ in range(4)]
        _assert_refines(source, width, inputs)
