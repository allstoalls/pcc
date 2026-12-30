"""What glibc's syslog functions do: a message for the socket /dev/log.

A Linux program of pcc is static and its C library has no syslog.
"""
import sys as _sys
import time as _time

import _socket
import posix as _posix

_PID = 1
_CONS = 2
_NDELAY = 8
_PERROR = 32
_USER = 8
_ERROR = 3
_PRIORITIES = 7
_FACILITIES = 0x3F8
_PATH = "/dev/log"
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

_ident = None
_options = 0
_facility = _USER
_mask = 0xFF
_connection = None


def _connect():
    """The connected socket, or None if nobody listens."""
    global _connection
    if _connection is None:
        for kind in (_socket.SOCK_DGRAM, _socket.SOCK_STREAM):
            connection = _socket.socket(_socket.AF_UNIX, kind | _socket.SOCK_CLOEXEC)
            try:
                connection.connect(_PATH)
            except OSError:
                connection.close()
            else:
                _connection = connection
                break
    return _connection


def _disconnect():
    global _connection
    if _connection is not None:
        _connection.close()
        _connection = None


def _send(message):
    """Whether the logger took the message. One that restarted has a new socket."""
    for _ in range(2):
        try:
            connection = _connect()
            if connection is None:
                return False
            stream = connection.type == _socket.SOCK_STREAM
            connection.sendall(message + b"\0" if stream else message)
            return True
        except OSError:
            _disconnect()
    return False


def _write(path, data):
    try:
        descriptor = _posix.open(path, _posix.O_WRONLY | _posix.O_NOCTTY | _posix.O_CLOEXEC)
        try:
            _posix.write(descriptor, data)
        finally:
            _posix.close(descriptor)
    except OSError:
        pass


def open_log(ident, options, facility):
    """*ident* is bytes or None."""
    global _ident, _options, _facility
    _ident = ident
    _options = options
    if facility & ~_FACILITIES == 0:
        _facility = facility
    if options & _NDELAY:
        try:
            _connect()
        except OSError:
            pass


def write_log(priority, data):
    unknown = priority & ~(_PRIORITIES | _FACILITIES)
    if unknown:
        write_log(_ERROR, b"syslog: unknown facility/priority: %x" % (priority & 0xFFFFFFFF))
        priority &= _PRIORITIES | _FACILITIES
    if not _mask >> (priority & _PRIORITIES) & 1:
        return
    if not priority & _FACILITIES:
        priority |= _facility
    ident = _ident
    if ident is None:
        program = (getattr(_sys, "orig_argv", None) or [""])[0]
        ident = program.encode("utf-8", "surrogateescape").rpartition(b"/")[2]
    if _options & _PID:
        ident += b"[%d]" % _posix.getpid()
    text = ident + b": " + data
    now = _time.localtime()
    stamp = "%s %2d %02d:%02d:%02d " % (_MONTHS[now.tm_mon - 1], now.tm_mday, now.tm_hour, now.tm_min, now.tm_sec)
    if _options & _PERROR:
        try:
            _posix.write(2, text if text.endswith(b"\n") else text + b"\n")
        except OSError:
            pass
    if not _send(b"<%d>" % priority + stamp.encode() + text) and _options & _CONS:
        _write("/dev/console", text + b"\r\n")


def close_log():
    global _ident
    _disconnect()
    _ident = None


def set_mask(mask):
    global _mask
    previous = _mask
    if mask:
        _mask = mask
    return previous
