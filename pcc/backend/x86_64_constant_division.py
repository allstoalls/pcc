"""A 64-bit division by a constant as a multiplication, for x86-64.

``idiv`` takes about three times as long. ``pcc/proof/constant_division.py``
proves that the quotient is the same for each dividend, for the factors that
`multiplier` returns.
"""

from __future__ import annotations


def multiplier(divisor: int, bits: int):
    """The first ``factor`` and ``shift`` so that ``n * factor >> 64 + shift``
    is ``n // divisor`` for each ``n`` up to ``2 ** bits``. The divisor is no
    power of two. With 63 bits the factor has at most 64, with 64 bits 65."""
    shift = 0
    while True:
        power = 1 << (64 + shift)
        factor = power // divisor + 1
        if (factor * divisor - power) << bits < power:
            return factor, shift
        shift += 1


def quotient_lines(divisor: int, signed: bool) -> list:
    """The quotient of r11 by a constant that is not 0, into rdx. Keeps r11
    and changes rax. As ``idiv``, a signed quotient drops the part behind the
    point; the one that 64 bits can't hold is the dividend itself."""
    size = -divisor if divisor < 0 else divisor
    if size & (size - 1) == 0:
        shift = size.bit_length() - 1
        lines = ["  mov rdx, r11"]
        if signed and shift:
            # A negative dividend is rounded up: one less than the divisor goes to it.
            lines += ["  sar rdx, 63", f"  shr rdx, {64 - shift}", "  add rdx, r11"]
        if shift:
            lines.append(f"  {'sar' if signed else 'shr'} rdx, {shift}")
    else:
        factor, shift = multiplier(size, 63 if signed else 64)
        if signed:
            # The register holds a factor from 2 ** 63 on less 2 ** 64.
            wide = factor >= 1 << 63
            lines = [f"  mov rax, {factor - (1 << 64) if wide else factor}", "  imul r11"]
            if wide:
                lines.append("  add rdx, r11")
            if shift:
                lines.append(f"  sar rdx, {shift}")
            # The product is rounded down, the quotient towards zero.
            lines += ["  mov rax, r11", "  shr rax, 63", "  add rdx, rax"]
        elif factor < 1 << 64:
            lines = [f"  mov rax, {factor}", "  mul r11"]
            if shift:
                lines.append(f"  shr rdx, {shift}")
        else:
            # The sum of the dividend and the high word has 65 bits; its half has 64.
            lines = [f"  mov rax, {factor - (1 << 64)}", "  mul r11", "  mov rax, r11", "  sub rax, rdx",
                     "  shr rax, 1", "  add rdx, rax"]
            if shift > 1:
                lines.append(f"  shr rdx, {shift - 1}")
    if divisor < 0:
        lines.append("  neg rdx")
    return lines


def remainder_lines(divisor: int) -> list:
    """What that quotient in rdx leaves of r11, in r11. Changes rax."""
    if -(1 << 31) <= divisor < 1 << 31:
        product = [f"  imul rdx, rdx, {divisor}"]
    else:
        product = [f"  mov rax, {divisor}", "  imul rdx, rax"]
    return product + ["  sub r11, rdx"]
