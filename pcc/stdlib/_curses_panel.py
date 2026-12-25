"""The part of ``curses.panel`` that CPython writes in C
(Modules/_curses_panel.c), over the system's panel library."""
from _clibrary import (
    direct as _direct, int_argument as _int_argument, library_function as _library_function,
    open_library as _open_library,
)
from _curses import _hold, _let_go, _need_initscr, window as _window
from sys import _report_unraisable
from weakref import ref as _ref

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_library = _open_library(
    (b"/usr/lib/libpanel.5.4.dylib\0",), (b"libpanelw.so.6\0", b"libpanelw.so.5\0"))
if not _library:
    raise ImportError("curses.panel needs the panel library of the system")


def _entry(name):
    return _library_function(_library, name + b"\0")


class error(Exception):
    """Exception raised when a curses panel library function returns an error."""


error.__module__ = "_curses_panel"

version = "2.1"
__version__ = "2.1"

_bottom_panel = _entry(b"bottom_panel")
_del_panel = _entry(b"del_panel")
_hide_panel = _entry(b"hide_panel")
_move_panel = _entry(b"move_panel")
_new_panel = _entry(b"new_panel")
_panel_above = _entry(b"panel_above")
_panel_below = _entry(b"panel_below")
_panel_hidden = _entry(b"panel_hidden")
_replace_panel = _entry(b"replace_panel")
_show_panel = _entry(b"show_panel")
_top_panel = _entry(b"top_panel")
_update_panels = _entry(b"update_panels")

_NOTHING = object()
_panels = {}  # The panel of each address


def _find(address, function, python_name=None):
    """The panel at an address, or None for none."""
    if not address:
        return None
    kept = _panels.get(address)
    result = None if kept is None else kept()
    if result is None:
        if python_name is None:
            raise RuntimeError(function + "(): cannot find panel object")
        raise RuntimeError(function + "() (called by " + python_name + "()): cannot find panel object")
    return result


def _window_argument(value, function):
    if not isinstance(value, _window):
        raise TypeError(function + "() argument must be _curses.window, not " + type(value).__name__)
    return value._win


class panel:
    """A curses panel.

Panel objects are returned by new_panel()."""

    __slots__ = ("_pan", "_wo", "_user", "__weakref__")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_curses_panel.panel' instances")

    def __del__(self):
        address = self._pan
        _panels.pop(address, None)
        # Off the stack before the user pointer goes, whose end may look at it.
        if _direct(_del_panel, address) & 0xFFFFFFFF == 0xFFFFFFFF:
            _report_unraisable(error("del_panel() (called by __del__()) returned ERR"),
                               "Exception ignored in PyCursesPanel_Dealloc()", None)
        _let_go(self._wo._win)
        self._user = _NOTHING

    def _check(self, result, function, python_name):
        if result & 0xFFFFFFFF == 0xFFFFFFFF:
            raise error(function + "() (called by " + python_name + "()) returned ERR")

    def above(self, /):
        """Return the panel above the current panel."""
        return _find(_direct(_panel_above, self._pan), "panel_above", "above")

    def below(self, /):
        """Return the panel below the current panel."""
        return _find(_direct(_panel_below, self._pan), "panel_below", "below")

    def bottom(self, /):
        """Push the panel to the bottom of the stack."""
        self._check(_direct(_bottom_panel, self._pan), "bottom_panel", "bottom")

    def hidden(self, /):
        """Return True if the panel is hidden (not visible), False otherwise."""
        return _direct(_panel_hidden, self._pan) & 0xFFFFFFFF != 0

    def hide(self, /):
        """Hide the panel.

This does not delete the object, it just makes the window on screen
invisible."""
        self._check(_direct(_hide_panel, self._pan), "hide_panel", "hide")

    def move(self, y, x, /):
        """Move the panel to the screen coordinates (y, x)."""
        self._check(_direct(_move_panel, self._pan, _int_argument(y), _int_argument(x)), "move_panel", "move")

    def replace(self, win, /):
        """Change the window associated with the panel to the window win."""
        address = _window_argument(win, "replace")
        _find(self._pan, "replace")
        self._check(_direct(_replace_panel, self._pan, address), "replace_panel", "replace")
        _hold(win._win)
        _let_go(self._wo._win)
        self._wo = win

    def set_userptr(self, obj, /):
        """Set the panel's user pointer to obj."""
        _need_initscr()
        self._user = obj

    def show(self, /):
        """Display the panel (which might have been hidden).

The panel is placed on top of the panel stack."""
        self._check(_direct(_show_panel, self._pan), "show_panel", "show")

    def top(self, /):
        """Push panel to the top of the stack."""
        self._check(_direct(_top_panel, self._pan), "top_panel", "top")

    def userptr(self, /):
        """Return the user pointer for the panel."""
        _need_initscr()
        if self._user is _NOTHING:
            raise error("panel_userptr() (called by userptr()) returned NULL")
        return self._user

    def window(self, /):
        """Return the window object associated with the panel."""
        return self._wo


panel.__module__ = "_curses_panel"


def bottom_panel():
    """Return the bottom panel in the panel stack."""
    _need_initscr()
    return _find(_direct(_panel_above, 0), "panel_above", "bottom_panel")


def new_panel(win, /):
    """Return a panel object, associating it with the given window win.

The new panel is placed on top of the panel stack."""
    address = _direct(_new_panel, _window_argument(win, "new_panel"))
    if not address:
        raise error("new_panel() returned NULL")
    result = object.__new__(panel)
    result._pan = address
    result._wo = win
    _hold(win._win)
    result._user = _NOTHING
    _panels[address] = _ref(result)
    return result


def top_panel():
    """Return the top panel in the panel stack."""
    _need_initscr()
    return _find(_direct(_panel_below, 0), "panel_below", "top_panel")


def update_panels():
    """Updates the virtual screen after changes in the panel stack.

This does not call curses.doupdate(), so you'll have to do this
yourself."""
    _need_initscr()
    _direct(_update_panels)
