"""An interface to the Unix syslog library routines."""
# CPython 3.15.3's Modules/syslogmodule.c in Python.
import sys as _sys

if _sys.platform in ("darwin", "ios"):
    import _syslog_darwin as _system
else:
    import _syslog_linux as _system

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
if _sys.platform in ("darwin", "ios"):
    LOG_NETINFO = 96
    LOG_REMOTEAUTH = 104
    LOG_INSTALL = 112
    LOG_RAS = 120
    LOG_LAUNCHD = 192

_opened = False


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


def openlog(ident=_NOT_GIVEN, logoption=0, facility=LOG_USER):
    """Set logging options of subsequent syslog() calls."""
    global _opened
    if ident is _NOT_GIVEN:
        ident = _program_name()
        data = None if ident is None else _text(ident, "openlog() argument 'ident'")
    else:
        data = _text(ident, "openlog() argument 'ident'")
    logoption = _number(logoption)
    facility = _number(facility)
    _sys.audit("syslog.openlog", ident, logoption, facility)
    _system.open_log(data, logoption, facility)
    _opened = True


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
    _system.write_log(priority, data)


def closelog():
    """Reset the syslog module values and call the system library closelog()."""
    global _opened
    _sys.audit("syslog.closelog")
    if _opened:
        _opened = False
        _system.close_log()


def setlogmask(maskpri, /):
    """Set the priority mask to maskpri and return the previous mask value."""
    maskpri = _number(maskpri)
    _sys.audit("syslog.setlogmask", maskpri)
    return _system.set_mask(maskpri)


def LOG_MASK(pri, /):
    """Calculates the mask for the individual priority pri."""
    return 1 << _number(pri)


def LOG_UPTO(pri, /):
    """Calculates the mask for all priorities up to and including pri."""
    return (1 << (_number(pri) + 1)) - 1
