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
_outer = extern("py_source_frame_outer", (c_int64,), c_obj)
_trace_source = extern("py_exc_trace_source", (c_obj, c_obj, c_int64), c_int64)
_traceback_type = extern("py_traceback_object_type", (c_int64,), c_obj)
_function_code = extern("py_source_function_code", (c_obj, c_obj), c_int64)
_new_definition = extern("py_source_definition_new", (c_obj, c_obj, c_int64, c_int64, c_int64), c_int64)
_use_definition = extern("py_source_definition_use", (c_obj, c_int64))

_NATIVE = sys.implementation.name == "pcc"
_FrameType = _traceback_type(1) if _NATIVE else object

# Under another Python: the frames that run, and what trace() was told if a
# test puts a list here.
_running = []
recorded = [None]


# What the runtime reads the names of generators from, for each set of names.
_definitions = {}


def show_code(function, code):
    """Make ``code`` the ``__code__`` of a function of the evaluator."""
    if _NATIVE:
        _function_code(function, code)


# The frames whose generator waits in ``yield from`` or ``await`` for another
# one, their ``value``, by the identity of that. They are not entered meanwhile.
waiting = {}


def described(execution, state):
    """The generator or coroutine that runs ``state``, with its names."""
    state.generator = _weakref.ref(execution)
    if _NATIVE:
        code = state.code
        address = code._definition
        if not address:
            texts = (code._name, code._qualname, code._filename, " ".join(code._varnames))
            counts = code._argcount | code._posonly << 16 | code._kwonly << 32
            key = (texts, code._flags, code._first, counts)
            address = _definitions.get(key)
            if address is None:
                address = _new_definition(execution, texts, code._flags, code._first, counts)
                _definitions[key] = address
            code._definition = address
        _use_definition(execution, address)
    return execution


def described_async(execution, state):
    """The same for an async generator."""
    state.generator = _weakref.ref(execution)
    if _NATIVE:
        code = state.code
        execution.__name__ = code._name
        execution.__qualname__ = code._qualname
        execution.ag_code = code
    return execution


class _View:
    """What only a frame has that a traceback or a frame object shows."""

    def __init__(self):
        self.reference = None       # to the frame object
        self.caller = None          # the evaluator's frame, after the run
        self.below = None           # the frame object of the caller, during it
        self.more_locals = None     # what a debugger added
        self.trace = None
        self.trace_lines = True
        self.trace_opcodes = False
        # For _pcc_watch.
        self.at = 0                 # the last instruction with a line
        self.raised = 0             # the counter when the last error came
        self.next = 0               # the instruction after one that it ran
        self.called = None          # the function without a frame that runs
        self.is_moved = False       # to a handler, and no line since then
        self.is_nowhere = False     # f_lineno is None, as several ways lead here
        self.handler = -1           # the instruction before that handler
        self.is_resumed = False     # after a yield
        self.is_thrown = False      # with an error
        self.leaves = 0             # how many handlers a jump of a debugger leaves


def view(state):
    found = state.view
    if found is None:
        found = state.view = _View()
    return found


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
    if not pc:
        return code._first + code._shift if code._qualname != "<module>" else 0
    if code._watch is not None:
        pc = _located(state, pc)
        return None if code._watch.lines[pc] < 0 else code._watch.lines[pc] + code._shift
    pc -= 1
    while code._places[pc][0] < 0 and pc:
        pc -= 1
    return code._places[pc][0] + code._shift


def _located(state, pc):
    """In watched code, the instruction before ``pc``, or if that is in no
    line, the last one that ran and has one. Where several ways lead to such
    an instruction it stays in no line, which only shows with line events."""
    pc -= 1
    watch = state.code._watch
    lines = watch.lines
    if lines[pc] < 0 and state.view is not None:
        if state.view.is_nowhere and watch.events & 0x60:
            return pc
        pc = state.view.at
    while lines[pc] < 0 and pc:
        pc -= 1
    return pc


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
        # those of this kind, as the others are copies of what is running. The
        # frame of a generator keeps none.
        caller = view.caller = _state_below(state) if state.generator is None else None
        if caller is not None and caller.view is None:
            caller.view = _View()
        view.below = None
    if _NATIVE:
        _leave(state.record)
    else:
        _running.pop()
    state.record = 0


def _delegating(state):
    """The frame whose generator waits for that of ``state``, or None."""
    if state.generator is None or not waiting:
        return None
    generator = state.generator()
    if generator is None:
        return None
    outer = waiting.get(id(generator))
    if outer is not None and outer.value is generator:
        return outer
    if type(generator).__name__ == "async_generator":
        # The other one waits for what __anext__(), asend() and the like gave.
        for outer in list(waiting.values()):
            step = outer.value
            if type(step).__name__.startswith("async_generator_") and (
                    getattr(step, "_generator", None) is generator or outer.stack and outer.stack[-1] is generator):
                return outer
    return None


