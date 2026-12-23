"""``logging`` without handler objects: every record goes to standard error.

Before basicConfig() a record of WARNING or above is written as its message
alone, as CPython's last-resort handler does; after it every record is
written in the given format. Loggers inherit their level along the dots of
their names. There are no handlers, filters or logging.config.
"""
from __future__ import annotations

import sys
import traceback

CRITICAL = 50
FATAL = CRITICAL
ERROR = 40
WARNING = 30
WARN = WARNING
INFO = 20
DEBUG = 10
NOTSET = 0

BASIC_FORMAT = "%(levelname)s:%(name)s:%(message)s"

_names = {CRITICAL: "CRITICAL", ERROR: "ERROR", WARNING: "WARNING", INFO: "INFO", DEBUG: "DEBUG", NOTSET: "NOTSET"}
_disabled = NOTSET
_format = None


def getLevelName(level):
    """The name of a level, or the level of a name."""
    if level in _names:
        return _names[level]
    for number, name in _names.items():
        if name == level:
            return number
    return "Level %s" % level


def addLevelName(level, levelName):
    _names[level] = levelName


def _checked_level(level):
    if isinstance(level, int):
        return level
    if not isinstance(level, str):
        raise TypeError("Level not an integer or a valid string: %r" % (level,))
    number = getLevelName(level)
    if not isinstance(number, int):
        raise ValueError("Unknown level: %r" % (level,))
    return number


class Logger:
    def __init__(self, name, level=NOTSET):
        self.name = name
        self.level = _checked_level(level)
        self.parent = None
        self.disabled = False

    def __repr__(self):
        return "<%s %s (%s)>" % (type(self).__name__, self.name, getLevelName(self.getEffectiveLevel()))

    def setLevel(self, level):
        self.level = _checked_level(level)

    def getEffectiveLevel(self):
        logger = self
        while logger is not None:
            if logger.level:
                return logger.level
            logger = logger.parent
        return NOTSET

    def isEnabledFor(self, level):
        return not self.disabled and level > _disabled and level >= self.getEffectiveLevel()

    def getChild(self, suffix):
        return getLogger(suffix if self is root else self.name + "." + suffix)

    def _write(self, level, msg, args, exc_info):
        if not self.isEnabledFor(level) or (_format is None and level < WARNING):
            return
        message = str(msg)
        if args:
            # One mapping gives the values of "%(name)s".
            message = message % (args[0] if len(args) == 1 and isinstance(args[0], dict) and args[0] else args)
        if _format is not None:
            message = _format % {"levelname": getLevelName(level), "levelno": level, "name": self.name, "message": message}
        if exc_info:
            error = exc_info
            if isinstance(exc_info, tuple):
                error = exc_info[1]
            elif not isinstance(exc_info, BaseException):
                error = sys.exc_info()[1]
            text = "NoneType: None" if error is None else "".join(traceback.format_exception(error)).rstrip("\n")
            message += "\n" + text
        sys.stderr.write(message + "\n")

    def log(self, level, msg, *args, exc_info=None, stack_info=False, stacklevel=1, extra=None):
        if not isinstance(level, int):
            raise TypeError("level must be an integer")
        self._write(level, msg, args, exc_info)

    def debug(self, msg, *args, exc_info=None, stack_info=False, stacklevel=1, extra=None):
        self._write(DEBUG, msg, args, exc_info)

    def info(self, msg, *args, exc_info=None, stack_info=False, stacklevel=1, extra=None):
        self._write(INFO, msg, args, exc_info)

    def warning(self, msg, *args, exc_info=None, stack_info=False, stacklevel=1, extra=None):
        self._write(WARNING, msg, args, exc_info)

    def error(self, msg, *args, exc_info=None, stack_info=False, stacklevel=1, extra=None):
        self._write(ERROR, msg, args, exc_info)

    def exception(self, msg, *args, exc_info=True, stack_info=False, stacklevel=1, extra=None):
        self._write(ERROR, msg, args, exc_info)

    def critical(self, msg, *args, exc_info=None, stack_info=False, stacklevel=1, extra=None):
        self._write(CRITICAL, msg, args, exc_info)


root = Logger("root", WARNING)
_loggers = {}


def getLogger(name=None):
    """The logger of a name, always the same one; the root without a name."""
    if not name or name == "root":
        return root
    if not isinstance(name, str):
        raise TypeError("A logger name must be a string")
    logger = _loggers.get(name)
    if logger is None:
        logger = Logger(name)
        dot = name.rfind(".")
        logger.parent = getLogger(name[:dot]) if dot > 0 else root
        _loggers[name] = logger
    return logger


def basicConfig(**kwargs):
    """Set the format and the root's level, once unless ``force`` is given."""
    global _format
    for name in kwargs:
        if name not in ("format", "level", "force", "stream", "style"):
            raise NotImplementedError("logging.basicConfig(%s=...)" % name)
    if kwargs.get("stream") not in (None, sys.stderr) or kwargs.get("style", "%") != "%":
        raise NotImplementedError("logging.basicConfig() writes %-style records to sys.stderr")
    if _format is not None and not kwargs.get("force"):
        return
    _format = kwargs.get("format") or BASIC_FORMAT
    if kwargs.get("level") is not None:
        root.setLevel(kwargs["level"])


def disable(level=CRITICAL):
    """Drop the records of ``level`` and below, of every logger."""
    global _disabled
    _disabled = _checked_level(level)


def log(level, msg, *args, exc_info=None):
    root.log(level, msg, *args, exc_info=exc_info)


def debug(msg, *args, exc_info=None):
    root.debug(msg, *args, exc_info=exc_info)


def info(msg, *args, exc_info=None):
    root.info(msg, *args, exc_info=exc_info)


def warning(msg, *args, exc_info=None):
    root.warning(msg, *args, exc_info=exc_info)


def error(msg, *args, exc_info=None):
    root.error(msg, *args, exc_info=exc_info)


def exception(msg, *args, exc_info=True):
    root.error(msg, *args, exc_info=exc_info)


def critical(msg, *args, exc_info=None):
    root.critical(msg, *args, exc_info=exc_info)
