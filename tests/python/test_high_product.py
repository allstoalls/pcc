"""The high word of a product: one machine instruction, and what 128-bit integers and carries make of it."""
import ctypes
import itertools
import os
import platform
import random
import re
import subprocess
import sys

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.self_backend_dispatch import emit_self_asm

ARM = ("arm64-apple-darwin", "aarch64-unknown-linux-gnu")
X86 = ("x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc")
HOST = "arm64-apple-darwin" if (sys.platform, platform.machine()) == ("darwin", "arm64") else None
NATIVE = None if HOST else "requires an arm64 Darwin host to load the result with the system linker"

PROGRAM = """
define i64 @high(i64 %a, i64 %b) {
entry:
  %r = umulh i64 %a, %b
  ret i64 %r
}
define i64 @high_literal(i64 %a) {
entry:
  %r = umulh i64 %a, 1229782938247303441
  ret i64 %r
}
define i64 @high_twice(i64 %a, i64 %b, i64 %c, i64 %d) {
entry:
  %p = umulh i64 %a, %b
  %q = umulh i64 %c, %d
  %s = umulh i64 %q, %p
  %t = xor i64 %s, %a
  %u = xor i64 %t, %d
  %v = xor i64 %u, %p
  ret i64 %v
}
define i64 @step(i64 %a, i64 %b, i64 %carry, i64 %old) {
entry:
  %h = umulh i64 %a, %b
  %l = mul i64 %a, %b
  %l1 = add i64 %l, %carry
  %c = icmp ult i64 %l1, %carry
  %cw = zext i1 %c to i64
  %h1 = add i64 %h, %cw
  %l2 = add i64 %l1, %old
  %d = icmp ult i64 %l2, %old
  %dw = zext i1 %d to i64
  %h2 = add i64 %h1, %dw
  %r = xor i64 %h2, %l2
  ret i64 %r
}
define i64 @compare_widened_and_kept(i64 %a, i64 %b) {
entry:
  %c = icmp ult i64 %a, %b
  %w = zext i1 %c to i64
  %s = select i1 %c, i64 %a, i64 %b
  %r = add i64 %s, %w
  ret i64 %r
}
define i32 @compare_widened_to_32(i64 %a, i64 %b) {
entry:
  %c = icmp slt i64 %a, %b
  %w = zext i1 %c to i32
  ret i32 %w
}
define i128 @multiply(i128 %a, i128 %b) {
entry:
  %r = mul i128 %a, %b
  ret i128 %r
}
define i128 @multiply_words(i64 %a, i64 %b) {
entry:
  %x = zext i64 %a to i128
  %y = zext i64 %b to i128
  %r = mul i128 %x, %y
  %h = lshr i128 %r, 64
  %l = shl i128 %r, 64
  %s = or i128 %h, %l
  ret i128 %s
}
define i128 @accumulate(i128 %a, i64 %b, i64 %count) {
entry:
  br label %loop
loop:
  %sum = phi i128 [ %a, %entry ], [ %next, %loop ]
  %last = phi i128 [ 0, %entry ], [ %moved, %loop ]
  %i = phi i64 [ 0, %entry ], [ %i1, %loop ]
  %w = zext i64 %b to i128
  %moved = lshr i128 %sum, 64
  %p = mul i128 %moved, %w
  %q = add i128 %p, %last
  %next = sub i128 %q, %w
  %i1 = add i64 %i, 1
  %more = icmp ult i64 %i1, %count
  br i1 %more, label %loop, label %done
done:
  ret i128 %next
}
"""
WORD, WIDE = (1 << 64) - 1, (1 << 128) - 1
EDGES = (0, 1, 2, (1 << 32) - 1, 1 << 32, (1 << 63) - 1, 1 << 63, WORD - 1, WORD)


def assembly_of(target):
    return emit_self_asm(f'target triple = "{target}"\n' + PROGRAM)


def body(assembly, name):
    """The instructions of one function."""
    return re.split(rf"\n_?{name}:", assembly, maxsplit=1)[1].partition("\n.globl")[0]


