"""Texts of 16-bit units, as JavaScript and Java have them, in the forms of bytes.

A unit is two bytes here, the high one first. That is how the functional layer
keeps a text. The callers hold both buffers: three bytes of UTF-8 are enough
for a unit, and one unit for a byte of any form.
"""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_ptr
from pcc.unsafe import load_i8, load_i32, load_i64, store_i8, store_i32, store_i64

__pcc_freestanding__ = True

# What is set in four units at once when one is not ASCII: the high bytes, and
# the highest bits of the low ones.
WIDE = -9151454082924314369


@c_abi_typed_export("pcc_units_unit", "i64", ("ptr", "i64"))
def _unit(units: c_ptr, at: i64) -> i64:
    return (load_i8(units, at * 2) & 255) << 8 | load_i8(units, at * 2 + 1) & 255


@c_abi_typed_export("pcc_units_put", "void", ("ptr", "i64", "i64"))
def _put(units: c_ptr, at: i64, unit: i64) -> None:
    store_i8(units, at * 2, unit >> 8)
    store_i8(units, at * 2 + 1, unit)


@c_abi_typed_export("pcc_units_to_utf8", "i64", ("ptr", "ptr", "i64"))
def to_utf8(out: c_ptr, units: c_ptr, count: i64) -> i64:
    """Write ``count`` units as UTF-8, half a pair as U+FFFD, and return the number of bytes."""
    at: i64 = 0
    end: i64 = 0
    while at < count:
        if at + 4 <= count:
            word: i64 = load_i64(units, at * 2)
            if word & WIDE == 0:
                store_i32(out, end, (word >> 8) & 255 | (word >> 16) & 65280
                          | (word >> 24) & 16711680 | (word >> 32) & 4278190080)
                at += 4
                end += 4
                continue
        code: i64 = _unit(units, at)
        at += 1
        if code < 128:
            store_i8(out, end, code)
            end += 1
            continue
        if code < 2048:
            store_i8(out, end, 192 | code >> 6)
            store_i8(out, end + 1, 128 | code & 63)
            end += 2
            continue
        if code >= 55296 and code < 57344:
            low: i64 = 0
            if code < 56320 and at < count:
                low = _unit(units, at)
            if low >= 56320 and low < 57344:
                at += 1
                code = 65536 + ((code - 55296) << 10) + low - 56320
                store_i8(out, end, 240 | code >> 18)
                store_i8(out, end + 1, 128 | (code >> 12) & 63)
                store_i8(out, end + 2, 128 | (code >> 6) & 63)
                store_i8(out, end + 3, 128 | code & 63)
                end += 4
                continue
            code = 65533
        store_i8(out, end, 224 | code >> 12)
        store_i8(out, end + 1, 128 | (code >> 6) & 63)
        store_i8(out, end + 2, 128 | code & 63)
        end += 3
    return end


@c_abi_typed_export("pcc_units_utf8_size", "i64", ("ptr", "i64"))
def utf8_size(units: c_ptr, count: i64) -> i64:
    """How many bytes ``pcc_units_to_utf8`` writes."""
    at: i64 = 0
    size: i64 = 0
    while at < count:
        if at + 4 <= count and load_i64(units, at * 2) & WIDE == 0:
            at += 4
            size += 4
            continue
        code: i64 = _unit(units, at)
        at += 1
        size += 1
        if code >= 128:
            size += 1
        if code >= 2048:
            size += 1
        if code >= 55296 and code < 56320 and at < count:
            low: i64 = _unit(units, at)
            if low >= 56320 and low < 57344:
                at += 1
                size += 1
    return size


@c_abi_typed_export("pcc_units_sequence", "i64", ("ptr", "i64", "i64"))
def _sequence(data: c_ptr, at: i64, size: i64) -> i64:
    """The character that starts at ``at``, times 8, and its number of bytes.

    Not a character: minus the number of bytes that one U+FFFD stands for, and
    0 when more bytes could complete one.
    """
    first: i64 = load_i8(data, at) & 255
    if first < 128:
        return first << 3 | 1
    if first < 194 or first > 244:
        return -1
    length: i64 = 2
    code: i64 = first & 31
    lowest: i64 = 128
    highest: i64 = 191
    if first >= 240:
        length = 4
        code = first & 7
        if first == 240:
            lowest = 144
        if first == 244:
            highest = 143
    elif first >= 224:
        length = 3
        code = first & 15
        if first == 224:
            lowest = 160
        if first == 237:
            highest = 159
    done: i64 = 1
    while done < length:
        if at + done >= size:
            return 0
        byte: i64 = load_i8(data, at + done) & 255
        if byte < lowest or byte > highest:
            return 0 - done
        lowest = 128
        highest = 191
        code = code << 6 | byte & 63
        done += 1
    return code << 3 | length


@c_abi_typed_export("pcc_utf8_valid", "i64", ("ptr", "i64"))
def valid_utf8(data: c_ptr, n: i64) -> i64:
    at: i64 = 0
    while at < n:
        found: i64 = _sequence(data, at, n)
        if found <= 0:
            return 0
        at += found & 7
    return 1


@c_abi_typed_export("pcc_utf8_rune_count", "i64", ("ptr", "i64"))
def rune_count(data: c_ptr, n: i64) -> i64:
    """One rune for each invalid byte, including a truncated final sequence."""
    at: i64 = 0
    count: i64 = 0
    while at < n:
        found: i64 = _sequence(data, at, n)
        at += (found & 7) if found > 0 else 1
        count += 1
    return count


