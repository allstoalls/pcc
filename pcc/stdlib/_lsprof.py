"""The profiler below ``profiling.tracing`` (cProfile), after Modules/_lsprof.c.

It gets sys.monitoring's events, which come from the source that ``exec()``
runs, so its report has the functions of that source and what they call. A
compiled function is one line of it: what that calls itself has no events.
"""

import sys
from time import perf_counter_ns as _perf_counter_ns
from types import FunctionType as _FunctionType

from _pcc_watch import _is_function, bound
from pcc.stdlib import _structseq

__pcc_recursion_counts__ = ()

_ENTRY = ("code", "callcount", "reccallcount", "totaltime", "inlinetime", "calls")
_SUBENTRY = _ENTRY[:5]

# Written in Python here; the report calls their functions builtin, as in CPython.
_BUILTIN_MODULES = frozenset(sys.builtin_module_names) | {
    "_bisect", "_bz2", "_csv", "_heapq", "_json", "_lsprof", "_lzma", "_pickle", "_posixsubprocess", "_queue",
    "_random", "_socket", "_struct", "_zstd", "array", "binascii", "cmath", "fcntl", "math", "mmap", "resource",
    "select", "syslog", "termios", "unicodedata", "zlib"}


class profiler_entry(tuple):
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _ENTRY
    n_fields = 6
    n_sequence_fields = 6
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _ENTRY, 6, "_lsprof.profiler_entry")

    code = _structseq.named(0)
    callcount = _structseq.named(1)
    reccallcount = _structseq.named(2)
    totaltime = _structseq.named(3)
    inlinetime = _structseq.named(4)
    calls = _structseq.named(5)

    def __repr__(self):
        return _structseq.described(self, "_lsprof.profiler_entry", _ENTRY)


class profiler_subentry(tuple):
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _SUBENTRY
    n_fields = 5
    n_sequence_fields = 5
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _SUBENTRY, 5, "_lsprof.profiler_subentry")

    code = _structseq.named(0)
    callcount = _structseq.named(1)
    reccallcount = _structseq.named(2)
    totaltime = _structseq.named(3)
    inlinetime = _structseq.named(4)

    def __repr__(self):
        return _structseq.described(self, "_lsprof.profiler_subentry", _SUBENTRY)


class _Entry:
    """A function, or a function as called from another one."""

    __slots__ = ("shown", "total", "inline", "count", "recursive", "level", "calls")

    def __init__(self, shown):
        self.shown = shown          # a code object or the text for a builtin
        self.total = 0
        self.inline = 0
        self.count = 0
        self.recursive = 0
        self.level = 0
        self.calls = {}             # entry -> the entry as called from here


class _Context:
    """A call that runs."""

    __slots__ = ("entry", "previous", "start", "below")

    def __init__(self, entry, previous):
        self.entry = entry
        self.previous = previous
        self.start = 0
        self.below = 0              # the time in the calls it made


def _add(entry, total, inline):
    entry.level -= 1
    if entry.level:
        entry.recursive += 1
    else:
        entry.total += total
    entry.inline += inline
    entry.count += 1


def _text(function):
    """The name of a builtin function or method in the report."""
    owner = getattr(function, "__self__", None)
    name = function.__name__
    if owner is not None and type(owner) is not type(sys):
        method = getattr(type(owner), name, None)
        if method is not None and type(method) is not type(function):
            return repr(method)
    module = getattr(function, "__module__", None)
    return "<built-in method " + (module + "." if isinstance(module, str) else "") + name + ">"


