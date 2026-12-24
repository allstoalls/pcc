"""The Linux side of ``_locale``: the C locale and its UTF-8 form.

The runtime uses no C library on Linux, so there is no locale data here. A
name other than C, POSIX and C.UTF-8 gets the error that a system without
that locale gives, and ``""`` takes the C locales that the environment names.
"""
import os as _os

LC_CTYPE = 0
LC_NUMERIC = 1
LC_TIME = 2
LC_COLLATE = 3
LC_MONETARY = 4
LC_MESSAGES = 5
LC_ALL = 6
CHAR_MAX = 127

CODESET = 14
ABDAY_1 = 0x20000
ABDAY_2 = 0x20001
ABDAY_3 = 0x20002
ABDAY_4 = 0x20003
ABDAY_5 = 0x20004
ABDAY_6 = 0x20005
ABDAY_7 = 0x20006
DAY_1 = 0x20007
DAY_2 = 0x20008
DAY_3 = 0x20009
DAY_4 = 0x2000a
DAY_5 = 0x2000b
DAY_6 = 0x2000c
DAY_7 = 0x2000d
ABMON_1 = 0x2000e
ABMON_2 = 0x2000f
ABMON_3 = 0x20010
ABMON_4 = 0x20011
ABMON_5 = 0x20012
ABMON_6 = 0x20013
ABMON_7 = 0x20014
ABMON_8 = 0x20015
ABMON_9 = 0x20016
ABMON_10 = 0x20017
ABMON_11 = 0x20018
ABMON_12 = 0x20019
MON_1 = 0x2001a
MON_2 = 0x2001b
MON_3 = 0x2001c
MON_4 = 0x2001d
MON_5 = 0x2001e
MON_6 = 0x2001f
MON_7 = 0x20020
MON_8 = 0x20021
MON_9 = 0x20022
MON_10 = 0x20023
MON_11 = 0x20024
MON_12 = 0x20025
AM_STR = 0x20026
PM_STR = 0x20027
D_T_FMT = 0x20028
D_FMT = 0x20029
T_FMT = 0x2002a
T_FMT_AMPM = 0x2002b
ERA = 0x2002c
ERA_D_FMT = 0x2002e
ALT_DIGITS = 0x2002f
ERA_D_T_FMT = 0x20030
ERA_T_FMT = 0x20031
RADIXCHAR = 0x10000
THOUSEP = 0x10001
YESEXPR = 0x50000
NOEXPR = 0x50001
CRNCYSTR = 0x4000f

_LANGINFO = {
    ABDAY_1: "Sun",
    ABDAY_2: "Mon",
    ABDAY_3: "Tue",
    ABDAY_4: "Wed",
    ABDAY_5: "Thu",
    ABDAY_6: "Fri",
    ABDAY_7: "Sat",
    DAY_1: "Sunday",
    DAY_2: "Monday",
    DAY_3: "Tuesday",
    DAY_4: "Wednesday",
    DAY_5: "Thursday",
    DAY_6: "Friday",
    DAY_7: "Saturday",
    ABMON_1: "Jan",
    ABMON_2: "Feb",
    ABMON_3: "Mar",
    ABMON_4: "Apr",
    ABMON_5: "May",
    ABMON_6: "Jun",
    ABMON_7: "Jul",
    ABMON_8: "Aug",
    ABMON_9: "Sep",
    ABMON_10: "Oct",
    ABMON_11: "Nov",
    ABMON_12: "Dec",
    MON_1: "January",
    MON_2: "February",
    MON_3: "March",
    MON_4: "April",
    MON_5: "May",
    MON_6: "June",
    MON_7: "July",
    MON_8: "August",
    MON_9: "September",
    MON_10: "October",
    MON_11: "November",
    MON_12: "December",
    AM_STR: "AM",
    PM_STR: "PM",
    D_T_FMT: "%a %b %e %H:%M:%S %Y",
    D_FMT: "%m/%d/%y",
    T_FMT: "%H:%M:%S",
    T_FMT_AMPM: "%I:%M:%S %p",
    ERA: "",
    ERA_D_FMT: "",
    ALT_DIGITS: "",
    ERA_D_T_FMT: "",
    ERA_T_FMT: "",
    RADIXCHAR: ".",
    THOUSEP: "",
    YESEXPR: "^[yY]",
    NOEXPR: "^[nN]",
    CRNCYSTR: "-",
}

# The kinds in the order in which the C library names a mixed setting.
_CATEGORIES = (
    ("LC_CTYPE", 0), ("LC_NUMERIC", 1), ("LC_TIME", 2), ("LC_COLLATE", 3), ("LC_MONETARY", 4),
    ("LC_MESSAGES", 5), ("LC_PAPER", 7), ("LC_NAME", 8), ("LC_ADDRESS", 9), ("LC_TELEPHONE", 10),
    ("LC_MEASUREMENT", 11), ("LC_IDENTIFICATION", 12),
)
_names = {}
for _name, _number in _CATEGORIES:
    _names[_number] = "C"


def _known(name):
    """The locale's own name, or None when there is no such locale."""
    if name == "C" or name == "POSIX":
        return "C"
    if name[:2] == "C." and name[2:].lower().replace("-", "") == "utf8":
        return name
    return None


def _from_environment(category_name):
    for variable in ("LC_ALL", category_name, "LANG"):
        value = _os.environ.get(variable)
        if value:
            return value
    return "C"


def _set(category, name):
    """The name of the category's locale, set to ``name`` first unless that
    is None; None for an unknown category or locale."""
    if category != LC_ALL and category not in _names:
        return None
    if name is not None:
        text = name.decode("utf-8", "surrogateescape")
        chosen = {}
        parts = None
        if category == LC_ALL and ";" in text:
            parts = {}
            for part in text.split(";"):
                key, _equals, value = part.partition("=")
                parts[key] = value
        for category_name, number in _CATEGORIES:
            if category != LC_ALL and category != number:
                continue
            wanted = text
            if parts is not None:
                wanted = parts.get(category_name, "?")
            elif not text:
                wanted = _from_environment(category_name)
            found = _known(wanted)
            if found is None:
                return None
            chosen[number] = found
        _names.update(chosen)
    if category != LC_ALL:
        return _names[category]
    first = _names[LC_CTYPE]
    for number in _names:
        if _names[number] != first:
            return ";".join([key + "=" + _names[number] for key, number in _CATEGORIES])
    return first


def _conventions():
    return {
        "int_curr_symbol": "", "currency_symbol": "", "mon_decimal_point": "",
        "mon_thousands_sep": "", "mon_grouping": [], "positive_sign": "", "negative_sign": "",
        "int_frac_digits": CHAR_MAX, "frac_digits": CHAR_MAX, "p_cs_precedes": CHAR_MAX,
        "p_sep_by_space": CHAR_MAX, "n_cs_precedes": CHAR_MAX, "n_sep_by_space": CHAR_MAX,
        "p_sign_posn": CHAR_MAX, "n_sign_posn": CHAR_MAX,
        "decimal_point": ".", "thousands_sep": "", "grouping": [],
    }


def _compare(left, right):
    return (left > right) - (left < right)


def _transform(text):
    return text


def _language_info(key):
    if key == CODESET:
        return "ANSI_X3.4-1968" if _names[LC_CTYPE] == "C" else "UTF-8"
    value = _LANGINFO.get(key)
    if value is None:
        raise ValueError("unsupported langinfo constant")
    return value
