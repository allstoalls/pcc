"""The loops of base64 over raw memory, for binascii.

The callers hold both buffers and hand over a part at a time, so that a long
one does not keep other threads waiting.
"""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_ptr
from pcc.unsafe import load_i8, load_i64, logical_shift_left_i64, ptr_add, store_i8, store_i64

__pcc_freestanding__ = True

# What a decode table holds for a character that is no digit.
PAD = 64
IGNORED = 254

# The state of a decoder, one word each.
AT = 0  # characters read
WRITTEN = 8  # bytes written
POSITION = 16  # digits of an unfinished group
HELD = 24  # their bits that are in no byte yet
PADS = 32  # "=" since the last digit

PADDED = 1
STRICT = 2
PAD_IGNORED = 4

# The results of a decoder that stops early. binascii.py has the messages.
LEADING_PAD = 1
EXCESS_PAD = 2
PAD_NOT_ALLOWED = 3
NOT_BASE64 = 4
DATA_AFTER_PAD = 5
PAD_INSIDE = 6
ONE_DIGIT = 7


@c_abi_typed_export("pcc_base64_encode", "i64", ("ptr", "ptr", "i64", "ptr", "i64"))
def encode(out: c_ptr, data: c_ptr, size: i64, digits: c_ptr, padded: i64) -> i64:
    """Write the characters for ``size`` bytes and return how many they are."""
    at: i64 = 0
    end: i64 = 0
    while at + 8 <= size:
        # Two groups of three bytes. The first byte is the lowest of the word.
        word: i64 = load_i64(data, at)
        low: i64 = ((load_i8(digits, (word >> 2) & 63) & 255)
                    | (load_i8(digits, (word << 4) & 48 | (word >> 12) & 15) & 255) << 8
                    | (load_i8(digits, (word >> 6) & 60 | (word >> 22) & 3) & 255) << 16
                    | (load_i8(digits, (word >> 16) & 63) & 255) << 24)
        high: i64 = ((load_i8(digits, (word >> 26) & 63) & 255)
                     | (load_i8(digits, (word >> 20) & 48 | (word >> 36) & 15) & 255) << 8
                     | (load_i8(digits, (word >> 30) & 60 | (word >> 46) & 3) & 255) << 16
                     | (load_i8(digits, (word >> 40) & 63) & 255) << 24)
        store_i64(out, end, low | logical_shift_left_i64(high, 32))
        at += 6
        end += 8
    while at + 3 <= size:
        held: i64 = (load_i8(data, at) & 255) << 16 | (load_i8(data, at + 1) & 255) << 8 | load_i8(data, at + 2) & 255
        store_i8(out, end, load_i8(digits, held >> 18))
        store_i8(out, end + 1, load_i8(digits, (held >> 12) & 63))
        store_i8(out, end + 2, load_i8(digits, (held >> 6) & 63))
        store_i8(out, end + 3, load_i8(digits, held & 63))
        at += 3
        end += 4
    if at < size:
        held = (load_i8(data, at) & 255) << 16
        if at + 1 < size:
            held = held | (load_i8(data, at + 1) & 255) << 8
        store_i8(out, end, load_i8(digits, held >> 18))
        store_i8(out, end + 1, load_i8(digits, (held >> 12) & 63))
        end += 2
        if at + 1 < size:
            store_i8(out, end, load_i8(digits, (held >> 6) & 63))
            end += 1
        while padded != 0 and end & 3 != 0:
            store_i8(out, end, 61)
            end += 1
    return end


@c_abi_typed_export("pcc_base64_decode_groups", "i64", ("ptr", "ptr", "i64", "ptr"))
def decode_groups(out: c_ptr, data: c_ptr, size: i64, table: c_ptr) -> i64:
    """Decode groups of four digits up to another character, and count them."""
    at: i64 = 0
    end: i64 = 0
    while at + 4 <= size:
        first: i64 = load_i8(table, load_i8(data, at) & 255) & 255
        second: i64 = load_i8(table, load_i8(data, at + 1) & 255) & 255
        third: i64 = load_i8(table, load_i8(data, at + 2) & 255) & 255
        fourth: i64 = load_i8(table, load_i8(data, at + 3) & 255) & 255
        if first | second | third | fourth > 63:
            break
        store_i8(out, end, first << 2 | second >> 4)
        store_i8(out, end + 1, second << 4 | third >> 2)
        store_i8(out, end + 2, third << 6 | fourth)
        at += 4
        end += 3
    return at >> 2


@c_abi_typed_export("pcc_base64_decode", "i64", ("ptr", "ptr", "ptr", "i64", "ptr", "i64"))
def decode(state: c_ptr, out: c_ptr, data: c_ptr, size: i64, table: c_ptr, rules: i64) -> i64:
    """Read the characters before ``size``: 0, or the reason to stop."""
    at: i64 = load_i64(state, AT)
    end: i64 = load_i64(state, WRITTEN)
    position: i64 = load_i64(state, POSITION)
    held: i64 = load_i64(state, HELD)
    pads: i64 = load_i64(state, PADS)
    strict: i64 = rules & STRICT
    pad_ignored: i64 = rules & PAD_IGNORED
    failure: i64 = 0
    while at < size:
        if position == 0 and pads == 0:
            groups: i64 = decode_groups(ptr_add(out, end), ptr_add(data, at), size - at, table)
            at += groups * 4
            end += groups * 3
            if at >= size:
                break
        digit: i64 = load_i8(table, load_i8(data, at) & 255) & 255
        at += 1
        if digit == PAD and rules & PADDED != 0:
            pads += 1
            if position >= 2 and position + pads <= 4 or pad_ignored != 0:
                continue
            if position == 1:
                failure = ONE_DIGIT
            elif position == 0 and end == 0:
                failure = LEADING_PAD
            else:
                failure = EXCESS_PAD
            break
        if digit > 63:
            if strict == 0 or digit == IGNORED or digit == PAD and pad_ignored != 0:
                continue
            failure = PAD_NOT_ALLOWED if digit == PAD else NOT_BASE64
            break
        if pads != 0 and pad_ignored == 0:
            failure = DATA_AFTER_PAD if position + pads == 4 else PAD_INSIDE
            break
        pads = 0
        if position == 0:
            held = digit
            position = 1
        elif position == 1:
            store_i8(out, end, held << 2 | digit >> 4)
            end += 1
            held = digit & 15
            position = 2
        elif position == 2:
            store_i8(out, end, held << 4 | digit >> 2)
            end += 1
            held = digit & 3
            position = 3
        else:
            store_i8(out, end, held << 6 | digit)
            end += 1
            held = 0
            position = 0
    store_i64(state, AT, at)
    store_i64(state, WRITTEN, end)
    store_i64(state, POSITION, position)
    store_i64(state, HELD, held)
    store_i64(state, PADS, pads)
    return failure
