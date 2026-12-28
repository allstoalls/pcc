"""Importing this module enables command line editing using GNU readline."""
# CPython 3.15.3's Modules/readline.c in Python. macOS has libedit with
# readline's functions; Linux needs libreadline or libedit. input() reads its
# line here when both standard streams are the terminal.
import os as _os
import sys as _sys

import _posixcall as _k
import select as _select
from _clibrary import (
    c_text as _c_text, call as _call, callback as _callback, direct as _direct, int_argument as _int, library_function as _function,
    octets_address as _address, open_library as _open_library, signed as _signed,
)
from pcc.unsafe import (
    free as _free, int_to_ptr as _at, load_i32 as _load_i32, load_i64 as _load_i64, load_i8 as _load_i8,
    malloc as _malloc, memcpy as _memcpy, ptr_to_int as _ptr_to_int,
    store_i32 as _store_i32, store_i64 as _store_i64, strlen as _strlen,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

if _sys.platform == "win32":
    raise ImportError("readline is not implemented for Windows")
_library = _open_library(
    (b"/usr/lib/libedit.3.dylib\0",), (b"libreadline.so.8\0", b"libreadline.so.7\0", b"libedit.so.2\0"))
if not _library:
    raise ImportError("readline needs the libreadline or libedit of the system")


def _entry(name):
    """The address of a function or variable of the library, or 0."""
    return _function(_library, name + b"\0")


def _pointer(name):
    """The value of a pointer variable of the library."""
    return _load_i64(_at(_entry(name)), 0)


def _set_pointer(name, value):
    address = _entry(name)
    if address:
        _store_i64(_at(address), 0, value)


def _set_int(name, value):
    address = _entry(name)
    if address:
        _store_i32(_at(address), 0, value)


_READLINE_LIBRARY_VERSION = _c_text(_pointer(b"rl_library_version"))
_READLINE_RUNTIME_VERSION = _load_i32(_at(_entry(b"rl_readline_version")), 0)
_READLINE_VERSION = _READLINE_RUNTIME_VERSION
_libedit = _READLINE_LIBRARY_VERSION.startswith("EditLine wrapper")
backend = "editline" if _libedit else "readline"
if _libedit:
    __doc__ = "Importing this module enables command line editing using libedit readline."

_add_history = _entry(b"add_history")
_history_get = _entry(b"history_get")
_replace_history_entry = _entry(b"replace_history_entry")
_free_history_entry = _entry(b"free_history_entry")
_rl_variable_bind = _entry(b"rl_variable_bind")
_libc_free = _entry(b"free")
_libc_strdup = _entry(b"strdup")
_completion_matches = _entry(b"rl_completion_matches") or _entry(b"completion_matches")

_history_length = -1
_auto_history = True
_display_hook = None
_startup_hook = None
_pre_input_hook = None
_completer = None
_begidx = 0
_endidx = 0


def _encode(string):
    """A str as the bytes of a C string, with its end."""
    if not isinstance(string, str):
        raise TypeError("bad argument type for built-in operation")
    if "\0" in string:
        raise ValueError("embedded null character")
    return string.encode("utf-8", "surrogateescape") + b"\0"


def _decode(address):
    """The str of a C string."""
    length = _strlen(_at(address))
    return bytes(_load_i8(_at(address), at) & 255 for at in range(length)).decode("utf-8", "surrogateescape")


def _copy(data):
    """The library may keep or change this memory, which the collector does
    not move."""
    copy = _malloc(len(data))
    _memcpy(copy, _at(_address(data)), len(data))
    return copy


def _on_text(function, string):
    """Call a function of one C string, which it may change."""
    copy = _copy(_encode(string))
    try:
        return _signed(_direct(function, _ptr_to_int(copy)))
    finally:
        _free(copy)


def _free_entry(entry):
    if _free_history_entry:
        data = _direct(_free_history_entry, entry)
        if data:
            _direct(_libc_free, data)
        return
    line, data = _load_i64(_at(entry), 0), _load_i64(_at(entry), 8)
    if line:
        _direct(_libc_free, line)
    if data:
        _direct(_libc_free, data)
    _direct(_libc_free, entry)


def _keep_paste_plain():
    if not _libedit:
        _bind_variable(b"enable-bracketed-paste\0", b"off\0")


def _bind_variable(name, value):
    _direct(_rl_variable_bind, _address(name), _address(value))


def _audit(filename, default, mode):
    _sys.audit("open", default if filename is None else filename, mode, 0)


def _on_file(function, filename):
    """Call a function of a file's name, or NULL, that returns an errno."""
    if filename is None:
        return _signed(_direct(function, 0))
    data = _os.fsencode(filename) + b"\0"
    if data.index(b"\0") != len(data) - 1:
        raise ValueError("embedded null byte")
    return _signed(_direct(function, _address(data)))


def _check_file(error):
    if error:
        raise OSError(error, _os.strerror(error))


def parse_and_bind(string, /):
    """Execute the init line provided in the string argument."""
    _on_text(_entry(b"rl_parse_and_bind"), string)


def read_init_file(filename=None, /):
    """Execute a readline initialization file.

The default filename is the last filename used."""
    _audit(filename, "<readline_init_file>", "r")
    _check_file(_on_file(_entry(b"rl_read_init_file"), filename))
    _keep_paste_plain()


def read_history_file(filename=None, /):
    """Load a readline history file.

The default filename is ~/.history."""
    _audit(filename, "~/.history", "r")
    _check_file(_on_file(_entry(b"read_history"), filename))


def _truncate(filename):
    """Keep the last lines of a history file. A failure leaves it longer."""
    if _history_length < 0:
        return
    if not _libedit or _sys.platform == "darwin":
        data = 0 if filename is None else _os.fsencode(filename) + b"\0"
        _direct(_entry(b"history_truncate_file"), data and _address(data), _history_length)
        return
    # libedit drops its header line together with old lines, and cannot read
    # the file again (python/cpython gh-123018).
    if filename is None:
        import pwd
        filename = pwd.getpwuid(_os.getuid()).pw_dir + "/.history"
    try:
        with open(filename, "r+b") as file:
            lines = file.read().splitlines(True)
            header = lines[:1] if lines[:1] == [b"_HiStOrY_V2_\n"] else []
            rest = lines[len(header):]
            if len(rest) > _history_length:
                file.seek(0)
                file.writelines(header + rest[len(rest) - _history_length:])
                file.truncate()
    except OSError:
        pass


def write_history_file(filename=None, /):
    """Save a readline history file.

The default filename is ~/.history."""
    _audit(filename, "~/.history", "w")
    error = _on_file(_entry(b"write_history"), filename)
    if not error:
        _truncate(filename)
    _check_file(error)


if _entry(b"append_history"):
    def append_history_file(nelements, filename=None, /):
        """Append the last nelements items of the history list to file.

The default filename is ~/.history."""
        nelements = _int(nelements)
        if nelements < 0:
            raise ValueError("nelements must be non-negative")
        _audit(filename, "~/.history", "a")
        data = 0 if filename is None else _os.fsencode(filename) + b"\0"
        error = _signed(_direct(_entry(b"append_history"), nelements - _replace_offset, data and _address(data)))
        if not error:
            _truncate(filename)
        _check_file(error)


def set_history_length(length, /):
    """Set the maximal number of lines which will be written to the history file.

A negative length is used to inhibit history truncation."""
    global _history_length
    _history_length = _int(length)


def get_history_length():
    """Return the maximum number of lines that will be written to the history file."""
    return _history_length


def _hook(name, function):
    if function is not None and not callable(function):
        raise TypeError("set_" + name + "(func): argument not callable")
    return function


def set_completion_display_matches_hook(function=None, /):
    """Set or remove the completion display function.

The function is called as
  function(substitution, [matches], longest_match_length)
once each time matches need to be displayed."""
    global _display_hook
    _display_hook = _hook("completion_display_matches_hook", function)
    # The library has its own display without a hook.
    _set_pointer(b"rl_completion_display_matches_hook", 0 if function is None else _display_entry)


def set_startup_hook(function=None, /):
    """Set or remove the function invoked by the rl_startup_hook callback.

The function is called with no arguments just
before readline prints the first prompt."""
    global _startup_hook
    _startup_hook = _hook("startup_hook", function)


def set_pre_input_hook(function=None, /):
    """Set or remove the function invoked by the rl_pre_input_hook callback.

The function is called with no arguments after the first prompt
has been printed and just before readline starts reading input
characters."""
    global _pre_input_hook
    _pre_input_hook = _hook("pre_input_hook", function)


def get_pre_input_hook():
    """Get the current pre-input hook function."""
    return _pre_input_hook


def get_completion_type():
    """Get the type of completion being attempted."""
    return _load_i32(_at(_entry(b"rl_completion_type")), 0)


def get_begidx():
    """Get the beginning index of the completion scope."""
    return _begidx


def get_endidx():
    """Get the ending index of the completion scope."""
    return _endidx


_delimiters = 0


def set_completer_delims(string, /):
    """Set the word delimiters for completion."""
    global _delimiters
    copy = _copy(_encode(string))
    previous = _delimiters
    _delimiters = _ptr_to_int(copy)
    if _libedit:
        _set_pointer(b"rl_basic_word_break_characters", _delimiters)
    _set_pointer(b"rl_completer_word_break_characters", _delimiters)
    if previous:
        _free(_at(previous))


def get_completer_delims():
    """Get the word delimiters for completion."""
    return _decode(_pointer(b"rl_completer_word_break_characters"))


def remove_history_item(pos, /):
    """Remove history item given by its zero-based position."""
    pos = _int(pos)
    if pos < 0:
        raise ValueError("History index cannot be negative")
    entry = _direct(_entry(b"remove_history"), pos)
    if not entry:
        raise ValueError(f"No history item at position {pos}")
    _free_entry(entry)


def replace_history_item(pos, line, /):
    """Replaces history item given by its position with contents of line.

pos is zero-based."""
    pos = _int(pos)
    if not isinstance(line, str):
        raise TypeError("replace_history_item() argument 2 must be str, not " + _k.type_name(line))
    if pos < 0:
        raise ValueError("History index cannot be negative")
    data = _encode(line)
    entry = _direct(_replace_history_entry, pos + _replace_offset, _address(data), 0)
    if not entry:
        raise ValueError(f"No history item at position {pos}")
    _free_entry(entry)


def add_history(string, /):
    """Add an item to the history buffer."""
    _on_text(_add_history, string)


def set_auto_history(enabled, /):
    """Enables or disables automatic history."""
    global _auto_history
    _auto_history = bool(enabled)


def set_completer(function=None, /):
    """Set or remove the completer function.

The function is called as function(text, state),
for state in 0, 1, 2, ..., until it returns a non-string.
It should return the next possible completion starting with 'text'."""
    global _completer
    _completer = _hook("completer", function)


def get_completer():
    """Get the current completer function."""
    return _completer


def get_current_history_length():
    """Return the current (not the maximum) length of history."""
    state = _direct(_entry(b"history_get_history_state"))
    length = _load_i32(_at(state), 0 if _libedit else 12)
    _direct(_libc_free, state)
    return length


def get_history_item(index, /):
    """Return the current contents of history item at one-based index."""
    index = _int(index)
    if _libedit:
        length = get_current_history_length()
        index += _history_start - 1
        # Apple's library crashes for an index that is out of range.
        if not _history_start <= index < length + _history_start:
            return None
    entry = _direct(_history_get, index)
    return _decode(_load_i64(_at(entry), 0)) if entry else None


def get_line_buffer():
    """Return the current contents of the line buffer."""
    return _decode(_pointer(b"rl_line_buffer"))


def clear_history():
    """Clear the current readline history."""
    _direct(_entry(b"clear_history"))


def insert_text(string, /):
    """Insert text into the line buffer at the cursor position."""
    _on_text(_entry(b"rl_insert_text"), string)


def redisplay():
    """Change what's displayed on the screen to reflect contents of the line buffer."""
    _direct(_entry(b"rl_redisplay"))


def _run_hook(function):
    if function is None:
        return 0
    try:
        result = function()
        return 0 if result is None else _int(result)
    except BaseException:
        return 0


def _on_startup(a, b, c, d, e, f):
    return _run_hook(_startup_hook)


def _on_pre_input(a, b, c, d, e, f):
    return _run_hook(_pre_input_hook)


def _on_display(matches, count, longest, d, e, f):
    count, longest = _signed(count), _signed(longest)
    try:
        texts = [_decode(_load_i64(_at(matches), 8 * at)) for at in range(count + 1)]
        _display_hook(texts[0], texts[1:], longest)
    except BaseException:
        pass
    return 0


def _on_generate(text, state, c, d, e, f):
    """One completion as a string that the library frees, or NULL."""
    if _completer is None:
        return 0
    _set_int(b"rl_attempted_completion_over", 1)
    try:
        result = _completer(_decode(text), _signed(state))
        if result is None:
            return 0
        data = _encode(result)
        return _direct(_libc_strdup, _address(data))
    except BaseException:
        return 0


def _on_attempt(text, start, end, d, e, f):
    global _begidx, _endidx
    start, end = _signed(start), _signed(end)
    _set_int(b"rl_completion_append_character", 0)
    _set_int(b"rl_completion_suppress_append", 0)
    try:
        # Characters, not bytes.
        line = _at(_pointer(b"rl_line_buffer"))
        data = bytes(_load_i8(line, at) & 255 for at in range(end))
        _begidx = len(data[:start].decode("utf-8", "surrogateescape"))
        _endidx = _begidx + len(data[start:].decode("utf-8", "surrogateescape"))
        return _direct(_completion_matches, text, _generate_entry)
    except BaseException:
        return 0


_line = 0
_finished = False


def _on_line(text, b, c, d, e, f):
    global _line, _finished
    _line = text
    _finished = True
    _direct(_entry(b"rl_callback_handler_remove"))
    return 0


def _read_line(prompt):
    """The line's address, or 0 at the end of the input."""
    global _finished
    _set_int(b"rl_catch_signals", 0)
    resize = _entry(b"rl_resize_terminal")
    size = _os.get_terminal_size(1) if resize else None
    _finished = False
    data = _ptr_to_int(_copy(prompt))
    try:
        _call(_entry(b"rl_callback_handler_install"), data, _line_entry)
        while not _finished:
            if not resize:
                ready = _select.select([0], [], [])[0]
            else:
                ready = _select.select([0], [], [], 0.1)[0]
                current = _os.get_terminal_size(1)
                if current != size:
                    size = current
                    _direct(resize)
            if ready:
                _call(_entry(b"rl_callback_read_char"))
    except BaseException:
        # A signal's handler raised: give the terminal back.
        for name in (b"rl_free_line_state", b"rl_callback_sigcleanup", b"rl_cleanup_after_signal",
                     b"rl_callback_handler_remove"):
            function = _entry(name)
            if function:
                _direct(function)
        raise
    finally:
        _free(_at(data))
    return _line


def _input(source, output, args):
    """Read an interactive line, or decline before converting the prompt."""
    try:
        encoding = source.encoding
        errors = source.errors
    except BaseException:
        return None
    if not isinstance(encoding, str) or not isinstance(errors, str):
        return None
    try:
        output.flush()
    except BaseException:
        pass
    prompt = b""
    if args:
        try:
            output_encoding = output.encoding
            output_errors = output.errors
        except BaseException:
            return None
        if not isinstance(output_encoding, str) or not isinstance(output_errors, str):
            return None
        prompt = str.encode(str(args[0]), output_encoding, output_errors)
        if b"\0" in prompt:
            raise ValueError("input: prompt string cannot contain null characters")
    address = _read_line(prompt + b"\0")
    if not address:
        raise EOFError
    try:
        length = _strlen(_at(address))
        data = bytes(_load_i8(_at(address), at) & 255 for at in range(length))
        if _auto_history and data:
            count = get_current_history_length()
            entry = _direct(_history_get, count + _history_start - 1 if _libedit else count) if count else 0
            if not entry or _decode(_load_i64(_at(entry), 0)).encode("utf-8", "surrogateescape") != data:
                _direct(_add_history, address)
    finally:
        _direct(_libc_free, address)
    return data.decode(encoding, errors)


_startup_entry = _callback(_on_startup)
_pre_input_entry = _callback(_on_pre_input)
_display_entry = _callback(_on_display)
_generate_entry = _callback(_on_generate)
_attempt_entry = _callback(_on_attempt)
_line_entry = _callback(_on_line)
_history_start = 1
_replace_offset = 0


def _set_up():
    global _history_start, _replace_offset
    # The library turns bytes into characters as the locale says.
    category = 2 if _sys.platform == "darwin" else 0  # LC_CTYPE
    set_locale = _entry(b"setlocale")
    if set_locale:
        name = _direct(set_locale, category, _address(b"\0"))
        if not name or _c_text(name) in ("C", "POSIX"):
            for text in (b"C.UTF-8\0", b"C.utf8\0", b"UTF-8\0"):
                if _direct(set_locale, category, _address(text)):
                    break
    _set_pointer(b"rl_readline_name", _ptr_to_int(_copy(b"python\0")))
    if _libedit:
        _direct(_entry(b"rl_initialize"))
    # Versions of libedit number the entries from 0 or from 1.
    _on_text(_add_history, "1")
    if not _direct(_history_get, 1):
        _history_start = 0
    _on_text(_add_history, "2")
    entry = _direct(_replace_history_entry, 1, _address(b"X\0"), 0)
    if entry:
        _free_entry(entry)
    entry = _direct(_history_get, _history_start)
    if not entry or not _load_i64(_at(entry), 0) or _decode(_load_i64(_at(entry), 0)) == "X":
        _replace_offset = 1
    clear_history()
    _direct(_entry(b"using_history"))
    complete = _entry(b"rl_complete")
    keys = _entry(b"emacs_meta_keymap")
    _direct(_entry(b"rl_bind_key"), 9, _entry(b"rl_insert"))
    _direct(_entry(b"rl_bind_key_in_map"), 9, complete, keys)
    _direct(_entry(b"rl_bind_key_in_map"), 27, complete, keys)
    _set_pointer(b"rl_startup_hook", _startup_entry)
    _set_pointer(b"rl_pre_input_hook", _pre_input_entry)
    _set_pointer(b"rl_attempted_completion_function", _attempt_entry)
    set_completer_delims(" \t\n`~!@#$%^&*()-=+[{]}\\|;:'\",<>/?")
    if _libedit:
        _direct(_entry(b"rl_read_init_file"), 0)
    else:
        if not _os.isatty(1):
            _bind_variable(b"enable-meta-key\0", b"off\0")
        _direct(_entry(b"rl_initialize"))
    _keep_paste_plain()


_set_up()
