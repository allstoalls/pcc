"""The Windows side of ``_locale``: only the C locale so far."""
from pcc.extern import extern as _extern, c_int as _c_int

_get_acp = _extern("GetACP", (), _c_int)


def _ansi_encoding():
    # CPython's Windows locale encoding is the ANSI code page; it is
    # independent of the console OEM page and Python UTF-8 mode.
    return "cp" + str(_get_acp())


LC_ALL = 0
LC_COLLATE = 1
LC_CTYPE = 2
LC_MONETARY = 3
LC_NUMERIC = 4
LC_TIME = 5
CHAR_MAX = 127


def _set(category, name):
    """The name of the category's locale; None for a locale other than C."""
    if name is None or name in (b"", b"C", b"POSIX"):
        return "C"
    return None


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
