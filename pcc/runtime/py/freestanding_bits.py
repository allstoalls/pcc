"""Word operations for the integer libraries of compiled languages.

A caller zero-extends the bit pattern (including a signed operand) to one
word and supplies the source width, 8, 16, 32 or 64. Results use the low
bits of a word. No operation shifts by 64, including a rotation by zero.
"""
from pcc import i64
from pcc.extern import c_abi_export
from pcc.unsafe import logical_shift_left_i64, logical_shift_right_i64

__pcc_freestanding__ = True


@c_abi_export("pcc_bits_ones")
def ones(x: i64) -> i64:
    x = x - (logical_shift_right_i64(x, 1) & 0x5555555555555555)
    x = (x & 0x3333333333333333) + (logical_shift_right_i64(x, 2) & 0x3333333333333333)
    x = (x + logical_shift_right_i64(x, 4)) & 0x0f0f0f0f0f0f0f0f
    x = x + logical_shift_right_i64(x, 8)
    x = x + logical_shift_right_i64(x, 16)
    return (x + logical_shift_right_i64(x, 32)) & 127


@c_abi_export("pcc_bits_len")
def bit_length(x: i64) -> i64:
    size: i64 = 0
    shift: i64 = 32
    while shift:
        high: i64 = logical_shift_right_i64(x, shift)
        if high:
            x = high
            size = size + shift
        shift = shift >> 1
    return size + x


@c_abi_export("pcc_bits_trailing")
def trailing(x: i64, width: i64) -> i64:
    if x == 0:
        return width
    return ones((x - 1) & ~x)


@c_abi_export("pcc_bits_swap")
def swap_bytes(x: i64, width: i64) -> i64:
    x = (logical_shift_left_i64(x & 0x00ff00ff00ff00ff, 8)
         | (logical_shift_right_i64(x, 8) & 0x00ff00ff00ff00ff))
    x = (logical_shift_left_i64(x & 0x0000ffff0000ffff, 16)
         | (logical_shift_right_i64(x, 16) & 0x0000ffff0000ffff))
    x = logical_shift_left_i64(x, 32) | logical_shift_right_i64(x, 32)
    return logical_shift_right_i64(x, 64 - width)


@c_abi_export("pcc_bits_reverse")
def reverse(x: i64, width: i64) -> i64:
    x = (logical_shift_left_i64(x & 0x5555555555555555, 1)
         | (logical_shift_right_i64(x, 1) & 0x5555555555555555))
    x = (logical_shift_left_i64(x & 0x3333333333333333, 2)
         | (logical_shift_right_i64(x, 2) & 0x3333333333333333))
    x = (logical_shift_left_i64(x & 0x0f0f0f0f0f0f0f0f, 4)
         | (logical_shift_right_i64(x, 4) & 0x0f0f0f0f0f0f0f0f))
    return swap_bytes(x, width)


@c_abi_export("pcc_bits_rotate")
def rotate(x: i64, width: i64, distance: i64) -> i64:
    shift: i64 = distance & (width - 1)
    if shift == 0:
        return x
    return (logical_shift_left_i64(x, shift) | logical_shift_right_i64(x, width - shift)) & logical_shift_right_i64(-1, 64 - width)
