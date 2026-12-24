"""pcc-native subset of :mod:`warnings`.

The implementation owns the process-wide filter table, recording contexts and
warning emission.  ``warn`` reports the frame ``stacklevel`` levels up, and the
source line is read from its file when the warning is shown.
"""

from __future__ import annotations

import sys

from pcc.extern import c_obj, extern

_linked_module = extern("pcc_linked_module", (c_obj,), c_obj)


class WarningMessage:
    def __init__(
        self,
        message,
        category,
        filename: str = "<sys>",
        lineno: int = 0,
        file=None,
        line=None,
        source=None,
    ) -> None:
        self.message = message
        self.category = category
        self.filename = filename
        self.lineno = lineno
        self.file = file
        self.line = line
        self.source = source


# Entries have CPython's public shape:
#   (action, message-regex, category, module-regex, lineno)
filters = []
_active_recorders = []
_once_registry = []
_module_registry = []
_default_registry = []


def _copy_list(values):
    copied = []
    i = 0
    while i < len(values):
        copied.append(values[i])
        i += 1
    return copied


def _replace_list(target, values) -> None:
    target.clear()
    i = 0
    while i < len(values):
        target.append(values[i])
        i += 1


def _validate_action(action: str) -> str:
    if action == "all":
        return "always"
    if action not in ("error", "ignore", "always", "default", "module", "once"):
        raise AssertionError("invalid action: " + str(action))
    return action


def _validate_category(category) -> None:
    if not isinstance(category, type) or not issubclass(category, Warning):
        raise AssertionError("category must be a Warning subclass")


def filterwarnings(
    action: str,
    message: str = "",
    category=Warning,
    module: str = "",
    lineno: int = 0,
    append: bool = False,
) -> None:
    """Insert a CPython-shaped warning filter.

    Message expressions use case-insensitive ``re.match`` semantics; module
    expressions use case-sensitive ``re.match`` semantics.
    """
    action = _validate_action(action)
    if not isinstance(message, str):
        raise AssertionError("message must be a string")
    _validate_category(category)
    if not isinstance(module, str):
        raise AssertionError("module must be a string")
    if not isinstance(lineno, int) or lineno < 0:
        raise AssertionError("lineno must be an int >= 0")
    item = (action, message, category, module, lineno)
    if append:
        filters.append(item)
    else:
        filters.insert(0, item)


def simplefilter(
    action: str,
    category=Warning,
    lineno: int = 0,
    append: bool = False,
) -> None:
    filterwarnings(action, "", category, "", lineno, append)


def resetwarnings() -> None:
    filters.clear()


def _matches_expression(expression: str, text: str, ignore_case: bool) -> bool:
    """``re.match``; an expression of letters, digits and ``_`` needs no re,
    which a program holds when it calls ``filterwarnings`` or imports re."""
    if expression.replace("_", "a").isalnum() and expression.isascii() and text.isascii():
        if ignore_case:
            return text[:len(expression)].lower() == expression.lower()
        return text.startswith(expression)
    module = _linked_module("re")
    return module.match(expression, text, module.IGNORECASE if ignore_case else 0) is not None


def _matches_filter(item, text: str, category, module: str, lineno: int) -> bool:
    action, message_expr, filter_category, module_expr, filter_lineno = item
    if message_expr != "" and not _matches_expression(message_expr, text, True):
        return False
    if not issubclass(category, filter_category):
        return False
    if module_expr != "" and not _matches_expression(module_expr, module, False):
        return False
    if filter_lineno != 0 and filter_lineno != lineno:
        return False
    return True


def _selected_action(text: str, category, module: str, lineno: int) -> str:
    i = 0
    while i < len(filters):
        item = filters[i]
        if _matches_filter(item, text, category, module, lineno):
            return item[0]
        i += 1
    return "default"


def _install_default_filters() -> None:
    """CPython's filters of a release build, the first one consulted first."""
    filterwarnings("default", category=DeprecationWarning, module="__main__", append=True)
    simplefilter("ignore", DeprecationWarning, append=True)
    simplefilter("ignore", PendingDeprecationWarning, append=True)
    simplefilter("ignore", ImportWarning, append=True)
    simplefilter("ignore", ResourceWarning, append=True)


_install_default_filters()


def _category_name(category) -> str:
    name = getattr(category, "__name__", None)
    if name is None:
        return "Warning"
    return str(name)


def _source_line(filename: str, lineno: int) -> str:
    """Line ``lineno`` of the file, or "" when it cannot be read.

    CPython asks linecache, which would compile tokenize into every program
    that can warn.
    """
    try:
        with open(filename, encoding="utf-8") as stream:
            number = 0
            for text in stream:
                number += 1
                if number == lineno:
                    return text
    except (OSError, ValueError):
        pass
    return ""


