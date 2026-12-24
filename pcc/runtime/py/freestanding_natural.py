"""Arithmetic on natural numbers of any size, for the integers of every language.

A number is an address and a count of 64-bit digits, the lowest first. Nothing
here allocates, knows a sign or reports an error: the caller supplies room for
the results and decides what a division by zero means. docs/design/shared-integers.md
says which language adds what.

A count may include zeros at the top unless a function says otherwise. A result
may be written over an operand only where a function says so. No operation
depends on a carry through a branch, because a carry is not predictable.
"""

from pcc import i64
from pcc.extern import c_abi_export
from pcc.unsafe import (
    load_i8,
    load_i64,
    logical_shift_left_i64,
    logical_shift_right_i64,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i8,
    store_i64,
    unsigned_div_i64,
    unsigned_greater_i64,
    unsigned_less_i64,
    unsigned_mul_high_i64,
)

__pcc_freestanding__ = True


@c_abi_export("pcc_natural_size")
def size(a, count: i64) -> i64:
    """The count without the zeros at the top. Zero has no digits."""
    while count > 0 and load_i64(a, count * 8 - 8) == 0:
        count = count - 1
    return count


@c_abi_export("pcc_natural_word_bits")
def word_bits(word: i64) -> i64:
    """How many bits a word needs, 0 to 64."""
    bits: i64 = 0
    step: i64 = 32
    while step > 0:
        high: i64 = logical_shift_right_i64(word, step)
        if high != 0:
            word = high
            bits = bits + step
        step = step >> 1
    return bits + word


@c_abi_export("pcc_natural_bits")
def bits_of(a, count: i64) -> i64:
    """How many bits a number needs. Zero needs none."""
    count = size(a, count)
    if count == 0:
        return 0
    return (count - 1) * 64 + word_bits(load_i64(a, count * 8 - 8))


@c_abi_export("pcc_natural_compare")
def compare(a, a_count: i64, b, b_count: i64) -> i64:
    """-1, 0 or 1 as a is less than, equal to or greater than b."""
    a_count = size(a, a_count)
    b_count = size(b, b_count)
    if a_count != b_count:
        return -1 if a_count < b_count else 1
    at: i64 = a_count * 8 - 8
    while at >= 0:
        x: i64 = load_i64(a, at)
        y: i64 = load_i64(b, at)
        if x != y:
            return 1 if unsigned_greater_i64(x, y) else -1
        at = at - 8
    return 0


# Addition and subtraction.


@c_abi_export("pcc_natural_add_word")
def add_word(r, a, count: i64, word: i64) -> i64:
    """r = a + word in `count` digits. Returns the carry. r may be a."""
    at: i64 = 0
    end: i64 = count * 8
    while at < end:
        total: i64 = load_i64(a, at) + word
        word = unsigned_less_i64(total, word)
        store_i64(r, at, total)
        at = at + 8
    return word


@c_abi_export("pcc_natural_subtract_word")
def subtract_word(r, a, count: i64, word: i64) -> i64:
    """r = a - word in `count` digits. Returns the borrow. r may be a."""
    at: i64 = 0
    end: i64 = count * 8
    while at < end:
        x: i64 = load_i64(a, at)
        store_i64(r, at, x - word)
        word = unsigned_less_i64(x, word)
        at = at + 8
    return word


@c_abi_export("pcc_natural_add")
def add(r, a, a_count: i64, b, b_count: i64) -> i64:
    """r = a + b in a_count digits, with a_count >= b_count. Returns the carry. r may be a or b."""
    carry: i64 = 0
    at: i64 = 0
    end: i64 = b_count * 8
    while at < end:
        y: i64 = load_i64(b, at)
        total: i64 = load_i64(a, at) + y
        out: i64 = unsigned_less_i64(total, y)
        total = total + carry
        carry = out + unsigned_less_i64(total, carry)
        store_i64(r, at, total)
        at = at + 8
    return add_word(ptr_add(r, end), ptr_add(a, end), a_count - b_count, carry)


