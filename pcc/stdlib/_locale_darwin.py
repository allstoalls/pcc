"""Darwin locale categories and collation over the installed data files.

Keep category changes private to the program. Loading a category never
changes the encoding used to read another category.
"""
import os as _os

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

_CATEGORIES = ("LC_ALL", "LC_COLLATE", "LC_CTYPE", "LC_MONETARY", "LC_NUMERIC", "LC_TIME", "LC_MESSAGES")
_DEFAULT_TIME = (
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    + "January February March April May June July August September October November December".split()
    + "Sun Mon Tue Wed Thu Fri Sat".split()
    + "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split()
    + ["%H:%M:%S", "%m/%d/%y", "%a %b %e %H:%M:%S %Y", "AM", "PM"]
)
_DEFAULT = (None, None, "US-ASCII", [""] * 7 + ["127"] * 8,
            [".", "", ""], _DEFAULT_TIME, ["^[yY]", "^[nN]"])
_names = ["C"] * 7
_values = list(_DEFAULT)


def _environment(category):
    for key in ("LC_ALL", _CATEGORIES[category], "LANG"):
        value = _os.environ.get(key)
        if value:
            return value
    return "C"


def _decode_fields(data, encoding):
    # Darwin's legacy wide characters are packed source bytes, not the
    # Unicode mapping of that encoding. In a single-byte locale a byte
    # therefore maps to the character with that ordinal.
    if encoding in ("", "UTF-8"):
        return data.decode("utf-8", "surrogateescape")
    if encoding not in ("Big5", "GB18030", "GBK", "GB2312", "eucJP", "eucKR", "SJIS"):
        return data.decode("latin-1")
    result = []
    index = 0
    while index < len(data):
        value = data[index]
        index += 1
        if value >= 128 and not (encoding == "SJIS" and 0xa1 <= value <= 0xdf):
            if index == len(data):
                raise ValueError("truncated multibyte field")
            value = (value << 8) | data[index]
            index += 1
        result.append(chr(value))
    return "".join(result)


def _load(category, name):
    if name == "C" or name == "POSIX" or name == "C.UTF-8":
        if category == LC_CTYPE and name == "C.UTF-8":
            return "UTF-8"
        return _DEFAULT[category]
    if not name or name[0] == "." or "/" in name or "\0" in name:
        raise ValueError("invalid locale name")
    path = "/usr/share/locale/" + name + "/" + _CATEGORIES[category]
    if category == LC_MESSAGES:
        path += "/LC_MESSAGES"
    with open(path, "rb") as source:
        if category == LC_CTYPE:
            if source.read(8) != b"RuneMagB":
                raise ValueError("invalid LC_CTYPE")
            if name == "UTF-8":
                return name
            return name.partition(".")[2]
        data = source.read()
    if category == LC_COLLATE:
        return _collation(data)
    fields = _decode_fields(data, name.partition(".")[2]).split("\n")
    if len(fields) < len(_DEFAULT[category]):
        raise ValueError("incomplete locale category")
    return fields


def _set(category, name):
    if category < LC_ALL or category > LC_MESSAGES:
        return None
    if name is not None:
        text = name.decode("utf-8", "surrogateescape")
        parts = None
        if category == LC_ALL and "/" in text:
            parts = text.split("/")
            # Darwin repeats the last supplied category for the remainder.
            while len(parts) < 6:
                parts.append(parts[-1])
        # Do not publish a partial LC_ALL when a later category fails.
        names = list(_names)
        values = list(_values)
        for number in range(1, 7):
            if category != LC_ALL and category != number:
                continue
            wanted = text
            if parts is not None:
                wanted = parts[number - 1]
            elif not text:
                wanted = _environment(number)
            if wanted == names[number]:
                continue
            try:
                values[number] = _load(number, wanted)
            except (OSError, ValueError, LookupError):
                return None
            names[number] = wanted
        _values[:] = values
        _names[:] = names
    if category != LC_ALL:
        return _names[category]
    for number in range(2, 7):
        if _names[number] != _names[1]:
            return "/".join(_names[1:])
    return _names[1]


def _grouping(text):
    if not text:
        return []
    result = []
    for item in text.split(";"):
        size = int(item)
        if size < 0 or size == CHAR_MAX:
            result.append(CHAR_MAX)
            return result
        if size == 0:
            break
        result.append(size)
    if result:
        result.append(0)
    return result


def _conventions():
    m = _values[LC_MONETARY]
    n = _values[LC_NUMERIC]
    result = {
        "int_curr_symbol": m[0], "currency_symbol": m[1], "mon_decimal_point": m[2],
        "mon_thousands_sep": m[3], "mon_grouping": _grouping(m[4]),
        "positive_sign": m[5], "negative_sign": m[6],
    }
    i = 7
    for field in ("int_frac_digits", "frac_digits", "p_cs_precedes", "p_sep_by_space",
                  "n_cs_precedes", "n_sep_by_space", "p_sign_posn", "n_sign_posn"):
        result[field] = CHAR_MAX if m[i] in ("", "-1") else int(m[i])
        i += 1
    result["decimal_point"] = n[0] or "."
    result["thousands_sep"] = n[1]
    result["grouping"] = _grouping(n[2])
    return result