@pytest.mark.parametrize("target", ARM + X86)
def test_every_target_has_the_instruction(target):
    assembly = assembly_of(target)
    expected = r"\bumulh\b" if target in ARM else r"\bmul r\w+"
    assert len(re.findall(expected, body(assembly, "high"))) == 1
    assert len(re.findall(expected, body(assembly, "multiply_words"))) == 1
    assert len(re.findall(expected, body(assembly, "multiply"))) == 1
    assert emit_owned_object(PROGRAM, target)


@pytest.mark.parametrize("target", ARM)
def test_a_carry_is_one_instruction(target):
    step = body(assembly_of(target), "step")
    assert len(re.findall(r"\bcset w\d+, lo\b", step)) == 2
    assert not re.search(r"\b(and|uxtb|b\.\w+)\b", step)


@pytest.mark.parametrize("target", X86)
def test_the_typed_x86_route_has_the_instruction(target, monkeypatch):
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT", "1")
    assembly = assembly_of(target)
    assert len(re.findall(r"\bmul r\w+", body(assembly, "high_twice"))) == 3


def test_the_copies_of_wide_halves_leave_quoted_text_alone():
    """The text of inline assembly may contain what looks like the name of a value."""
    from pcc.backend.self_backend_wide_int import _forward_copies
    lines = ['  %a = or i64 %x, 0', '  call void asm "mov %a, %b", "r"(i64 %a)', '  %b = or i64 %a, 0',
             '  %c = add i64 %b, %ab', '  %d = phi i64 [ %b, %a ], [ 7, %n ]']
    assert _forward_copies(lines, {"%a": "%x", "%b": "%a"}) == [
        '  call void asm "mov %a, %b", "r"(i64 %x)', '  %c = add i64 %x, %ab', '  %d = phi i64 [ %x, %x ], [ 7, %n ]']


class Pair(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint64), ("high", ctypes.c_uint64)]


@pytest.mark.pcc_gate(unavailable=NATIVE)
def test_the_results_are_those_of_python(tmp_path):
    (tmp_path / "product.o").write_bytes(emit_owned_object(PROGRAM, HOST))
    subprocess.run(["cc", "-dynamiclib", "-o", tmp_path / "product.dylib", tmp_path / "product.o"], check=True)
    library = ctypes.CDLL(os.fspath(tmp_path / "product.dylib"))

    def call(name, result, *operands):
        function = getattr(library, name)
        function.restype = result
        value = function(*(ctypes.c_uint64(word) for word in operands))
        return value.high << 64 | value.low if result is Pair else value

    def accumulated(a, b, count):
        total, last = a, 0
        for _ in range(count):
            moved = total >> 64
            total, last = (moved * b + last - b) & WIDE, moved
        return total

    pick = random.Random(7)
    numbers = [*itertools.product(EDGES, EDGES), *((pick.getrandbits(64), pick.getrandbits(64)) for _ in range(300))]
    for a, b in numbers:
        c, d = pick.choice(EDGES), pick.getrandbits(64)
        high = a * b >> 64
        assert call("high", ctypes.c_uint64, a, b) == high
        assert call("high_literal", ctypes.c_uint64, a) == a * 0x1111111111111111 >> 64
        assert call("high_twice", ctypes.c_uint64, a, b, c, d) == (high * (c * d >> 64) >> 64) ^ a ^ d ^ high
        total = a * b + c + d
        assert call("step", ctypes.c_uint64, a, b, c, d) == (total >> 64) ^ (total & WORD)
        assert call("compare_widened_and_kept", ctypes.c_uint64, a, b) == (min(a, b) + (a < b)) & WORD
        signed = [word - (1 << 64) if word >> 63 else word for word in (a, b)]
        assert call("compare_widened_to_32", ctypes.c_uint32, a, b) == (signed[0] < signed[1])
        assert call("multiply", Pair, a, c, b, d) == (c << 64 | a) * (d << 64 | b) & WIDE
        assert call("multiply_words", Pair, a, b) == high | (a * b & WORD) << 64
        count = pick.randrange(1, 5)
        assert call("accumulate", Pair, a, b, c, count) == accumulated(b << 64 | a, c, count)