def _state_below(state):
    if _NATIVE:
        return _below(state.record)
    place = len(_running) - 1
    while _running[place] is not state:
        place -= 1
    return _running[place - 1] if place else None


def _back(state):
    outer = _delegating(state)
    entered = state
    if not state.record:
        if state.value is not None:
            # A frame that waits runs when the one that it waits for does.
            for entered in running():
                inner = entered
                while inner is not None and inner is not state:
                    inner = _delegating(inner)
                if inner is not None:
                    break
            else:
                entered = None
        if state.value is None or entered is None:
            caller = state.view.caller
            return None if caller is None else shown(caller)
    return _beneath(entered) if outer is None else shown(outer)


def _beneath(state):
    """What called the running ``state``, or the frames that wait for it."""
    if _NATIVE:
        # The runtime copies a frame of compiled code: a debugger that walks
        # there again has to meet the same object.
        found = view(state).below
        if found is None:
            found = state.view.below = _caller(state.record)
        return found
    below = _state_below(state)
    if below is not None:
        return shown(below)
    found = sys._getframe(1)
    while found.f_globals["__name__"] in ("_pcc_eval", "_pcc_frames"):
        found = found.f_back
    return found


def running():
    """The evaluator's frames that run in this thread, the innermost first."""
    if not _NATIVE:
        return _running[::-1]
    found = []
    state = _outer(0)
    while state is not None:
        found.append(state)
        state = _outer(state.record)
    return found


def active():
    """The innermost running frame, or None if that is one of compiled code."""
    if _NATIVE:
        return _active()
    return _running[-1] if _running else None


def at(depth):
    """sys._getframe(depth) for the code that called the evaluator."""
    if _NATIVE and not waiting:
        return sys._getframe(depth)
    found = sys._getframe(0) if _NATIVE else shown(_running[-1])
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
    def f_generator(self):
        generator = self._state.generator
        return None if generator is None else generator()

    @property
    def f_globals(self):
        return self._state.global_names

    @property
    def f_builtins(self):
        return self._state.builtin_names

    @property
    def f_locals(self):
        state = self._state
        return FrameLocalsProxy(self) if state.local_names is None or hides(state) else state.local_names

    @property
    def f_lasti(self):
        state = self._state
        if state.pc and state.code._watch is not None:
            return 2 * _located(state, state.pc) + 2
        return 2 * state.pc

    @property
    def f_lineno(self):
        return line(self._state, self._state.pc)

    @f_lineno.setter
    def f_lineno(self, value):
        if type(value) is not int:
            raise ValueError("lineno must be an integer")
        try:
            import _pcc_watch
        except ImportError:
            raise ValueError("f_lineno can only be set in a trace function") from None
        _pcc_watch.jump(self._state, value)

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
        if value:
            try:
                import _pcc_watch
            except ImportError:
                return
            _pcc_watch.watch_opcodes(self._state.code)

    def clear(self, /):
        """Clear all references held by the frame."""
        state = self._state
        if state.record:
            raise RuntimeError("cannot clear an executing frame")
        if state.is_suspended:
            raise RuntimeError("cannot clear an suspended frame")
        state.fast = [_UNBOUND] * len(state.fast)
        state.stack = []
        state.view.more_locals = None

    def __repr__(self):
        code = self._state.code
        return ("<frame at " + hex(id(self)) + ", file " + repr(code.co_filename) + ", line "
                + str(self.f_lineno) + ", code " + code.co_name + ">")


def hides(state):
    """Whether a comprehension runs. It hides the other variables with the
    same names and, outside of a function, all of them."""
    pc = state.pc - 1
    for first, end, _ in state.code._comprehensions:
        if first <= pc < end:
            return True
    return False


def _places(state):
    """(name, slot, whether it holds a cell) of the variables; a later one
    hides one with the same name."""
    places = state.code._shown if state.local_names is None else ()
    if state.code._comprehensions and hides(state):
        pc = state.pc - 1
        inside = [shown for first, end, shown in state.code._comprehensions if first <= pc < end]
        while inside:
            places += inside.pop()      # the innermost comes first
    return places


def variables(state):
    """A dict of the variables of a function or a comprehension."""
    fast = state.fast
    found = {}
    for name, slot, is_cell in _places(state):
        value = fast[slot]
        if is_cell and value is not _UNBOUND:
            value = value[0]
        if value is not _UNBOUND:
            found[name] = value
        elif name in found:
            del found[name]
    if state.view is not None and state.view.more_locals is not None:
        found.update(state.view.more_locals)
    return found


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
            found = None
            for known, slot, is_cell in _places(self._state):
                if known == name:
                    found = slot, is_cell
            return found
        hash(name)
        return None

    def _value(self, place):
        value = self._state.fast[place[0]]
        return value[0] if place[1] and value is not _UNBOUND else value

    def _found(self):
        return variables(self._state)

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