@c_abi_export("pcc_natural_subtract")
def subtract(r, a, a_count: i64, b, b_count: i64) -> i64:
    """r = a - b in a_count digits, with a_count >= b_count. Returns the borrow, 1 when a < b. r may be a or b."""
    borrow: i64 = 0
    at: i64 = 0
    end: i64 = b_count * 8
    while at < end:
        x: i64 = load_i64(a, at)
        y: i64 = load_i64(b, at)
        rest: i64 = x - y
        out: i64 = unsigned_less_i64(x, y)
        store_i64(r, at, rest - borrow)
        borrow = out + unsigned_less_i64(rest, borrow)
        at = at + 8
    return subtract_word(ptr_add(r, end), ptr_add(a, end), a_count - b_count, borrow)


# Multiplication.


@c_abi_export("pcc_natural_multiply_word")
def multiply_word(r, a, count: i64, word: i64, carry: i64) -> i64:
    """r = a * word + carry in `count` digits. Returns the digit above them. r may be a."""
    at: i64 = 0
    end: i64 = count * 8
    while at < end:
        x: i64 = load_i64(a, at)
        high: i64 = unsigned_mul_high_i64(x, word)
        low: i64 = x * word + carry
        carry = high + unsigned_less_i64(low, carry)
        store_i64(r, at, low)
        at = at + 8
    return carry


@c_abi_export("pcc_natural_add_product")
def add_product(r, a, count: i64, word: i64) -> i64:
    """r += a * word in `count` digits. Returns the digit to add above them."""
    carry: i64 = 0
    at: i64 = 0
    end: i64 = count * 8
    while at < end:
        x: i64 = load_i64(a, at)
        old: i64 = load_i64(r, at)
        # The carry comes in last, so that the next digit waits for as little as possible.
        low: i64 = x * word + old
        high: i64 = unsigned_mul_high_i64(x, word) + unsigned_less_i64(low, old)
        low = low + carry
        carry = high + unsigned_less_i64(low, carry)
        store_i64(r, at, low)
        at = at + 8
    return carry


@c_abi_export("pcc_natural_subtract_product")
def subtract_product(r, a, count: i64, word: i64) -> i64:
    """r -= a * word in `count` digits. Returns the digit to subtract above them."""
    borrow: i64 = 0
    at: i64 = 0
    end: i64 = count * 8
    while at < end:
        x: i64 = load_i64(a, at)
        old: i64 = load_i64(r, at)
        low: i64 = x * word
        high: i64 = unsigned_mul_high_i64(x, word) + unsigned_less_i64(old, low)
        rest: i64 = old - low
        store_i64(r, at, rest - borrow)
        borrow = high + unsigned_less_i64(rest, borrow)
        at = at + 8
    return borrow


@c_abi_export("pcc_natural_square")
def square(r, a, count: i64) -> None:
    """r = a * a in 2 * count digits. r is apart from a."""
    if count == 0:
        return
    # Each product of two different digits occurs twice. Add them once and double the sum.
    store_i64(r, count * 8, multiply_word(ptr_add(r, 8), ptr_add(a, 8), count - 1, load_i64(a, 0), 0))
    i: i64 = 1
    while i < count:
        above: i64 = add_product(ptr_add(r, i * 16 + 8), ptr_add(a, i * 8 + 8), count - i - 1, load_i64(a, i * 8))
        store_i64(r, (count + i) * 8, above)
        i = i + 1
    store_i64(r, 0, 0)
    carry: i64 = 0
    top: i64 = 0
    i = 0
    while i < count:
        x: i64 = load_i64(a, i * 8)
        low: i64 = load_i64(r, i * 16)
        high: i64 = load_i64(r, i * 16 + 8)
        once: i64 = logical_shift_left_i64(low, 1) | top
        twice: i64 = logical_shift_left_i64(high, 1) | logical_shift_right_i64(low, 63)
        top = logical_shift_right_i64(high, 63)
        product: i64 = x * x + carry
        above: i64 = unsigned_mul_high_i64(x, x) + unsigned_less_i64(product, carry)
        once = once + product
        above = above + unsigned_less_i64(once, product)
        twice = twice + above
        carry = unsigned_less_i64(twice, above)
        store_i64(r, i * 16, once)
        store_i64(r, i * 16 + 8, twice)
        i = i + 1


