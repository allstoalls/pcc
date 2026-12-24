"""ANSI colors for terminal output: the part of CPython's ``_colorize`` that
``argparse`` and ``tokenize`` use.

Ported from CPython 3.15.3 ``Lib/_colorize.py``. The color names, the
environment rules of ``can_colorize`` and the theme sections are CPython's.
Differences: ``Theme`` holds the argparse, syntax and tokenize sections only,
because the modules that use the others print without color in pcc; a section names its
fields in ``_fields`` instead of being a dataclass, because pcc's dataclasses
have no public ``__dataclass_fields__``; and ``sys.flags.ignore_environment``
is not read.
"""

from __future__ import annotations

import os
import sys

COLORIZE = True


class ANSIColors:
    RESET = "\x1b[0m"
    BLACK = "\x1b[30m"
    BLUE = "\x1b[34m"
    CYAN = "\x1b[36m"
    GREEN = "\x1b[32m"
    GREY = "\x1b[90m"
    MAGENTA = "\x1b[35m"
    RED = "\x1b[31m"
    WHITE = "\x1b[37m"  # more like LIGHT GRAY
    YELLOW = "\x1b[33m"

    BOLD = "\x1b[1m"
    BOLD_BLACK = "\x1b[1;30m"  # DARK GRAY
    BOLD_BLUE = "\x1b[1;34m"
    BOLD_CYAN = "\x1b[1;36m"
    BOLD_GREEN = "\x1b[1;32m"
    BOLD_MAGENTA = "\x1b[1;35m"
    BOLD_RED = "\x1b[1;31m"
    BOLD_WHITE = "\x1b[1;37m"  # actual WHITE
    BOLD_YELLOW = "\x1b[1;33m"

    # intense = like bold but without being bold
    INTENSE_BLACK = "\x1b[90m"
    INTENSE_BLUE = "\x1b[94m"
    INTENSE_CYAN = "\x1b[96m"
    INTENSE_GREEN = "\x1b[92m"
    INTENSE_MAGENTA = "\x1b[95m"
    INTENSE_RED = "\x1b[91m"
    INTENSE_WHITE = "\x1b[97m"
    INTENSE_YELLOW = "\x1b[93m"

    BACKGROUND_BLACK = "\x1b[40m"
    BACKGROUND_BLUE = "\x1b[44m"
    BACKGROUND_CYAN = "\x1b[46m"
    BACKGROUND_GREEN = "\x1b[42m"
    BACKGROUND_MAGENTA = "\x1b[45m"
    BACKGROUND_RED = "\x1b[41m"
    BACKGROUND_WHITE = "\x1b[47m"
    BACKGROUND_YELLOW = "\x1b[43m"

    INTENSE_BACKGROUND_BLACK = "\x1b[100m"
    INTENSE_BACKGROUND_BLUE = "\x1b[104m"
    INTENSE_BACKGROUND_CYAN = "\x1b[106m"
    INTENSE_BACKGROUND_GREEN = "\x1b[102m"
    INTENSE_BACKGROUND_MAGENTA = "\x1b[105m"
    INTENSE_BACKGROUND_RED = "\x1b[101m"
    INTENSE_BACKGROUND_WHITE = "\x1b[107m"
    INTENSE_BACKGROUND_YELLOW = "\x1b[103m"


ColorCodes = set()
NoColors = ANSIColors()

for attr, code in ANSIColors.__dict__.items():
    if not attr.startswith("__"):
        ColorCodes.add(code)
        setattr(NoColors, attr, "")


class ThemeSection:
    """Named colors, read as attributes or as a mapping."""

    _fields = ()

    def __init__(self, **colors):
        for name in self._fields:
            object.__setattr__(self, name, colors.pop(name, getattr(type(self), name)))
        for name in colors:
            raise TypeError(
                f"{type(self).__name__}.__init__() got an unexpected keyword argument {name!r}")

    def __setattr__(self, name, value):
        raise AttributeError(f"cannot assign to field {name!r}")

    def copy_with(self, **kwargs):
        colors = {name: getattr(self, name) for name in self._fields}
        colors.update(kwargs)
        return type(self)(**colors)

    @classmethod
    def no_colors(cls):
        return cls(**{name: "" for name in cls._fields})

    def __getitem__(self, key):
        if key not in self._fields:
            raise KeyError(key)
        return getattr(self, key)

    def __len__(self):
        return len(self._fields)

    def __iter__(self):
        return iter(self._fields)

    def __contains__(self, key):
        return key in self._fields

    def keys(self):
        return list(self._fields)

    def values(self):
        return [getattr(self, name) for name in self._fields]

    def items(self):
        return [(name, getattr(self, name)) for name in self._fields]


