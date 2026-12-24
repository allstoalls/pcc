"""The macOS side of ``_locale``: the system library's locales."""
from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import (
    free, load_i8, load_i32, load_ptr, malloc, null, ptr_is_null, stack_alloc, store_i8,
    store_i32, strlen,
)

LC_ALL = 0
LC_COLLATE = 1
LC_CTYPE = 2
LC_MONETARY = 3
LC_NUMERIC = 4
LC_TIME = 5
LC_MESSAGES = 6
CHAR_MAX = 127

CODESET = 0
D_T_FMT = 1
D_FMT = 2
T_FMT = 3
T_FMT_AMPM = 4
AM_STR = 5
PM_STR = 6
DAY_1 = 7
DAY_2 = 8
DAY_3 = 9
DAY_4 = 10
DAY_5 = 11
DAY_6 = 12
DAY_7 = 13
ABDAY_1 = 14
ABDAY_2 = 15
ABDAY_3 = 16
ABDAY_4 = 17
ABDAY_5 = 18
ABDAY_6 = 19
ABDAY_7 = 20
MON_1 = 21
MON_2 = 22
MON_3 = 23
MON_4 = 24
MON_5 = 25
MON_6 = 26
MON_7 = 27
MON_8 = 28
MON_9 = 29
MON_10 = 30
MON_11 = 31
MON_12 = 32
ABMON_1 = 33
ABMON_2 = 34
ABMON_3 = 35
ABMON_4 = 36
ABMON_5 = 37
ABMON_6 = 38
ABMON_7 = 39
ABMON_8 = 40
ABMON_9 = 41
ABMON_10 = 42
ABMON_11 = 43
ABMON_12 = 44
ERA = 45
ERA_D_FMT = 46
ERA_D_T_FMT = 47
ERA_T_FMT = 48
ALT_DIGITS = 49
RADIXCHAR = 50
THOUSEP = 51
YESEXPR = 52
NOEXPR = 53
CRNCYSTR = 56

_c_setlocale = extern("setlocale", (c_int, c_rawptr), c_rawptr)
_c_localeconv = extern("localeconv", (), c_rawptr)
_c_nl_langinfo = extern("nl_langinfo", (c_int,), c_rawptr)
_c_mbstowcs = extern("mbstowcs", (c_rawptr, c_rawptr, c_int64), c_int64)
_c_wcscoll = extern("wcscoll", (c_rawptr, c_rawptr), c_int)
_c_wcsxfrm = extern("wcsxfrm", (c_rawptr, c_rawptr, c_int64), c_int64)
_errno_get = extern("pcc_errno_get", (), c_int)
_errno_set = extern("pcc_errno_set", (c_int,), c_void)
_new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)

_ERANGE = 34


def _c_text(data):
    """A NUL-terminated copy of ``data`` that the caller frees."""
    size = len(data)
    text = malloc(size + 1)
    if ptr_is_null(text):
        raise MemoryError
    for i in range(size):
        value = data[i]
        store_i8(text, i, value - 256 if value > 127 else value)
    store_i8(text, size, 0)
    return text


def _decode(text):
    """The string that a C text is in the present LC_CTYPE encoding."""
    size = _c_mbstowcs(null(), text, 0)
    if size < 0:
        raise UnicodeDecodeError("locale", _new_bytes(text, strlen(text)), 0, 1, "decoding error")
    if size == 0:
        return ""
    wide = malloc((size + 1) * 4)
    if ptr_is_null(wide):
        raise MemoryError
    _c_mbstowcs(wide, text, size + 1)
    points = []
    for i in range(size):
        points.append(chr(load_i32(wide, i * 4)))
    free(wide)
    return "".join(points)


def _set(category, name):
    """The name of the category's locale, set to ``name`` first unless that
    is None; None when the C library refuses."""
    if name is None:
        found = _c_setlocale(category, null())
    else:
        text = _c_text(name)
        found = _c_setlocale(category, text)
        free(text)
    if ptr_is_null(found):
        return None
    return _decode(found)


def _grouping(text):
    # An empty text means no grouping at all; else the last size repeats
    # after a 0, or grouping ends after CHAR_MAX.
    sizes = []
    if load_i8(text, 0) == 0:
        return sizes
    i = 0
    while True:
        value = load_i8(text, i)
        sizes.append(value)
        if value == 0 or value == CHAR_MAX:
            return sizes
        i += 1


def _is_ascii_char(text):
    return load_i8(text, 0) > 0 and load_i8(text, 1) == 0


def _all_ascii(text):
    i = 0
    while True:
        value = load_i8(text, i)
        if value == 0:
            return True
        if value < 0:
            return False
        i += 1


def _enter(category):
    """Make LC_CTYPE another category's locale. The name of the one that it
    had, for _leave(), or None when they are the same."""
    current = _set(LC_CTYPE, None)
    other = _set(category, None)
    if current is None or other is None or current == other:
        return None
    _set(LC_CTYPE, other.encode())
    return current


