"""Byte pattern matching for Darwin and Linux, with their own flag values."""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import cstr, load_i8, ptr_add, target_sys_platform

__pcc_freestanding__ = True


@c_abi_export("pcc_posix_pattern_byte")
def _byte(text: c_ptr, index: i64) -> i64:
    return load_i8(text, index) & 255


@c_abi_export("pcc_posix_pattern_fold")
def _fold(value: i64, flags: i64) -> i64:
    # FNM_CASEFOLD.
    if flags & 16 != 0 and value >= 65 and value <= 90:
        return value + 32
    return value


@c_abi_export("pcc_posix_pattern_in_class")
def _in_class(name: c_ptr, value: i64) -> i64:
    """Whether the class at name, such as ``alpha:]``, has the character."""
    lower = value >= 97 and value <= 122
    upper = value >= 65 and value <= 90
    digit = value >= 48 and value <= 57
    if _starts(name, cstr("alpha:]")) != 0:
        return 1 if lower or upper else 0
    if _starts(name, cstr("digit:]")) != 0:
        return 1 if digit else 0
    if _starts(name, cstr("alnum:]")) != 0:
        return 1 if lower or upper or digit else 0
    if _starts(name, cstr("upper:]")) != 0:
        return 1 if upper else 0
    if _starts(name, cstr("lower:]")) != 0:
        return 1 if lower else 0
    if _starts(name, cstr("space:]")) != 0:
        return 1 if value == 32 or (value >= 9 and value <= 13) else 0
    if _starts(name, cstr("blank:]")) != 0:
        return 1 if value == 32 or value == 9 else 0
    if _starts(name, cstr("punct:]")) != 0:
        return 1 if value > 32 and value < 127 and not (lower or upper or digit) else 0
    if _starts(name, cstr("print:]")) != 0:
        return 1 if value >= 32 and value < 127 else 0
    if _starts(name, cstr("graph:]")) != 0:
        return 1 if value > 32 and value < 127 else 0
    if _starts(name, cstr("cntrl:]")) != 0:
        return 1 if value < 32 or value == 127 else 0
    if _starts(name, cstr("xdigit:]")) != 0:
        return 1 if digit or (value >= 65 and value <= 70) or (value >= 97 and value <= 102) else 0
    return -1


@c_abi_export("pcc_posix_pattern_starts")
def _starts(text: c_ptr, prefix: c_ptr) -> i64:
    index: i64 = 0
    while _byte(prefix, index) != 0:
        if _byte(text, index) != _byte(prefix, index):
            return 0
        index += 1
    return 1


@c_abi_export("pcc_posix_pattern_bracket")
def _bracket(pattern: c_ptr, start: i64, value: i64, flags: i64) -> i64:
    """Compare a character with the set after ``[``.

    The result is twice the index after ``]``, plus one for a match, or -1
    when the bracket has no end and stands for itself.
    """
    index: i64 = start
    negated: i64 = 0
    if _byte(pattern, index) == 33 or _byte(pattern, index) == 94:
        negated = 1
        index += 1
    first: i64 = index
    matched: i64 = 0
    wanted: i64 = _fold(value, flags)
    while True:
        low: i64 = _byte(pattern, index)
        if low == 93 and index != first:
            break
        if low == 91 and _byte(pattern, index + 1) == 58:
            found: i64 = _in_class(ptr_add(pattern, index + 2), value)
            if found == 0 and flags & 16 != 0:
                # Either case of a letter is in [:upper:] and [:lower:].
                if value >= 65 and value <= 90:
                    found = _in_class(ptr_add(pattern, index + 2), value + 32)
                elif value >= 97 and value <= 122:
                    found = _in_class(ptr_add(pattern, index + 2), value - 32)
            if found >= 0:
                index += 2
                while _byte(pattern, index) != 93:
                    index += 1
                index += 1
                if found == 1:
                    matched = 1
                continue
        if low == 92 and flags & 2 == 0:
            index += 1
            low = _byte(pattern, index)
        if low == 0:
            return -1
        index += 1
        high: i64 = low
        after: i64 = 0
        if _byte(pattern, index) == 45:
            after = _byte(pattern, index + 1)
        if after != 93 and after != 0:
            index += 1
            if after == 92 and flags & 2 == 0:
                index += 1
            high = _byte(pattern, index)
            if high == 0:
                return -1
            index += 1
        if _fold(low, flags) <= wanted and wanted <= _fold(high, flags):
            matched = 1
    return (index + 1) * 2 + (matched ^ negated)


@c_abi_typed_export("fnmatch", "i32", ("ptr", "ptr", "i32"))
def fnmatch_c(pattern: c_ptr, text: c_ptr, flags: i64) -> i64:
    # Darwin numbers FNM_NOESCAPE and FNM_PATHNAME in the opposite order.
    if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105):
        flags = (flags & ~3) | ((flags & 1) << 1) | ((flags & 2) >> 1)
    # FNM_PATHNAME 1, FNM_NOESCAPE 2, FNM_PERIOD 4, FNM_LEADING_DIR 8,
    # FNM_CASEFOLD 16. After a mismatch the last * takes one character more.
    # An earlier * need not: it already ended at the first possible place.
    at: i64 = 0
    position: i64 = 0
    star: i64 = -1
    star_position: i64 = 0
    while True:
        wanted: i64 = _byte(pattern, at)
        value: i64 = _byte(text, position)
        slash = value == 47 and flags & 1 != 0
        period: i64 = 0
        if value == 46 and flags & 4 != 0:
            if position == 0 or (flags & 1 != 0 and _byte(text, position - 1) == 47):
                period = 1
        literal: i64 = 1
        if wanted == 0:
            if value == 0 or (value == 47 and flags & 8 != 0):
                return 0
            literal = 0
        elif wanted == 42:
            if period != 0:
                return 1
            at += 1
            star = at
            star_position = position
            continue
        elif wanted == 63:
            literal = 0
            if value != 0 and not slash and period == 0:
                at += 1
                position += 1
                continue
        elif wanted == 91:
            if value == 0 or slash or period != 0:
                literal = 0
            else:
                end: i64 = _bracket(pattern, at + 1, value, flags)
                if end >= 0:
                    literal = 0
                    if end & 1 != 0:
                        at = end >> 1
                        position += 1
                        continue
        elif wanted == 92 and flags & 2 == 0:
            wanted = _byte(pattern, at + 1)
            if wanted == 0:
                return 1
            if value != 0 and _fold(wanted, flags) == _fold(value, flags):
                at += 2
                position += 1
                continue
            literal = 0
        if literal != 0 and value != 0 and _fold(wanted, flags) == _fold(value, flags):
            at += 1
            position += 1
            continue
        if star < 0:
            return 1
        value = _byte(text, star_position)
        if value == 0 or (value == 47 and flags & 1 != 0):
            return 1
        star_position += 1
        position = star_position
        at = star