@c_abi_typed_export("pcc_utf8_advance", "i64", ("ptr", "i64", "i64", "i64"))
def utf8_advance(data: c_ptr, n: i64, start: i64, count: i64) -> i64:
    """Skip at most count runes from a byte boundary, stopping at the end."""
    at: i64 = start
    if at < 0:
        at = 0
    if at > n:
        return n
    while count > 0 and at < n:
        found: i64 = _sequence(data, at, n)
        at += (found & 7) if found > 0 else 1
        count -= 1
    return at


@c_abi_typed_export("pcc_utf8_full_rune", "i64", ("ptr", "i64"))
def full_rune(data: c_ptr, n: i64) -> i64:
    if n == 0:
        return 0
    return 0 if _sequence(data, 0, n) == 0 else 1


@c_abi_typed_export("pcc_utf8_boundary", "i64", ("ptr", "i64", "i64"))
def boundary(data: c_ptr, n: i64, index: i64) -> i64:
    """A byte index into a known valid UTF-8 string."""
    if index < 0 or index > n:
        return 0
    if index == n:
        return 1
    return 0 if (load_i8(data, index) & 192) == 128 else 1


@c_abi_typed_export("pcc_utf8_rune_len", "i64", ("i64",))
def rune_length(code: i64) -> i64:
    if code < 0 or code > 1114111 or (code >= 55296 and code < 57344):
        return -1
    if code < 128:
        return 1
    if code < 2048:
        return 2
    return 3 if code < 65536 else 4


@c_abi_typed_export("pcc_units_of_utf8", "i64", ("ptr", "ptr", "i64"))
def of_utf8(out: c_ptr, data: c_ptr, size: i64) -> i64:
    """Write the units of ``size`` bytes of UTF-8 and return their number.

    What is no character becomes U+FFFD in the way of the Encoding Standard.
    """
    at: i64 = 0
    end: i64 = 0
    while at < size:
        if at + 4 <= size:
            word: i64 = load_i32(data, at) & 4294967295
            if word & 2155905152 == 0:
                store_i64(out, end * 2, (word & 127) << 8 | (word & 32512) << 16
                          | (word & 8323072) << 24 | (word & 2130706432) << 32)
                at += 4
                end += 4
                continue
        found: i64 = _sequence(data, at, size)
        if found <= 0:
            _put(out, end, 65533)
            end += 1
            if found == 0:
                return end
            at -= found
            continue
        code: i64 = found >> 3
        at += found & 7
        if code >= 65536:
            _put(out, end, 55296 + ((code - 65536) >> 10))
            end += 1
            code = 56320 + ((code - 65536) & 1023)
        _put(out, end, code)
        end += 1
    return end


@c_abi_typed_export("pcc_utf8_unfinished", "i64", ("ptr", "i64"))
def unfinished(data: c_ptr, size: i64) -> i64:
    """How many bytes at the end start a character that more bytes could complete."""
    back: i64 = 1
    while back <= 3 and back <= size:
        byte: i64 = load_i8(data, size - back) & 255
        if byte < 128 or byte >= 192:
            if byte >= 192 and _sequence(data, size - back, size) == 0:
                return back
            return 0
        back += 1
    return 0


@c_abi_typed_export("pcc_units_to_bytes", "void", ("ptr", "ptr", "i64"))
def to_bytes(out: c_ptr, units: c_ptr, count: i64) -> None:
    """The low byte of each unit: Latin-1 without a check."""
    at: i64 = 0
    while at < count:
        store_i8(out, at, load_i8(units, at * 2 + 1))
        at += 1


@c_abi_typed_export("pcc_units_of_bytes", "void", ("ptr", "ptr", "i64", "i64"))
def of_bytes(out: c_ptr, data: c_ptr, size: i64, mask: i64) -> None:
    """A unit for each byte: Latin-1 with mask 255, ASCII with 127."""
    at: i64 = 0
    while at < size:
        store_i8(out, at * 2, 0)
        store_i8(out, at * 2 + 1, load_i8(data, at) & mask)
        at += 1


@c_abi_typed_export("pcc_units_swap", "void", ("ptr", "ptr", "i64"))
def swap(out: c_ptr, data: c_ptr, count: i64) -> None:
    """``count`` units with the low byte first from units with the high byte first, or back."""
    at: i64 = 0
    while at < count * 2:
        low: i64 = load_i8(data, at)
        store_i8(out, at, load_i8(data, at + 1))
        store_i8(out, at + 1, low)
        at += 2


@c_abi_typed_export("pcc_units_digit", "i64", ("i64",))
def _digit(unit: i64) -> i64:
    if unit >= 48 and unit <= 57:
        return unit - 48
    lower: i64 = unit | 32
    if lower >= 97 and lower <= 102:
        return lower - 87
    return -1


@c_abi_typed_export("pcc_units_of_hex", "void", ("ptr", "ptr", "i64"))
def of_hex(out: c_ptr, data: c_ptr, size: i64) -> None:
    """Two units with small hexadecimal digits for each byte."""
    at: i64 = 0
    while at < size:
        high: i64 = (load_i8(data, at) >> 4) & 15
        low: i64 = load_i8(data, at) & 15
        _put(out, at * 2, high + 48 if high < 10 else high + 87)
        _put(out, at * 2 + 1, low + 48 if low < 10 else low + 87)
        at += 1


@c_abi_typed_export("pcc_units_to_hex_bytes", "i64", ("ptr", "ptr", "i64"))
def to_hex_bytes(out: c_ptr, units: c_ptr, count: i64) -> i64:
    """The bytes that pairs of digits name, up to what is no pair, and their number."""
    at: i64 = 0
    while at * 2 + 1 < count:
        high: i64 = _digit(_unit(units, at * 2))
        low: i64 = _digit(_unit(units, at * 2 + 1))
        if high < 0 or low < 0:
            return at
        store_i8(out, at, high << 4 | low)
        at += 1
    return at
