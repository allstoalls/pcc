"""Support for POSIX locales."""
# Port of CPython's C module of the same name. Each system's part, with its
# constants, is in _locale_darwin, _locale_linux or _locale_windows.
import sys as _sys
from operator import index as _index

from pcc.extern import c_int64 as _c_int64, c_obj as _c_obj, extern as _extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    from _locale_darwin import *
    from _locale_darwin import _compare, _conventions, _language_info, _set, _transform
elif _sys.platform == "win32":
    from _locale_windows import *
    from _locale_windows import _ansi_encoding, _compare, _conventions, _set, _transform
else:
    from _locale_linux import *
    from _locale_linux import _compare, _conventions, _language_info, _set, _transform


class Error(Exception):
    __module__ = "locale"


_set_numeric = _extern("py_format_set_numeric_locale", (_c_obj, _c_obj, _c_obj), _c_int64)


def _publish_numeric():
    """Give the format type "n" the conventions of the new locale."""
    values = _conventions()
    if _set_numeric(values["decimal_point"], values["thousands_sep"], bytes(values["grouping"])) < 0:
        raise MemoryError


def _c_int(value):
    value = _index(value)
    if not -0x80000000 <= value <= 0x7fffffff:
        raise OverflowError("Python int too large to convert to C int" if value > 0
                            else "Python int too small to convert to C int")
    return value


def _text(function, position, value):
    if not isinstance(value, str):
        raise TypeError(f"{function}() argument{position} must be str, not "
                        f"{'None' if value is None else type(value).__name__}")
    if "\0" in value:
        raise ValueError("embedded null character")
    return value


def setlocale(category, locale=None, /):
    """Activates/queries locale processing."""
    category = _c_int(category)
    if locale is None:
        name = _set(category, None)
        if name is None:
            raise Error("locale query failed")
        return name
    if not isinstance(locale, str):
        raise TypeError("setlocale() argument 2 must be str or None, not " + type(locale).__name__)
    if "\0" in locale:
        raise ValueError("embedded null character")
    name = _set(category, locale.encode())
    if name is None:
        raise Error("unsupported locale setting")
    if category == LC_ALL or category == LC_NUMERIC:
        _publish_numeric()
    return name


def localeconv():
    """Returns numeric and monetary locale-specific parameters."""
    return _conventions()


def strcoll(os1, os2, /):
    """Compares two strings according to the locale."""
    return _compare(_text("strcoll", " 1", os1), _text("strcoll", " 2", os2))


def strxfrm(string, /):
    """Return a string that can be used as a key for locale-aware comparisons."""
    return _transform(_text("strxfrm", "", string))


if _sys.platform == "win32":
    def getencoding():
        """Get the current locale encoding."""
        return _ansi_encoding()

    def _getdefaultlocale():
        return None, getencoding()
else:
    def nl_langinfo(key, /):
        """Return the value for the locale information associated with key."""
        return _language_info(_c_int(key))

    def getencoding():
        """Get the current locale encoding."""
        return _language_info(CODESET) or "UTF-8"

    # The interpreter takes the character type from the environment when it
    # starts, and turns an unset or C one into the C locale's UTF-8 form
    # unless LC_ALL asks for it (PEP 538).
    def _start():
        import os
        found = _set(LC_CTYPE, b"")
        if found in (None, "C", "POSIX") and not os.environ.get("LC_ALL"):
            for name in (b"C.UTF-8", b"C.utf8", b"UTF-8"):
                if _set(LC_CTYPE, name) is not None:
                    return

    _start()