@c_abi_export("pcc_natural_multiply")
def multiply(r, a, a_count: i64, b, b_count: i64) -> None:
    """r = a * b in a_count + b_count digits. r is apart from a and b, which may be the same."""
    if a_count < b_count:
        multiply(r, b, b_count, a, a_count)
        return
    if ptr_eq(a, b) and a_count == b_count:
        square(r, a, a_count)
        return
    if b_count == 0:
        i: i64 = 0
        while i < a_count:
            store_i64(r, i * 8, 0)
            i = i + 1
        return
    store_i64(r, a_count * 8, multiply_word(r, a, a_count, load_i64(b, 0), 0))
    i: i64 = 1
    while i < b_count:
        store_i64(r, (a_count + i) * 8, add_product(ptr_add(r, i * 8), a, a_count, load_i64(b, i * 8)))
        i = i + 1


# Shifts.


@c_abi_export("pcc_natural_shift_left")
def shift_left(r, a, count: i64, distance: i64) -> None:
    """r = a << distance in count + distance // 64 + 1 digits. r may be a."""
    words: i64 = distance >> 6
    bits: i64 = distance & 63
    # Shifting by 1 and then by the rest avoids a shift by 64, which has no meaning.
    rest: i64 = 63 - bits
    above: i64 = 0
    i: i64 = count - 1
    while i >= 0:
        x: i64 = load_i64(a, i * 8)
        carried: i64 = logical_shift_right_i64(logical_shift_right_i64(x, 1), rest)
        store_i64(r, (i + words + 1) * 8, above | carried)
        above = logical_shift_left_i64(x, bits)
        i = i - 1
    store_i64(r, words * 8, above)
    i = 0
    while i < words:
        store_i64(r, i * 8, 0)
        i = i + 1


@c_abi_export("pcc_natural_shift_right")
def shift_right(r, a, count: i64, distance: i64) -> i64:
    """r = a >> distance in count - distance // 64 digits. Returns 1 when a bit that was set is lost. r may be a."""
    words: i64 = distance >> 6
    bits: i64 = distance & 63
    rest: i64 = 63 - bits
    lost: i64 = 0
    i: i64 = 0
    while i < words and i < count:
        lost = lost | load_i64(a, i * 8)
        i = i + 1
    if words >= count:
        return 1 if lost != 0 else 0
    x: i64 = load_i64(a, words * 8)
    lost = lost | logical_shift_left_i64(logical_shift_left_i64(x, 1), rest) if bits != 0 else lost
    i = words + 1
    while i < count:
        above: i64 = load_i64(a, i * 8)
        carried: i64 = logical_shift_left_i64(logical_shift_left_i64(above, 1), rest)
        store_i64(r, (i - words - 1) * 8, logical_shift_right_i64(x, bits) | carried)
        x = above
        i = i + 1
    store_i64(r, (count - words - 1) * 8, logical_shift_right_i64(x, bits))
    return 1 if lost != 0 else 0


# Division. A machine divides two digits by one slowly or not at all, so the
# loops multiply by the reciprocal of the divisor's highest digit instead
# (Möller and Granlund, "Improved division by invariant integers", 2011).


@c_abi_export("pcc_natural_reciprocal")
def reciprocal(d: i64) -> i64:
    """(2**128 - 1) // d - 2**64 for a digit d whose highest bit is set."""
    # The numerator is (2**64 - 1 - d, 2**64 - 1). Divide it by d in two steps of 32 bits each.
    high: i64 = logical_shift_right_i64(d, 32)
    low: i64 = d & 4294967295
    result: i64 = 0
    above: i64 = ~d
    step: i64 = 0
    while step < 2:
        q: i64 = unsigned_div_i64(above, high)
        rest: i64 = above - q * high
        # q is at most 2 too large, and it may need 33 bits.
        while logical_shift_right_i64(q, 32) != 0 or unsigned_greater_i64(
            q * low, logical_shift_left_i64(rest, 32) | 4294967295
        ):
            q = q - 1
            rest = rest + high
            if logical_shift_right_i64(rest, 32) != 0:
                break
        above = (logical_shift_left_i64(above, 32) | 4294967295) - q * d
        result = logical_shift_left_i64(result, 32) | q
        step = step + 1
    return result


