"""CPython's C module ``_warnings``: the filters and what a warning does.

``warnings`` replaces the Python versions of these names in _py_warnings by
the ones here, as in CPython. A filter that the program did not write is
matched by comparing text, so the default filters need no regular expression.
"""

import sys

import _contextvars
import _thread
from _py_warnings import _match_filename, _next_external_frame, _is_internal_filename

# CPython has these functions in C.
__pcc_builtin_functions__ = True

# (action, message, category, module, line): ``message`` and ``module`` are
# None, the exact text or a compiled regular expression.
filters = [
    ("default", None, DeprecationWarning, "__main__", 0),
    ("ignore", None, DeprecationWarning, None, 0),
    ("ignore", None, PendingDeprecationWarning, None, 0),
    ("ignore", None, ImportWarning, None, 0),
    ("ignore", None, ResourceWarning, None, 0),
]
_defaultaction = "default"
_onceregistry = {}
_warnings_context = _contextvars.ContextVar("warnings_context")

_lock = _thread.RLock()
_version = 0


def _acquire_lock():
    _lock.acquire()


def _release_lock():
    _lock.release()


def _filters_mutated_lock_held():
    global _version
    _version += 1


def _attribute(name, default):
    # A program may assign to the attributes of warnings.
    return getattr(sys.modules.get("warnings"), name, default)


def _matches(pattern, text):
    if pattern is None:
        return True
    if type(pattern) is str:
        return pattern == text
    return pattern.match(text) is not None


def _matches_module(pattern, module, filename):
    if pattern is None:
        return True
    if module is not None:
        return _matches(pattern, module)
    if type(pattern) is str:
        return pattern == (filename.removesuffix(".py") or "<unknown>")
    return _match_filename(pattern, filename)


def _find_action(category, text, lineno, module, filename):
    """The action for the warning, and the filter that gave it."""
    context = _attribute("_get_context", None)
    found = _attribute("filters", filters) if context is None else context()._filters
    if not isinstance(found, list):
        raise ValueError("_warnings.filters must be a list")
    for index, item in enumerate(found):
        if not isinstance(item, tuple) or len(item) != 5:
            raise ValueError(f"warnings.filters item {index} isn't a 5-tuple")
        action, message, kind, place, line = item
        if not isinstance(action, str):
            raise TypeError(f"action must be a string, not '{type(action).__name__}'")
        if (_matches(message, text) and issubclass(category, kind)
                and _matches_module(place, module, filename)):
            if not isinstance(line, int):
                raise TypeError("an integer is required")
            if line == 0 or line == lineno:
                return action, item
    global _defaultaction
    action = _attribute("defaultaction", _defaultaction)
    if not isinstance(action, str):
        raise TypeError(f"_warnings.defaultaction must be a string, not '{type(action).__name__}'")
    _defaultaction = action  # used when a program deletes the attribute
    return action, None


def _already_warned(registry, key, record):
    if registry.get("version") != _version:
        registry.clear()
        registry["version"] = _version
    elif registry.get(key):
        return True
    if record:
        registry[key] = True
    return False


def _must_show(message, category, text, filename, lineno, module, registry):
    """Whether the warning is shown; the "error" action raises it."""
    key = text, category, lineno
    if registry is not None and _already_warned(registry, key, False):
        return False
    action, item = _find_action(category, text, lineno, module, filename)
    if action == "error":
        raise message
    if action == "ignore":
        return False
    if action in ("always", "all"):
        return True
    if registry is not None:
        registry[key] = True
    if action == "once":
        if registry is None:
            registry = _attribute("onceregistry", _onceregistry)
        return not _already_warned(registry, (text, category), True)
    if action == "module":
        return registry is None or not _already_warned(registry, (text, category), True)
    if action != "default":
        raise RuntimeError(f"Unrecognized action ({action!r}) in warnings.filters:\n {item!r}")
    return True


def _warn(message, category, filename, lineno, module, registry, source):
    if registry is not None and not isinstance(registry, dict):
        raise TypeError("'registry' must be a dict or None")
    if isinstance(message, Warning):
        text = str(message)
        category = type(message)
    else:
        text = message
        message = category(message)
    _acquire_lock()
    try:
        shown = _must_show(message, category, text, filename, lineno, module, registry)
    finally:
        _release_lock()
    if shown:
        warnings = sys.modules["warnings"]
        warnings._showwarnmsg(warnings.WarningMessage(
            message, category, filename, lineno, None, None, source, module))