def _language_info(key):
    if key == CODESET:
        return _values[LC_CTYPE]
    t = _values[LC_TIME]
    if D_T_FMT <= key <= T_FMT:
        return t[41 - key]
    if key == T_FMT_AMPM:
        return t[57] if len(t) > 57 and t[57] else "%I:%M:%S %p"
    if key == AM_STR or key == PM_STR:
        return t[41 + key - AM_STR] or ("AM" if key == AM_STR else "PM")
    if DAY_1 <= key <= DAY_7:
        return t[31 + key - DAY_1]
    if ABDAY_1 <= key <= ABDAY_7:
        return t[24 + key - ABDAY_1]
    if MON_1 <= key <= MON_12:
        return t[12 + key - MON_1]
    if ABMON_1 <= key <= ABMON_12:
        return t[key - ABMON_1]
    if ERA <= key <= ALT_DIGITS:
        return ""
    if key == RADIXCHAR or key == THOUSEP:
        return _values[LC_NUMERIC][key - RADIXCHAR]
    if key == YESEXPR or key == NOEXPR:
        return _values[LC_MESSAGES][key - YESEXPR]
    if key == CRNCYSTR:
        m = _values[LC_MONETARY]
        if m[9] != m[11] or not m[1]:
            return ""
        return ("-" if m[9] == "1" else "+") + m[1]
    raise ValueError("unsupported langinfo constant")


# File layout: https://github.com/apple-oss-distributions/Libc/blob/main/locale/FreeBSD/collate.h
# Each key has up to ten signed 32-bit priorities. The short character table
# is followed by per-pass expansions, multi-character chains and a sorted
# table of characters outside the first 256. Search the latter in place.
_HEADER = 168
_PRIORITIES = 40
_EXPANSION = 100
_CHAIN = 136
_LARGE = 44
_SUBSTITUTE = 0x40000000


def _word(data, index):
    return (data[index] | (data[index + 1] << 8) | (data[index + 2] << 16)
            | (data[index + 3] << 24))


def _collation(data):
    if len(data) < _HEADER or data[:12] != b"DARWIN 1.0\n\0" or not 1 <= data[24] <= 10:
        raise ValueError("invalid LC_COLLATE header")
    offsets = [_HEADER + _PRIORITIES * 256]
    for level in range(data[24]):
        offsets.append(offsets[-1] + _EXPANSION * _word(data, 88 + level * 4))
    large = offsets[-1] + _CHAIN * _word(data, 80)
    if large + _LARGE * _word(data, 84) != len(data):
        raise ValueError("invalid LC_COLLATE length")
    return data, offsets, large


def _lower_bound(data, start, end, stride, key):
    count = (end - start) // stride
    while count:
        half = count // 2
        middle = start + half * stride
        if _word(data, middle) < key:
            start = middle + stride
            count -= half + 1
        else:
            count = half
    return start


def _priority(table, text, index, level):
    data, offsets, large = table
    key = ord(text[index])
    pos = _lower_bound(data, offsets[-1], large, _CHAIN, key)
    while pos < large and _word(data, pos) == key:
        size = 1
        while size < 24:
            part = _word(data, pos + size * 4)
            if not part or index + size == len(text) or ord(text[index + size]) != part:
                break
            size += 1
        if size == 24 or not part:
            weight = _word(data, pos + 96 + 4 * level)
            if weight < 0x80000000:
                return weight, size
        pos += _CHAIN
    if key < 256:
        return _word(data, _HEADER + _PRIORITIES * key + 4 * level), 1
    pos = _lower_bound(data, large, len(data), _LARGE, key)
    if pos < len(data) and _word(data, pos) == key:
        return _word(data, pos + 4 + 4 * level), 1
    if data[25 + level] & 8:
        return key, 1
    return _word(data, 128 + level * 4), 1


def _weights(table, text, level):
    data, offsets, _large = table
    direction = data[25 + level]
    source = text[::-1] if direction & 2 else text
    result = []
    ignored = False
    index = 0
    while index < len(source):
        weight, size = _priority(table, source, index, level)
        index += size
        ignored = weight == 0 and not (direction & 4)
        if weight >= 0x80000000:
            raise OSError(22, "invalid collation weight")
        if weight & _SUBSTITUTE:
            base = offsets[level] + (weight - _SUBSTITUTE) * _EXPANSION
            if base >= offsets[level + 1] or _word(data, base) != weight:
                raise OSError(22, "invalid collation expansion")
            for pos in range(base + 4, base + _EXPANSION, 4):
                part = _word(data, pos)
                if not part:
                    break
                result.append(part)
        elif weight:
            result.append(weight)
        elif direction & 4:
            result.append(0x7fffffff)
    # After trailing ignorables a comparison ends at priority zero.
    # An ordinary end-of-pass has separator priority one.
    return result, 0 if ignored else 1


def _compare(left, right):
    table = _values[LC_COLLATE]
    if table is None:
        a = [ord(c) for c in left]
        b = [ord(c) for c in right]
    else:
        if not left or not right:
            return int(bool(left)) - int(bool(right))
        for level in range(table[0][24]):
            a, end_a = _weights(table, left, level)
            b, end_b = _weights(table, right, level)
            if a != b:
                return _difference(a, b, end_a, end_b)
        return 0
    return _difference(a, b, 0, 0)


def _difference(a, b, end_a, end_b):
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return a[i] - b[i]
    if len(a) > len(b):
        return a[len(b)] - end_b
    if len(a) < len(b):
        return end_a - b[len(a)]
    return 0


def _transform(text):
    table = _values[LC_COLLATE]
    weights = []
    if table is None:
        weights = [ord(c) for c in text]
    else:
        for level in range(table[0][24]):
            values, end = _weights(table, text, level)
            if values:
                if level:
                    weights.append(1)
                weights.extend(values)
    pieces = []
    for value in weights:
        if value > 0x10000:
            pieces.append(chr((value >> 16) | 0x10000))
            pieces.append(chr(value & 0xffff))
        else:
            pieces.append(chr(value))
    return "".join(pieces)
