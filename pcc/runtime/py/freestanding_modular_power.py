"""Powers modulo an odd number of any usual size, as RSA and Diffie-Hellman need them.

Numbers are unsigned and stand in bytes, the most significant one first. The
caller owns all memory. Which words are read and which branches are taken
depends on the sizes of the numbers and on the modulus, never on the base or
the exponent, so a secret exponent does not show in the time it takes.

The method is that of Montgomery: a number x stands as x * R modulo m, where R
is 2 to the power of the bits of all limbs. A limb has 32 bits in 8 bytes.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import (
    load_i8, load_i64, logical_shift_right_i64, memcpy, memset, ptr_add, stack_alloc, store_i8, store_i64,
)

__pcc_freestanding__ = True

LIMBS: i64 = 512  # 16384 bits.


@c_abi_export("pcc_modular_limbs")
def _read(limbs: c_ptr, count: i64, data: c_ptr, size: i64) -> i64:
    """The limbs of a number, the least significant one first."""
    memset(limbs, 0, count * 8)
    at: i64 = 0
    while at < size:
        place: i64 = (size - 1 - at) // 4 * 8
        store_i64(limbs, place, load_i64(limbs, place) * 256 + (load_i8(data, at) & 255))
        at += 1
    return 0


@c_abi_export("pcc_modular_reduce")
def _reduce(number: c_ptr, high: i64, modulus: c_ptr, count: i64, spare: c_ptr) -> i64:
    """Take the modulus away once if the number, whose word behind the last limb is `high`, is not below it."""
    borrow: i64 = 0
    i: i64 = 0
    while i < count:
        rest: i64 = load_i64(number, i * 8) - load_i64(modulus, i * 8) - borrow
        store_i64(spare, i * 8, rest & 0xFFFFFFFF)
        borrow = logical_shift_right_i64(rest, 63)
        i += 1
    keep: i64 = 0 - logical_shift_right_i64(high - borrow, 63)  # All bits if the number was below.
    i = 0
    while i < count:
        store_i64(number, i * 8, load_i64(number, i * 8) & keep | load_i64(spare, i * 8) & (-1 - keep))
        i += 1
    return 0


@c_abi_export("pcc_modular_multiply")
def _multiply(out: c_ptr, a: c_ptr, b: c_ptr, modulus: c_ptr, count: i64, inverse: i64, work: c_ptr) -> i64:
    """a * b / R modulo the modulus. `work` has two limbs more than a number, then room for one number."""
    memset(work, 0, count * 8 + 16)
    i: i64 = 0
    while i < count:
        factor: i64 = load_i64(a, i * 8)
        carry: i64 = 0
        j: i64 = 0
        while j < count:
            value: i64 = load_i64(work, j * 8) + factor * load_i64(b, j * 8) + carry
            store_i64(work, j * 8, value & 0xFFFFFFFF)
            carry = logical_shift_right_i64(value, 32)
            j += 1
        value = load_i64(work, count * 8) + carry
        store_i64(work, count * 8, value & 0xFFFFFFFF)
        store_i64(work, count * 8 + 8, logical_shift_right_i64(value, 32))
        factor = load_i64(work, 0) * inverse & 0xFFFFFFFF
        carry = logical_shift_right_i64(load_i64(work, 0) + factor * load_i64(modulus, 0), 32)
        j = 1
        while j < count:
            value = load_i64(work, j * 8) + factor * load_i64(modulus, j * 8) + carry
            store_i64(work, j * 8 - 8, value & 0xFFFFFFFF)
            carry = logical_shift_right_i64(value, 32)
            j += 1
        value = load_i64(work, count * 8) + carry
        store_i64(work, count * 8 - 8, value & 0xFFFFFFFF)
        store_i64(work, count * 8, load_i64(work, count * 8 + 8) + logical_shift_right_i64(value, 32))
        i += 1
    _reduce(work, load_i64(work, count * 8), modulus, count, ptr_add(work, count * 8 + 16))
    memcpy(out, work, count * 8)
    return 0


@c_abi_typed_export("pcc_modular_power", "i64", ("ptr", "ptr", "ptr", "i64", "ptr", "i64"))
def modular_power(out: c_ptr, base: c_ptr, exponent: c_ptr, exponent_size: i64, modulus: c_ptr, size: i64) -> i64:
    """Write `base` to the power of `exponent` modulo `modulus`. Gives 0, or -1 for numbers it does not take.

    `out`, `base` and `modulus` have `size` bytes. The modulus is odd, more than 1 and has at most 16384 bits, and
    the base is below it.
    """
    count: i64 = (size + 3) // 4
    if size < 1 or count > LIMBS or exponent_size < 0 or load_i8(modulus, size - 1) & 1 == 0:
        return -1
    room: i64 = count * 8
    memory = stack_alloc(28736)  # Six numbers of LIMBS limbs and the room that `_multiply` needs.
    m = memory
    _read(m, count, modulus, size)
    other: i64 = 0
    i: i64 = 1
    while i < count:
        other |= load_i64(m, i * 8)
        i += 1
    if other == 0 and load_i64(m, 0) == 1:
        return -1
    x = ptr_add(memory, room)
    _read(x, count, base, size)
    borrow: i64 = 0
    i = 0
    while i < count:
        borrow = logical_shift_right_i64(load_i64(x, i * 8) - load_i64(m, i * 8) - borrow, 63)
        i += 1
    if borrow == 0:
        return -1
    # Newton: each step doubles the bits of the inverse of the lowest limb modulo 2 to the 32.
    low: i64 = load_i64(m, 0)
    inverse: i64 = low
    i = 0
    while i < 4:
        inverse = inverse * (2 - low * inverse & 0xFFFFFFFF) & 0xFFFFFFFF
        i += 1
    inverse = 0 - inverse & 0xFFFFFFFF
    # R * R modulo m, by doubling 1.
    square = ptr_add(memory, room * 2)
    spare = ptr_add(memory, room * 3)
    memset(square, 0, room)
    store_i64(square, 0, 1)
    i = 0
    while i < count * 64:
        carry: i64 = 0
        j: i64 = 0
        while j < count:
            value: i64 = load_i64(square, j * 8) * 2 + carry
            store_i64(square, j * 8, value & 0xFFFFFFFF)
            carry = logical_shift_right_i64(value, 32)
            j += 1
        _reduce(square, carry, m, count, spare)
        i += 1
    work = ptr_add(memory, room * 5)
    result = ptr_add(memory, room * 4)
    _multiply(x, x, square, m, count, inverse, work)
    memset(spare, 0, room)
    store_i64(spare, 0, 1)
    _multiply(result, spare, square, m, count, inverse, work)
    i = 0
    while i < exponent_size * 8:
        _multiply(result, result, result, m, count, inverse, work)
        _multiply(spare, result, x, m, count, inverse, work)
        bit: i64 = logical_shift_right_i64(load_i8(exponent, i // 8) & 255, 7 - i % 8) & 1
        take: i64 = 0 - bit
        j = 0
        while j < count:
            store_i64(result, j * 8, load_i64(spare, j * 8) & take | load_i64(result, j * 8) & (-1 - take))
            j += 1
        i += 1
    memset(spare, 0, room)
    store_i64(spare, 0, 1)
    _multiply(result, result, spare, m, count, inverse, work)
    i = 0
    while i < size:
        place: i64 = size - 1 - i
        store_i8(out, i, logical_shift_right_i64(load_i64(result, place // 4 * 8), place % 4 * 8) & 255)
        i += 1
    memset(memory, 0, 28736)
    return 0