def _ask_loader(module_globals):
    """What finding the line of the source does: importlib's check of the
    module's loader, and the call of its get_source. Nothing shows the line."""
    missing = object()
    loader = module_globals.get("__loader__")
    spec = module_globals.get("__spec__", missing)
    if loader is None and spec is missing:
        return
    message = "Module globals is missing a __spec__.loader"
    if loader is None and spec is None:
        raise ValueError(message)
    spec_loader = getattr(spec, "loader", missing)
    if spec_loader is missing or spec_loader is None:
        if loader is None:
            raise AttributeError(message) if spec_loader is missing else ValueError(message)
        warn(message, DeprecationWarning)
        spec_loader = loader
    elif loader is not None and loader != spec_loader:
        warn("Module globals; __loader__ != __spec__.loader", DeprecationWarning)
    get_source = getattr(spec_loader, "get_source", None)
    if get_source is not None and "__name__" in module_globals:
        get_source(module_globals["__name__"])


_from_filename = object()


def warn_explicit(message, category, filename, lineno, module=_from_filename, registry=None,
                  module_globals=None, source=None):
    """Issue a warning, or maybe ignore it or raise an exception."""
    if not isinstance(filename, str):
        shown = "None" if filename is None else type(filename).__name__
        raise TypeError("warn_explicit() argument 'filename' must be str, not " + shown)
    # Naming the class frozendict would link its module.
    if not (module_globals is None or isinstance(module_globals, dict)
            or type(module_globals).__name__ == "frozendict"):
        raise TypeError("module_globals must be a dict or a frozendict, not "
                        + type(module_globals).__name__)
    lineno = range(lineno).stop
    if module_globals is not None:
        _ask_loader(module_globals)
    if module is None:  # as in CPython, where this is a module gone at exit
        return
    if module is _from_filename:
        module = None
    _warn(message, category, filename, lineno, module, registry, source)


def warn(message, category=None, stacklevel=1, source=None, *, skip_file_prefixes=()):
    """Issue a warning, or maybe ignore it or raise an exception.

  message
    Text of the warning message.
  category
    The Warning category subclass. Defaults to UserWarning.
  stacklevel
    How far up the call stack to make this warning appear. A value of 2 for
    example attributes the warning to the caller of the code calling warn().
  source
    If supplied, the destroyed object which emitted a ResourceWarning
  skip_file_prefixes
    An optional tuple of module filename prefixes indicating frames to skip
    during stacklevel computations for stack frame attribution."""
    if isinstance(message, Warning):
        category = type(message)
    if category is None:
        category = UserWarning
    elif not isinstance(category, type):
        raise TypeError("category must be a Warning subclass, not "
                        f"'{type(category).__name__}'")
    elif not issubclass(category, Warning):
        raise TypeError(f"category must be a Warning subclass, not class '{category.__name__}'")
    if not isinstance(skip_file_prefixes, tuple):
        raise TypeError("warn() argument 'skip_file_prefixes' must be tuple, not "
                        + type(skip_file_prefixes).__name__)
    for prefix in skip_file_prefixes:
        if not isinstance(prefix, str):
            raise TypeError(f"Found non-str '{type(prefix).__name__}' in skip_file_prefixes.")
    stacklevel = range(stacklevel).stop
    if skip_file_prefixes and stacklevel < 2:
        stacklevel = 2
    frame = sys._getframe(1)
    if stacklevel <= 1 or _is_internal_filename(frame.f_code.co_filename):
        while stacklevel > 1 and frame is not None:
            frame = frame.f_back
            stacklevel -= 1
    else:
        while stacklevel > 1 and frame is not None:
            frame = _next_external_frame(frame, skip_file_prefixes)
            stacklevel -= 1
    if frame is None:
        known = sys.__dict__
        filename = "<sys>"
        lineno = 0
    else:
        known = frame.f_globals
        filename = frame.f_code.co_filename
        lineno = frame.f_lineno
    _warn(message, category, filename, lineno, known.get("__name__", "<string>"),
          known.setdefault("__warningregistry__", {}), source)
