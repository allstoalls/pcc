"""This module provides an interface to the Posix calls for tty I/O control.
For a complete description of these calls, see the Posix or Unix manual
pages. It is only available for those Unix versions that support Posix
termios style tty I/O control.

All functions in this module take a file descriptor fd as their first
argument. This can be an integer file descriptor, such as returned by
sys.stdin.fileno(), or a file object, such as sys.stdin itself."""
import sys as _sys

import _posixcall as _k
from pcc.unsafe import load_i32, load_i64, load_i8, stack_alloc, store_i32, store_i64, store_i8

# CPython has these functions in C.
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    from _termios_darwin import *
    _POSIX_VDISABLE = 255
else:
    from _termios_linux import *
    _POSIX_VDISABLE = 0
    _ZERO_INPUT_SPEED = 0x80000000  # IBAUD0


class error(Exception):
    pass


def _check(result):
    if result < 0:
        raise error(-result, _k.message(-result))
    return result


def _attributes(fd):
    """The flags, the speeds and the control characters as integers."""
    record = stack_alloc(80)
    _check(_k.call_blocking(1040, fd, record, 0, 0, 0, 0))
    if _k.DARWIN:
        flags = [load_i64(record, 0), load_i64(record, 8), load_i64(record, 16),
                 load_i64(record, 24), load_i64(record, 56), load_i64(record, 64)]
        return flags, [load_i8(record, 32 + place) & 255 for place in range(20)]
    flags = [load_i32(record, 4 * place) & 0xFFFFFFFF for place in range(4)]
    speed = flags[2] & CBAUD
    flags += [0 if flags[0] & _ZERO_INPUT_SPEED else speed, speed]
    # The kernel has 19 of the C library's 32 characters.
    return flags, [load_i8(record, 17 + place) & 255 for place in range(19)] + [0] * 13


def tcgetattr(fd, /):
    """Get the tty attributes for file descriptor fd.

    Returns a list [iflag, oflag, cflag, lflag, ispeed, ospeed, cc]
    where cc is a list of the tty special characters (each a string of
    length 1, except the items with indices VMIN and VTIME, which are
    integers when these fields are defined).  The interpretation of the
    flags and the speeds as well as the indexing in the cc array must be
    done using the symbolic constants defined in this module."""
    flags, characters = _attributes(_k.fileno(fd))
    control = [bytes([character]) for character in characters]
    if flags[3] & ICANON == 0:
        control[VMIN] = characters[VMIN]
        control[VTIME] = characters[VTIME]
    return flags + [control]


def tcsetattr(fd, when, attributes, /):
    """Set the tty attributes for file descriptor fd.

    The attributes to be set are taken from the attributes argument, which
    is a list like the one returned by tcgetattr(). The when argument
    determines when the attributes are changed: termios.TCSANOW to
    change immediately, termios.TCSADRAIN to change after transmitting all
    queued output, or termios.TCSAFLUSH to change after transmitting all
    queued output and discarding all queued input."""
    descriptor = _k.fileno(fd)
    moment = _k.int_argument(when)
    if not isinstance(attributes, list) or len(attributes) != 7:
        raise TypeError("tcsetattr, arg 3: must be 7 element list")
    _attributes(descriptor)
    flags = [_k.integer(attributes[place]) for place in range(6)]
    control = attributes[6]
    if not isinstance(control, list) or len(control) != NCCS:
        raise TypeError("tcsetattr: attributes[6] must be " + str(NCCS) + " element list")
    characters = []
    for item in control:
        if isinstance(item, bytes) and len(item) == 1:
            characters.append(item[0])
        elif isinstance(item, int):
            characters.append(_k.integer(item) & 255)
        else:
            raise TypeError("tcsetattr: elements of attributes must be bytes objects of "
                            "length 1 or integers")
    record = stack_alloc(80)
    if _k.DARWIN:
        for place in range(4):
            store_i64(record, 8 * place, flags[place])
        store_i64(record, 48, 0)
        store_i64(record, 56, flags[4])
        store_i64(record, 64, flags[5])
        for place in range(20):
            store_i8(record, 32 + place, characters[place])
    else:
        for speed in flags[4:]:
            if speed & ~CBAUD and not B57600 <= speed <= B4000000:
                raise error(22, _k.message(22))  # glibc takes only the B constants
        # The speed of both directions is in the control flags.
        speed = flags[5] & CBAUD
        if flags[4] == 0:
            flags[0] |= _ZERO_INPUT_SPEED
        else:
            flags[0] &= ~_ZERO_INPUT_SPEED
            speed = flags[4] & CBAUD
        flags[2] = flags[2] & ~CBAUD | speed
        for place in range(4):
            store_i32(record, 4 * place, flags[place] & 0xFFFFFFFF)
        store_i8(record, 16, 0)
        for place in range(19):
            store_i8(record, 17 + place, characters[place])
    _check(_k.call_blocking(1041, descriptor, moment, record, 0, 0, 0))


def tcsendbreak(fd, duration, /):
    """Send a break on file descriptor fd.

    A zero duration sends a break for 0.25-0.5 seconds; a nonzero duration
    has a system dependent meaning."""
    _check(_k.call_blocking(1042, _k.fileno(fd), _k.int_argument(duration), 0, 0, 0, 0))


def tcdrain(fd, /):
    """Wait until all output written to file descriptor fd has been transmitted."""
    _check(_k.call_blocking(1043, _k.fileno(fd), 0, 0, 0, 0, 0))


def tcflush(fd, queue, /):
    """Discard queued data on file descriptor fd.

    The queue selector specifies which queue: termios.TCIFLUSH for the input
    queue, termios.TCOFLUSH for the output queue, or termios.TCIOFLUSH for
    both queues."""
    _check(_k.call_blocking(1044, _k.fileno(fd), _k.int_argument(queue), 0, 0, 0, 0))


def tcflow(fd, action, /):
    """Suspend or resume input or output on file descriptor fd.

    The action argument can be termios.TCOOFF to suspend output,
    termios.TCOON to restart output, termios.TCIOFF to suspend input,
    or termios.TCION to restart input."""
    _check(_k.call_blocking(1045, _k.fileno(fd), _k.int_argument(action), 0, 0, 0, 0))


def tcgetwinsize(fd, /):
    """Get the tty winsize for file descriptor fd.

    Returns a tuple (ws_row, ws_col)."""
    size = stack_alloc(8)
    _check(_k.call(16, _k.fileno(fd), TIOCGWINSZ, size, 0, 0, 0))
    word = load_i32(size, 0) & 0xFFFFFFFF
    return word & 0xFFFF, word >> 16


def tcsetwinsize(fd, winsize, /):
    """Set the tty winsize for file descriptor fd.

    The winsize to be set is taken from the winsize argument, which
    is a two-item tuple (ws_row, ws_col) like the one returned by
    tcgetwinsize()."""
    descriptor = _k.fileno(fd)
    if not hasattr(type(winsize), "__getitem__") or isinstance(winsize, dict) or len(winsize) != 2:
        raise TypeError("tcsetwinsize, arg 2: must be a two-item sequence")
    rows = _k.index(winsize[0])
    columns = _k.index(winsize[1])
    if not 0 <= rows <= 0xFFFF or not 0 <= columns <= 0xFFFF:
        raise OverflowError("winsize value(s) out of range.")
    size = stack_alloc(8)
    # The pixel sizes stay as they are.
    _check(_k.call(16, descriptor, TIOCGWINSZ, size, 0, 0, 0))
    store_i32(size, 0, rows | columns << 16)
    _check(_k.call(16, descriptor, TIOCSWINSZ, size, 0, 0, 0))
