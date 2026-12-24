"""pcc-owned locale encoding surface used by Python build tools.

The native runtime stores Python strings as UTF-8 and all currently supported
pcc hosts run in UTF-8 mode.  Meson uses :func:`getpreferredencoding` when
reading subprocess output; it does not need process-global locale mutation.
That narrow, deterministic contract is provided here.  A process stays in the
C locale, whose number conventions :func:`localeconv` returns.  Locale
categories, formatting, and process-global mutation are intentionally not
claimed by this build-tool port.
"""

from __future__ import annotations

CHAR_MAX = 127


def getpreferredencoding(do_setlocale: bool = True) -> str:
    # ``do_setlocale`` is intentionally ignored: pcc never mutates the
    # process-global C locale as an incidental encoding query.
    return "UTF-8"


def localeconv() -> dict:
    """The numeric and monetary conventions of the C locale. CHAR_MAX stands
    for a value that the locale does not give."""
    return {
        "decimal_point": ".", "thousands_sep": "", "grouping": [],
        "int_curr_symbol": "", "currency_symbol": "",
        "mon_decimal_point": "", "mon_thousands_sep": "", "mon_grouping": [],
        "positive_sign": "", "negative_sign": "",
        "int_frac_digits": CHAR_MAX, "frac_digits": CHAR_MAX,
        "p_cs_precedes": CHAR_MAX, "p_sep_by_space": CHAR_MAX,
        "n_cs_precedes": CHAR_MAX, "n_sep_by_space": CHAR_MAX,
        "p_sign_posn": CHAR_MAX, "n_sign_posn": CHAR_MAX,
    }