@c_abi_export("pcc_natural_divide_word")
def divide_word(q, a, count: i64, d: i64) -> i64:
    """q = a // d in `count` digits. Returns a % d. d is not 0. q may be a, or null."""
    bits: i64 = 64 - word_bits(d)
    d = logical_shift_left_i64(d, bits)
    return divide_shifted_word(q, a, count, d, bits, reciprocal(d))


@c_abi_export("pcc_natural_divide_shifted_word")
def divide_shifted_word(q, a, count: i64, d: i64, bits: i64, inverse: i64) -> i64:
    """divide_word by d >> bits, for a d whose highest bit is set."""
    rest: i64 = 63 - bits
    keep: i64 = 0 if ptr_is_null(q) else 1
    # r is the remainder so far, already shifted by `bits` as the divisor is.
    r: i64 = 0
    x: i64 = 0
    i: i64 = count - 1
    if i >= 0:
        x = load_i64(a, i * 8)
        r = logical_shift_right_i64(logical_shift_right_i64(x, 1), rest)
    while i >= 0:
        below: i64 = load_i64(a, i * 8 - 8) if i > 0 else 0
        low: i64 = logical_shift_left_i64(x, bits) | logical_shift_right_i64(logical_shift_right_i64(below, 1), rest)
        x = below
        q0: i64 = inverse * r + low
        q1: i64 = unsigned_mul_high_i64(inverse, r) + r + 1 + unsigned_less_i64(q0, low)
        r = low - q1 * d
        over: i64 = 0 - unsigned_less_i64(q0, r)
        q1 = q1 + over
        r = r + (over & d)
        if not unsigned_greater_i64(d, r):
            q1 = q1 + 1
            r = r - d
        if keep != 0:
            store_i64(q, i * 8, q1)
        i = i - 1
    return logical_shift_right_i64(r, bits)


@c_abi_export("pcc_natural_divide")
def divide(q, r, a, a_count: i64, b, b_count: i64, work) -> None:
    """q = a // b in a_count - b_count + 1 digits, r = a % b in b_count digits.

    b's highest digit is not 0, and a_count >= b_count. `work` has room for
    a_count + b_count + 1 digits and is apart from the rest. q and r are apart
    from each other and may be null or an operand.
    """
    if b_count == 1:
        rest: i64 = divide_word(q, a, a_count, load_i64(b, 0))
        if not ptr_is_null(r):
            store_i64(r, 0, rest)
        return
    # Shift both so that the divisor's highest bit is set. The quotient stays.
    bits: i64 = 64 - word_bits(load_i64(b, b_count * 8 - 8))
    u = work
    v = ptr_add(work, a_count * 8 + 8)
    shift_left(u, a, a_count, bits)
    # The divisor needs no digit more. shift_left would write one, so its highest digit comes last.
    carried: i64 = 0
    i: i64 = 0
    while i < b_count:
        x: i64 = load_i64(b, i * 8)
        store_i64(v, i * 8, logical_shift_left_i64(x, bits) | carried)
        carried = logical_shift_right_i64(logical_shift_right_i64(x, 1), 63 - bits)
        i = i + 1
    d: i64 = load_i64(v, b_count * 8 - 8)
    second: i64 = load_i64(v, b_count * 8 - 16)
    inverse: i64 = reciprocal(d)
    keep: i64 = 0 if ptr_is_null(q) else 1
    j: i64 = a_count - b_count
    while j >= 0:
        part = ptr_add(u, j * 8)
        top: i64 = load_i64(part, b_count * 8)
        next_digit: i64 = load_i64(part, b_count * 8 - 8)
        guess: i64 = -1
        rest: i64 = 0
        fits: i64 = 1
        if unsigned_greater_i64(d, top):
            q0: i64 = inverse * top + next_digit
            guess = unsigned_mul_high_i64(inverse, top) + top + 1 + unsigned_less_i64(q0, next_digit)
            rest = next_digit - guess * d
            over: i64 = 0 - unsigned_less_i64(q0, rest)
            guess = guess + over
            rest = rest + (over & d)
            if not unsigned_greater_i64(d, rest):
                guess = guess + 1
                rest = rest - d
        else:
            # top == d. The largest digit is the guess, and what is left of the first two may need 65 bits.
            rest = next_digit + d
            fits = 1 - unsigned_less_i64(rest, d)
        # Correct the guess by the divisor's second digit. It is then at most 1 too large.
        while fits != 0:
            high: i64 = unsigned_mul_high_i64(guess, second)
            if unsigned_greater_i64(rest, high) or (
                rest == high and not unsigned_greater_i64(guess * second, load_i64(part, b_count * 8 - 16))
            ):
                break
            guess = guess - 1
            rest = rest + d
            fits = 1 - unsigned_less_i64(rest, d)
        above: i64 = subtract_product(part, v, b_count, guess)
        if unsigned_greater_i64(above, top):
            guess = guess - 1
            add(part, part, b_count, v, b_count)
        if keep != 0:
            store_i64(q, j * 8, guess)
        j = j - 1
    if not ptr_is_null(r):
        i = 0
        while i < b_count:
            low: i64 = logical_shift_right_i64(load_i64(u, i * 8), bits)
            if i + 1 < b_count:
                low = low | logical_shift_left_i64(logical_shift_left_i64(load_i64(u, i * 8 + 8), 1), 63 - bits)
            store_i64(r, i * 8, low)
            i = i + 1


