"""Integers of any size in two's complement, for every language.

A number is a string of bytes, the least significant one first, in the fewest
bytes that hold it with its sign, and zero has none. So equal numbers are equal
strings. The caller owns all memory. Each function tells how much room it needs
for its work, and its result is the size of the number that it wrote. A result
never stands in the same memory as an argument.

The arithmetic uses limbs of 32 bits. Multiplication is the schoolbook method
and division is algorithm D of Knuth, volume 2, section 4.3.1.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import (
    float_to_i64, i64_to_float, load_i8, load_i32, logical_shift_right_i64, memcpy, memset, ptr_add, store_i8,
    store_i32, unsigned_div_i64, unsigned_greater_i64,
)

__pcc_freestanding__ = True

@c_abi_export("pcc_integer_fill")
def _fill(a: c_ptr, size: i64) -> i64:
    """What stands above the highest byte: 0 or -1."""
    if size > 0 and load_i8(a, size - 1) & 128 != 0:
        return -1
    return 0


@c_abi_export("pcc_integer_limb")
def _limb(a: c_ptr, size: i64, index: i64, fill: i64) -> i64:
    at: i64 = index * 4
    if at + 4 <= size:
        if at < 0:
            return 0
        return load_i32(a, at) & 0xFFFFFFFF
    value: i64 = fill
    i: i64 = size - 1
    while i >= at:
        value = value * 256 + (load_i8(a, i) & 255)
        i -= 1
    return value & 0xFFFFFFFF


@c_abi_export("pcc_integer_trim")
def _trim(a: c_ptr, size: i64) -> i64:
    """The size without bytes that only repeat the sign."""
    while size > 0:
        last: i64 = load_i8(a, size - 1) & 255
        below: i64 = 0
        if size > 1:
            below = load_i8(a, size - 2) & 128
        if last == 0 and below == 0 or last == 255 and below != 0:
            size -= 1
        else:
            break
    return size


@c_abi_export("pcc_integer_sum")
def _sum(out: c_ptr, a: c_ptr, a_size: i64, b: c_ptr, b_size: i64, flip: i64) -> i64:
    """a + b, or a - b if `flip` has all bits."""
    a_fill: i64 = _fill(a, a_size)
    b_fill: i64 = _fill(b, b_size)
    count: i64 = a_size // 4 + 1
    if b_size > a_size:
        count = b_size // 4 + 1
    carry: i64 = flip & 1
    i: i64 = 0
    while i < count:
        value: i64 = _limb(a, a_size, i, a_fill) + (_limb(b, b_size, i, b_fill) ^ flip) + carry
        store_i32(out, i * 4, value & 0xFFFFFFFF)
        carry = value >> 32
        i += 1
    return _trim(out, count * 4)


@c_abi_typed_export("pcc_integer_add", "i64", ("ptr", "i64", "ptr", "i64", "ptr", "i64"))
def integer_add(out: c_ptr, room: i64, a: c_ptr, a_size: i64, b: c_ptr, b_size: i64) -> i64:
    """Room: 4 bytes more than the longer number has."""
    return _sum(out, a, a_size, b, b_size, 0)


@c_abi_typed_export("pcc_integer_subtract", "i64", ("ptr", "i64", "ptr", "i64", "ptr", "i64"))
def integer_subtract(out: c_ptr, room: i64, a: c_ptr, a_size: i64, b: c_ptr, b_size: i64) -> i64:
    """Room: 4 bytes more than the longer number has."""
    return _sum(out, a, a_size, b, b_size, 0xFFFFFFFF)


@c_abi_typed_export("pcc_integer_bitwise", "i64", ("ptr", "i64", "ptr", "i64", "ptr", "i64", "i64"))
def integer_bitwise(out: c_ptr, room: i64, a: c_ptr, a_size: i64, b: c_ptr, b_size: i64, kind: i64) -> i64:
    """And (0), or (1), exclusive or (2). Room: 4 bytes more than the longer number has."""
    a_fill: i64 = _fill(a, a_size)
    b_fill: i64 = _fill(b, b_size)
    count: i64 = a_size // 4 + 1
    if b_size > a_size:
        count = b_size // 4 + 1
    i: i64 = 0
    while i < count:
        x: i64 = _limb(a, a_size, i, a_fill)
        y: i64 = _limb(b, b_size, i, b_fill)
        if kind == 0:
            x = x & y
        elif kind == 1:
            x = x | y
        else:
            x = x ^ y
        store_i32(out, i * 4, x)
        i += 1
    return _trim(out, count * 4)


@c_abi_export("pcc_integer_take")
def _take(out: c_ptr, first: i64, count: i64, b: c_ptr, b_size: i64) -> i64:
    """Take the bits of `b`, read without a sign, away from the limbs of `out` from `first` on."""
    borrow: i64 = 0
    fill: i64 = _fill(b, b_size)
    i: i64 = 0
    while first + i < count:
        value: i64 = (load_i32(out, (first + i) * 4) & 0xFFFFFFFF) - _limb(b, b_size, i, fill) - borrow
        store_i32(out, (first + i) * 4, value & 0xFFFFFFFF)
        borrow = logical_shift_right_i64(value, 63)
        i += 1
    return 0


@c_abi_typed_export("pcc_integer_multiply", "i64", ("ptr", "i64", "ptr", "i64", "ptr", "i64"))
def integer_multiply(out: c_ptr, room: i64, a: c_ptr, a_size: i64, b: c_ptr, b_size: i64) -> i64:
    """Room: 8 bytes more than both numbers have together."""
    if a_size == 0 or b_size == 0:
        return 0
    a_fill: i64 = _fill(a, a_size)
    b_fill: i64 = _fill(b, b_size)
    a_count: i64 = (a_size + 3) // 4
    b_count: i64 = (b_size + 3) // 4
    count: i64 = a_count + b_count
    whole: i64 = b_size // 4  # The limbs of b that have all their bytes.
    last: i64 = _limb(b, b_size, whole, b_fill)
    memset(out, 0, count * 4)
    i: i64 = 0
    while i < a_count:
        factor: i64 = _limb(a, a_size, i, a_fill)
        row = ptr_add(out, i * 4)
        carry: i64 = 0
        j: i64 = 0
        while j < whole:
            value: i64 = factor * (load_i32(b, j * 4) & 0xFFFFFFFF) + (load_i32(row, j * 4) & 0xFFFFFFFF) + carry
            store_i32(row, j * 4, value & 0xFFFFFFFF)
            carry = logical_shift_right_i64(value, 32)
            j += 1
        if whole < b_count:
            value = factor * last + (load_i32(row, j * 4) & 0xFFFFFFFF) + carry
            store_i32(row, j * 4, value & 0xFFFFFFFF)
            carry = logical_shift_right_i64(value, 32)
        store_i32(row, b_count * 4, carry)
        i += 1
    # The limbs of a negative number count too much by a power of two.
    if a_fill != 0:
        _take(out, a_count, count, b, b_size)
    if b_fill != 0:
        _take(out, b_count, count, a, a_size)
    return _trim(out, count * 4)


@c_abi_export("pcc_integer_magnitude")
def _magnitude(out: c_ptr, a: c_ptr, a_size: i64, count: i64) -> i64:
    """Write `count` limbs of the number without its sign, and give how many of them are in use."""
    fill: i64 = _fill(a, a_size)
    carry: i64 = fill & 1
    used: i64 = 0
    i: i64 = 0
    while i < count:
        value: i64 = (_limb(a, a_size, i, fill) ^ (fill & 0xFFFFFFFF)) + carry
        store_i32(out, i * 4, value & 0xFFFFFFFF)
        if value & 0xFFFFFFFF != 0:
            used = i + 1
        carry = logical_shift_right_i64(value, 32)
        i += 1
    return used


@c_abi_export("pcc_integer_signed")
def _signed(out: c_ptr, count: i64, negative: i64) -> i64:
    """Give `count` limbs without a sign their sign. There is room for one more limb."""
    store_i32(out, count * 4, 0)
    if negative != 0:
        carry: i64 = 1
        i: i64 = 0
        while i <= count:
            value: i64 = ((load_i32(out, i * 4) & 0xFFFFFFFF) ^ 0xFFFFFFFF) + carry
            store_i32(out, i * 4, value & 0xFFFFFFFF)
            carry = logical_shift_right_i64(value, 32)
            i += 1
    return _trim(out, count * 4 + 4)


@c_abi_export("pcc_integer_step")
def _step(u: c_ptr, v: c_ptr, count: i64, guess: i64) -> i64:
    """Take `guess` times v away from the limbs at u. Gives the digit, which is the guess or one less."""
    carry: i64 = 0
    borrow: i64 = 0
    i: i64 = 0
    while i < count:
        product: i64 = guess * (load_i32(v, i * 4) & 0xFFFFFFFF) + carry
        carry = logical_shift_right_i64(product, 32)
        value: i64 = (load_i32(u, i * 4) & 0xFFFFFFFF) - (product & 0xFFFFFFFF) - borrow
        store_i32(u, i * 4, value & 0xFFFFFFFF)
        borrow = logical_shift_right_i64(value, 63)
        i += 1
    value = (load_i32(u, count * 4) & 0xFFFFFFFF) - carry - borrow
    store_i32(u, count * 4, value & 0xFFFFFFFF)
    if value >= 0:
        return guess
    carry = 0
    i = 0
    while i < count:
        value = (load_i32(u, i * 4) & 0xFFFFFFFF) + (load_i32(v, i * 4) & 0xFFFFFFFF) + carry
        store_i32(u, i * 4, value & 0xFFFFFFFF)
        carry = logical_shift_right_i64(value, 32)
        i += 1
    store_i32(u, count * 4, (load_i32(u, count * 4) + carry) & 0xFFFFFFFF)
    return guess - 1


@c_abi_export("pcc_integer_divide_limbs")
def _divide_limbs(quotient: c_ptr, u: c_ptr, u_count: i64, v: c_ptr, count: i64) -> i64:
    """Divide u by v, which has at least two limbs and not more than u. Leaves the remainder in u."""
    shift: i64 = 0
    while (load_i32(v, count * 4 - 4) & 0xFFFFFFFF) << shift < 0x80000000:
        shift += 1
    carry: i64 = 0
    i: i64 = 0
    while i < count:
        value: i64 = (load_i32(v, i * 4) & 0xFFFFFFFF) << shift | carry
        store_i32(v, i * 4, value & 0xFFFFFFFF)
        carry = logical_shift_right_i64(value, 32)
        i += 1
    carry = 0
    i = 0
    while i < u_count:
        value = (load_i32(u, i * 4) & 0xFFFFFFFF) << shift | carry
        store_i32(u, i * 4, value & 0xFFFFFFFF)
        carry = logical_shift_right_i64(value, 32)
        i += 1
    store_i32(u, u_count * 4, carry)
    top: i64 = load_i32(v, count * 4 - 4) & 0xFFFFFFFF
    below: i64 = load_i32(v, count * 4 - 8) & 0xFFFFFFFF
    i = u_count - count
    while i >= 0:
        high: i64 = (load_i32(u, (i + count) * 4) & 0xFFFFFFFF) << 32 | load_i32(u, (i + count) * 4 - 4) & 0xFFFFFFFF
        next_limb: i64 = load_i32(u, (i + count) * 4 - 8) & 0xFFFFFFFF
        guess: i64 = unsigned_div_i64(high, top)
        rest: i64 = high - guess * top
        while rest <= 0xFFFFFFFF:
            if guess <= 0xFFFFFFFF:
                if not unsigned_greater_i64(guess * below, rest << 32 | next_limb):
                    break
            guess -= 1
            rest += top
        store_i32(quotient, i * 4, _step(ptr_add(u, i * 4), v, count, guess))
        i -= 1
    i = 0
    while i < count:
        value = (load_i32(u, i * 4 + 4) & 0xFFFFFFFF) << 32 | load_i32(u, i * 4) & 0xFFFFFFFF
        store_i32(u, i * 4, logical_shift_right_i64(value, shift) & 0xFFFFFFFF)
        i += 1
    return 0


@c_abi_export("pcc_integer_divide_small")
def _divide_small(quotient: c_ptr, u: c_ptr, count: i64, divisor: i64) -> i64:
    """Divide by one limb and give the remainder. The quotient can stand in the memory of u."""
    rest: i64 = 0
    i: i64 = count - 1
    while i >= 0:
        value: i64 = rest << 32 | load_i32(u, i * 4) & 0xFFFFFFFF
        digit: i64 = unsigned_div_i64(value, divisor)
        store_i32(quotient, i * 4, digit)
        rest = value - digit * divisor
        i -= 1
    return rest


@c_abi_typed_export("pcc_integer_divide", "i64", ("ptr", "i64", "ptr", "i64", "ptr", "i64", "i64"))
def integer_divide(out: c_ptr, room: i64, a: c_ptr, a_size: i64, b: c_ptr, b_size: i64, kind: i64) -> i64:
    """The quotient rounded towards zero (0), or the remainder with the sign of a (1). Gives -1 for a division by zero.

    Room: 32 bytes more than twice the size of a and the size of b.
    """
    if b_size == 0:
        return -1
    a_count: i64 = (a_size + 3) // 4
    b_count: i64 = (b_size + 3) // 4
    u = ptr_add(out, a_count * 4 + 4)
    v = ptr_add(u, a_count * 4 + 4)
    negative: i64 = _fill(a, a_size)
    a_used: i64 = _magnitude(u, a, a_size, a_count)
    b_used: i64 = _magnitude(v, b, b_size, b_count)
    if a_used < b_used:
        if kind == 0:
            return 0
        memcpy(out, a, a_size)
        return a_size
    if b_used == 1:
        rest: i64 = _divide_small(out, u, a_used, load_i32(v, 0) & 0xFFFFFFFF)
        if kind != 0:
            store_i32(out, 0, rest)
            return _signed(out, 1, negative)
    else:
        _divide_limbs(out, u, a_used, v, b_used)
        if kind != 0:
            memcpy(out, u, b_used * 4)
            return _signed(out, b_used, negative)
    return _signed(out, a_used - b_used + 1, negative ^ _fill(b, b_size))


@c_abi_typed_export("pcc_integer_shift", "i64", ("ptr", "i64", "ptr", "i64", "i64"))
def integer_shift(out: c_ptr, room: i64, a: c_ptr, a_size: i64, count: i64) -> i64:
    """a * 2**count rounded down. Room: 8 bytes more than the number has, and an eighth of a positive count."""
    if a_size == 0:
        return 0
    fill: i64 = _fill(a, a_size)
    words: i64 = count >> 5  # Rounded down, where a division would round towards zero.
    bits: i64 = count - words * 32
    limbs: i64 = (a_size * 8 + count >> 5) + 1
    i: i64 = 0
    while i < limbs:
        high: i64 = _limb(a, a_size, i - words, fill) << 32 | _limb(a, a_size, i - words - 1, fill)
        store_i32(out, i * 4, logical_shift_right_i64(high << bits, 32) & 0xFFFFFFFF)
        i += 1
    if limbs <= 0:
        store_i8(out, 0, fill & 255)
        return 0 - fill
    return _trim(out, limbs * 4)


@c_abi_typed_export("pcc_integer_wrap", "i64", ("ptr", "i64", "ptr", "i64", "i64", "i64"))
def integer_wrap(out: c_ptr, room: i64, a: c_ptr, a_size: i64, bits: i64, signed: i64) -> i64:
    """The lowest bits of a, the highest of which is a sign if `signed` is not 0. Gives -1 for too little room.

    Room: the size of a, and for a negative number without a sign one byte more than an eighth of the bits.
    """
    fill: i64 = _fill(a, a_size)
    whole: i64 = bits // 8
    if a_size <= whole and (fill == 0 or signed != 0):
        memcpy(out, a, a_size)
        return a_size
    if whole >= room:
        return -1
    if a_size > whole:
        memcpy(out, a, whole + 1)
    else:
        memcpy(out, a, a_size)
        memset(ptr_add(out, a_size), 255, whole + 1 - a_size)
    rest: i64 = bits - whole * 8
    last: i64 = load_i8(out, whole) & (1 << rest) - 1
    if signed != 0 and bits > 0:
        sign: i64 = 0
        if rest > 0:
            sign = last >> rest - 1 & 1
        else:
            sign = load_i8(out, whole - 1) >> 7 & 1
        if sign != 0:
            last = last | 0 - (1 << rest)
    store_i8(out, whole, last & 255)
    return _trim(out, whole + 1)


@c_abi_typed_export("pcc_integer_compare", "i64", ("ptr", "i64", "ptr", "i64"))
def integer_compare(a: c_ptr, a_size: i64, b: c_ptr, b_size: i64) -> i64:
    """-1, 0 or 1."""
    fill: i64 = _fill(a, a_size)
    other: i64 = _fill(b, b_size)
    if fill != other:
        return fill - other
    if a_size != b_size:
        if (a_size > b_size) == (fill == 0):
            return 1
        return -1
    i: i64 = a_size - 1
    while i >= 0:
        x: i64 = load_i8(a, i) & 255
        y: i64 = load_i8(b, i) & 255
        if x != y:
            if x > y:
                return 1
            return -1
        i -= 1
    return 0


@c_abi_typed_export("pcc_integer_to_text", "i64", ("ptr", "i64", "ptr", "i64", "i64"))
def integer_to_text(out: c_ptr, room: i64, a: c_ptr, a_size: i64, radix: i64) -> i64:
    """The digits of a in ASCII, the letters small, with `-` in front of a negative number.

    The radix is from 2 to 36. Room: 48 bytes more than 9 times the size of a, or 4 times from the radix 10 on.
    """
    count: i64 = (a_size + 3) // 4
    work = ptr_add(out, room - count * 4)
    used: i64 = _magnitude(work, a, a_size, count)
    if used == 0:
        store_i8(out, 0, 48)
        return 1
    chunk: i64 = radix
    digits: i64 = 1
    while chunk * radix <= 0xFFFFFFFF:
        chunk *= radix
        digits += 1
    size: i64 = 0
    while used > 0:
        rest: i64 = _divide_small(work, work, used, chunk)
        if load_i32(work, used * 4 - 4) == 0:
            used -= 1
        i: i64 = 0
        while i < digits and (used > 0 or rest > 0):
            digit: i64 = rest % radix
            rest = rest // radix
            if digit < 10:
                store_i8(out, size, 48 + digit)
            else:
                store_i8(out, size, 87 + digit)
            size += 1
            i += 1
    if _fill(a, a_size) != 0:
        store_i8(out, size, 45)
        size += 1
    i = 0
    while i < size // 2:
        last: i64 = load_i8(out, size - 1 - i)
        store_i8(out, size - 1 - i, load_i8(out, i))
        store_i8(out, i, last)
        i += 1
    return size


@c_abi_typed_export("pcc_integer_from_text", "i64", ("ptr", "i64", "ptr", "i64", "i64"))
def integer_from_text(out: c_ptr, room: i64, text: c_ptr, size: i64, radix: i64) -> i64:
    """The number that these digits without a sign mean, or -1 if a byte is no digit. Room: 8 bytes more than digits."""
    used: i64 = 0
    at: i64 = 0
    while at < size:
        factor: i64 = 1
        carry: i64 = 0
        while at < size and factor * radix <= 0xFFFFFFFF:
            digit: i64 = load_i8(text, at) & 255
            if 48 <= digit <= 57:
                digit -= 48
            elif 97 <= digit <= 122:
                digit -= 87
            elif 65 <= digit <= 90:
                digit -= 55
            else:
                return -1
            if digit >= radix:
                return -1
            carry = carry * radix + digit
            factor *= radix
            at += 1
        i: i64 = 0
        while i < used:
            value: i64 = (load_i32(out, i * 4) & 0xFFFFFFFF) * factor + carry
            store_i32(out, i * 4, value & 0xFFFFFFFF)
            carry = logical_shift_right_i64(value, 32)
            i += 1
        if carry != 0:
            store_i32(out, used * 4, carry)
            used += 1
    return _signed(out, used, 0)


@c_abi_typed_export("pcc_integer_from_float", "i64", ("ptr", "i64", "f64"))
def integer_from_float(out: c_ptr, room: i64, value: float) -> i64:
    """The integer that a floating-point number is, or -1 if it is none. Room: 136 bytes."""
    if not value - value == 0.0:
        return -1
    low: i64 = 0  # Bytes of zeros: a number of this size is a multiple of 1024.
    while value >= 4611686018427387904.0 or value <= -4611686018427387904.0:
        value = value * 0.00390625
        low += 1
    whole: i64 = float_to_i64(value)
    if not i64_to_float(whole) == value:
        return -1
    memset(out, 0, low)
    store_i32(out, low, whole & 0xFFFFFFFF)
    store_i32(out, low + 4, whole >> 32 & 0xFFFFFFFF)
    return _trim(out, low + 8)


@c_abi_typed_export("pcc_integer_to_float", "f64", ("ptr", "i64"))
def integer_to_float(a: c_ptr, a_size: i64) -> float:
    """The nearest floating-point number, the even one of two, or an infinity."""
    low: i64 = a_size - 8
    if low < 0:
        low = 0
    value: i64 = _fill(a, a_size)
    i: i64 = a_size - 1
    while i >= low:
        value = value << 8 | load_i8(a, i) & 255
        i -= 1
    # These bits are more than a float has. What is below them matters only when it is not zero.
    while i >= 0:
        if load_i8(a, i) != 0:
            value = value | 1
            break
        i -= 1
    found: float = i64_to_float(value)
    if low > 128:
        low = 128
    while low > 0:
        found = found * 256.0
        low -= 1
    return found