def formatwarning(
    message,
    category,
    filename: str,
    lineno: int,
    line=None,
) -> str:
    text = (
        str(filename)
        + ":"
        + str(lineno)
        + ": "
        + _category_name(category)
        + ": "
        + str(message)
        + "\n"
    )
    if line is None:
        line = _source_line(str(filename), lineno)
    source_line = str(line).strip()
    if source_line != "":
        text += "  " + source_line + "\n"
    return text


def showwarning(
    message,
    category,
    filename: str,
    lineno: int,
    file=None,
    line=None,
) -> None:
    destination = file
    if destination is None:
        destination = sys.stderr
    destination.write(formatwarning(message, category, filename, lineno, line))


def _registry_key(text: str, category, suffix: str) -> str:
    return _category_name(category) + ":" + text + ":" + suffix


def _registry_seen(registry, key: str) -> bool:
    if registry is None:
        return False
    if isinstance(registry, dict):
        if registry.get(key, False):
            return True
        registry[key] = True
        return False
    i = 0
    while i < len(registry):
        if registry[i] == key:
            return True
        i += 1
    registry.append(key)
    return False


def warn_explicit(
    message,
    category,
    filename: str,
    lineno: int,
    module=None,
    registry=None,
    module_globals=None,
    source=None,
) -> None:
    _validate_category(category)
    if isinstance(message, Warning):
        warning = message
        category = type(message)
    else:
        warning = category(message)
    text = str(warning)
    module_name = module
    if module_name is None:
        module_name = str(filename)
    action = _selected_action(text, category, str(module_name), lineno)
    if action == "ignore":
        return None
    if action == "error":
        raise warning

    key = _registry_key(text, category, "")
    if action == "once":
        if _registry_seen(_once_registry, key):
            return None
    elif action == "module":
        if _registry_seen(_module_registry, key + str(module_name)):
            return None
    elif action == "default":
        location = str(filename) + ":" + str(lineno)
        selected_registry = registry
        if selected_registry is None:
            selected_registry = _default_registry
        if _registry_seen(selected_registry, key + location):
            return None

    if len(_active_recorders) > 0:
        _active_recorders[-1].append(
            WarningMessage(
                warning,
                category,
                filename,
                lineno,
                None,
                None,
                source,
            )
        )
        return None
    showwarning(warning, category, filename, lineno)
    return None


def warn(message, category=None, stacklevel: int = 1, source=None) -> None:
    """Issue a warning for the caller, or for the frame ``stacklevel`` up."""
    if category is None:
        category = UserWarning
    if not isinstance(stacklevel, int) or stacklevel < 1:
        raise ValueError("stacklevel must be >= 1")
    try:
        frame = sys._getframe(stacklevel)
    except ValueError:
        filename, lineno, module = "<sys>", 0, "sys"
    else:
        filename = frame.f_code.co_filename
        lineno = frame.f_lineno
        module = frame.f_globals.get("__name__", "<string>")
    return warn_explicit(message, category, filename, lineno, module=module, source=source)


_DEPRECATED_MSG = "{name!r} is deprecated and slated for removal in Python {remove}"


def _deprecated(name, message=_DEPRECATED_MSG, *, remove, _version=sys.version_info):
    """Warn that *name* is deprecated or should be removed.

    RuntimeError is raised if *remove* specifies a major/minor tuple older than
    the current Python version or the same version but past the alpha.

    The *message* argument is formatted with *name* and *remove* as a Python
    version tuple (e.g. (3, 11)).
    """
    remove_formatted = f"{remove[0]}.{remove[1]}"
    if (_version[:2] > remove) or (_version[:2] == remove and _version[3] != "alpha"):
        msg = f"{name!r} was slated for removal after Python {remove_formatted} alpha"
        raise RuntimeError(msg)
    msg = message.format(name=name, remove=remove_formatted)
    warn(msg, DeprecationWarning, stacklevel=3)


class catch_warnings:
    """Save/restore filters and optionally record emitted warnings."""

    def __init__(self, *, record: bool = False, module=None) -> None:
        if module is not None:
            raise NotImplementedError(
                "catch_warnings(module=...) is not owned by pcc-native warnings"
            )
        self._record = record
        self._saved_filters = []
        self._log = []
        self._entered = False

    def __enter__(self):
        if self._entered:
            raise RuntimeError("Cannot enter catch_warnings twice")
        self._entered = True
        self._saved_filters = _copy_list(filters)
        if self._record:
            _active_recorders.append(self._log)
            return self._log
        return None

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        if not self._entered:
            raise RuntimeError("Cannot exit catch_warnings without entering")
        if self._record and len(_active_recorders) > 0:
            _active_recorders.pop()
        _replace_list(filters, self._saved_filters)
        self._entered = False
        return False