def _leave(name):
    if name is not None:
        _set(LC_CTYPE, name.encode())


def _conventions():
    record = _c_localeconv()
    result = {}
    before = None
    # A change of the locale can move the record's texts: read them anew.
    if not (_is_ascii_char(load_ptr(record, 24)) and _is_ascii_char(load_ptr(record, 32))
            and _is_ascii_char(load_ptr(record, 40)) and _is_ascii_char(load_ptr(record, 48))):
        before = _enter(LC_MONETARY)
        record = _c_localeconv()
    try:
        result["int_curr_symbol"] = _decode(load_ptr(record, 24))
        result["currency_symbol"] = _decode(load_ptr(record, 32))
        result["mon_decimal_point"] = _decode(load_ptr(record, 40))
        result["mon_thousands_sep"] = _decode(load_ptr(record, 48))
    finally:
        _leave(before)
    record = _c_localeconv()
    result["mon_grouping"] = _grouping(load_ptr(record, 56))
    result["positive_sign"] = _decode(load_ptr(record, 64))
    result["negative_sign"] = _decode(load_ptr(record, 72))
    result["int_frac_digits"] = load_i8(record, 80)
    result["frac_digits"] = load_i8(record, 81)
    result["p_cs_precedes"] = load_i8(record, 82)
    result["p_sep_by_space"] = load_i8(record, 83)
    result["n_cs_precedes"] = load_i8(record, 84)
    result["n_sep_by_space"] = load_i8(record, 85)
    result["p_sign_posn"] = load_i8(record, 86)
    result["n_sign_posn"] = load_i8(record, 87)
    before = None
    if not (_is_ascii_char(load_ptr(record, 0))
            and (load_i8(load_ptr(record, 8), 0) == 0 or _is_ascii_char(load_ptr(record, 8)))):
        before = _enter(LC_NUMERIC)
        record = _c_localeconv()
    try:
        result["decimal_point"] = _decode(load_ptr(record, 0))
        result["thousands_sep"] = _decode(load_ptr(record, 8))
    finally:
        _leave(before)
    result["grouping"] = _grouping(load_ptr(_c_localeconv(), 16))
    return result


def _wide(text):
    wide = malloc((len(text) + 1) * 4)
    if ptr_is_null(wide):
        raise MemoryError
    i = 0
    for char in text:
        store_i32(wide, i * 4, ord(char))
        i += 1
    store_i32(wide, i * 4, 0)
    return wide


def _compare(left, right):
    a = _wide(left)
    b = _wide(right)
    result = _c_wcscoll(a, b)
    free(a)
    free(b)
    return result


def _transform(text):
    source = _wide(text)
    # Ask for the size with a real one-element buffer, as CPython does.
    one = stack_alloc(8)
    _errno_set(0)
    size = _c_wcsxfrm(one, source, 1)
    error = _errno_get()
    if error and error != _ERANGE:
        free(source)
        raise OSError(error, "wcsxfrm failed")
    out = malloc((size + 1) * 4)
    if ptr_is_null(out):
        free(source)
        raise MemoryError
    _errno_set(0)
    size = _c_wcsxfrm(out, source, size + 1)
    error = _errno_get()
    free(source)
    if error:
        free(out)
        raise OSError(error, "wcsxfrm failed")
    pieces = []
    for i in range(size):
        value = load_i32(out, i * 4)
        if value < 0:
            value += 1 << 32
        # The values are no code points. A larger one becomes two characters
        # that keep the order.
        if value > 0x10000:
            pieces.append(chr((value >> 16) | 0x10000))
            pieces.append(chr(value & 0xffff))
        else:
            pieces.append(chr(value))
    free(out)
    return "".join(pieces)


# The locale of a constant's own category gives its encoding.
_LANGINFO_CATEGORIES = {}
for _key in range(1, 50):
    _LANGINFO_CATEGORIES[_key] = LC_TIME
_LANGINFO_CATEGORIES[CODESET] = LC_CTYPE
_LANGINFO_CATEGORIES[RADIXCHAR] = LC_NUMERIC
_LANGINFO_CATEGORIES[THOUSEP] = LC_NUMERIC
_LANGINFO_CATEGORIES[YESEXPR] = LC_MESSAGES
_LANGINFO_CATEGORIES[NOEXPR] = LC_MESSAGES
_LANGINFO_CATEGORIES[CRNCYSTR] = LC_MONETARY


def _language_info(key):
    category = _LANGINFO_CATEGORIES.get(key)
    if category is None:
        raise ValueError("unsupported langinfo constant")
    text = _c_nl_langinfo(key)
    if ptr_is_null(text):
        return ""
    if category == LC_CTYPE or _all_ascii(text):
        return _decode(text)
    before = _enter(category)
    try:
        return _decode(_c_nl_langinfo(key))
    finally:
        _leave(before)
