"""An interface to the Unix syslog library routines."""
# CPython 3.15.3's Modules/syslogmodule.c in Python, over libc's syslog.
import sys as _sys

from pcc.extern import c_int, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import int_to_ptr, ptr_to_int

# CPython has these functions in C.
__pcc_builtin_functions__ = True

LOG_EMERG = 0
LOG_ALERT = 1
LOG_CRIT = 2
LOG_ERR = 3
LOG_WARNING = 4
LOG_NOTICE = 5
LOG_INFO = 6
LOG_DEBUG = 7
LOG_PID = 1
LOG_CONS = 2
LOG_NDELAY = 8
LOG_ODELAY = 4
LOG_NOWAIT = 16
LOG_PERROR = 32
LOG_KERN = 0
LOG_USER = 8
LOG_MAIL = 16
LOG_DAEMON = 24
LOG_AUTH = 32
LOG_LPR = 48
LOG_LOCAL0 = 128
LOG_LOCAL1 = 136
LOG_LOCAL2 = 144
LOG_LOCAL3 = 152
LOG_LOCAL4 = 160
LOG_LOCAL5 = 168
LOG_LOCAL6 = 176
LOG_LOCAL7 = 184
LOG_SYSLOG = 40
LOG_CRON = 72
LOG_UUCP = 64
LOG_NEWS = 56
LOG_AUTHPRIV = 80
LOG_FTP = 88
if _sys.platform == "darwin":
    LOG_NETINFO = 96
    LOG_REMOTEAUTH = 104
    LOG_INSTALL = 112
    LOG_RAS = 120
    LOG_LAUNCHD = 192

_c_openlog = extern("openlog", (c_rawptr, c_int, c_int), c_void)
_c_syslog = extern("syslog", (c_int, c_rawptr), c_void)
_c_closelog = extern("closelog", (), c_void)
_c_setlogmask = extern("setlogmask", (c_int,), c_int)
_c_strdup = extern("strdup", (c_rawptr,), c_rawptr)
_c_free = extern("free", (c_rawptr,), c_void)
_bytes_address = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)

_opened = False
_ident_address = 0  # openlog keeps the pointer


def _text(value, name):
    if not isinstance(value, str):
        kind = "None" if value is None else type(value).__name__
        raise TypeError(f"{name} must be str, not {kind}")
    return value.encode("utf-8")


def _number(value):
    if isinstance(value, float) or not hasattr(type(value), "__index__"):
        raise TypeError(f"'{type(value).__name__}' object cannot be interpreted as an integer")
    return value.__index__()


def _program_name():
    arguments = getattr(_sys, "argv", None)
    if not isinstance(arguments, list) or not arguments:
        return None
    script = arguments[0]
    if not isinstance(script, str) or not script:
        return None
    return script.rpartition("/")[2]


_NOT_GIVEN = object()


def _forget_ident():
    global _ident_address
    if _ident_address:
        _c_free(int_to_ptr(_ident_address))
        _ident_address = 0


def openlog(ident=_NOT_GIVEN, logoption=0, facility=LOG_USER):
    """Set logging options of subsequent syslog() calls."""
    global _opened, _ident_address
    if ident is _NOT_GIVEN:
        ident = _program_name()
        data = None if ident is None else _text(ident, "openlog() argument 'ident'")
    else:
        data = _text(ident, "openlog() argument 'ident'")
    logoption = _number(logoption)
    facility = _number(facility)
    _sys.audit("syslog.openlog", ident, logoption, facility)
    address = 0
    if data is not None:
        data = data + b"\0"
        address = ptr_to_int(_c_strdup(_bytes_address(data)))
    _c_openlog(int_to_ptr(address), logoption, facility)
    _opened = True
    _forget_ident()
    _ident_address = address


def syslog(*args):
    """syslog([priority=LOG_INFO,] message)
Send the string message to the system logger."""
    if len(args) == 1:
        priority = LOG_INFO
        message = args[0]
        where = "syslog() argument 1"
    elif len(args) == 2:
        priority, message = args
        priority = _number(priority)
        where = "syslog() argument 2"
    else:
        raise TypeError("syslog.syslog requires 1 to 2 arguments")
    data = _text(message, where)
    if b"\0" in data:
        raise ValueError("embedded null character")
    _sys.audit("syslog.syslog", priority, message)
    if not _opened:
        openlog()
    # The text is the format, so that no argument follows it.
    data = data.replace(b"%", b"%%") + b"\0"
    _c_syslog(priority, _bytes_address(data))


def closelog():
    """Reset the syslog module values and call the system library closelog()."""
    global _opened
    _sys.audit("syslog.closelog")
    if _opened:
        _opened = False
        _c_closelog()
        _forget_ident()


def setlogmask(maskpri, /):
    """Set the priority mask to maskpri and return the previous mask value."""
    maskpri = _number(maskpri)
    _sys.audit("syslog.setlogmask", maskpri)
    return int(_c_setlogmask(maskpri))


def LOG_MASK(pri, /):
    """Calculates the mask for the individual priority pri."""
    return 1 << _number(pri)


def LOG_UPTO(pri, /):
    """Calculates the mask for all priorities up to and including pri."""
    return (1 << (_number(pri) + 1)) - 1