# Bit operations. A negative number acts as if its sign had infinitely many bits.


@c_abi_export("pcc_natural_logic")
def logic(r, a, a_count: i64, a_negative: i64, b, b_count: i64, b_negative: i64, operation: i64) -> i64:
    """The magnitude of a & b (operation 0), a | b (1) or a ^ b (2) in max(a_count, b_count) + 1 digits.

    The numbers are signed magnitudes, a flag 0 or 1 for each sign. Returns the
    sign's flag of the result. r may be a or b.
    """
    # -n is ~(n - 1), so a borrow turns each magnitude into its bits, and a carry turns them back.
    a_mask: i64 = 0 - a_negative
    b_mask: i64 = 0 - b_negative
    negative: i64 = a_negative ^ b_negative
    if operation == 0:
        negative = a_negative & b_negative
    elif operation == 1:
        negative = a_negative | b_negative
    mask: i64 = 0 - negative
    a_borrow: i64 = a_negative
    b_borrow: i64 = b_negative
    carry: i64 = negative
    count: i64 = a_count if a_count > b_count else b_count
    i: i64 = 0
    while i <= count:
        x: i64 = load_i64(a, i * 8) if i < a_count else 0
        y: i64 = load_i64(b, i * 8) if i < b_count else 0
        x_bits: i64 = (x - a_borrow) ^ a_mask
        y_bits: i64 = (y - b_borrow) ^ b_mask
        a_borrow = unsigned_less_i64(x, a_borrow)
        b_borrow = unsigned_less_i64(y, b_borrow)
        z: i64 = x_bits ^ y_bits
        if operation == 0:
            z = x_bits & y_bits
        elif operation == 1:
            z = x_bits | y_bits
        z = (z ^ mask) + carry
        carry = unsigned_less_i64(z, carry)
        store_i64(r, i * 8, z)
        i = i + 1
    return negative


# Text of digits in any base from 2 to 36, the highest digit first.


@c_abi_export("pcc_natural_text_step")
def text_step(base: i64) -> i64:
    """How many digits of this base always fit in a word."""
    if base == 10:
        return 19
    step: i64 = 0
    limit: i64 = unsigned_div_i64(-1, base)
    power: i64 = 1
    while not unsigned_greater_i64(power, limit):
        power = power * base
        step = step + 1
    return step


