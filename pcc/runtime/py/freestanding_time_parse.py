"""Owned C-locale strptime, POSIX.1-2017 strptime().

The counterpart of freestanding_time_format. White space in the format takes
any white space of the input, and before a number, too. After the last
conversion the year, month and day give the day of the week and of the year,
and a day of the year or a week with its day gives the date. Every other member
of the struct tm keeps its value.

The GNU conversions %F, %G, %g, %k, %l, %u, %V, %z and %Z are here as in glibc:
a numbered ISO week and a zone name are read and not used. `%s`, which needs
the local time zone, fails as an unknown conversion.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, extern
from pcc.unsafe import (
    cstr, load_i8, load_i32, load_i64, null, ptr_add, ptr_diff, ptr_is_null, stack_alloc, store_i32, store_i64,
)

__pcc_freestanding__ = True

# Platform struct tm: nine C int fields, then tm_gmtoff.
TM_HOUR_OFFSET = 8

# What one call has read, as i64 fields.
READ = 0  # The bits YEAR, MONTH, DAY_OF_MONTH, DAY_OF_YEAR and DAY_OF_WEEK.
AFTERNOON = 8
HOUR_OF_12 = 16
CENTURY = 24
YEAR_OF_CENTURY = 32
WEEK = 40
WEEK_START = 48
STATE_SIZE = 56
YEAR = 1
MONTH = 2
DAY_OF_MONTH = 4
DAY_OF_YEAR = 8
DAY_OF_WEEK = 16

floor_div = extern("pcc_time_format_floor_div", (c_int64, c_int64), c_int64)
floor_mod = extern("pcc_time_format_floor_mod", (c_int64, c_int64), c_int64)
days_from_civil = extern("pcc_time_days_from_civil", (c_int64, c_int64, c_int64), c_int64)
word = extern("pcc_time_format_word", (c_int64, c_int64, c_int64), c_ptr)


@c_abi_export("pcc_time_parse_blanks")
def blanks(text: c_ptr) -> i64:
    count: i64 = 0
    while True:
        code: i64 = load_i8(text, count) & 255
        if code != 32 and (code < 9 or code > 13):
            return count
        count = count + 1


@c_abi_export("pcc_time_parse_number")
def number(text: c_ptr, width: i64, low: i64, high: i64, value: c_ptr) -> i64:
    # The length of a number of up to `width` digits after blanks, or 0.
    index: i64 = blanks(text)
    end: i64 = index + width
    result: i64 = 0
    digits: i64 = 0
    while index < end:
        code: i64 = load_i8(text, index) & 255
        if code < 48 or code > 57:
            break
        result = result * 10 + code - 48
        digits = digits + 1
        index = index + 1
    if digits == 0 or result < low or result > high:
        return 0
    store_i64(value, 0, result)
    return index


@c_abi_export("pcc_time_parse_same")
def same(text: c_ptr, expected: c_ptr) -> i64:
    # The length of `expected` if the input starts with it in any case, or 0.
    index: i64 = 0
    while load_i8(expected, index) != 0:
        left: i64 = load_i8(text, index) & 255
        right: i64 = load_i8(expected, index) & 255
        if left >= 65 and left <= 90:
            left = left + 32
        if right >= 65 and right <= 90:
            right = right + 32
        if left != right:
            return 0
        index = index + 1
    return index


@c_abi_export("pcc_time_parse_word")
def named(text: c_ptr, month: i64, count: i64, value: c_ptr) -> i64:
    # The length of a full or abbreviated name of a month or a weekday, or 0.
    index: i64 = 0
    while index < count:
        size: i64 = same(text, word(index, month, 1))
        if size == 0:
            size = same(text, word(index, month, 0))
        if size != 0:
            store_i64(value, 0, index)
            return size
        index = index + 1
    return 0


@c_abi_export("pcc_time_parse_offset")
def offset(text: c_ptr, tm: c_ptr) -> i64:
    # The length of `Z`, `+hh`, `+hhmm` or `+hh:mm`, or 0.
    index: i64 = blanks(text)
    sign: i64 = load_i8(text, index)
    index = index + 1
    if sign == 90:
        store_i64(tm, 40, 0)
        return index
    if sign != 43 and sign != 45:
        return 0
    seconds: i64 = 0
    digits: i64 = 0
    while digits < 4:
        code: i64 = load_i8(text, index) & 255
        if code == 58 and digits == 2:
            index = index + 1
            code = load_i8(text, index) & 255
        if code < 48 or code > 57:
            break
        scale: i64 = 36000 if digits == 0 else 3600 if digits == 1 else 600 if digits == 2 else 60
        if digits == 2 and code > 53:
            return 0
        seconds = seconds + (code - 48) * scale
        digits = digits + 1
        index = index + 1
    if digits != 2 and digits != 4:
        return 0
    if seconds > 50400:
        return 0
    store_i64(tm, 40, 0 - seconds if sign == 45 else seconds)
    return index


@c_abi_export("pcc_time_parse_fields")
def fields(text: c_ptr, fmt: c_ptr, tm: c_ptr, state: c_ptr) -> c_ptr:
    # Reads the input along the format. Returns what is left, or null.
    position: i64 = 0
    at: i64 = 0
    slot = stack_alloc(8)
    while load_i8(fmt, position) != 0:
        code: i64 = load_i8(fmt, position) & 255
        position = position + 1
        if code == 32 or (code >= 9 and code <= 13):
            at = at + blanks(ptr_add(text, at))
            continue
        if code == 37:
            code = load_i8(fmt, position) & 255
            position = position + 1
            if code == 69 or code == 79:
                code = load_i8(fmt, position) & 255
                position = position + 1
            if code == 0:
                return null()
            if code == 110 or code == 116:
                at = at + blanks(ptr_add(text, at))
                continue
        else:
            if (load_i8(text, at) & 255) != code:
                return null()
            at = at + 1
            continue
        if code == 37:
            if load_i8(text, at) != 37:
                return null()
            at = at + 1
            continue
        here = ptr_add(text, at)
        size: i64 = 0
        composite = cstr("")
        if code == 99: composite = cstr("%a %b %e %H:%M:%S %Y")
        elif code == 120 or code == 68: composite = cstr("%m/%d/%y")
        elif code == 88 or code == 84: composite = cstr("%H:%M:%S")
        elif code == 70: composite = cstr("%Y-%m-%d")
        elif code == 82: composite = cstr("%H:%M")
        elif code == 114: composite = cstr("%I:%M:%S %p")
        if load_i8(composite, 0) != 0:
            rest = fields(here, composite, tm, state)
            if ptr_is_null(rest):
                return null()
            at = ptr_diff(rest, text)
            continue
        seen: i64 = 0
        if code == 97 or code == 65:
            size = named(here, 0, 7, slot)
            if size != 0:
                store_i32(tm, 24, load_i64(slot, 0))
            seen = DAY_OF_WEEK
        elif code == 98 or code == 66 or code == 104:
            size = named(here, 1, 12, slot)
            if size != 0:
                store_i32(tm, 16, load_i64(slot, 0))
            seen = MONTH
        elif code == 112:
            size = same(here, cstr("AM"))
            store_i64(state, AFTERNOON, 0)
            if size == 0:
                size = same(here, cstr("PM"))
                store_i64(state, AFTERNOON, 1)
        elif code == 122:
            size = offset(here, tm)
        elif code == 90:
            size = blanks(here)
            while load_i8(here, size) != 0 and blanks(ptr_add(here, size)) == 0:
                size = size + 1
            at = at + size
            continue
        else:
            width: i64 = 2
            low: i64 = 0
            high: i64 = 99
            place: i64 = -1
            less: i64 = 0
            if code == 100 or code == 101: place = 12; low = 1; high = 31; seen = DAY_OF_MONTH
            elif code == 72 or code == 107: place = TM_HOUR_OFFSET; high = 23
            elif code == 73 or code == 108: low = 1; high = 12
            elif code == 106: place = 28; width = 3; low = 1; high = 366; less = 1; seen = DAY_OF_YEAR
            elif code == 109: place = 16; low = 1; high = 12; less = 1; seen = MONTH
            elif code == 77: place = 4; high = 59
            elif code == 83: place = 0; high = 60
            elif code == 119: place = 24; width = 1; high = 6; seen = DAY_OF_WEEK
            elif code == 117: width = 1; low = 1; high = 7; seen = DAY_OF_WEEK
            elif code == 89: place = 20; width = 4; high = 9999; less = 1900; seen = YEAR
            elif code == 67 or code == 121: seen = YEAR
            elif code == 85 or code == 87: high = 53
            elif code == 86: low = 1; high = 53
            elif code == 71: width = 4; high = 9999
            elif code != 103:
                return null()
            size = number(here, width, low, high, slot)
            if size != 0:
                value: i64 = load_i64(slot, 0)
                if place != -1: store_i32(tm, place, value - less)
                if code == 72 or code == 107:
                    store_i64(state, HOUR_OF_12, -1)
                elif code == 73 or code == 108:
                    store_i64(state, HOUR_OF_12, value % 12)
                elif code == 117:
                    store_i32(tm, 24, value % 7)
                elif code == 89:
                    store_i64(state, CENTURY, -1)
                    store_i64(state, YEAR_OF_CENTURY, -1)
                elif code == 67:
                    store_i64(state, CENTURY, value)
                elif code == 121:
                    store_i64(state, YEAR_OF_CENTURY, value)
                elif code == 85 or code == 87:
                    store_i64(state, WEEK, value)
                    store_i64(state, WEEK_START, 1 if code == 87 else 0)
        if size == 0:
            return null()
        at = at + size
        store_i64(state, READ, load_i64(state, READ) | seen)
    return ptr_add(text, at)


@c_abi_export("pcc_time_parse_complete")
def complete(tm: c_ptr, state: c_ptr) -> None:
    # Stores what follows from the members that the input gives.
    read: i64 = load_i64(state, READ)
    if load_i64(state, HOUR_OF_12) != -1:
        hour: i64 = load_i64(state, HOUR_OF_12)
        store_i32(tm, TM_HOUR_OFFSET, hour + 12 if load_i64(state, AFTERNOON) == 1 else hour)
    century: i64 = load_i64(state, CENTURY)
    short: i64 = load_i64(state, YEAR_OF_CENTURY)
    if century != -1 or short != -1:
        if century == -1:
            century = 19 if short >= 69 else 20
        store_i32(tm, 20, century * 100 + (0 if short == -1 else short) - 1900)
    if not (read & YEAR):
        return
    year: i64 = load_i32(tm, 20) + 1900
    first: i64 = days_from_civil(year, 1, 1)
    if not (read & DAY_OF_YEAR):
        if (read & MONTH) and (read & DAY_OF_MONTH):
            store_i32(tm, 28, days_from_civil(year, load_i32(tm, 16) + 1, load_i32(tm, 12)) - first)
        elif load_i64(state, WEEK) != -1:
            start: i64 = load_i64(state, WEEK_START)
            if not (read & DAY_OF_WEEK):
                store_i32(tm, 24, start)
            day: i64 = floor_mod(start - (first + 4), 7) + (load_i64(state, WEEK) - 1) * 7
            day = day + (load_i32(tm, 24) - start + 7) % 7
            if day < 0:
                year = year - 1
                first = days_from_civil(year, 1, 1)
                day = day + days_from_civil(year + 1, 1, 1) - first
                store_i32(tm, 20, year - 1900)
            store_i32(tm, 28, day)
        else:
            return
    today: i64 = first + load_i32(tm, 28)
    if not (read & MONTH) or not (read & DAY_OF_MONTH):
        month: i64 = 1
        while month < 12 and days_from_civil(year, month + 1, 1) <= today:
            month = month + 1
        if not (read & MONTH):
            store_i32(tm, 16, month - 1)
        if not (read & DAY_OF_MONTH):
            store_i32(tm, 12, today - days_from_civil(year, month, 1) + 1)
    if not (read & DAY_OF_WEEK):
        store_i32(tm, 24, floor_mod(today + 4, 7))


@c_abi_export("strptime")
def strptime(text: c_ptr, fmt: c_ptr, tm: c_ptr) -> c_ptr:
    state = stack_alloc(STATE_SIZE)
    store_i64(state, READ, 0)
    index: i64 = 8
    while index < STATE_SIZE:
        store_i64(state, index, -1)
        index = index + 8
    rest = fields(text, fmt, tm, state)
    if ptr_is_null(rest):
        return null()
    complete(tm, state)
    return rest