class Argparse(ThemeSection):
    usage = ANSIColors.BOLD_BLUE
    prog = ANSIColors.BOLD_MAGENTA
    prog_extra = ANSIColors.MAGENTA
    heading = ANSIColors.BOLD_BLUE
    summary_long_option = ANSIColors.CYAN
    summary_short_option = ANSIColors.GREEN
    summary_label = ANSIColors.YELLOW
    summary_action = ANSIColors.GREEN
    long_option = ANSIColors.BOLD_CYAN
    short_option = ANSIColors.BOLD_GREEN
    label = ANSIColors.BOLD_YELLOW
    action = ANSIColors.BOLD_GREEN
    default = ANSIColors.GREY
    interpolated_value = ANSIColors.YELLOW
    reset = ANSIColors.RESET
    error = ANSIColors.BOLD_MAGENTA
    warning = ANSIColors.BOLD_YELLOW
    message = ANSIColors.MAGENTA

    _fields = (
        "usage", "prog", "prog_extra", "heading", "summary_long_option",
        "summary_short_option", "summary_label", "summary_action",
        "long_option", "short_option", "label", "action", "default",
        "interpolated_value", "reset", "error", "warning", "message",
    )


class Syntax(ThemeSection):
    prompt = ANSIColors.BOLD_MAGENTA
    keyword = ANSIColors.BOLD_BLUE
    keyword_constant = ANSIColors.BOLD_BLUE
    builtin = ANSIColors.CYAN
    comment = ANSIColors.RED
    string = ANSIColors.GREEN
    number = ANSIColors.YELLOW
    op = ANSIColors.RESET
    definition = ANSIColors.BOLD
    soft_keyword = ANSIColors.BOLD_BLUE
    reset = ANSIColors.RESET

    _fields = (
        "prompt", "keyword", "keyword_constant", "builtin", "comment",
        "string", "number", "op", "definition", "soft_keyword", "reset",
    )


class Tokenize(ThemeSection):
    whitespace = ANSIColors.GREY
    error = ANSIColors.BOLD_RED
    position = ANSIColors.GREY
    delimiter = ANSIColors.RESET

    _fields = ("whitespace", "error", "position", "delimiter")


class Theme:
    """The theme's sections; see the module docstring for which exist."""

    def __init__(self, *, argparse=None, syntax=None, tokenize=None):
        self.argparse = Argparse() if argparse is None else argparse
        self.syntax = Syntax() if syntax is None else syntax
        self.tokenize = Tokenize() if tokenize is None else tokenize

    def copy_with(self, *, argparse=None, syntax=None, tokenize=None):
        return type(self)(
            argparse=argparse or self.argparse,
            syntax=syntax or self.syntax,
            tokenize=tokenize or self.tokenize,
        )

    @classmethod
    def no_colors(cls):
        return cls(
            argparse=Argparse.no_colors(),
            syntax=Syntax.no_colors(),
            tokenize=Tokenize.no_colors(),
        )


def get_colors(colorize=False, *, file=None):
    if colorize or can_colorize(file=file):
        return ANSIColors()
    else:
        return NoColors


def decolor(text):
    """Remove ANSI color codes from a string."""
    for code in ColorCodes:
        text = text.replace(code, "")
    return text


def can_colorize(*, file=None):

    def _safe_getenv(k, fallback=None):
        """Exception-safe environment retrieval. See gh-128636."""
        try:
            return os.environ.get(k, fallback)
        except Exception:
            return fallback

    if file is None:
        file = sys.stdout

    # A native program has no -E or -I option, so the environment always counts.
    if _safe_getenv("PYTHON_COLORS") == "0":
        return False
    if _safe_getenv("PYTHON_COLORS") == "1":
        return True
    if _safe_getenv("NO_COLOR"):
        return False
    if not COLORIZE:
        return False
    if _safe_getenv("FORCE_COLOR"):
        return True
    if _safe_getenv("TERM") == "dumb":
        return False

    if not hasattr(file, "fileno"):
        return False

    if sys.platform == "win32":
        try:
            import nt

            if not nt._supports_virtual_terminal():
                return False
        except (ImportError, AttributeError):
            return False

    try:
        return os.isatty(file.fileno())
    except OSError:
        return hasattr(file, "isatty") and file.isatty()


default_theme = Theme()
theme_no_color = default_theme.no_colors()


def get_theme(
    *,
    tty_file=None,
    force_color=False,
    force_no_color=False,
):
    """Returns the currently set theme, potentially in a zero-color variant.

    In cases where colorizing is not possible (see `can_colorize`), the returned
    theme contains all empty strings in all color definitions.
    See `Theme.no_colors()` for more information.

    It is recommended not to cache the result of this function for extended
    periods of time because the user might influence theme selection by
    the interactive shell, a debugger, or application-specific code. The
    environment (including environment variable state and console configuration
    on Windows) can also change in the course of the application life cycle.
    """
    if force_color or (not force_no_color and
                       can_colorize(file=tty_file)):
        return _theme
    return theme_no_color


def set_theme(t):
    global _theme

    if not isinstance(t, Theme):
        raise ValueError(f"Expected Theme object, found {t}")

    _theme = t


set_theme(default_theme)
