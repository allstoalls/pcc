"""Frames of source that _pcc_eval runs, as programs see them.

The evaluator tells the runtime which of its frames run, so that
``sys._getframe()`` finds them between the frames of compiled code, and adds
one to the traceback of every error that is raised in it or arrives there.
``frame`` and ``FrameLocalsProxy`` are views of the evaluator's own frame,
made when somebody asks; so are the traceback's own objects.

Under another Python, for the tests, the running frames are in a list here.
"""

from __future__ import annotations

import sys

import _weakref
from _pcc_compile import UNBOUND as _UNBOUND
from pcc.extern import c_int64, c_obj, extern

# These stand for C code: none of them counts toward the recursion limit.
__pcc_recursion_counts__ = ()

_enter = extern("py_source_frame_enter", (c_obj,), c_int64)
_leave = extern("py_source_frame_leave", (c_int64,))
_caller = extern("py_source_frame_back", (c_int64,), c_obj)
_below = extern("py_source_frame_below", (c_int64,), c_obj)
_active = extern("py_source_frame_active", (), c_obj)
_trace_source = extern("py_exc_trace_source", (c_obj, c_obj, c_int64), c_int64)
_traceback_type = extern("py_traceback_object_type", (c_int64,), c_obj)

_NATIVE = sys.implementation.name == "pcc"
_FrameType = _traceback_type(1) if _NATIVE else object

# Under another Python: the frames that run, and what trace() was told if a
# test puts a list here.
_running = []
recorded = [None]


class _View:
    """What only a frame has that a traceback or a frame object shows."""

    def __init__(self):
        self.reference = None       # to the frame object
        self.caller = None          # the evaluator's frame, after the run
        self.more_locals = None     # what a debugger added
        self.trace = None
        self.trace_lines = True
        self.trace_opcodes = False


def shown(state):
    """The frame object of ``state``."""
    view = state.view
    if view is None:
        view = state.view = _View()
    found = None if view.reference is None else view.reference()
    if found is None:
        found = frame(state)
        view.reference = _weakref.ref(found)
    return found


def line(state, pc):
    """The line of the instruction before ``pc``."""
    code = state.code
    return code._places[max(pc - 1, 0)][0] + code._shift


def enter(state):
    """``state`` runs from now on."""
    if _NATIVE:
        state.record = _enter(state)
    else:
        state.record = 1
        _running.append(state)


def leave(state):
    view = state.view
    if view is not None:
        # Like CPython, keep the callers that somebody may ask for: only
        # those of this kind, as the others are copies of what is running.
        caller = view.caller = None if state.is_suspended else _state_below(state)
        if caller is not None and caller.view is None:
            caller.view = _View()
    if _NATIVE:
        _leave(state.record)
    else:
        _running.pop()
    state.record = 0


def _state_below(state):
    if _NATIVE:
        return _below(state.record)
    place = len(_running) - 1
    while _running[place] is not state:
        place -= 1
    return _running[place - 1] if place else None


def _back(state):
    if not state.record:
        caller = state.view.caller
        return None if caller is None else shown(caller)
    if _NATIVE:
        return _caller(state.record)
    below = _state_below(state)
    if below is not None:
        return shown(below)
    found = sys._getframe(1)
    while found.f_globals["__name__"] in ("_pcc_eval", "_pcc_frames"):
        found = found.f_back
    return found


def active():
    """The innermost running frame, or None if that is one of compiled code."""
    if _NATIVE:
        return _active()
    return _running[-1] if _running else None


def at(depth):
    """sys._getframe(depth) for the code that called the evaluator."""
    if _NATIVE:
        return sys._getframe(depth)
    found = shown(_running[-1])
    while depth:
        found = found.f_back
        if found is None:
            raise ValueError("call stack is not deep enough")
        depth -= 1
    return found


def trace(error, state):
    """Add the frame, at the line it is at, to the traceback of ``error``."""
    if state.view is None:
        state.view = _View()
    if _NATIVE:
        _trace_source(error, state, state.pc)
    elif recorded[0] is not None:
        recorded[0].append((error, state.code.co_name, state.code.co_filename, line(state, state.pc)))


def traced(state, pc):
    """What the runtime asks when somebody reads a traceback: the frame
    object, the line of the instruction before ``pc``, and two names."""
    return shown(state), line(state, pc), state.code.co_name, state.code.co_filename


