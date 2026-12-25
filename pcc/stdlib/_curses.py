"""The part of ``curses`` that CPython writes in C (Modules/_cursesmodule.c),
over the system's ncurses library, which opens when this module is imported.
"""
import sys as _sys

from _clibrary import (
    c_octets as _c_octets, call as _call, direct as _direct, index_argument as _index_argument,
    int_argument as _int_argument, library_function as _library_function, octets as _octets,
    octets_address as _octets_address, open_library as _open_library, signed as _signed,
)
from _posixcall import check_signals as _check_signals
from os import set_inheritable as _set_inheritable
from pcc.extern import c_int as _c_int, c_obj as _c_obj, extern as _extern
from pcc.stdlib import _structseq
from pcc.unsafe import (
    call_c_abi as _call_c_abi, free as _free, int_to_ptr as _int_to_ptr, load_i32 as _load_i32,
    load_i64 as _load_i64, malloc as _malloc, ptr_to_int as _ptr_to_int, stack_alloc as _stack_alloc,
    store_i32 as _store_i32, store_i64 as _store_i64,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_has_buffer = _extern("PyObject_CheckBuffer", (_c_obj,), _c_int)

_library = _open_library(
    (b"/usr/lib/libncurses.5.4.dylib\0",), (b"libncursesw.so.6\0", b"libncursesw.so.5\0"))
if not _library:
    raise ImportError("curses needs the ncurses library of the system")


def _entry(name):
    """The address of a function or variable of the library or of a library it
    uses, or 0."""
    return _library_function(_library, name + b"\0")


class error(Exception):
    """Exception raised when a curses library function returns an error."""


error.__module__ = "_curses"

version = b"2.2"
__version__ = b"2.2"

_ERR = 0xFFFFFFFF
_LONG_MIN = -0x8000000000000000
_LONG_MAX = 0x7FFFFFFFFFFFFFFF

ERR = -1
OK = 0
A_ATTRIBUTES = 0xFFFFFF00
A_NORMAL = 0
A_STANDOUT = 0x10000
A_UNDERLINE = 0x20000
A_REVERSE = 0x40000
A_BLINK = 0x80000
A_DIM = 0x100000
A_BOLD = 0x200000
A_ALTCHARSET = 0x400000
A_INVIS = 0x800000
A_PROTECT = 0x1000000
A_CHARTEXT = 0xFF
A_COLOR = 0xFF00
A_HORIZONTAL = 0x2000000
A_LEFT = 0x4000000
A_LOW = 0x8000000
A_RIGHT = 0x10000000
A_TOP = 0x20000000
A_VERTICAL = 0x40000000
A_ITALIC = 0x80000000
COLOR_BLACK = 0
COLOR_RED = 1
COLOR_GREEN = 2
COLOR_YELLOW = 3
COLOR_BLUE = 4
COLOR_MAGENTA = 5
COLOR_CYAN = 6
COLOR_WHITE = 7
BUTTON1_PRESSED = 0x2
BUTTON1_RELEASED = 0x1
BUTTON1_CLICKED = 0x4
BUTTON1_DOUBLE_CLICKED = 0x8
BUTTON1_TRIPLE_CLICKED = 0x10
if _sys.platform == "darwin":
    # Six bits for each of four buttons
    BUTTON2_PRESSED = 0x80
    BUTTON2_RELEASED = 0x40
    BUTTON2_CLICKED = 0x100
    BUTTON2_DOUBLE_CLICKED = 0x200
    BUTTON2_TRIPLE_CLICKED = 0x400
    BUTTON3_PRESSED = 0x2000
    BUTTON3_RELEASED = 0x1000
    BUTTON3_CLICKED = 0x4000
    BUTTON3_DOUBLE_CLICKED = 0x8000
    BUTTON3_TRIPLE_CLICKED = 0x10000
    BUTTON4_PRESSED = 0x80000
    BUTTON4_RELEASED = 0x40000
    BUTTON4_CLICKED = 0x100000
    BUTTON4_DOUBLE_CLICKED = 0x200000
    BUTTON4_TRIPLE_CLICKED = 0x400000
    BUTTON_SHIFT = 0x2000000
    BUTTON_CTRL = 0x1000000
    BUTTON_ALT = 0x4000000
    ALL_MOUSE_EVENTS = 0x7FFFFFF
    REPORT_MOUSE_POSITION = 0x8000000
else:
    # Five bits for each of five buttons
    BUTTON2_PRESSED = 0x40
    BUTTON2_RELEASED = 0x20
    BUTTON2_CLICKED = 0x80
    BUTTON2_DOUBLE_CLICKED = 0x100
    BUTTON2_TRIPLE_CLICKED = 0x200
    BUTTON3_PRESSED = 0x800
    BUTTON3_RELEASED = 0x400
    BUTTON3_CLICKED = 0x1000
    BUTTON3_DOUBLE_CLICKED = 0x2000
    BUTTON3_TRIPLE_CLICKED = 0x4000
    BUTTON4_PRESSED = 0x10000
    BUTTON4_RELEASED = 0x8000
    BUTTON4_CLICKED = 0x20000
    BUTTON4_DOUBLE_CLICKED = 0x40000
    BUTTON4_TRIPLE_CLICKED = 0x80000
    BUTTON5_PRESSED = 0x200000
    BUTTON5_RELEASED = 0x100000
    BUTTON5_CLICKED = 0x400000
    BUTTON5_DOUBLE_CLICKED = 0x800000
    BUTTON5_TRIPLE_CLICKED = 0x1000000
    BUTTON_SHIFT = 0x4000000
    BUTTON_CTRL = 0x2000000
    BUTTON_ALT = 0x8000000
    ALL_MOUSE_EVENTS = 0xFFFFFFF
    REPORT_MOUSE_POSITION = 0x10000000
KEY_BREAK = 257
KEY_DOWN = 258
KEY_UP = 259
KEY_LEFT = 260
KEY_RIGHT = 261
KEY_HOME = 262
KEY_BACKSPACE = 263
KEY_F0 = 264
KEY_F1 = 265
KEY_F2 = 266
KEY_F3 = 267
KEY_F4 = 268
KEY_F5 = 269
KEY_F6 = 270
KEY_F7 = 271
KEY_F8 = 272
KEY_F9 = 273
KEY_F10 = 274
KEY_F11 = 275
KEY_F12 = 276
KEY_F13 = 277
KEY_F14 = 278
KEY_F15 = 279
KEY_F16 = 280
KEY_F17 = 281
KEY_F18 = 282
KEY_F19 = 283
KEY_F20 = 284
KEY_F21 = 285
KEY_F22 = 286
KEY_F23 = 287
KEY_F24 = 288
KEY_F25 = 289
KEY_F26 = 290
KEY_F27 = 291
KEY_F28 = 292
KEY_F29 = 293
KEY_F30 = 294
KEY_F31 = 295
KEY_F32 = 296
KEY_F33 = 297
KEY_F34 = 298
KEY_F35 = 299
KEY_F36 = 300
KEY_F37 = 301
KEY_F38 = 302
KEY_F39 = 303
KEY_F40 = 304
KEY_F41 = 305
KEY_F42 = 306
KEY_F43 = 307
KEY_F44 = 308
KEY_F45 = 309
KEY_F46 = 310
KEY_F47 = 311
KEY_F48 = 312
KEY_F49 = 313
KEY_F50 = 314
KEY_F51 = 315
KEY_F52 = 316
KEY_F53 = 317
KEY_F54 = 318
KEY_F55 = 319
KEY_F56 = 320
KEY_F57 = 321
KEY_F58 = 322
KEY_F59 = 323
KEY_F60 = 324
KEY_F61 = 325
KEY_F62 = 326
KEY_F63 = 327
KEY_DL = 328
KEY_IL = 329
KEY_DC = 330
KEY_IC = 331
KEY_EIC = 332
KEY_CLEAR = 333
KEY_EOS = 334
KEY_EOL = 335
KEY_SF = 336
KEY_SR = 337
KEY_NPAGE = 338
KEY_PPAGE = 339
KEY_STAB = 340
KEY_CTAB = 341
KEY_CATAB = 342
KEY_ENTER = 343
KEY_SRESET = 344
KEY_RESET = 345
KEY_PRINT = 346
KEY_LL = 347
KEY_A1 = 348
KEY_A3 = 349
KEY_B2 = 350
KEY_C1 = 351
KEY_C3 = 352
KEY_BTAB = 353
KEY_BEG = 354
KEY_CANCEL = 355
KEY_CLOSE = 356
KEY_COMMAND = 357
KEY_COPY = 358
KEY_CREATE = 359
KEY_END = 360
KEY_EXIT = 361
KEY_FIND = 362
KEY_HELP = 363
KEY_MARK = 364
KEY_MESSAGE = 365
KEY_MOVE = 366
KEY_NEXT = 367
KEY_OPEN = 368
KEY_OPTIONS = 369
KEY_PREVIOUS = 370
KEY_REDO = 371
KEY_REFERENCE = 372
KEY_REFRESH = 373
KEY_REPLACE = 374
KEY_RESTART = 375
KEY_RESUME = 376
KEY_SAVE = 377
KEY_SBEG = 378
KEY_SCANCEL = 379
KEY_SCOMMAND = 380
KEY_SCOPY = 381
KEY_SCREATE = 382
KEY_SDC = 383
KEY_SDL = 384
KEY_SELECT = 385
KEY_SEND = 386
KEY_SEOL = 387
KEY_SEXIT = 388
KEY_SFIND = 389
KEY_SHELP = 390
KEY_SHOME = 391
KEY_SIC = 392
KEY_SLEFT = 393
KEY_SMESSAGE = 394
KEY_SMOVE = 395
KEY_SNEXT = 396
KEY_SOPTIONS = 397
KEY_SPREVIOUS = 398
KEY_SPRINT = 399
KEY_SREDO = 400
KEY_SREPLACE = 401
KEY_SRIGHT = 402
KEY_SRSUME = 403
KEY_SSAVE = 404
KEY_SSUSPEND = 405
KEY_SUNDO = 406
KEY_SUSPEND = 407
KEY_UNDO = 408
KEY_MOUSE = 409
KEY_RESIZE = 410
KEY_MIN = 257
KEY_MAX = 511

_KEY_CODE_YES = 256
_module = _sys.modules[__name__]
_setupterm_called = False
_initscr_called = False
_start_color_called = False
_screen_encoding = "utf-8"


def _failure(function, python_name=None, returned="ERR"):
    if python_name is None:
        return error(function + "() returned " + returned)
    return error(function + "() (called by " + python_name + "()) returned " + returned)


def _check(result, function, python_name=None):
    if result & 0xFFFFFFFF == _ERR:
        raise _failure(function, python_name)


def _need_setupterm():
    if not _setupterm_called:
        raise error("must call setupterm() first")


def _need_initscr():
    if not _initscr_called:
        raise error("must call initscr() first")


def _need_color():
    _need_initscr()
    if not _start_color_called:
        raise error("must call start_color() first")


def _variable(name):
    """The value of an int variable of the library."""
    return _load_i32(_int_to_ptr(_entry(name)), 0)


def _pointer(name):
    """The value of a pointer variable of the library."""
    return _load_i64(_int_to_ptr(_entry(name)), 0)


# Arguments

def _parsed_int(value):
    number = _index_argument(value)
    if number > 2147483647:
        if number > _LONG_MAX:
            raise OverflowError("Python int too large to convert to C long")
        raise OverflowError("signed integer is greater than maximum")
    if number < -2147483648:
        if number < _LONG_MIN:
            raise OverflowError("Python int too large to convert to C long")
        raise OverflowError("signed integer is less than minimum")
    return number


def _long_argument(value):
    number = _index_argument(value)
    if number > _LONG_MAX or number < _LONG_MIN:
        raise OverflowError("Python int too large to convert to C long")
    return number


def _short_argument(value):
    number = _long_argument(value)
    if number < -32768:
        raise OverflowError("signed short integer is less than minimum")
    if number > 32767:
        raise OverflowError("signed short integer is greater than maximum")
    return number


def _parsed_unsigned(value):
    number = _index_argument(value)
    if number < 0:
        raise ValueError("Cannot convert negative int")
    if number > 0xFFFFFFFF:
        raise OverflowError("Python int too large for C unsigned int")
    return number


def _mask_argument(value, function):
    if not hasattr(type(value), "__index__"):
        raise TypeError(function + " must be int, not " + type(value).__name__)
    return _index_argument(value) & 0xFFFFFFFFFFFFFFFF


def _color_or_default(value):
    number = _index_argument(value)
    colors = _variable(b"COLORS")
    if number >= colors:
        raise ValueError(f"Color number is greater than COLORS-1 ({colors - 1}).")
    return -1 if number < 0 else number


def _color(value):
    number = _color_or_default(value)
    if number < 0:
        raise ValueError("Color number is less than 0.")
    return number


def _pair(value):
    number = _index_argument(value)
    pairs = _variable(b"COLOR_PAIRS")
    if number >= pairs:
        raise ValueError(f"Color pair is greater than COLOR_PAIRS-1 ({pairs - 1}).")
    if number < 0:
        raise ValueError("Color pair is less than 0.")
    return number


def _component(value):
    number = _index_argument(value)
    if number > 1000:
        raise ValueError("Color component is greater than 1000")
    if number < 0:
        raise ValueError("Color component is less than 0")
    return number


_CHARACTER = "expect int or bytes or str of length 1, got "


def _cell(value, encoding):
    """A character or an integer as a chtype."""
    if isinstance(value, bytes):
        if len(value) != 1:
            raise TypeError(_CHARACTER + "a bytes of length " + str(len(value)))
        return value[0]
    if isinstance(value, str):
        if len(value) != 1:
            raise TypeError(_CHARACTER + "a str of length " + str(len(value)))
        code = ord(value)
        if code <= 128:
            return code
        data = value.encode(encoding)
        if len(data) != 1:
            raise OverflowError("byte doesn't fit in chtype")
        return data[0]
    if type(value) is not int:
        raise TypeError(_CHARACTER + type(value).__name__)
    if value < 0 or value > 0xFFFFFFFF:
        raise OverflowError("byte doesn't fit in chtype")
    return value


def _wide_or_cell(value):
    """The code of a one-character string and True, or a chtype and False."""
    if isinstance(value, str):
        if len(value) != 1:
            raise TypeError(_CHARACTER + "a str of length " + str(len(value)))
        return ord(value), True
    if type(value) is int and (value < _LONG_MIN or value > _LONG_MAX):
        raise OverflowError("int doesn't fit in long")
    return _cell(value, ""), False


def _wide_cell(code, attributes, python_name):
    """A cchar_t of one character, as a bytes object."""
    cell = bytes(28)
    text = code.to_bytes(8, "little")
    _check(_direct(_setcchar, _octets_address(cell), _octets_address(text),
                   attributes & 0xFFFFFFFF, _pair_of(attributes), 0),
           "setcchar", python_name)
    return cell


def _text_argument(value):
    """The characters of a string argument as they go to the library, and
    whether they are wide characters."""
    if isinstance(value, str):
        if "\0" in value:
            raise ValueError("embedded null character")
        return value.encode("utf-32-le", "surrogatepass") + b"\0\0\0\0", True
    if isinstance(value, bytes):
        if 0 in value:
            raise ValueError("embedded null byte")
        return value + b"\0", False
    raise TypeError("expect bytes or str, got " + type(value).__name__)


def _name_argument(value, function):
    if not isinstance(value, str):
        raise TypeError(function + " must be str, not " + type(value).__name__)
    if "\0" in value:
        raise ValueError("embedded null character")
    return value.encode() + b"\0"


def _octets_argument(value):
    """The bytes of a bytes-like argument without null bytes."""
    if isinstance(value, str) or not _has_buffer(value):
        raise TypeError("a bytes-like object is required, not '" + type(value).__name__ + "'")
    data = _octets(value)
    if 0 in data:
        raise ValueError("embedded null byte")
    return data + b"\0"


def _pair_of(attributes):
    return (attributes & 0xFF00) >> 8


def _arguments(count, name, low, high):
    if count < low or count > high:
        raise TypeError(f"_curses.window.{name} requires {low} to {high} arguments")


_getattrs = _entry(b"getattrs")
_getbegx = _entry(b"getbegx")
_getbegy = _entry(b"getbegy")
_getbkgd = _entry(b"getbkgd")
_getcchar = _entry(b"getcchar")
_getcurx = _entry(b"getcurx")
_getcury = _entry(b"getcury")
_getmaxx = _entry(b"getmaxx")
_getmaxy = _entry(b"getmaxy")
_getparx = _entry(b"getparx")
_getpary = _entry(b"getpary")
_is_pad = _entry(b"is_pad")
_key_name = _entry(b"keyname")
_setcchar = _entry(b"setcchar")
_touchline = _entry(b"touchline")
_waddch = _entry(b"waddch")
_waddnstr = _entry(b"waddnstr")
_waddnwstr = _entry(b"waddnwstr")
_wattrset = _entry(b"wattrset")
_wget_wch = _entry(b"wget_wch")
_wgetch = _entry(b"wgetch")
_wgetnstr = _entry(b"wgetnstr")
_winnstr = _entry(b"winnstr")
_wins_nwstr = _entry(b"wins_nwstr")
_winsnstr = _entry(b"winsnstr")
_wmove = _entry(b"wmove")
_wnoutrefresh = _entry(b"wnoutrefresh")
_wrefresh = _entry(b"wrefresh")


def _no_input(function, python_name):
    _check_signals()
    return error(function + "() (called by " + python_name + "()): no input")


def _codeset():
    if _sys.platform == "darwin":
        codeset = _c_octets(_direct(_entry(b"nl_langinfo"), 0))
    else:
        codeset = _c_octets(_direct(_entry(b"nl_langinfo"), 14))
    return codeset.decode("ascii", "replace") if codeset else "utf-8"


def _use_locale():
    """Take the character set of the environment, as CPython does when it
    starts, with the one of UTF-8 in place of the C locale's."""
    set_locale = _entry(b"setlocale")
    if _sys.platform == "darwin":
        category = 2
    else:
        category = 0
    name = _c_octets(_direct(set_locale, category, _octets_address(b"\0")))
    if name is None or name == b"C" or name == b"POSIX":
        for choice in (b"C.UTF-8\0", b"C.utf8\0", b"UTF-8\0"):
            if _direct(set_locale, category, _octets_address(choice)):
                break


_uses = {}  # For each WINDOW the number of windows, panels and windows in it that need it
_outer = {}  # The WINDOW in which a WINDOW is


def _hold(address):
    _uses[address] = _uses.get(address, 0) + 1


def _let_go(address):
    """Delete a WINDOW after its last user. The objects of a cycle end in any
    order, and the library needs a panel and an inner window to go first."""
    left = _uses[address] - 1
    if left:
        _uses[address] = left
        return
    del _uses[address]
    if address != _pointer(b"stdscr") and _direct(_entry(b"delwin"), address) & 0xFFFFFFFF == _ERR:
        _sys._report_unraisable(_failure("delwin", "__del__"), "Exception ignored in delwin()", None)
    outer = _outer.pop(address, 0)
    if outer:
        _let_go(outer)


def _new_window(address, encoding=None, outer=0):
    result = object.__new__(window)
    result._win = address
    result._encoding = _codeset() if encoding is None else encoding
    _hold(address)
    if outer:
        _hold(outer)
        _outer[address] = outer
    return result


def _flag(value):
    """A flag that a method takes as a C int, of which the library sees a bool."""
    return 1 if _parsed_int(value) else 0


def _optional_position(args, name):
    if not args:
        return None
    if len(args) != 2:
        raise TypeError(f"_curses.window.{name} requires 0 to 2 arguments")
    return _parsed_int(args[0]), _parsed_int(args[1])


def _optional_position_limit(args):
    """The arguments of getstr() and instr(), which share a message."""
    count = len(args)
    if count == 0:
        return None, 2047
    if count == 1:
        return None, min(_parsed_unsigned(args[0]), 2047)
    if count == 2:
        return (_parsed_int(args[0]), _parsed_int(args[1])), 2047
    if count == 3:
        return (_parsed_int(args[0]), _parsed_int(args[1])), min(_parsed_unsigned(args[2]), 2047)
    raise TypeError("_curses.window.instr requires 0 to 3 arguments")


def _limited_text(args, name):
    count = len(args)
    if count < 2 or count > 5:
        raise TypeError(f"_curses.window.{name} requires 2 to 5 arguments")
    position = None
    first = 0
    if count > 3:
        first = 2
        position = (_parsed_int(args[0]), _parsed_int(args[1]))
    limit = _parsed_int(args[first + 1])
    attributes = _long_argument(args[count - 1]) if count & 1 else None
    return position, args[first], limit, attributes


def _frame(args, name):
    if len(args) == 2:
        return 0, 0, _parsed_int(args[0]), _parsed_int(args[1])
    if len(args) == 4:
        return tuple([_parsed_int(value) for value in args])
    raise TypeError(f"_curses.window.{name} requires 2 to 4 arguments")


def _pad_area(args, name):
    if args and len(args) != 6:
        raise TypeError(f"_curses.window.{name} requires 0 to 6 arguments")
    return [_parsed_int(value) for value in args]


def _long_call(function, values):
    """Call a function of nine integers and addresses."""
    result = _stack_alloc(8)
    _store_i64(result, 0, 0)
    a, b, c, d, e, f, g, h, i = values
    _call_c_abi(_int_to_ptr(function), "i64",
                ("i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64"),
                (a, b, c, d, e, f, g, h, i), result)
    return _load_i64(result, 0)


def _temporary_stream():
    stream = _direct(_entry(b"tmpfile"))
    if not stream:
        raise OSError("no temporary file")
    _set_inheritable(_signed(_direct(_entry(b"fileno"), stream)), False)
    return stream


_absent = object()


class window:
    """A curses window.

Window objects are returned by initscr() and newwin(), and by the
methods that create subwindows and pads."""

    __slots__ = ("_win", "_encoding")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_curses.window' instances")

    def __del__(self):
        _let_go(self._win)

    @property
    def encoding(self):
        """the typecode character used to create the array"""
        return self._encoding

    @encoding.setter
    def encoding(self, value):
        if not isinstance(value, str):
            raise TypeError("setting encoding to a non-string")
        value.encode("ascii")
        self._encoding = value

    @encoding.deleter
    def encoding(self):
        raise TypeError("encoding may not be deleted")

    # Functions of the library with no or integer arguments

    def _run(self, name, a=0, b=0, python_name=None):
        _check(_direct(_entry(name), self._win, a, b), name.decode(), python_name)

    def addch(self, *args):
        """addch([y, x,] ch, [attr=_curses.A_NORMAL])
Paint the character.

  y
    Y-coordinate.
  x
    X-coordinate.
  ch
    Character to add.
  attr
    Attributes for the character.

Paint character ch at (y, x) with attributes attr,
overwriting any character previously painted at that location.
By default, the character position and attributes are the
current settings for the window object."""
        count = len(args)
        _arguments(count, "addch", 1, 4)
        position = None
        if count > 2:
            position = (_parsed_int(args[0]), _parsed_int(args[1]))
        attributes = _long_argument(args[count - 1]) if not count & 1 else 0
        code, wide = _wide_or_cell(args[2] if count > 2 else args[0])
        if wide:
            cell = _wide_cell(code, attributes, "addch")
            self._put(position, _entry(b"wadd_wch"), "wadd_wch", "addch", _octets_address(cell))
        else:
            self._put(position, _waddch, "waddch", "addch", (code | attributes) & 0xFFFFFFFF)

    def _put(self, position, function, name, python_name, a=0, b=0, moved_name=None):
        """Call a function of the library at a position, as its mvw form does,
        or at the cursor."""
        if position is not None:
            name = moved_name or "mv" + name
            _check(_direct(_wmove, self._win, position[0], position[1]), name, python_name)
        _check(_direct(function, self._win, a, b), name, python_name)

    def _put_text(self, position, text, limit, attributes, python_name, wide_name, name):
        data, wide = _text_argument(text)
        before = 0
        if attributes is not None:
            before = _direct(_getattrs, self._win)
            _check(_direct(_wattrset, self._win, attributes), "wattrset", python_name)
        if wide:
            function = _entry(wide_name)
            shown = wide_name.decode()
        else:
            function = _entry(name)
            shown = name.decode()
        failed = False
        if position is not None:
            shown = "mv" + shown
            failed = _direct(_wmove, self._win, position[0], position[1]) & 0xFFFFFFFF == _ERR
        if not failed:
            failed = _direct(function, self._win, _octets_address(data), limit) & 0xFFFFFFFF == _ERR
        if attributes is not None:
            restored = _direct(_wattrset, self._win, before)
            if not failed:
                _check(restored, "wattrset", python_name)
        if failed:
            raise _failure(shown, python_name)

    def addstr(self, *args):
        """addstr([y, x,] str, [attr])
Paint the string.

  y
    Y-coordinate.
  x
    X-coordinate.
  str
    String to add.
  attr
    Attributes for characters.

Paint the string str at (y, x) with attributes attr,
overwriting anything previously on the display.
By default, the character position and attributes are the
current settings for the window object."""
        count = len(args)
        _arguments(count, "addstr", 1, 4)
        position = None
        if count > 2:
            position = (_parsed_int(args[0]), _parsed_int(args[1]))
        attributes = _long_argument(args[count - 1]) if not count & 1 else None
        self._put_text(position, args[2] if count > 2 else args[0], -1, attributes, "addstr",
                       b"waddwstr", b"waddstr")

    def addnstr(self, *args):
        """addnstr([y, x,] str, n, [attr])
Paint at most n characters of the string.

  y
    Y-coordinate.
  x
    X-coordinate.
  str
    String to add.
  n
    Maximal number of characters.
  attr
    Attributes for characters.

Paint at most n characters of the string str at (y, x) with
attributes attr, overwriting anything previously on the display.
By default, the character position and attributes are the
current settings for the window object."""
        position, text, limit, attributes = _limited_text(args, "addnstr")
        self._put_text(position, text, limit, attributes, "addnstr", b"waddnwstr", b"waddnstr")

    def insstr(self, *args):
        """insstr([y, x,] str, [attr])
Insert the string before the current or specified position.

  y
    Y-coordinate.
  x
    X-coordinate.
  str
    String to insert.
  attr
    Attributes for characters.

Insert a character string (as many characters as will fit on the
line) before the character under the cursor.  All characters to the
right of the cursor are shifted right, with the rightmost characters
on the line being lost.  The cursor position does not change (after
moving to y, x, if specified)."""
        count = len(args)
        _arguments(count, "insstr", 1, 4)
        position = None
        if count > 2:
            position = (_parsed_int(args[0]), _parsed_int(args[1]))
        attributes = _long_argument(args[count - 1]) if not count & 1 else None
        self._put_text(position, args[2] if count > 2 else args[0], -1, attributes, "insstr",
                       b"wins_wstr", b"winsstr")

    def insnstr(self, *args):
        """insnstr([y, x,] str, n, [attr])
Insert at most n characters of the string.

  y
    Y-coordinate.
  x
    X-coordinate.
  str
    String to insert.
  n
    Maximal number of characters.
  attr
    Attributes for characters.

Insert a character string (as many characters as will fit on the
line) before the character under the cursor, up to n characters.  If
n is zero or negative, the entire string is inserted.  All
characters to the right of the cursor are shifted right, with the
rightmost characters on the line being lost.  The cursor position
does not change (after moving to y, x, if specified)."""
        position, text, limit, attributes = _limited_text(args, "insnstr")
        self._put_text(position, text, limit, attributes, "insnstr", b"wins_nwstr", b"winsnstr")

    def bkgd(self, ch, attr=A_NORMAL, /):
        """Set the background property of the window.

  ch
    Background character.
  attr
    Background attributes."""
        attr = _long_argument(attr)
        cell = _cell(ch, self._encoding)
        _check(_direct(_entry(b"wbkgd"), self._win, (cell | attr) & 0xFFFFFFFF), "wbkgd", "bkgd")

    def bkgdset(self, ch, attr=A_NORMAL, /):
        """Set the window's background.

  ch
    Background character.
  attr
    Background attributes."""
        attr = _long_argument(attr)
        cell = _cell(ch, self._encoding)
        _direct(_entry(b"wbkgdset"), self._win, (cell | attr) & 0xFFFFFFFF)

    def attroff(self, attr, /):
        """Remove attribute attr from the "background" set."""
        self._run(b"wattroff", _long_argument(attr) & 0xFFFFFFFF, 0, "attroff")

    def attron(self, attr, /):
        """Add attribute attr to the "background" set."""
        self._run(b"wattron", _long_argument(attr) & 0xFFFFFFFF, 0, "attron")

    def attrset(self, attr, /):
        """Set the "background" set of attributes."""
        self._run(b"wattrset", _long_argument(attr) & 0xFFFFFFFF, 0, "attrset")

    def border(self, ls=_absent, rs=_absent, ts=_absent, bs=_absent, tl=_absent, tr=_absent,
               bl=_absent, br=_absent, /):
        """Draw a border around the edges of the window.

  ls
    Left side.
  rs
    Right side.
  ts
    Top side.
  bs
    Bottom side.
  tl
    Upper-left corner.
  tr
    Upper-right corner.
  bl
    Bottom-left corner.
  br
    Bottom-right corner.

Each parameter specifies the character to use for a specific part of
the border.  The characters can be specified as integers or as
one-character strings.  A 0 value for any parameter will cause the
default character to be used for that parameter."""
        encoding = self._encoding
        cells = [0 if value is _absent else _cell(value, encoding)
                 for value in (ls, rs, ts, bs, tl, tr, bl, br)]
        _check(_long_call(_entry(b"wborder"), [self._win] + cells), "wborder", "border")

    def box(self, *args):
        """box([verch=0, horch=0])
Draw a border around the edges of the window.

  verch
    Left and right side.
  horch
    Top and bottom side.

Similar to border(), but both ls and rs are verch and both ts and bs
are horch.  The default corner characters are always used by this
function."""
        vertical = horizontal = 0
        if args:
            if len(args) != 2:
                raise TypeError("_curses.window.box requires 0 to 2 arguments")
            vertical = _cell(args[0], self._encoding)
            horizontal = _cell(args[1], self._encoding)
        _check(_long_call(_entry(b"wborder"), [
            self._win, vertical, vertical, horizontal, horizontal, 0, 0, 0, 0]), "box")

    def chgat(self, *args):
        """chgat([y, x,] [n=-1,] attr)
Set the attributes of characters.

  y
    Y-coordinate.
  x
    X-coordinate.
  n
    Number of characters.
  attr
    Attributes for characters.

Set the attributes of num characters at the current cursor position, or at
position (y, x) if supplied.  If no value of num is given or num = -1, the
attribute will be set on all the characters to the end of the line.  This
function does not move the cursor.  The changed line will be touched using
the touchline() method so that the contents will be redisplayed by the next
window refresh."""
        count = len(args)
        if count < 1 or count > 4:
            raise TypeError("_curses.window.chgat requires 1 to 4 arguments")
        numbers = [_parsed_int(value) for value in args[:count - 1]]
        attributes = _long_argument(args[count - 1]) & 0xFFFFFFFF
        limit = numbers[count - 2] if not count & 1 else -1
        name = "wchgat"
        if count > 2:
            line = numbers[0]
            name = "mvwchgat"
            _check(_direct(_wmove, self._win, line, numbers[1]), name, "chgat")
        else:
            line = _direct(_getcury, self._win)
        _check(_direct(_entry(b"wchgat"), self._win, limit, attributes & A_ATTRIBUTES,
                       _pair_of(attributes), 0), name, "chgat")
        _check(_direct(_touchline, self._win, line, 1), "touchline", "chgat")

    def clear(self, /):
        """Clear the window and repaint it completely on the next refresh()."""
        _direct(_entry(b"wclear"), self._win)

    def clearok(self, flag, /):
        """Clear the window on the next refresh() if flag is true."""
        self._run(b"clearok", _flag(flag))

    def clrtobot(self, /):
        """Erase from the cursor to the end of the window."""
        _direct(_entry(b"wclrtobot"), self._win)

    def clrtoeol(self, /):
        """Erase from the cursor to the end of the line."""
        _direct(_entry(b"wclrtoeol"), self._win)

    def cursyncup(self, /):
        """Update the cursor position of all ancestor windows to match."""
        _direct(_entry(b"wcursyncup"), self._win)

    def delch(self, *args):
        """delch([y, x])
Delete the character under the cursor, or at (y, x) if specified.

  y
    Y-coordinate.
  x
    X-coordinate.

All characters to the right on the same line are shifted one
position left."""
        position = _optional_position(args, "delch")
        self._put(position, _entry(b"wdelch"), "wdelch", "delch")

    def deleteln(self, /):
        """Delete the line under the cursor; move following lines up by one."""
        self._run(b"wdeleteln")

    def derwin(self, *args):
        """derwin([nlines=0, ncols=0,] begin_y, begin_x)
Create a sub-window (window-relative coordinates).

  nlines
    Height.
  ncols
    Width.
  begin_y
    Top side y-coordinate.
  begin_x
    Left side x-coordinate.

derwin() is the same as calling subwin(), except that begin_y and
begin_x are relative to the origin of the window, rather than
relative to the entire screen."""
        lines, columns, y, x = _frame(args, "derwin")
        win = _direct(_entry(b"derwin"), self._win, lines, columns, y, x)
        if not win:
            raise _failure("derwin", None, "NULL")
        return _new_window(win, None, self._win)

    def echochar(self, ch, attr=A_NORMAL, /):
        """Add character ch with attribute attr, and refresh.

  ch
    Character to add.
  attr
    Attributes for the character."""
        attr = _long_argument(attr)
        cell = (_cell(ch, self._encoding) | attr) & 0xFFFFFFFF
        if _direct(_is_pad, self._win) & 0xFF:
            self._run(b"pechochar", cell, 0, "echochar")
        else:
            self._run(b"wechochar", cell, 0, "echochar")

    def enclose(self, y, x, /):
        """Return True if the screen-relative coordinates are enclosed by the window.

  y
    Y-coordinate.
  x
    X-coordinate."""
        return _direct(_entry(b"wenclose"), self._win, _int_argument(y), _int_argument(x)) & 0xFF != 0

    def erase(self, /):
        """Clear the window."""
        self._run(b"werase")

    def getbegyx(self, /):
        """Return a tuple (y, x) of the upper-left corner coordinates."""
        return _signed(_direct(_getbegy, self._win)), _signed(_direct(_getbegx, self._win))

    def getbkgd(self, /):
        """Return the window's current background character/attribute pair."""
        cell = _direct(_getbkgd, self._win) & 0xFFFFFFFF
        _check(cell, "getbkgd")
        return cell

    def getch(self, *args):
        """getch([y, x])
Read a key press and return it as an integer.

  y
    Y-coordinate.
  x
    X-coordinate.

Wait until a key is pressed, or return -1 if the read is
non-blocking or times out.

An ordinary key is returned as the code of a single byte of its
encoding in the current locale, so a character encoded with several
bytes takes several calls.  Use get_wch() to read it as a single
character.

In keypad mode function keys and other special keys are returned as
one of the KEY_* constants, which cannot be mistaken for an ordinary
key.  Otherwise their bytes are returned one at a time."""
        key = self._key(_optional_position(args, "getch"))
        if key == -1:
            _check_signals()
        return key

    def _key(self, position):
        if position is not None and \
                _direct(_wmove, self._win, position[0], position[1]) & 0xFFFFFFFF == _ERR:
            return -1
        return _signed(_call(_wgetch, self._win))

    def getkey(self, *args):
        """getkey([y, x])
Read a key press and return it as a str.

  y
    Y-coordinate.
  x
    X-coordinate.

Read as getch() does, but return an ordinary key as a one-character
string, the byte decoded as Latin-1, and a special key as its name,
such as 'KEY_UP'.  Raise curses.error instead of returning -1 if
there is no input."""
        position = _optional_position(args, "getkey")
        key = self._key(position)
        if key == -1:
            raise _no_input("wgetch" if position is None else "mvwgetch", "getkey")
        if key <= 255:
            return chr(key & 0xFF)
        name = _c_octets(_direct(_key_name, key))
        return "" if name is None else name.decode()

    def get_wch(self, *args):
        """get_wch([y, x])
Read a key press and return it as a one-character str.

  y
    Y-coordinate.
  x
    X-coordinate.

Wait until a key is pressed, or raise curses.error if the read is
non-blocking or times out.

In keypad mode function keys and other special keys are returned as
one of the KEY_* constants, an integer.  Otherwise their characters
are returned one at a time."""
        position = _optional_position(args, "get_wch")
        name = "wget_wch"
        kind = -1
        code = 0
        moved = 0
        if position is not None:
            name = "mvwget_wch"
            moved = _signed(_direct(_wmove, self._win, position[0], position[1]))
        if moved != -1:
            place = _malloc(8)
            _store_i64(place, 0, 0)
            kind = _signed(_call(_wget_wch, self._win, _ptr_to_int(place)))
            code = _load_i32(place, 0)
            _free(place)
        if kind == -1:
            raise _no_input(name, "get_wch")
        return code if kind == _KEY_CODE_YES else chr(code)

    def getmaxyx(self, /):
        """Return a tuple (y, x) of the window height and width."""
        return _signed(_direct(_getmaxy, self._win)), _signed(_direct(_getmaxx, self._win))

    def getparyx(self, /):
        """Return (y, x) relative to the parent window, or (-1, -1) if none."""
        return _signed(_direct(_getpary, self._win)), _signed(_direct(_getparx, self._win))

    def getstr(self, *args):
        """getstr([[y, x,] n=2047])
Read a line of input and return it as a bytes object.

  y
    Y-coordinate.
  x
    X-coordinate.
  n
    Maximal number of bytes."""
        position, limit = _optional_position_limit(args)
        if position is not None and \
                _direct(_wmove, self._win, position[0], position[1]) & 0xFFFFFFFF == _ERR:
            return b""
        text = _malloc(2049)
        try:
            # Not every version ends an empty answer.
            _store_i64(text, 0, 0)
            if _signed(_call(_wgetnstr, self._win, _ptr_to_int(text), limit)) == -1:
                return b""
            return _c_octets(_ptr_to_int(text))
        finally:
            _free(text)

    def getyx(self, /):
        """Return a tuple (y, x) of the current cursor position."""
        return _signed(_direct(_getcury, self._win)), _signed(_direct(_getcurx, self._win))

    def _line(self, args, function, name):
        count = len(args)
        if count < 2 or count > 5:
            raise TypeError(f"_curses.window.{name} requires 2 to 5 arguments")
        first = 0
        position = None
        if count > 3:
            first = 2
            position = (_parsed_int(args[0]), _parsed_int(args[1]))
        length = _parsed_int(args[first + 1])
        attributes = _long_argument(args[count - 1]) if count & 1 else 0
        cell = _cell(args[first], self._encoding)
        if position is not None:
            _check(_direct(_wmove, self._win, position[0], position[1]), "wmove", name)
        self._run(function, (cell | attributes) & 0xFFFFFFFF, length, name)

    def hline(self, *args):
        """hline([y, x,] ch, n, [attr=_curses.A_NORMAL])
Display a horizontal line.

  y
    Starting Y-coordinate.
  x
    Starting X-coordinate.
  ch
    Character to draw.
  n
    Line length.
  attr
    Attributes for the characters."""
        self._line(args, b"whline", "hline")

    def vline(self, *args):
        """vline([y, x,] ch, n, [attr=_curses.A_NORMAL])
Display a vertical line.

  y
    Starting Y-coordinate.
  x
    Starting X-coordinate.
  ch
    Character to draw.
  n
    Line length.
  attr
    Attributes for the character."""
        self._line(args, b"wvline", "vline")

    def idcok(self, flag, /):
        """Enable or disable the hardware insert/delete character feature."""
        _direct(_entry(b"idcok"), self._win, _flag(flag))

    def idlok(self, flag, /):
        """Enable or disable the hardware insert/delete line feature."""
        self._run(b"idlok", _flag(flag))

    def immedok(self, flag, /):
        """If flag is true, refresh the window on every change to it."""
        _direct(_entry(b"immedok"), self._win, _flag(flag))

    def inch(self, *args):
        """inch([y, x])
Return the character at the given position in the window.

  y
    Y-coordinate.
  x
    X-coordinate.

The bottom 8 bits are the character proper, and upper bits are the
attributes."""
        position = _optional_position(args, "inch")
        name = "win_wch"
        if position is not None:
            name = "mvwin_wch"
            _check(_direct(_wmove, self._win, position[0], position[1]), name, "inch")
        cell = bytes(32)
        _check(_direct(_entry(b"win_wch"), self._win, _octets_address(cell)), name, "inch")
        text = bytes(24)
        attributes = _stack_alloc(8)
        pair = _stack_alloc(8)
        _store_i64(attributes, 0, 0)
        _store_i64(pair, 0, 0)
        _check(_direct(_getcchar, _octets_address(cell), _octets_address(text), _ptr_to_int(attributes),
                       _ptr_to_int(pair), 0), "getcchar", "inch")
        byte = 0
        first = int.from_bytes(text[:4], "little")
        if first and text[4:8] == b"\0\0\0\0":
            byte = _signed(_direct(_entry(b"wctob"), first))
            if byte == -1:
                byte = 0
        return ((byte & 0xFFFFFFFF) | (_load_i32(attributes, 0) & 0xFFFF00FF)
                | (_load_i32(pair, 0) & 0xFFFF) << 8) & 0xFFFFFFFF

    def insch(self, *args):
        """insch([y, x,] ch, [attr=_curses.A_NORMAL])
Insert a character before the current or specified position.

  y
    Y-coordinate.
  x
    X-coordinate.
  ch
    Character to insert.
  attr
    Attributes for the character.

All characters to the right of the cursor are shifted one position
right, with the rightmost characters on the line being lost."""
        count = len(args)
        _arguments(count, "insch", 1, 4)
        position = None
        if count > 2:
            position = (_parsed_int(args[0]), _parsed_int(args[1]))
        attributes = _long_argument(args[count - 1]) if not count & 1 else 0
        cell = _cell(args[2] if count > 2 else args[0], self._encoding)
        byte = cell & A_CHARTEXT
        if byte > 127:
            code = _direct(_entry(b"btowc"), byte) & 0xFFFFFFFF
            if code != 0xFFFFFFFF:
                wide = _wide_cell(code, (cell | attributes) & 0xFFFFFF00, "insch")
                self._put(position, _entry(b"wins_wch"), "wins_wch", "insch", _octets_address(wide))
                return
        self._put(position, _entry(b"winsch"), "winsch", "insch", (cell | attributes) & 0xFFFFFFFF, 0,
                  "mvwwinsch")

    def insdelln(self, nlines, /):
        """Insert (nlines > 0) or delete (nlines < 0) lines above the cursor."""
        self._run(b"winsdelln", _parsed_int(nlines))

    def insertln(self, /):
        """Insert a blank line under the cursor; move following lines down."""
        self._run(b"winsertln")

    def instr(self, *args):
        """instr([y, x,] n=2047)
Return the text of the window as a bytes object.

  y
    Y-coordinate.
  x
    X-coordinate.
  n
    Maximal number of bytes.

Read from the current cursor position, or from y, x if specified, to
the end of the line, and return the text in the encoding of the
current locale, with attributes and color pairs stripped.  At most n
bytes are read."""
        position, limit = _optional_position_limit(args)
        if position is not None and \
                _direct(_wmove, self._win, position[0], position[1]) & 0xFFFFFFFF == _ERR:
            return b""
        text = bytes(2049)
        count = _signed(_direct(_winnstr, self._win, _octets_address(text), limit))
        return b"" if count == -1 else text[:count]

    def is_linetouched(self, line, /):
        """Return True if the specified line was modified, otherwise return False.

  line
    Line number.

Raise a curses.error exception if line is not valid for the given
window."""
        # The function answers with a bool of the library, in which ERR is true.
        touched = _direct(_entry(b"is_linetouched"), self._win, _int_argument(line))
        return touched & 0xFF != 0

    def is_wintouched(self, /):
        """Return True if the window changed since the last refresh()."""
        return _direct(_entry(b"is_wintouched"), self._win) & 0xFF != 0

    def keypad(self, flag, /):
        """Interpret escape sequences for special keys if flag is true."""
        self._run(b"keypad", _flag(flag))

    def leaveok(self, flag, /):
        """If flag is true, leave the cursor where the update leaves it."""
        self._run(b"leaveok", _flag(flag))

    def move(self, new_y, new_x, /):
        """Move the cursor to (new_y, new_x)."""
        self._run(b"wmove", _parsed_int(new_y), _parsed_int(new_x))

    def mvderwin(self, y, x, /):
        """Move the window inside its parent window."""
        self._run(b"mvderwin", _parsed_int(y), _parsed_int(x))

    def mvwin(self, new_y, new_x, /):
        """Move the window so its upper-left corner is at (new_y, new_x)."""
        self._run(b"mvwin", _parsed_int(new_y), _parsed_int(new_x))

    def nodelay(self, flag, /):
        """If flag is true, getch() becomes non-blocking."""
        self._run(b"nodelay", _flag(flag))

    def notimeout(self, flag, /):
        """If flag is true, do not time out escape sequences."""
        self._run(b"notimeout", _flag(flag))

    def noutrefresh(self, *args):
        """noutrefresh([pminrow, pmincol, sminrow, smincol, smaxrow, smaxcol])
Mark for refresh but wait.

This function updates the data structure representing the desired
state of the window, but does not force an update of the physical
screen.  To accomplish that, call doupdate()."""
        area = _pad_area(args, "noutrefresh")
        if _direct(_is_pad, self._win) & 0xFF:
            if not area:
                raise TypeError("noutrefresh() called for a pad requires 6 arguments")
            _check(_call(_entry(b"pnoutrefresh"), self._win, *area), "pnoutrefresh", "noutrefresh")
            return
        if area:
            raise TypeError("noutrefresh() takes no arguments (6 given)")
        _check(_call(_wnoutrefresh, self._win), "wnoutrefresh", "noutrefresh")

    def refresh(self, *args):
        """refresh([pminrow, pmincol, sminrow, smincol, smaxrow, smaxcol])
Update the display immediately.

Synchronize actual screen with previous drawing/deleting methods.
The 6 optional arguments can only be specified when the window is
a pad created with newpad().  The additional parameters are needed
to indicate what part of the pad and screen are involved.  pminrow
and pmincol specify the upper left-hand corner of the rectangle to
be displayed in the pad.  sminrow, smincol, smaxrow, and smaxcol
specify the edges of the rectangle to be displayed on the screen.
The lower right-hand corner of the rectangle to be displayed in the
pad is calculated from the screen coordinates, since the rectangles
must be the same size.  Both rectangles must be entirely contained
within their respective structures.  Negative values of pminrow,
pmincol, sminrow, or smincol are treated as if they were zero."""
        area = _pad_area(args, "refresh")
        if _direct(_is_pad, self._win) & 0xFF:
            if not area:
                raise TypeError("refresh() for a pad requires 6 arguments")
            _check(_call(_entry(b"prefresh"), self._win, *area), "prefresh", "refresh")
            return
        if area:
            raise TypeError("refresh() takes no arguments (6 given)")
        _check(_call(_wrefresh, self._win), "wrefresh", "refresh")

    def _copy(self, args, name, transparent):
        count = len(args)
        if count != 1 and count != 7:
            raise TypeError(f"_curses.window.{name} requires 1 to 7 arguments")
        target = args[0]
        if type(target) is not window:
            raise TypeError(f"{name}() argument 1 must be _curses.window, not {type(target).__name__}")
        if count == 1:
            self._run(name.encode(), target._win)
            return
        area = [_parsed_int(value) for value in args[1:]]
        _check(_long_call(_entry(b"copywin"), [self._win, target._win] + area + [transparent]),
               "copywin", name)

    def overlay(self, *args):
        """overlay(destwin, [sminrow, smincol, dminrow, dmincol, dmaxrow, dmaxcol])
Overlay the window on top of destwin.

The windows need not be the same size, only the overlapping region
is copied.  This copy is non-destructive, which means that the
current background character does not overwrite the old contents of
destwin.

To get fine-grained control over the copied region, the second form
of overlay() can be used.  sminrow and smincol are the upper-left
coordinates of the source window, and the other variables mark
a rectangle in the destination window."""
        self._copy(args, "overlay", 1)

    def overwrite(self, *args):
        """overwrite(destwin, [sminrow, smincol, dminrow, dmincol, dmaxrow,
          dmaxcol])
Overwrite the window on top of destwin.

The windows need not be the same size, in which case only the
overlapping region is copied.  This copy is destructive, which means
that the current background character overwrites the old contents of
destwin.

To get fine-grained control over the copied region, the second form
of overwrite() can be used. sminrow and smincol are the upper-left
coordinates of the source window, the other variables mark
a rectangle in the destination window."""
        self._copy(args, "overwrite", 0)

    def putwin(self, file, /):
        """Write all data associated with the window into the provided file object.

This information can be later retrieved using the getwin() function."""
        stream = _temporary_stream()
        try:
            self._run(b"putwin", stream)
            _direct(_entry(b"rewind"), stream)
            result = None
            while True:
                block = bytes(1024)
                count = _direct(_entry(b"fread"), _octets_address(block), 1, 1024, stream)
                if count <= 0:
                    return result
                result = file.write(block[:count])
        finally:
            _direct(_entry(b"fclose"), stream)

    def redrawln(self, beg, num, /):
        """Mark the specified lines corrupted.

  beg
    Starting line number.
  num
    The number of lines.

They should be completely redrawn on the next refresh() call."""
        self._run(b"wredrawln", _int_argument(beg), _int_argument(num), "redrawln")

    def redrawwin(self, /):
        """Mark the entire window for redraw on the next refresh()."""
        self._run(b"redrawwin")

    def resize(self, nlines, ncols, /):
        """Resize the window to nlines rows and ncols columns."""
        self._run(b"wresize", _parsed_int(nlines), _parsed_int(ncols))

    def scroll(self, *args):
        """scroll([lines=1])
Scroll the screen or scrolling region.

  lines
    Number of lines to scroll.

Scroll upward if the argument is positive and downward if it is
negative."""
        if not args:
            self._run(b"scroll", 0, 0, "scroll")
        elif len(args) == 1:
            self._run(b"wscrl", _parsed_int(args[0]), 0, "scroll")
        else:
            raise TypeError("_curses.window.scroll requires 0 to 1 arguments")

    def scrollok(self, flag, /):
        """Control whether the window scrolls when the cursor moves off it."""
        self._run(b"scrollok", _flag(flag))

    def setscrreg(self, top, bottom, /):
        """Define a software scrolling region.

  top
    First line number.
  bottom
    Last line number.

All scrolling actions will take place in this region."""
        self._run(b"wsetscrreg", _int_argument(top), _int_argument(bottom), "setscrreg")

    def standend(self, /):
        """Turn off the standout attribute."""
        self._attributes(0)

    def standout(self, /):
        """Turn on the A_STANDOUT attribute."""
        self._attributes(A_STANDOUT)

    def _attributes(self, value):
        # wstandend() and wstandout() are macros over these in every version.
        if value:
            _direct(_entry(b"wattron"), self._win, value)
        else:
            _direct(_wattrset, self._win, 0)

    def subwin(self, *args):
        """subwin([nlines=0, ncols=0,] begin_y, begin_x)
Create a sub-window (screen-relative coordinates).

  nlines
    Height.
  ncols
    Width.
  begin_y
    Top side y-coordinate.
  begin_x
    Left side x-coordinate.

By default, the sub-window will extend from the specified position
to the lower right corner of the window."""
        lines, columns, y, x = _frame(args, "subwin")
        name = b"subpad" if _direct(_is_pad, self._win) & 0xFF else b"subwin"
        win = _direct(_entry(name), self._win, lines, columns, y, x)
        if not win:
            raise _failure(name.decode(), "subwin", "NULL")
        return _new_window(win, self._encoding, self._win)

    subpad = subwin

    def syncdown(self, /):
        """Touch each location changed in any ancestor of the window."""
        _direct(_entry(b"wsyncdown"), self._win)

    def syncok(self, flag, /):
        """If flag is true, call syncup() on every change to the window."""
        self._run(b"syncok", _flag(flag))

    def syncup(self, /):
        """Touch locations in ancestors that changed in this window."""
        _direct(_entry(b"wsyncup"), self._win)

    def timeout(self, delay, /):
        """Set blocking or non-blocking read behavior for the window."""
        _direct(_entry(b"wtimeout"), self._win, _parsed_int(delay))

    def touchline(self, *args):
        """touchline(start, count, [changed=True])
Pretend count lines have been changed, starting with line start.

If changed is supplied, it specifies whether the affected lines are
marked as having been changed (changed=True) or unchanged
(changed=False)."""
        count = len(args)
        if count < 2 or count > 3:
            raise TypeError("_curses.window.touchline requires 2 to 3 arguments")
        start = _parsed_int(args[0])
        lines = _parsed_int(args[1])
        if count == 2:
            self._run(b"touchline", start, lines, "touchline")
        else:
            _check(_direct(_entry(b"wtouchln"), self._win, start, lines, 1 if args[2] else 0),
                   "wtouchln", "touchline")

    def touchwin(self, /):
        """Mark the whole window as changed."""
        self._run(b"touchwin")

    def untouchwin(self, /):
        """Mark all lines in the window as unchanged since last refresh()."""
        self._run(b"untouchwin")


window.__module__ = "_curses"


# Functions of the module

def _state(name, python_name=None):
    """Call a function that changes a state of the terminal."""
    _need_initscr()
    _check(_call(_entry(name)), name.decode(), python_name)


def _answer(name):
    """Call a function that answers with a bool."""
    _need_initscr()
    return _direct(_entry(name)) & 0xFF != 0


def _description(name):
    _need_initscr()
    result = _c_octets(_direct(_entry(name)))
    if result is None:
        raise _failure(name.decode(), None, "NULL")
    return result


def filter():
    """Restrict screen updates to the current line.

Must be called before initscr().  Afterwards curses confines the cursor
and screen updates to a single line, which is useful for enabling
character-at-a-time line editing without touching the rest of the
screen."""
    _direct(_entry(b"filter"))


def baudrate():
    """Return the output speed of the terminal in bits per second."""
    _need_initscr()
    rate = _signed(_direct(_entry(b"baudrate")))
    _check(rate, "baudrate")
    return rate


def beep():
    """Emit a short attention sound."""
    _state(b"beep")


def can_change_color():
    """Return True if the programmer can change the colors displayed by the terminal."""
    return _answer(b"can_change_color")


def cbreak(flag=True, /):
    """Enter cbreak mode.

  flag
    If false, the effect is the same as calling nocbreak().

In cbreak mode (sometimes called "rare" mode) normal tty line buffering
is turned off and characters are available to be read one by one.
However, unlike raw mode, special characters (interrupt, quit, suspend,
and flow control) retain their effects on the tty driver and calling
program.  Calling first raw() then cbreak() leaves the terminal in
cbreak mode."""
    _state(b"cbreak" if flag else b"nocbreak", "cbreak")


def color_content(color_number, /):
    """Return the red, green, and blue (RGB) components of the specified color.

  color_number
    The number of the color (0 - (COLORS-1)).

A 3-tuple is returned, containing the R, G, B values for the given
color, which will be between 0 (no component) and 1000 (maximum amount
of component)."""
    number = _color(color_number)
    _need_color()
    parts = _stack_alloc(8)
    _store_i64(parts, 0, 0)
    place = _ptr_to_int(parts)
    _check(_direct(_entry(b"color_content"), number, place, place + 2, place + 4), "color_content",
           "color_content")
    values = _load_i64(parts, 0)
    return values & 0xFFFF, values >> 16 & 0xFFFF, values >> 32 & 0xFFFF


def color_pair(pair_number, /):
    """Return the attribute value for displaying text in the specified color.

  pair_number
    The number of the color pair.

This attribute value can be combined with A_STANDOUT, A_REVERSE, and the
other A_* attributes.  pair_number() is the counterpart to this
function."""
    number = _int_argument(pair_number)
    _need_color()
    return number << 8 & 0xFFFFFFFF


def curs_set(visibility, /):
    """Set the cursor state.

  visibility
    0 for invisible, 1 for normal visible, or 2 for very visible.

If the terminal supports the visibility requested, the previous cursor
state is returned; otherwise, an exception is raised.  On many
terminals, the "visible" mode is an underline cursor and the "very
visible" mode is a block cursor."""
    visibility = _int_argument(visibility)
    _need_initscr()
    before = _signed(_direct(_entry(b"curs_set"), visibility))
    _check(before, "curs_set")
    return before


def def_prog_mode():
    """Save the current terminal mode as the "program" mode.

The "program" mode is the mode when the running program is using curses.

Subsequent calls to reset_prog_mode() will restore this mode."""
    _state(b"def_prog_mode")


def def_shell_mode():
    """Save the current terminal mode as the "shell" mode.

The "shell" mode is the mode when the running program is not using
curses.

Subsequent calls to reset_shell_mode() will restore this mode."""
    _state(b"def_shell_mode")


def delay_output(ms, /):
    """Insert a pause in output.

  ms
    Duration in milliseconds."""
    ms = _int_argument(ms)
    _need_initscr()
    _check(_call(_entry(b"delay_output"), ms), "delay_output")


def doupdate():
    """Update the physical screen to match the virtual screen."""
    _state(b"doupdate")


def echo(flag=True, /):
    """Enter echo mode.

  flag
    If false, the effect is the same as calling noecho().

In echo mode, each character input is echoed to the screen as it is
entered."""
    _state(b"echo" if flag else b"noecho", "echo")


def endwin():
    """De-initialize the library, and return terminal to normal status."""
    _state(b"endwin")


def erasechar():
    """Return the user's current erase character."""
    _need_initscr()
    return bytes((_direct(_entry(b"erasechar")) & 0xFF,))


def flash():
    """Flash the screen.

That is, change it to reverse-video and then change it back in a short
interval."""
    _state(b"flash")


def flushinp():
    """Flush all input buffers.

This throws away any typeahead that has been typed by the user and has
not yet been processed by the program."""
    _need_initscr()
    _direct(_entry(b"flushinp"))


def get_escdelay():
    """Gets the curses ESCDELAY setting.

Gets the number of milliseconds to wait after reading an escape
character, to distinguish between an individual escape character entered
on the keyboard from escape sequences sent by cursor and function keys."""
    return _variable(b"ESCDELAY")


def set_escdelay(ms, /):
    """Sets the curses ESCDELAY setting.

  ms
    length of the delay in milliseconds.

Sets the number of milliseconds to wait after reading an escape
character, to distinguish between an individual escape character entered
on the keyboard from escape sequences sent by cursor and function keys."""
    ms = _int_argument(ms)
    if ms <= 0:
        raise ValueError("ms must be > 0")
    _check(_direct(_entry(b"set_escdelay"), ms), "set_escdelay")


def get_tabsize():
    """Gets the curses TABSIZE setting.

Gets the number of columns used by the curses library when converting
a tab character to spaces as it adds the tab to a window."""
    return _variable(b"TABSIZE")


def set_tabsize(size, /):
    """Sets the curses TABSIZE setting.

  size
    rendered cell width of a tab character.

Sets the number of columns used by the curses library when converting
a tab character to spaces as it adds the tab to a window."""
    size = _int_argument(size)
    if size <= 0:
        raise ValueError("size must be > 0")
    _check(_direct(_entry(b"set_tabsize"), size), "set_tabsize")


def getsyx():
    """Return the current coordinates of the virtual screen cursor.

Return a (y, x) tuple.  If leaveok is currently true, return (-1, -1)."""
    _need_initscr()
    screen = _pointer(b"newscr")
    if not screen:
        return 0, 0
    if _direct(_entry(b"is_leaveok"), screen) & 0xFF:
        return -1, -1
    return _signed(_direct(_getcury, screen)), _signed(_direct(_getcurx, screen))


def setsyx(y, x, /):
    """Set the virtual screen cursor.

  y
    Y-coordinate.
  x
    X-coordinate.

If y and x are both -1, then leaveok is set."""
    y = _int_argument(y)
    x = _int_argument(x)
    _need_initscr()
    screen = _pointer(b"newscr")
    if not screen:
        return
    if y == -1 and x == -1:
        _direct(_entry(b"leaveok"), screen, 1)
    else:
        _direct(_entry(b"leaveok"), screen, 0)
        _direct(_wmove, screen, y, x)


def getmouse():
    """Retrieve the queued mouse event.

After getch() returns KEY_MOUSE to signal a mouse event, this function
returns a 5-tuple (id, x, y, z, bstate)."""
    _need_initscr()
    event = _stack_alloc(24)
    _store_i64(event, 0, 0)
    _check(_direct(_entry(b"getmouse"), _ptr_to_int(event)), "getmouse")
    number = _load_i32(event, 0) & 0xFFFF
    return (number - 0x10000 if number > 0x7FFF else number, _load_i32(event, 4), _load_i32(event, 8),
            _load_i32(event, 12), _load_i32(event, 16) & 0xFFFFFFFF)


def ungetmouse(id, x, y, z, bstate, /):
    """Push a KEY_MOUSE event onto the input queue.

The following getmouse() will return the given state data."""
    id = _short_argument(id)
    x = _int_argument(x)
    y = _int_argument(y)
    z = _int_argument(z)
    bstate = _mask_argument(bstate, "ungetmouse() argument 5")
    _need_initscr()
    event = _stack_alloc(24)
    _store_i32(event, 0, id & 0xFFFF)
    _store_i32(event, 4, x)
    _store_i32(event, 8, y)
    _store_i32(event, 12, z)
    _store_i32(event, 16, _signed(bstate))
    _check(_direct(_entry(b"ungetmouse"), _ptr_to_int(event)), "ungetmouse")


def getwin(file, /):
    """Read window related data stored in the file by an earlier putwin() call.

The routine then creates and initializes a new window using that data,
returning the new window object."""
    _need_initscr()
    stream = _temporary_stream()
    try:
        data = file.read()
        if not isinstance(data, bytes):
            raise TypeError(f"f.read() returned {type(data).__name__} instead of bytes")
        _direct(_entry(b"fwrite"), _octets_address(data), 1, len(data), stream)
        _direct(_entry(b"rewind"), stream)
        win = _direct(_entry(b"getwin"), stream)
        if not win:
            raise _failure("getwin", None, "NULL")
        return _new_window(win)
    finally:
        _direct(_entry(b"fclose"), stream)


def halfdelay(tenths, /):
    """Enter half-delay mode.

  tenths
    Maximal blocking delay in tenths of seconds (1 - 255).

Use nocbreak() to leave half-delay mode."""
    tenths = _long_argument(tenths)
    if tenths < 0:
        raise OverflowError("unsigned byte integer is less than minimum")
    if tenths > 255:
        raise OverflowError("unsigned byte integer is greater than maximum")
    _need_initscr()
    _check(_direct(_entry(b"halfdelay"), tenths), "halfdelay")


def has_colors():
    """Return True if the terminal can display colors; otherwise, return False."""
    return _answer(b"has_colors")


def has_extended_color_support():
    """Return True if the module supports extended colors; otherwise, return False.

Extended color support allows more than 256 color-pairs for terminals
that support more than 16 colors (e.g. xterm-256color)."""
    return False


def has_ic():
    """Return True if the terminal has insert- and delete-character capabilities."""
    return _answer(b"has_ic")


def has_il():
    """Return True if the terminal has insert- and delete-line capabilities."""
    return _answer(b"has_il")


def has_key(key, /):
    """Return True if the current terminal type recognizes a key with that value.

  key
    Key number."""
    key = _int_argument(key)
    _need_initscr()
    return _direct(_entry(b"has_key"), key) & 0xFFFFFFFF != 0


def init_color(color_number, r, g, b, /):
    """Change the definition of a color.

  color_number
    The number of the color to be changed (0 - (COLORS-1)).
  r
    Red component (0 - 1000).
  g
    Green component (0 - 1000).
  b
    Blue component (0 - 1000).

When init_color() is used, all occurrences of that color on the screen
immediately change to the new definition.  This function is a no-op on
most terminals; it is active only if can_change_color() returns true."""
    number = _color(color_number)
    r = _component(r)
    g = _component(g)
    b = _component(b)
    _need_color()
    _check(_direct(_entry(b"init_color"), number, r, g, b), "init_color")


def init_pair(pair_number, fg, bg, /):
    """Change the definition of a color-pair.

  pair_number
    The number of the color-pair to be changed (1 - (COLOR_PAIRS-1)).
  fg
    Foreground color number (-1 - (COLORS-1)).
  bg
    Background color number (-1 - (COLORS-1)).

If the color-pair was previously initialized, the screen is refreshed
and all occurrences of that color-pair are changed to the new
definition."""
    number = _pair(pair_number)
    fg = _color_or_default(fg)
    bg = _color_or_default(bg)
    _need_color()
    _check(_direct(_entry(b"init_pair"), number, fg, bg), "init_pair", "init_pair")


_GRAPHICS = (
    ("ACS_ULCORNER", "l"), ("ACS_LLCORNER", "m"), ("ACS_URCORNER", "k"), ("ACS_LRCORNER", "j"),
    ("ACS_LTEE", "t"), ("ACS_RTEE", "u"), ("ACS_BTEE", "v"), ("ACS_TTEE", "w"), ("ACS_HLINE", "q"),
    ("ACS_VLINE", "x"), ("ACS_PLUS", "n"), ("ACS_S1", "o"), ("ACS_S9", "s"), ("ACS_DIAMOND", "`"),
    ("ACS_CKBOARD", "a"), ("ACS_DEGREE", "f"), ("ACS_PLMINUS", "g"), ("ACS_BULLET", "~"),
    ("ACS_LARROW", ","), ("ACS_RARROW", "+"), ("ACS_DARROW", "."), ("ACS_UARROW", "-"),
    ("ACS_BOARD", "h"), ("ACS_LANTERN", "i"), ("ACS_BLOCK", "0"), ("ACS_BSSB", "l"), ("ACS_SSBB", "m"),
    ("ACS_BBSS", "k"), ("ACS_SBBS", "j"), ("ACS_SBSS", "u"), ("ACS_SSSB", "t"), ("ACS_SSBS", "v"),
    ("ACS_BSSS", "w"), ("ACS_BSBS", "q"), ("ACS_SBSB", "x"), ("ACS_SSSS", "n"), ("ACS_S3", "p"),
    ("ACS_S7", "r"), ("ACS_LEQUAL", "y"), ("ACS_GEQUAL", "z"), ("ACS_PI", "{"), ("ACS_NEQUAL", "|"),
    ("ACS_STERLING", "}"),
)


def initscr():
    """Initialize the library.

Return a window object which represents the whole screen."""
    global _initscr_called, _setupterm_called, _screen_encoding
    if _initscr_called:
        if _call(_wrefresh, _pointer(b"stdscr")) & 0xFFFFFFFF == _ERR:
            raise _failure("wrefresh", "initscr", "NULL")
        result = _new_window(_pointer(b"stdscr"))
        _screen_encoding = result._encoding
        return result
    win = _direct(_entry(b"initscr"))
    if not win:
        raise _failure("initscr", None, "NULL")
    _initscr_called = _setupterm_called = True
    symbols = _int_to_ptr(_entry(b"acs_map"))
    for name, character in _GRAPHICS:
        setattr(_module, name, _load_i32(symbols, 4 * ord(character)) & 0xFFFFFFFF)
    setattr(_module, "LINES", _variable(b"LINES"))
    setattr(_module, "COLS", _variable(b"COLS"))
    result = _new_window(win)
    _screen_encoding = result._encoding
    return result


def setupterm(term=None, fd=-1):
    """Initialize the terminal.

  term
    Terminal name.
    If omitted, the value of the TERM environment variable will be used.
  fd
    File descriptor to which any initialization sequences will be sent.
    If not supplied, the file descriptor for sys.stdout will be used."""
    global _setupterm_called
    if term is None:
        name = 0
    else:
        if not isinstance(term, str):
            raise TypeError("setupterm() argument 'term' must be str or None, not " + type(term).__name__)
        text = _name_argument(term, "")
        name = _octets_address(text)
    fd = _int_argument(fd)
    if fd == -1:
        output = getattr(_sys, "stdout", None)
        if output is None:
            raise error("lost sys.stdout")
        fd = _file_descriptor(output)
    if _setupterm_called:
        return
    status = _stack_alloc(8)
    _store_i64(status, 0, 0)
    if _direct(_entry(b"setupterm"), name, fd, _ptr_to_int(status)) & 0xFFFFFFFF == _ERR:
        reason = _load_i32(status, 0)
        if reason == 0:
            raise error("setupterm: could not find terminal")
        if reason == -1:
            raise error("setupterm: could not find terminfo database")
        raise error("setupterm: unknown error")
    _setupterm_called = True


def _file_descriptor(value):
    if isinstance(value, int):
        fd = value
    else:
        fd = value.fileno()
        if not isinstance(fd, int):
            raise TypeError("fileno() returned a non-integer")
    if fd < 0:
        raise ValueError(f"file descriptor cannot be a negative integer ({fd})")
    return fd


def intrflush(flag, /):
    """Control flushing of the output buffer when an interrupt key is pressed.

If flag is true, pressing an interrupt key (interrupt, break, or quit)
flushes all output in the terminal driver queue.  If flag is false, no
flushing is done."""
    flag = 1 if flag else 0
    _need_initscr()
    _check(_direct(_entry(b"intrflush"), 0, flag), "intrflush")


def isendwin():
    """Return True if endwin() has been called."""
    return _answer(b"isendwin")


def is_term_resized(nlines, ncols, /):
    """Return True if resize_term() would modify the window structure, False otherwise.

  nlines
    Height.
  ncols
    Width."""
    nlines = _int_argument(nlines)
    ncols = _int_argument(ncols)
    _need_initscr()
    return _direct(_entry(b"is_term_resized"), nlines, ncols) & 0xFF != 0


def keyname(key, /):
    """Return the name of specified key.

  key
    Key number."""
    key = _int_argument(key)
    _need_initscr()
    if key < 0:
        raise ValueError("invalid key number")
    name = _c_octets(_direct(_key_name, key))
    return b"" if name is None else name


def killchar():
    """Return the user's current line kill character."""
    _need_initscr()
    return bytes((_direct(_entry(b"killchar")) & 0xFF,))


def longname():
    """Return the terminfo long name field describing the current terminal.

The maximum length of a verbose description is 128 characters.  It is
defined only after the call to initscr()."""
    return _description(b"longname")


def meta(yes, /):
    """Enable/disable meta keys.

If yes is True, allow 8-bit characters to be input.  If yes is False,
allow only 7-bit characters."""
    yes = 1 if yes else 0
    _need_initscr()
    _check(_direct(_entry(b"meta"), _pointer(b"stdscr"), yes), "meta")


def mouseinterval(interval, /):
    """Set and retrieve the maximum time between press and release in a click.

  interval
    Time in milliseconds.

Set the maximum time that can elapse between press and release events in
order for them to be recognized as a click, and return the previous
interval value."""
    interval = _int_argument(interval)
    _need_initscr()
    before = _signed(_direct(_entry(b"mouseinterval"), interval))
    _check(before, "mouseinterval")
    return before


def mousemask(newmask, /):
    """Set the mouse events to be reported, and return (availmask, oldmask).

Return a tuple (availmask, oldmask).  availmask indicates which of the
specified mouse events can be reported; on complete failure it returns
0.  oldmask is the previous value of the mouse event mask.  If this
function is never called, no mouse events are ever reported."""
    mask = _mask_argument(newmask, "mousemask() argument")
    _need_initscr()
    before = _stack_alloc(8)
    _store_i64(before, 0, 0)
    available = _direct(_entry(b"mousemask"), mask & 0xFFFFFFFF, _ptr_to_int(before)) & 0xFFFFFFFF
    return available, _load_i32(before, 0) & 0xFFFFFFFF


def napms(ms, /):
    """Sleep for specified time.

  ms
    Duration in milliseconds."""
    ms = _int_argument(ms)
    _need_initscr()
    return _signed(_call(_entry(b"napms"), ms))


def newpad(nlines, ncols, /):
    """Create and return a pointer to a new pad data structure.

  nlines
    Height.
  ncols
    Width."""
    nlines = _int_argument(nlines)
    ncols = _int_argument(ncols)
    _need_initscr()
    win = _direct(_entry(b"newpad"), nlines, ncols)
    if not win:
        raise _failure("newpad", None, "NULL")
    return _new_window(win)


def newwin(*args):
    """newwin(nlines, ncols, [begin_y=0, begin_x=0])
Return a new window.

  nlines
    Height.
  ncols
    Width.
  begin_y
    Top side y-coordinate.
  begin_x
    Left side x-coordinate.

By default, the window will extend from the specified position to the
lower right corner of the screen."""
    if len(args) != 2 and len(args) != 4:
        raise TypeError("_curses.newwin requires 2 to 4 arguments")
    numbers = [_parsed_int(value) for value in args]
    if len(args) == 2:
        numbers += [0, 0]
    _need_initscr()
    win = _direct(_entry(b"newwin"), *numbers)
    if not win:
        raise _failure("newwin", None, "NULL")
    return _new_window(win)


def nl(flag=True, /):
    """Enter newline mode.

  flag
    If false, the effect is the same as calling nonl().

This mode translates the return key into newline on input, and
translates newline into return and line-feed on output.  Newline mode
is initially on."""
    _state(b"nl" if flag else b"nonl", "nl")


def nocbreak():
    """Leave cbreak mode.

Return to normal "cooked" mode with line buffering."""
    _state(b"nocbreak")


def noecho():
    """Leave echo mode.

Echoing of input characters is turned off."""
    _state(b"noecho")


def nonl():
    """Leave newline mode.

Disable translation of return into newline on input, and disable
low-level translation of newline into newline/return on output."""
    _state(b"nonl")


def noqiflush():
    """Disable queue flushing.

When queue flushing is disabled, normal flush of input and output queues
associated with the INTR, QUIT and SUSP characters will not be done."""
    _need_initscr()
    _direct(_entry(b"noqiflush"))


def qiflush(flag=True, /):
    """Enable queue flushing.

  flag
    If false, the effect is the same as calling noqiflush().

If queue flushing is enabled, all output in the display driver queue
will be flushed when the INTR, QUIT and SUSP characters are read."""
    _need_initscr()
    _direct(_entry(b"qiflush" if flag else b"noqiflush"))


def noraw():
    """Leave raw mode.

Return to normal "cooked" mode with line buffering."""
    _state(b"noraw")


def raw(flag=True, /):
    """Enter raw mode.

  flag
    If false, the effect is the same as calling noraw().

In raw mode, normal line buffering and processing of interrupt, quit,
suspend, and flow control keys are turned off; characters are presented
to curses input functions one by one."""
    _state(b"raw" if flag else b"noraw", "raw")


def pair_content(pair_number, /):
    """Return a tuple (fg, bg) containing the colors for the requested color pair.

  pair_number
    The number of the color pair (0 - (COLOR_PAIRS-1))."""
    number = _pair(pair_number)
    _need_color()
    colors = _stack_alloc(8)
    _store_i64(colors, 0, 0)
    place = _ptr_to_int(colors)
    _check(_direct(_entry(b"pair_content"), number, place, place + 2), "pair_content", "pair_content")
    values = _load_i32(colors, 0)
    foreground = values & 0xFFFF
    background = values >> 16 & 0xFFFF
    return (foreground - 0x10000 if foreground > 0x7FFF else foreground,
            background - 0x10000 if background > 0x7FFF else background)


def pair_number(attr, /):
    """Return the number of the color-pair set by the specified attribute value.

color_pair() is the counterpart to this function."""
    attr = _int_argument(attr)
    _need_color()
    return _pair_of(attr)


def putp(string, /):
    """Emit the value of a specified terminfo capability for the current terminal.

Note that the output of putp() always goes to standard output."""
    text = _octets_argument(string)
    _check(_direct(_entry(b"putp"), _octets_address(text)), "putp")


def reset_prog_mode():
    """Restore the terminal to "program" mode, as previously saved by def_prog_mode()."""
    _state(b"reset_prog_mode")


def reset_shell_mode():
    """Restore the terminal to "shell" mode, as previously saved by def_shell_mode()."""
    _state(b"reset_shell_mode")


def resetty():
    """Restore terminal mode."""
    _state(b"resetty")


def savetty():
    """Save terminal mode."""
    _state(b"savetty")


def _resize(name, nlines, ncols):
    nlines = _short_argument(nlines)
    ncols = _short_argument(ncols)
    _need_initscr()
    _check(_direct(_entry(name), nlines, ncols), name.decode())
    update_lines_cols()


def resize_term(nlines, ncols, /):
    """Backend function used by resizeterm(), performing most of the work.

  nlines
    Height.
  ncols
    Width.

When resizing the windows, resize_term() blank-fills the areas that are
extended.  The calling application should fill in these areas with
appropriate data.  The resize_term() function attempts to resize all
windows.  However, due to the calling convention of pads, it is not
possible to resize these without additional interaction with the
application."""
    _resize(b"resize_term", nlines, ncols)


def resizeterm(nlines, ncols, /):
    """Resize the standard and current windows to the specified dimensions.

  nlines
    Height.
  ncols
    Width.

Adjusts other bookkeeping data used by the curses library that record
the window dimensions (in particular the SIGWINCH handler)."""
    _resize(b"resizeterm", nlines, ncols)


def update_lines_cols():
    """Update the LINES and COLS module variables.

This is useful for detecting manual screen resize."""
    exposed = _sys.modules.get("curses")
    for name, value in (("LINES", _variable(b"LINES")), ("COLS", _variable(b"COLS"))):
        setattr(_module, name, value)
        if exposed is not None:
            setattr(exposed, name, value)


def start_color():
    """Initializes eight basic colors and global variables COLORS and COLOR_PAIRS.

Must be called if the programmer wants to use colors, and before any
other color manipulation routine is called.  It is good practice to call
this routine right after initscr().

It also restores the colors on the terminal to the values they had when
the terminal was just turned on."""
    global _start_color_called
    _state(b"start_color")
    _start_color_called = True
    setattr(_module, "COLORS", _variable(b"COLORS"))
    setattr(_module, "COLOR_PAIRS", _variable(b"COLOR_PAIRS"))


def termattrs():
    """Return a logical OR of all video attributes supported by the terminal."""
    _need_initscr()
    return _direct(_entry(b"termattrs")) & 0xFFFFFFFF


def termname():
    """Return the value of the environment variable TERM, truncated to 14 characters."""
    return _description(b"termname")


def tigetflag(capname, /):
    """Return the value of the Boolean capability.

  capname
    The terminfo capability name.

The value -1 is returned if capname is not a Boolean capability, or 0 if
it is canceled or absent from the terminal description."""
    name = _name_argument(capname, "tigetflag() argument")
    _need_setupterm()
    return _signed(_direct(_entry(b"tigetflag"), _octets_address(name)))


def tigetnum(capname, /):
    """Return the value of the numeric capability.

  capname
    The terminfo capability name.

The value -2 is returned if capname is not a numeric capability, or -1
if it is canceled or absent from the terminal description."""
    name = _name_argument(capname, "tigetnum() argument")
    _need_setupterm()
    return _signed(_direct(_entry(b"tigetnum"), _octets_address(name)))


def tigetstr(capname, /):
    """Return the value of the string capability.

  capname
    The terminfo capability name.

None is returned if capname is not a string capability, or is canceled
or absent from the terminal description."""
    name = _name_argument(capname, "tigetstr() argument")
    _need_setupterm()
    address = _direct(_entry(b"tigetstr"), _octets_address(name))
    return None if address == -1 else _c_octets(address)


def _string_parameters(text):
    """The numbers of the parameters of a terminfo string that the library
    takes as strings: those that %s or %l follows directly after %p."""
    found = set()
    last = 0
    i = 0
    end = len(text) - 1  # The null character
    while i < end:
        i += 1
        if text[i - 1] != 37:  # %
            continue
        minus = False
        while i < end:
            byte = text[i]
            if byte == 58:  # :
                minus = True
            elif not (byte == 35 or byte == 32 or byte == 46 or 48 <= byte <= 57 or byte == 45 and minus):
                break
            i += 1
        if i >= end:
            break
        byte = text[i]
        if byte == 112:  # p
            if 49 <= text[i + 1] <= 57:
                last = text[i + 1] - 48
            i += 1
        elif byte == 115 or byte == 108:  # s l
            if last:
                found.add(last)
        elif byte == 39:  # '
            i += 2
            last = 0
        elif byte in b"doxXc+-*/m&|^=<>AO!~":
            last = 0
        i += 1
    return found


def tparm(str, i1=0, i2=0, i3=0, i4=0, i5=0, i6=0, i7=0, i8=0, i9=0, /):
    """Instantiate the specified byte string with the supplied parameters.

  str
    Parameterized byte string obtained from the terminfo database."""
    text = _octets_argument(str)
    values = [_parsed_int(value) for value in (i1, i2, i3, i4, i5, i6, i7, i8, i9)]
    _need_setupterm()
    # The library would take a number other than zero as a string's address.
    for number in _string_parameters(text):
        if values[number - 1]:
            raise TypeError(f"tparm() argument {number + 1}: string parameters are not supported")
    a, b, c, d, e, f, g, h, i = values
    result = _stack_alloc(8)
    _store_i64(result, 0, 0)
    # The variable arguments are the second to tenth here, or the ninth to
    # seventeenth, where Darwin on ARM expects them.
    if _sys.platform == "darwin":
        _call_c_abi(
            _int_to_ptr(_entry(b"tparm")), "i64",
            ("i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64",
             "i64", "i64", "i64", "i64"),
            (_octets_address(text), 0, 0, 0, 0, 0, 0, 0, a, b, c, d, e, f, g, h, i), result)
    else:
        _call_c_abi(
            _int_to_ptr(_entry(b"tparm")), "i64",
            ("i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64"),
            (_octets_address(text), a, b, c, d, e, f, g, h, i), result)
    answer = _c_octets(_load_i64(result, 0))
    if answer is None:
        raise _failure("tparm", None, "NULL")
    return answer


def typeahead(fd, /):
    """Specify that the file descriptor fd be used for typeahead checking.

  fd
    File descriptor.

If fd is -1, then no typeahead checking is done."""
    fd = _int_argument(fd)
    _need_initscr()
    _check(_direct(_entry(b"typeahead"), fd), "typeahead")


def unctrl(ch, /):
    """Return a bytes object which is a printable representation of ch.

Control characters are displayed as a caret followed by the
character, for example as ^C.  Printing characters are left as they
are.  Any attributes and color pair are ignored."""
    _need_initscr()
    result = _c_octets(_direct(_entry(b"unctrl"), _cell(ch, _screen_encoding)))
    if result is None:
        raise _failure("unctrl", None, "NULL")
    return result


def ungetch(ch, /):
    """Push ch so the next getch() will return it."""
    _need_initscr()
    _check(_direct(_entry(b"ungetch"), _signed(_cell(ch, _screen_encoding))), "ungetch")


def unget_wch(ch, /):
    """Push ch so the next get_wch() will return it."""
    _need_initscr()
    if isinstance(ch, str):
        if len(ch) != 1:
            raise TypeError(f"expect int or str of length 1, got a str of length {len(ch)}")
        code = ord(ch)
    elif type(ch) is int:
        if ch < _LONG_MIN or ch > _LONG_MAX:
            raise OverflowError("int doesn't fit in long")
        if ch < -2147483648 or ch > 2147483647:
            raise OverflowError("character doesn't fit in wchar_t")
        code = ch
    else:
        raise TypeError("expect int or str of length 1, got " + type(ch).__name__)
    _check(_direct(_entry(b"unget_wch"), code), "unget_wch")


def use_env(flag, /):
    """Use environment variables LINES and COLUMNS.

If used, this function should be called before initscr() or newterm()
are called.

When flag is False, the values of lines and columns specified in the
terminfo database will be used, even if environment variables LINES and
COLUMNS (used by default) are set, or if curses is running in a window
(in which case default behavior would be to use the window size if LINES
and COLUMNS are not set)."""
    _direct(_entry(b"use_env"), 1 if flag else 0)


def use_default_colors():
    """Equivalent to assume_default_colors(-1, -1)."""
    _need_color()
    _check(_direct(_entry(b"use_default_colors")), "use_default_colors")


def assume_default_colors(fg, bg, /):
    """Allow use of default values for colors on terminals supporting this feature.

Assign terminal default foreground/background colors to color number -1.
Change the definition of the color-pair 0 to (fg, bg).

Use this to support transparency in your application."""
    fg = _int_argument(fg)
    bg = _int_argument(bg)
    _need_color()
    _check(_direct(_entry(b"assume_default_colors"), fg, bg), "assume_default_colors")


_VERSION_FIELDS = ("major", "minor", "patch")


class _ncurses_version(tuple):
    """curses.ncurses_version

Ncurses version information as a named tuple."""

    __pcc_struct_sequence__ = True
    __slots__ = ()
    n_fields = 3
    n_sequence_fields = 3
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _VERSION_FIELDS, 3, "curses.ncurses_version")

    major = _structseq.named(0)
    minor = _structseq.named(1)
    patch = _structseq.named(2)

    def __repr__(self):
        return _structseq.described(self, "curses.ncurses_version", _VERSION_FIELDS)


_ncurses_version.__name__ = _ncurses_version.__qualname__ = "ncurses_version"
_ncurses_version.__module__ = "curses"
# "ncurses 6.4.20230520"
ncurses_version = _ncurses_version([
    int(part) for part in _c_octets(_direct(_entry(b"curses_version"))).split()[-1].split(b".")])
_use_locale()