@c_abi_export("pcc_natural_power")
def small_power(base: i64, exponent: i64) -> i64:
    """base ** exponent, which fits in a word."""
    if base == 10 and exponent == 19:
        return -8446744073709551616
    power: i64 = 1
    while exponent > 0:
        power = power * base
        exponent = exponent - 1
    return power


@c_abi_export("pcc_natural_from_text_room")
def from_text_room(length: i64, base: i64) -> i64:
    """How many digits from_text may write for a text of this length."""
    return length // text_step(base) + 1


@c_abi_export("pcc_natural_from_text")
def from_text(r, text, length: i64, base: i64) -> i64:
    """Read a number. Returns its size without zeros at the top, or -1 when a character is no digit of the base."""
    step: i64 = text_step(base)
    power: i64 = small_power(base, step)
    count: i64 = 0
    at: i64 = 0
    # The first piece is the short one. The others then all have the same power.
    end: i64 = length % step
    if end == 0:
        end = step
    while at < length:
        word: i64 = 0
        while at < end:
            byte: i64 = load_i8(text, at) & 255
            digit: i64 = 99
            if byte >= 48 and byte <= 57:
                digit = byte - 48
            elif (byte | 32) >= 97 and (byte | 32) <= 122:
                digit = (byte | 32) - 87
            if digit >= base:
                return -1
            word = word * base + digit
            at = at + 1
        carry: i64 = multiply_word(r, r, count, power, word)
        if carry != 0:
            store_i64(r, count * 8, carry)
            count = count + 1
        end = end + step
    return count


@c_abi_export("pcc_natural_to_text_room")
def to_text_room(count: i64, base: i64) -> i64:
    """How many characters to_text may write for `count` digits."""
    # A word has at most one more digit than always fit in it. The first piece of the text is written whole.
    step: i64 = text_step(base)
    return count * (step + 1) + step


@c_abi_export("pcc_natural_eight_decimals")
def eight_decimals(number: i64) -> i64:
    """The eight characters of a number below 10**8, the first in the lowest byte."""
    # One word holds first two pieces of four digits, then four of two, then eight of one.
    fours: i64 = unsigned_div_i64(number, 10000)
    fours = fours | logical_shift_left_i64(number - fours * 10000, 32)
    hundreds: i64 = logical_shift_right_i64(fours * 10486, 20) & 0x7F0000007F
    twos: i64 = logical_shift_left_i64(fours - hundreds * 100, 16) + hundreds
    tens: i64 = logical_shift_right_i64(twos * 103, 10) & 0xF000F000F000F
    return tens + logical_shift_left_i64(twos - tens * 10, 8) + 0x3030303030303030


@c_abi_export("pcc_natural_to_text")
def to_text(text, room: i64, a, count: i64, base: i64) -> i64:
    """Write a number at the end of a text with this room. Returns its length. a becomes 0."""
    step: i64 = text_step(base)
    power: i64 = small_power(base, step)
    bits: i64 = 64 - word_bits(power)
    power = logical_shift_left_i64(power, bits)
    inverse: i64 = reciprocal(power)
    at: i64 = room
    count = size(a, count)
    while count > 0:
        word: i64 = divide_shifted_word(a, a, count, power, bits, inverse)
        count = size(a, count)
        if base == 10:
            # 3, 8 and 8 characters. The last five of the first eight are written over.
            at = at - 19
            above: i64 = unsigned_div_i64(word, 100000000)
            top: i64 = unsigned_div_i64(above, 100000000)
            store_i64(text, at, logical_shift_right_i64(eight_decimals(top), 40))
            store_i64(text, at + 3, eight_decimals(above - top * 100000000))
            store_i64(text, at + 11, eight_decimals(word - above * 100000000))
        else:
            end: i64 = at - step
            while at > end:
                above: i64 = unsigned_div_i64(word, base)
                digit: i64 = word - above * base
                at = at - 1
                store_i8(text, at, digit + 48 if digit < 10 else digit + 87)
                word = above
    while at < room and load_i8(text, at) == 48:
        at = at + 1
    if at == room:
        at = at - 1
        store_i8(text, at, 48)
    return room - at