class Profiler:
    """Build a profiler object using the specified timer function.

    The default timer is a fast built-in one based on real time.
    For custom timer functions returning integers, 'timeunit' can
    be a float specifying a scale (that is, how long each integer unit
    is, in seconds)."""

    def __init__(self, timer=None, timeunit=0.0, subcalls=True, builtins=True):
        if getattr(self, "_timing", 0):
            raise RuntimeError("cannot initialize profiler in external timer")
        self._timer = timer
        self._unit = float(timeunit)
        self._subcalls = bool(subcalls)
        self._builtins = bool(builtins)
        self._timing = 0
        self._entries = {}
        self._context = None
        self._enabled = False

    def _now(self):
        if self._timer is None:
            return _perf_counter_ns()
        self._timing += 1
        try:
            value = self._timer()
            return int(value) if self._unit > 0.0 else int(value * 1000000000 // 1)
        except Exception as error:
            _unraisable(error, self._timer)
            return 0
        finally:
            self._timing -= 1

    def _enter(self, key, shown):
        # The events of the timer itself do not count.
        if self._timing:
            return
        entry = self._entries.get(key)
        if entry is None:
            entry = self._entries[key] = _Entry(shown if type(key) is int else _text(shown))
        previous = self._context
        context = self._context = _Context(entry, previous)
        entry.level += 1
        if self._subcalls and previous is not None:
            calls = previous.entry.calls
            called = calls.get(entry)
            if called is None:
                called = calls[entry] = _Entry(entry.shown)
            called.level += 1
        context.start = self._now()

    def _leave(self, key):
        if self._timing:
            return
        context = self._context
        if context is None:
            return
        entry = self._entries.get(key)
        if entry is None:
            self._context = context.previous
        else:
            self._stop(context, entry)

    def _stop(self, context, entry):
        total = self._now() - context.start
        inline = total - context.below
        previous = context.previous
        self._context = previous
        _add(entry, total, inline)
        if previous is not None:
            previous.below += total
            if self._subcalls:
                called = previous.entry.calls.get(entry)
                if called is not None:
                    _add(called, total, inline)

    def _pystart_callback(self, code, instruction_offset, /):
        self._enter(id(code), code)

    def _pythrow_callback(self, code, instruction_offset, exception, /):
        self._enter(id(code), code)

    def _pyreturn_callback(self, code, instruction_offset, retval, /):
        self._leave(id(code))

    def _called(self, function, first):
        """(key, what the report shows) for a function that is no source. The
        key is None if it does not count, as a class does not."""
        if type(function) is type(list.append):
            function = bound(function, first)
        if isinstance(function, _FunctionType):
            if _is_function(function):
                return None, None
            if function.__module__ not in _BUILTIN_MODULES:
                return id(function.__code__), function.__code__
        elif not isinstance(function, (type(len), type([].append))):
            return None, None
        owner = getattr(function, "__self__", None)
        if owner is None or type(owner) is type(sys):
            owner = getattr(function, "__module__", None)
        else:
            owner = type(owner)
        return (function.__name__, owner), function

    def _ccall_callback(self, code, instruction_offset, callable, self_arg, /):
        if self._builtins:
            key, shown = self._called(callable, self_arg)
            if key is not None:
                self._enter(key, shown)

    def _creturn_callback(self, code, instruction_offset, callable, self_arg, /):
        if self._builtins:
            key, _ = self._called(callable, self_arg)
            if key is not None:
                self._leave(key)

    def _callbacks(self):
        events = sys.monitoring.events
        return (
            (events.PY_START, self._pystart_callback), (events.PY_RESUME, self._pystart_callback),
            (events.PY_THROW, self._pythrow_callback), (events.PY_RETURN, self._pyreturn_callback),
            (events.PY_YIELD, self._pyreturn_callback), (events.PY_UNWIND, self._pyreturn_callback),
            (events.CALL, self._ccall_callback), (events.C_RETURN, self._creturn_callback),
            (events.C_RAISE, self._creturn_callback),
        )

    def enable(self, subcalls=True, builtins=True):
        """Start collecting profiling information.

        subcalls
          If True, also records for each function
          statistics separated according to its current caller.
        builtins
          If True, records the time spent in
          built-in functions separately from their caller."""
        self._subcalls = bool(subcalls)
        self._builtins = bool(builtins)
        monitoring = sys.monitoring
        monitoring.use_tool_id(monitoring.PROFILER_ID, "cProfile")
        wanted = 0
        for event, callback in self._callbacks():
            monitoring.register_callback(monitoring.PROFILER_ID, event, callback)
            wanted |= event
        monitoring.set_events(monitoring.PROFILER_ID, wanted)
        self._enabled = True

    def disable(self):
        """Stop collecting profiling information."""
        if self._timing:
            raise RuntimeError("cannot disable profiler in external timer")
        if self._enabled:
            monitoring = sys.monitoring
            for event, _ in self._callbacks():
                monitoring.register_callback(monitoring.PROFILER_ID, event, None)
            monitoring.set_events(monitoring.PROFILER_ID, 0)
            monitoring.free_tool_id(monitoring.PROFILER_ID)
            self._enabled = False
            while self._context is not None:
                self._stop(self._context, self._context.entry)

    def clear(self):
        """Clear all profiling information collected so far."""
        if self._timing:
            raise RuntimeError("cannot clear profiler in external timer")
        self._entries = {}
        self._context = None

    def getstats(self):
        """list of profiler_entry objects.

        getstats() -> list of profiler_entry objects

        Return all information collected by the profiler.
        Each profiler_entry is a tuple-like object with the
        following attributes:

            code          code object
            callcount     how many times this was called
            reccallcount  how many times called recursively
            totaltime     total time in this entry
            inlinetime    inline time in this entry (not in subcalls)
            calls         details of the calls

        The calls attribute is either None or a list of
        profiler_subentry objects:

            code          called code object
            callcount     how many times this is called
            reccallcount  how many times this is called recursively
            totaltime     total time spent in this call
            inlinetime    inline time (not in further subcalls)"""
        factor = 1e-9 if self._timer is None or self._unit == 0.0 else self._unit
        found = []
        for entry in self._entries.values():
            if entry.count:
                calls = [
                    profiler_subentry((called.shown, called.count, called.recursive, factor * called.total,
                                       factor * called.inline))
                    for called in entry.calls.values()]
                found.append(profiler_entry((entry.shown, entry.count, entry.recursive, factor * entry.total,
                                             factor * entry.inline, calls or None)))
        return found

    def __del__(self):
        if getattr(self, "_enabled", False):
            self._timer = None
            self.disable()


def _unraisable(error, timer):
    from types import SimpleNamespace

    sys.unraisablehook(SimpleNamespace(
        exc_type=type(error), exc_value=error, exc_traceback=error.__traceback__,
        err_msg="Exception ignored while calling _lsprof timer " + repr(timer), object=None))


Profiler.__module__ = profiler_entry.__module__ = profiler_subentry.__module__ = "_lsprof"