class frame(_FrameType):
    __module__ = "builtins"

    def __init__(self, state):
        self._state = state

    @property
    def f_back(self):
        return _back(self._state)

    @property
    def f_code(self):
        return self._state.code

    @property
    def f_globals(self):
        return self._state.global_names

    @property
    def f_builtins(self):
        return self._state.builtin_names

    @property
    def f_locals(self):
        state = self._state
        return FrameLocalsProxy(self) if state.local_names is None else state.local_names

    @property
    def f_lasti(self):
        return 2 * self._state.pc - 2 if self._state.pc else -1

    @property
    def f_lineno(self):
        return line(self._state, self._state.pc)

    @f_lineno.setter
    def f_lineno(self, value):
        if type(value) is not int:
            raise ValueError("lineno must be an integer")
        raise ValueError("f_lineno can only be set by a trace function")

    @property
    def f_trace(self):
        return self._state.view.trace

    @f_trace.setter
    def f_trace(self, value):
        self._state.view.trace = value

    @f_trace.deleter
    def f_trace(self):
        self._state.view.trace = None

    @property
    def f_trace_lines(self):
        return self._state.view.trace_lines

    @f_trace_lines.setter
    def f_trace_lines(self, value):
        if type(value) is not bool:
            raise TypeError("attribute value type must be bool")
        self._state.view.trace_lines = value

    @property
    def f_trace_opcodes(self):
        return self._state.view.trace_opcodes

    @f_trace_opcodes.setter
    def f_trace_opcodes(self, value):
        if type(value) is not bool:
            raise TypeError("attribute value type must be bool")
        self._state.view.trace_opcodes = value

    def clear(self, /):
        """Clear all references held by the frame."""
        state = self._state
        if state.record:
            raise RuntimeError("cannot clear an executing frame")
        if state.is_suspended:
            raise RuntimeError("cannot clear a suspended frame")
        state.fast = [_UNBOUND] * len(state.fast)
        state.stack = []
        state.view.more_locals = None

    def __repr__(self):
        code = self._state.code
        return ("<frame at " + hex(id(self)) + ", file " + repr(code.co_filename) + ", line "
                + str(self.f_lineno) + ", code " + code.co_name + ">")


class FrameLocalsProxy:
    """The variables of a function's frame: reads and writes go to the frame."""

    __module__ = "builtins"
    __hash__ = None

    def __init__(self, frame, /):
        if type(frame).__name__ != "frame":
            raise TypeError("expect frame, not " + type(frame).__name__)
        self._state = frame._state

    def _place(self, name):
        """(slot, whether it holds a cell), or None if no variable has the name."""
        if isinstance(name, str):
            for known, slot, is_cell in self._state.code._shown:
                if known == name:
                    return slot, is_cell
        else:
            hash(name)
        return None

    def _value(self, place):
        value = self._state.fast[place[0]]
        return value[0] if place[1] and value is not _UNBOUND else value

    def _found(self):
        found = {}
        state = self._state
        for name, slot, is_cell in state.code._shown:
            value = state.fast[slot]
            if is_cell and value is not _UNBOUND:
                value = value[0]
            if value is not _UNBOUND:
                found[name] = value
        if state.view.more_locals is not None:
            found.update(state.view.more_locals)
        return found

    def __getitem__(self, name):
        place = self._place(name)
        if place is not None:
            value = self._value(place)
            if value is not _UNBOUND:
                return value
        elif self._state.view.more_locals is not None and name in self._state.view.more_locals:
            return self._state.view.more_locals[name]
        raise KeyError("local variable '" + repr(name) + "' is not defined")

    def __setitem__(self, name, value):
        state = self._state
        place = self._place(name)
        if place is None:
            if state.view.more_locals is None:
                state.view.more_locals = {}
            state.view.more_locals[name] = value
        elif place[1] and state.fast[place[0]] is not _UNBOUND:
            state.fast[place[0]][0] = value
        else:
            state.fast[place[0]] = value

    def __delitem__(self, name):
        if self._place(name) is not None:
            raise ValueError("cannot remove local variables from FrameLocalsProxy")
        if self._state.view.more_locals is None or name not in self._state.view.more_locals:
            raise KeyError(name)
        del self._state.view.more_locals[name]

    def __contains__(self, name):
        place = self._place(name)
        if place is not None:
            return self._value(place) is not _UNBOUND
        return self._state.view.more_locals is not None and name in self._state.view.more_locals

    def __iter__(self):
        return iter(list(self._found()))

    def __reversed__(self):
        return iter(list(self._found())[::-1])

    def __len__(self):
        return len(self._found())

    def __eq__(self, other):
        if isinstance(other, FrameLocalsProxy):
            return self._state is other._state
        if isinstance(other, dict):
            return self._found() == other
        return NotImplemented

    def __repr__(self):
        return repr(self._found())

    def __or__(self, other):
        if not isinstance(other, (dict, FrameLocalsProxy)):
            return NotImplemented
        found = self._found()
        found.update(other)
        return found

    def __ror__(self, other):
        if not isinstance(other, (dict, FrameLocalsProxy)):
            return NotImplemented
        found = dict(other)
        found.update(self._found())
        return found

    def __ior__(self, other):
        self.update(other)
        return self

    def keys(self):
        return list(self._found())

    def values(self):
        return list(self._found().values())

    def items(self):
        return list(self._found().items())

    def copy(self):
        return self._found()

    def get(self, name, default=None, /):
        return self[name] if name in self else default

    def setdefault(self, name, default=None, /):
        if name not in self:
            self[name] = default
        return self[name]

    def update(self, other, /):
        if hasattr(other, "keys"):
            for name in other.keys():
                self[name] = other[name]
        else:
            for name, value in other:
                self[name] = value

    def pop(self, name, *default):
        if self._place(name) is not None:
            raise ValueError("cannot remove local variables from FrameLocalsProxy")
        if len(default) > 1:
            raise TypeError("pop expected at most 2 arguments, got " + str(len(default) + 1))
        names = self._state.view.more_locals
        if names is None or name not in names:
            if default:
                return default[0]
            raise KeyError(name)
        return names.pop(name)
