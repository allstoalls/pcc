"""sys.settrace, sys.setprofile and sys.monitoring for source that exec() runs.

Compiled code gives no events, and a program that never runs source cannot
set a function: NotImplementedError. The evaluator (_pcc_eval) gives them: each
code object knows which of its instructions somebody waits for, as their
numbers are negative, and the evaluator calls :func:`step` before it runs one.
So code that nobody watches runs as fast as before. An event goes to the tools
of sys.monitoring that asked for it, 0 to 5; 6 is the function of setprofile
and 7 that of settrace, which are different in each thread.

The offset of an instruction, as callbacks and f_lasti give it, is twice its
number, which begins at 1: at 0 a block starts. It says nothing about
CPython's bytecode, and here and there a branch ends in another line than
there. A compiled function counts as a C function, so a profiler sees the
calls of it that the source makes.
"""

from __future__ import annotations

import sys
from operator import index as _index
from types import (
    CellType as _CellType, FunctionType as _FunctionType, MethodType as _MethodType, ModuleType as _ModuleType,
    SimpleNamespace as _SimpleNamespace,
)

import _weakref
from _thread import _local, get_ident as _get_ident

from pcc.extern import c_int64, c_obj, c_str, c_void, extern

try:
    import _pcc_eval as _evaluator
    import _pcc_frames as _frames
except ImportError:
    _evaluator = _frames = None     # the program has no source to run

_publish_builtin: "extern" = extern("py_builtin_function_publish_in", (c_obj, c_str, c_str, c_str), c_obj)
_set_class_attribute: "extern" = extern("py_class_setattr_raw", (c_obj, c_str, c_obj), c_int64)
_add_class_method: "extern" = extern("py_class_add_method", (c_obj, c_str, c_obj), c_void)

# These stand for C code: none of them counts toward the recursion limit.
__pcc_recursion_counts__ = ()

_EVENTS = (
    "PY_START", "PY_RESUME", "PY_RETURN", "PY_YIELD", "CALL", "LINE", "INSTRUCTION", "JUMP", "BRANCH_LEFT",
    "BRANCH_RIGHT", "STOP_ITERATION", "RAISE", "EXCEPTION_HANDLED", "PY_UNWIND", "PY_THROW", "RERAISE",
    "C_RETURN", "C_RAISE", "BRANCH",
)
_PY_START = 0
_PY_RESUME = 1
_PY_RETURN = 2
_PY_YIELD = 3
_CALL = 4
_LINE = 5
_INSTRUCTION = 6
_JUMP = 7
_BRANCH_LEFT = 8
_BRANCH_RIGHT = 9
_STOP_ITERATION = 10
_RAISE = 11
_EXCEPTION_HANDLED = 12
_PY_UNWIND = 13
_PY_THROW = 14
_RERAISE = 15
_C_RETURN = 16
_C_RAISE = 17
_BRANCH = 18
_BOTH_BRANCHES = _BRANCH_LEFT, _BRANCH_RIGHT
_C_EVENTS = 1 << _C_RETURN | 1 << _C_RAISE
_BRANCHES = 1 << _BRANCH_LEFT | 1 << _BRANCH_RIGHT

_PROFILE = 6
_TRACE = 7
_PROFILE_EVENTS = (1 << _PY_START | 1 << _PY_RESUME | 1 << _PY_RETURN | 1 << _PY_YIELD | 1 << _CALL
                   | 1 << _PY_UNWIND | 1 << _PY_THROW)
_TRACE_EVENTS = (1 << _PY_START | 1 << _PY_RESUME | 1 << _PY_RETURN | 1 << _PY_YIELD | 1 << _RAISE
                 | 1 << _LINE | 1 << _JUMP | 1 << _PY_UNWIND | 1 << _PY_THROW | 1 << _STOP_ITERATION)
_LEGACY = {
    _PY_START: "call", _PY_RESUME: "call", _PY_THROW: "call", _PY_RETURN: "return", _PY_YIELD: "return",
    _PY_UNWIND: "return", _LINE: "line", _JUMP: "line", _RAISE: "exception", _STOP_ITERATION: "exception",
    _INSTRUCTION: "opcode", _CALL: "c_call", _C_RETURN: "c_return", _C_RAISE: "c_exception",
}

DISABLE = object()
MISSING = object()

# Operations of _pcc_compile.
_CALLS = (8, 26, 41, 59, 80, 81, 87, 92, 93)
_JUMPS = (11, 12, 31, 32, 42)       # they look at the value on the stack


def __build_class__(function, name, /, *bases, metaclass=None, **keywords):
    """What the events of a class statement show as the function."""
    raise NotImplementedError("__build_class__")


_publish_builtin(__build_class__, "builtins", "__build_class__", "__build_class__")


class async_generator_wrapped_value:
    """What the event of a yield in an asynchronous generator shows."""

    __module__ = "builtins"


class _Thread:
    """What a thread has: its two functions, and the depth and the event of
    the callbacks that run."""

    def __init__(self):
        self.trace = _all_threads[1]
        self.profile = _all_threads[0]
        self.busy = 0
        self.event = -1


class _Watch:
    """What a code object keeps for this module."""

    def __init__(self, code):
        self.version = -1               # of the events, when they were set up
        self.restart = 0
        self.own = [0] * 8              # events that only this code gives
        self.own_versions = [0] * 8
        self.events = 0                 # all that some tool wants
        self.tools = [0] * 18           # who wants each event
        self.disabled = {}              # (event, instruction) -> who does not
        self.lines = code._lines()
        self.starts = _line_starts(code, self.lines)
        self.nowhere = [pc for pc in range(len(self.lines)) if self.lines[pc] < 0]
        self.unknown = _unknown_lines(code, self.nowhere)
        self.jumps = _jumps(code)


_current = _local()
_threads = {}                           # a weak reference to the _Thread of each
_all_threads = [None, None]             # see set_in_all_threads()
_wanted = [0] * 8                       # the events of each tool
_names = {}
_callbacks = {}
_branch_tools = set()                   # those with a callback for BRANCH
_state = [0, 0]                         # the version of the events, the last restart
_tool_versions = [0] * 8


def _here():
    try:
        return _current.thread
    except AttributeError:
        found = _current.thread = _Thread()
        _threads[_get_ident()] = _weakref.ref(found)
        return found


def _is_used(tool):
    for ident in list(_threads):
        thread = _threads[ident]()
        if thread is None:
            _threads.pop(ident, None)       # that thread ended
        elif (thread.trace if tool == _TRACE else thread.profile) is not None:
            return True
    return False


# ------------------------------------------------------------ which instructions


def _setup(code):
    """Bring the instructions of ``code`` up to date."""
    watch = code._watch
    if watch is None:
        watch = code._watch = _Watch(code)
    watch.version = _state[0]
    if watch.restart != _state[1]:
        watch.restart = _state[1]
        watch.disabled = {}
    tools = [0] * 18
    events = 0
    for tool in range(8):
        if watch.own_versions[tool] != _tool_versions[tool]:
            watch.own_versions[tool] = _tool_versions[tool]
            watch.own[tool] = 0
        wanted = _wanted[tool]
        if wanted or tool != _TRACE:
            wanted |= watch.own[tool]
        if wanted & 1 << _CALL:
            wanted |= _C_EVENTS
        events |= wanted
        for event in range(18):
            if wanted >> event & 1:
                tools[event] |= 1 << tool
    watch.events = events
    watch.tools = tools
    for key in list(watch.disabled):
        watch.disabled[key] &= tools[key[0]]
    code._version = -1 if events else _state[0]
    ops = code._ops
    marked = _marked(code, watch, events) if events else set()
    for pc in range(len(ops)):
        ops[pc] = -abs(ops[pc]) if pc in marked else abs(ops[pc])


def _marked(code, watch, events):
    """The instructions at which one of ``events`` may come."""
    ops = code._ops
    count = len(ops)
    if events & 1 << _INSTRUCTION:
        return set(range(count))
    found = set(watch.nowhere)
    if events & 1 << _LINE:
        found.update(watch.starts)
    if events & (1 << _JUMP | 1 << _CALL):
        found.update(code._loops)
    if events & 1 << _JUMP:
        found.update(watch.jumps)
    for pc in range(count):
        op = abs(ops[pc])
        if op in _CALLS:
            if events & 1 << _CALL:
                found.add(pc)
                found.add(pc + 1)
        elif op == 18:
            if events & 1 << _PY_RETURN:
                found.add(pc)
        elif op == 36:
            if events & 1 << _PY_YIELD:
                found.add(pc)
        elif op == 14:
            if events & (_BRANCHES | 1 << _STOP_ITERATION | 1 << _RAISE):
                found.add(pc)
        elif op == 39:
            if events & 1 << _RERAISE:
                found.add(pc)
        elif op == 43:
            if events & (1 << _RERAISE | 1 << _BRANCH_RIGHT):
                found.add(pc)
        elif op == 35:
            if events & 1 << _BRANCH_LEFT and pc > 1 and abs(ops[pc - 2]) == 91:
                found.add(pc)       # an async for loop got an item
        elif op in _JUMPS:
            if events & _BRANCHES:
                found.add(pc)
    return found


def _line_starts(code, lines):
    """The instructions that may begin a line: those with another line than
    the one before, and those that a jump or an error leads to."""
    ops = code._ops
    args = code._args
    found = set()
    current = -1
    for pc in range(len(ops)):
        line = lines[pc]
        if abs(ops[pc]) != 43:
            if line != current and line >= 0:
                found.add(pc)
            current = line
    for pc in range(len(ops)):
        op = abs(ops[pc])
        if (op in _JUMPS or op == 13 or op == 34 or op == 44) and args[pc] < len(ops):
            target = args[pc]
            if abs(ops[target]) != 43 and lines[target] >= 0:
                found.add(target)
    return found


def _unknown_lines(code, nowhere):
    """The instructions in no line that several ones lead to, so that the next
    one with a line begins it again. If such a block ends with a jump or a
    return, CPython has a copy of it for each way that leads there; for a jump
    forward, only for a jump without a condition, and the value is true."""
    ops = code._ops
    args = code._args
    sources = {}
    for pc in range(len(ops)):
        op = abs(ops[pc])
        if op in _JUMPS or op == 13 or op == 14:
            sources.setdefault(args[pc], []).append(op)
    found = {}
    known = set(nowhere)
    for pc in nowhere:
        if pc not in sources:
            continue
        end = pc
        is_empty = True
        ways = len([source for source in sources[pc] if source in _JUMPS])
        if pc and abs(ops[pc - 1]) not in (13, 18, 39, 69):
            ways += 1
        while True:
            op = abs(ops[end])
            if op == 18 or op == 69 or op == 39 or (op == 13 and args[end] <= end):
                break
            if op == 13:
                if ways > 1:
                    for place in range(pc, end + 1):
                        found[place] = True
                break
            if op != 35:
                is_empty = False        # POP_BLOCK does nothing in CPython
            end += 1
            if end not in known or end in sources:
                if is_empty:
                    break
                is_copied = _is_short_exit(ops, sources, pc, end)
                if not is_copied or ways > 1:
                    for place in range(pc, end):
                        found[place] = is_copied
                break
    return found


def _is_short_exit(ops, sources, pc, end):
    """Whether the block that begins at ``pc`` leaves the code after at most
    four instructions of CPython, where a call takes one more."""
    count = 0
    for place in range(pc, min(pc + 4, len(ops))):
        if place >= end and place in sources:
            return False
        op = abs(ops[place])
        count += 2 if op in _CALLS else 1
        if op in (18, 39, 69):
            return count <= 4
    return False


def _jumps(code):
    """The instructions that are a jump in CPython, and where each leads.

    CPython has the handlers after all the rest, so that the statement before
    does not jump over them and the handler of a with statement jumps back.
    A short end of the code is copied to where a jump would lead to it."""
    ops = code._ops
    args = code._args
    handlers = {args[pc] for pc in range(len(ops)) if abs(ops[pc]) == 34 or abs(ops[pc]) == 44}
    found = {}
    for pc in range(len(ops)):
        op = abs(ops[pc])
        if op == 13:
            if pc + 1 in handlers and abs(ops[pc - 1]) == 35:
                continue
            target = args[pc]
        elif op == 40 and pc > 3 and abs(ops[pc - 1]) == 16 and abs(ops[pc - 2]) == 39 and args[pc - 2] == 2:
            target = pc + 2
        else:
            continue
        target = code._landing(target)
        if not _is_short_exit(ops, (), target, 0):
            found[pc] = 2 * target + 2
    return found


def _changed():
    """The events are others now: set up the code that runs in this thread;
    the rest follows when it starts."""
    _state[0] += 1
    _evaluator.watched(_state[0])
    for frame in _frames.running():
        _setup(frame.code)


# ------------------------------------------------------------ giving events


def _give(frame, event, pc, *args):
    """Tell the tools that want ``event`` about it."""
    here = _here()
    if here.busy:
        return
    code = frame.code
    watch = code._watch
    tools = watch.tools[event] & ~watch.disabled.get((event, pc), 0)
    tool = 7
    while tools:
        if tools >> tool & 1:
            tools &= ~(1 << tool)
            if tool >= _PROFILE:
                _give_legacy(here, frame, tool, event, pc, args)
            else:
                _give_tool(here, code, watch, tool, event, pc, args)
        tool -= 1


def _give_tool(here, code, watch, tool, event, pc, args):
    callback = _callbacks.get((tool, event))
    if callback is None:
        return
    if event == _CALL or event >= _C_RETURN:
        called = args[0]
        if type(called) is type([].append) and type(called.__self__) is not _ModuleType:
            # CPython calls the descriptor.
            method = getattr(type(called.__self__), called.__name__, None)
            if method is None or type(method) is type(called):
                method = called
            args = method, called.__self__
    before = here.event
    here.busy += 1
    here.event = event
    try:
        if event == _LINE:
            result = callback(code, args[0])
        else:
            result = callback(code, 2 * pc + 2 if event else 0, *args)
    finally:
        here.busy -= 1
        here.event = before
    if result is DISABLE:
        if event == _C_RETURN or event == _C_RAISE:
            del _callbacks[tool, event]
            raise ValueError("Cannot disable " + _EVENTS[event] + " events. Callback removed.")
        if event > _STOP_ITERATION:
            watch.tools[event] &= ~(1 << tool)
        else:
            events = _BOTH_BRANCHES if tool in _branch_tools and event in _BOTH_BRANCHES else (event,)
            for event in events:
                watch.disabled[event, pc] = watch.disabled.get((event, pc), 0) | 1 << tool


def _give_legacy(here, frame, tool, event, pc, args):
    view = frame.view
    arg = None
    if event == _PY_RETURN or event == _PY_YIELD:
        arg = args[0]
    if tool == _PROFILE:
        function = here.profile
        if event >= _C_RETURN or event == _CALL:
            arg = args[0]
            if type(arg) is type(list.append):
                arg = bound(arg, args[1])
            if not _is_c_function(arg):
                return
    else:
        function = here.trace
        if function is None:
            return
        if event == _RAISE or event == _STOP_ITERATION:
            arg = type(args[0]), args[0], args[0].__traceback__
        elif event == _INSTRUCTION:
            if not view.trace_opcodes:
                return
        elif event == _JUMP:
            # A line that jumps back to itself.
            target = frame.code._args[pc] if abs(frame.code._ops[pc]) == 13 else args[0] // 2 - 1
            if target > pc or not view.trace_lines:
                return
            lines = frame.code._watch.lines
            line = lines[pc]
            if lines[target] != (lines[view.at] if line < 0 else line):
                return
        elif event == _LINE:
            if not view.trace_lines:
                return
        elif view.trace_opcodes:
            watch_opcodes(frame.code)
        if _LEGACY[event] != "call":
            function = view.trace
    if function is None:
        return
    before = here.event
    here.busy += 1
    here.event = event
    try:
        result = function(_frames.shown(frame), _LEGACY[event], arg)
    except BaseException:
        if tool == _TRACE:
            settrace(None)
            view.trace = None
        else:
            setprofile(None)
        raise
    finally:
        here.busy -= 1
        here.event = before
    if tool == _TRACE and result is not None:
        view.trace = result


_NATIVE = sys.implementation.name == "pcc"


def bound(method, first):
    """The method of a builtin type as called with ``first``, or None."""
    if first is MISSING:
        return None
    try:
        return method.__get__(first)
    except TypeError:
        return None


def _is_function(value):
    """Whether it is a function of source that exec() runs. The compiled ones
    count as C functions, as they have no events of their own."""
    return isinstance(value, _FunctionType) and (not _NATIVE or type(value.__code__) is _evaluator._Code)


def _is_c_function(value):
    return isinstance(value, (type(len), type([].append))) or (
        _NATIVE and isinstance(value, _FunctionType) and not _is_function(value))



# ------------------------------------------------------------ what the evaluator calls


def begin(frame, event, error=None):
    """``frame`` starts (0), goes on (1) or gets ``error`` (14)."""
    code = frame.code
    if code._watch is None or code._watch.version != _state[0]:
        _setup(code)
    view = _frames.view(frame)
    if event == _PY_RESUME and not view.is_resumed:
        return      # it goes on after what it waited for or in a handler
    view.is_resumed = False
    view.is_thrown = event == _PY_THROW
    if code._watch.events >> event & 1:
        pc = max(frame.pc - 1, 0)
        if event == _PY_THROW:
            _give(frame, event, pc, error)
        else:
            _give(frame, event, pc)


def step(frame, pc):
    """What comes before instruction ``pc``. The result is the operation to
    run, or 0 if that was done; then the next is ``frame.view.next``."""
    code = frame.code
    watch = code._watch
    events = watch.events
    view = _frames.view(frame)
    before = frame.pc - 1
    if view.called is not None:
        called = view.called
        view.called = None
        _give(frame, _C_RETURN, before, *called)
    frame.pc = pc + 1
    if view.leaves:
        # A debugger jumped out of a handler. This operation ends it.
        view.leaves -= 1
        frame.pc = pc
        return 40
    lines = watch.lines
    line = lines[pc]
    if before >= 0 and before != view.handler and lines[before] >= 0:
        view.at = before
    view.handler = -1
    if line < 0:
        if pc in watch.unknown and (pc - 1 == before or not watch.unknown[pc] or abs(code._ops[before]) != 13):
            view.is_moved = True
            if not watch.unknown[pc]:
                view.is_nowhere = True
    else:
        view.is_nowhere = False
        # Instructions in no line are like the one that ran before them.
        if (view.is_moved or before < 0 or abs(code._ops[before]) == 36 or line != lines[view.at]) and (
                pc in watch.starts and events & 1 << _LINE):
            view.is_moved = False
            _give(frame, _LINE, pc, line + code._shift)
            if frame.pc != pc + 1:
                view.next = frame.pc - 1
                return 0
        view.is_moved = False
    if events & 1 << _INSTRUCTION:
        _give(frame, _INSTRUCTION, pc)
    op = abs(code._ops[pc])
    stack = frame.stack
    if op == 18:
        if events & 1 << _PY_RETURN:
            value = stack[-1]
            if code._args[pc]:
                # A class body returns two cells to the evaluator.
                value = None if value[0] is None else _CellType()
            _give(frame, _PY_RETURN, pc, value)
    elif op == 36:
        if events & 1 << _PY_YIELD:
            _give(frame, _PY_YIELD, pc, stack[-1] if not code._flags & 0x200 else async_generator_wrapped_value())
            if frame.pc != pc + 1:
                view.next = frame.pc - 1
                return 0
    elif op == 14:
        if events & (_BRANCHES | 1 << _STOP_ITERATION | 1 << _RAISE):
            _iterate(frame, view, pc)
            return 0
    elif op == 13:
        if events & 1 << _JUMP and pc in watch.jumps:
            _give(frame, _JUMP, pc, watch.jumps[pc])
            if frame.pc != pc + 1:
                view.next = frame.pc - 1
                return 0
    elif op == 40:
        if events & 1 << _JUMP and pc in watch.jumps:
            _give(frame, _JUMP, pc + 1, watch.jumps[pc])
    elif op == 39:
        _give(frame, _RERAISE, pc, frame.handled[-1])
    elif op == 43:
        if isinstance(stack[-1], StopAsyncIteration):
            start = pc
            while abs(code._ops[start]) != 34 or code._args[start] != pc:
                start -= 1
            _give(frame, _BRANCH_RIGHT, start + 3, 2 * pc + 4)
        else:
            _give(frame, _RERAISE, pc, stack[-1])
    elif op == 35:
        if events & 1 << _BRANCH_LEFT and pc > 1 and abs(code._ops[pc - 2]) == 91:
            _give(frame, _BRANCH_LEFT, pc, 2 * pc + 4)
    elif op in _JUMPS:
        if events & _BRANCHES:
            _branch(frame, view, pc, op)
            return 0
    elif op in _CALLS:
        if pc in code._loops and _consume(frame, view, pc):
            return 0
        if events & 1 << _CALL:
            _call(frame, view, pc, op)
    return op


def _consume(frame, view, pc):
    """``all(x for ...)`` and the like. CPython compiles a loop for them, so
    there is no call of the function, but a jump after each item."""
    stack = frame.stack
    generator = stack[-1]
    called = stack[-2]
    if called is not all and called is not any and called is not tuple and called is not list and called is not set:
        return False
    found = set() if called is set else []
    for item in generator:
        if called is all or called is any:
            if bool(item) != (called is all):
                found = None
                break
        elif called is set:
            found.add(item)
        else:
            found.append(item)
        _give(frame, _JUMP, pc, 2 * pc + 2)
    if called is all or called is any:
        found = (found is None) != (called is all)
    elif called is tuple:
        found = tuple(found)
    stack.pop()
    stack[-1] = found
    view.next = pc + 1
    return True


def _iterate(frame, view, pc):
    """The next item of a for loop, or its end."""
    stack = frame.stack
    iterator = stack[-1]
    target = frame.code._args[pc]
    kind = type(iterator)
    try:
        value = next(iterator)
    except StopIteration as error:
        if _is_generator(iterator):
            if error.value is not None:
                _give(frame, _RAISE, pc, error.with_traceback(None))
        elif _is_function(getattr(kind, "__next__", None)):
            _give(frame, _RAISE, pc, error)
        stack.pop()
        view.next = target
        _give(frame, _BRANCH_RIGHT, pc, 2 * frame.code._landing(target) + 2)
    else:
        stack.append(value)
        view.next = pc + 1
        _give(frame, _BRANCH_LEFT, pc, 2 * pc + 4)
    if frame.pc != pc + 1:
        view.next = frame.pc - 1


def _is_generator(value):
    return type(value).__name__ == "generator" and type(value).__module__ == "builtins"


def _branch(frame, view, pc, op):
    stack = frame.stack
    if op == 42:
        jumps = stack.pop() is None
    elif op == 11 or op == 12:
        jumps = not stack.pop()
        if op == 12:
            jumps = not jumps
    else:
        jumps = bool(stack[-1]) == (op == 32)
        if not jumps:
            stack.pop()
    target = frame.code._args[pc]
    view.next = target if jumps else pc + 1
    if target in frame.code._repeats:
        jumps = not jumps           # CPython's jump leads to the element
    _give(frame, _BRANCH_RIGHT if jumps else _BRANCH_LEFT, pc, 2 * frame.code._landing(view.next) + 2)
    if frame.pc != pc + 1:
        view.next = frame.pc - 1


def _call(frame, view, pc, op):
    stack = frame.stack
    count = frame.code._args[pc]
    first = MISSING
    if op == 87:
        called = frame.builtin_names.get("__build_class__", __build_class__)
        place, name = frame.code._data[count]
        first = _evaluator._body_function(frame, frame.code._consts[place], stack[-3])
    elif op == 80 or op == 92:
        first = stack[-1]
        name = "__enter__" if op == 80 else "__aenter__"
        called = _evaluator._special(first, name)
        if called is None or not hasattr(type(first), "__exit__" if op == 80 else "__aexit__"):
            return
    elif op == 81 or op == 93:
        called = stack[-1]
    elif op == 59:
        called = stack[-3]
        for first in stack[-2]:
            break
    else:
        if op == 26:
            count, names = frame.code._data[count]
            count += len(names)
        called = stack[-1 - count]
        if count:
            first = stack[-count]
    if type(called) is _MethodType:
        first = called.__self__
        called = called.__func__
    if not _is_function(called):
        view.called = called, first
    _give(frame, _CALL, pc, called, first)


def raised(frame, error, is_new):
    """``error`` arrives in ``frame``; ``is_new`` is false for a bare raise."""
    view = _frames.view(frame)
    pc = max(frame.pc - 1, 0)
    lines = frame.code._watch.lines
    if lines[pc] >= 0:
        view.at = pc
    if view.called is not None:
        called = view.called
        view.called = None
        _give(frame, _C_RAISE, pc, *called)
    code = frame.code
    op = abs(code._ops[pc])
    _give(frame, _RAISE if is_new else _RERAISE, pc, error)
    if view.is_thrown and (op == 37 or op == 38):
        _give(frame, _LINE, pc, lines[view.at] + code._shift)
    for first, end, _ in code._comprehensions:
        if first <= pc < end:
            if frame.blocks and first <= frame.blocks[-1][0] < end:
                break       # the end of an async for loop
            # In CPython the variables get their former values back here.
            frame.pc = end + 1
            view.at = end
            _give(frame, _LINE, end, lines[end] + code._shift)
    view.raised = frame.pc


def left(frame, error):
    """``error`` leaves a handler, or a generator. In CPython another handler
    ends the first one and raises the error again."""
    pc = max(frame.pc - 1, 0)
    op = abs(frame.code._ops[pc])
    if op == 39 and frame.code._args[pc] == 1:
        _restore(frame, _frames.view(frame))
    elif op != 43:
        _give(frame, _EXCEPTION_HANDLED, pc, error)
        _give(frame, _RERAISE, pc, error)


def _restore(frame, view):
    """At the end of some handlers the error is again where it was before."""
    pc = max(frame.pc - 1, 0)
    if abs(frame.code._ops[pc]) == 39 and frame.code._args[pc]:
        frame.pc = view.raised
        if frame.code._watch.lines[frame.pc - 1] >= 0:
            view.at = frame.pc - 1


def handled(frame, error, target):
    """``error`` leads to the instruction ``target``."""
    view = _frames.view(frame)
    _restore(frame, view)
    # The handlers of a with statement and an async for loop are in its line.
    view.is_moved = view.is_nowhere = view.is_thrown or abs(frame.code._ops[target]) not in (43, 82, 94)
    view.is_thrown = False
    view.raised = frame.pc
    view.handler = target - 1
    _give(frame, _EXCEPTION_HANDLED, target, error)


def unwound(frame, error):
    view = _frames.view(frame)
    _restore(frame, view)
    pc = max(frame.pc - 1, 0)
    if abs(frame.code._ops[pc]) == 69 and frame.code._args[pc] == 3:
        view.is_nowhere = True      # what an except* statement left
    if frame.code._flags & 0x2a0:
        left(frame, error)
    frame.stack.clear()
    _give(frame, _PY_UNWIND, pc, error)


def delegated(frame, inner):
    """``yield from`` and ``await`` of watched code: the frame that waits
    stops and goes on with the generator ``inner``."""
    send = getattr(inner, "send", None)
    view = _frames.view(frame)
    result = None
    error = None
    while True:
        frame.is_suspended = False
        _frames.enter(frame)
        try:
            if error is not None:
                view.is_thrown = True
                result = _thrown(inner, error)
                view.is_thrown = False
                error = None
            else:
                begin(frame, _PY_RESUME)
                if send is not None:
                    result = send(result)
                else:
                    result = next(inner) if result is None else inner.send(result)
                _give(frame, _PY_YIELD, frame.pc - 1, result)
        except StopIteration as end:
            if error is not None:
                begin(frame, _PY_THROW, end)
                _give(frame, _RAISE, frame.pc - 1, end)
                _give(frame, _LINE, frame.pc - 1, _frames.line(frame, frame.pc))
                view.is_thrown = False
            elif type(inner).__name__ in ("generator", "coroutine"):
                _give(frame, _STOP_ITERATION, frame.pc - 1, end.with_traceback(None))
            return end.value
        finally:
            frame.is_suspended = True
            _frames.leave(frame)
        try:
            result = yield result
        except BaseException as thrown:
            error = thrown
        view.is_resumed = True


def _thrown(inner, error):
    if isinstance(error, GeneratorExit):
        close = getattr(inner, "close", None)
        if close is not None:
            close()
        raise error
    throw = getattr(inner, "throw", None)
    if throw is None:
        raise error
    return throw(error)


# ------------------------------------------------------------ settrace and setprofile


def _needs_evaluator(name):
    if _evaluator is None:
        raise NotImplementedError(name + ": compiled code has no events")


def _set_legacy(tool, events):
    wanted = events if _is_used(tool) else 0
    if _wanted[tool] != wanted:
        _wanted[tool] = wanted
        _changed()


def settrace(function):
    if function is not None:
        _needs_evaluator("sys.settrace")
    elif _evaluator is None:
        return
    here = _here()
    here.trace = function
    _set_legacy(_TRACE, _TRACE_EVENTS)


def gettrace():
    return _here().trace


def watch_opcodes(code):
    """Some frame of ``code`` has f_trace_opcodes set."""
    _set_own(code, _TRACE, 1 << _INSTRUCTION)


def jump(frame, line):
    """Set ``f_lineno``."""
    import _pcc_jumps

    _pcc_jumps.jump(frame, line, _here().event)


def setprofile(function):
    if function is not None:
        _needs_evaluator("sys.setprofile")
    elif _evaluator is None:
        return
    here = _here()
    here.profile = function
    _set_legacy(_PROFILE, _PROFILE_EVENTS)


def getprofile():
    return _here().profile


def set_in_all_threads(function, is_trace):
    """What threading.settrace_all_threads() does for the threads that run. A
    thread that did not ask for events before gets the function when it does."""
    if function is not None:
        _needs_evaluator("threading.settrace_all_threads" if is_trace else "threading.setprofile_all_threads")
    elif _evaluator is None:
        return
    _all_threads[1 if is_trace else 0] = function
    _here()
    for reference in list(_threads.values()):
        thread = reference()
        if thread is not None:
            if is_trace:
                thread.trace = function
            else:
                thread.profile = function
    _set_legacy(_TRACE if is_trace else _PROFILE, _TRACE_EVENTS if is_trace else _PROFILE_EVENTS)


def call_tracing(func, args, /):
    """Call func(*args), while tracing is enabled.

    The tracing state is saved, and restored afterwards.  This is intended
    to be called from a debugger from a checkpoint, to recursively debug
    some other code."""
    if type(args) is not tuple:
        raise TypeError("call_tracing() argument 2 must be tuple, not " + type(args).__name__)
    here = _here()
    busy = here.busy
    here.busy = 0
    try:
        return func(*args)
    finally:
        here.busy = busy


_publish_builtin(call_tracing, "sys", "call_tracing", "sys.call_tracing")


def _set_own(code, tool, events):
    watch = code._watch
    if watch is None:
        watch = code._watch = _Watch(code)
    if watch.own_versions[tool] == _tool_versions[tool] and watch.own[tool] == events:
        return
    watch.own_versions[tool] = _tool_versions[tool]
    watch.own[tool] = events
    if not _state[0]:
        _changed()
    _setup(code)


# ------------------------------------------------------------ sys.monitoring

monitoring = _ModuleType("sys.monitoring")
monitoring.events = _SimpleNamespace(**{name: 1 << index for index, name in enumerate(_EVENTS)}, NO_EVENTS=0)
monitoring.DISABLE = DISABLE
monitoring.MISSING = MISSING
monitoring.DEBUGGER_ID = 0
monitoring.COVERAGE_ID = 1
monitoring.PROFILER_ID = 2
monitoring.OPTIMIZER_ID = 5


def _tool(tool_id):
    tool_id = _index(tool_id)
    if not 0 <= tool_id <= 5:
        raise ValueError("invalid tool " + str(tool_id) + " (must be between 0 and 5)")
    return tool_id


def _used(tool):
    if tool not in _names:
        raise ValueError("tool " + str(tool) + " is not in use")
    return tool


def _event_set(events):
    if events & _C_EVENTS and not events & 1 << _CALL:
        raise ValueError("cannot set C_RETURN or C_RAISE events independently")
    events &= ~_C_EVENTS
    if events & 1 << _BRANCH:
        events = events & ~(1 << _BRANCH) | _BRANCHES
    return events


def use_tool_id(tool_id, name, /):
    tool = _tool(tool_id)
    if not isinstance(name, str):
        raise ValueError("tool name must be a str")
    if tool in _names:
        raise ValueError("tool " + str(tool) + " is already in use")
    _names[tool] = name


def clear_tool_id(tool_id, /):
    tool = _tool(tool_id)
    if tool in _names:
        for event in range(len(_EVENTS)):
            _callbacks.pop((tool, event), None)
        _wanted[tool] = 0
        _tool_versions[tool] += 1
        if _evaluator is not None:
            _changed()


def free_tool_id(tool_id, /):
    clear_tool_id(tool_id)
    _names.pop(_tool(tool_id), None)


def get_tool(tool_id, /):
    return _names.get(_tool(tool_id))


def register_callback(tool_id, event, func, /):
    tool = _tool(tool_id)
    event = _index(event)
    if event.bit_count() != 1:
        raise ValueError("The callback can only be set for one event at a time")
    number = event.bit_length() - 1
    if event < 0 or number >= len(_EVENTS):
        raise ValueError("invalid event " + str(event))
    numbers = (number,)
    if number == _BRANCH:
        numbers = _BOTH_BRANCHES
        _branch_tools.add(tool)
    elif number in _BOTH_BRANCHES:
        _branch_tools.discard(tool)
    previous = None
    for number in numbers:
        previous = _callbacks.pop((tool, number), None)
        if func is not None:
            _callbacks[tool, number] = func
    return previous


def get_events(tool_id, /):
    return _wanted[_tool(tool_id)]


def set_events(tool_id, event_set, /):
    tool = _tool(tool_id)
    if event_set < 0 or event_set >= 1 << len(_EVENTS):
        raise ValueError("invalid event set 0x" + hex(event_set & 0xffffffff)[2:])
    events = _event_set(event_set)
    _used(tool)
    if events:
        _needs_evaluator("sys.monitoring")
    if _wanted[tool] != events:
        _wanted[tool] = events
        _changed()


def get_local_events(tool_id, code, /):
    _check_code(code)
    tool = _tool(tool_id)
    watch = getattr(code, "_watch", None)
    if watch is None or watch.own_versions[tool] != _tool_versions[tool]:
        return 0
    return watch.own[tool]


def set_local_events(tool_id, code, event_set, /):
    _check_code(code)
    tool = _tool(tool_id)
    events = _event_set(event_set)
    if events < 0 or events >= 1 << _C_RETURN:
        raise ValueError("invalid local event set 0x" + hex(events & 0xffffffff)[2:])
    _used(tool)
    if not hasattr(code, "_watch"):
        if events:
            raise NotImplementedError("sys.monitoring: compiled code has no events")
        return
    _set_own(code, tool, events)


def _check_code(code):
    if type(code).__name__ != "code":
        raise TypeError("code must be a code object")


def restart_events():
    _state[1] += 1
    if _evaluator is not None:
        _changed()


def _all_events():
    found = {}
    for event in range(_C_RETURN):
        tools = 0
        for tool in range(8):
            tools |= (_wanted[tool] >> event & 1) << tool
        if tools:
            found[_EVENTS[event]] = tools
    return found


_publish_builtin(clear_tool_id, "sys.monitoring", "clear_tool_id", "sys.monitoring.clear_tool_id")
_publish_builtin(free_tool_id, "sys.monitoring", "free_tool_id", "sys.monitoring.free_tool_id")
_publish_builtin(get_events, "sys.monitoring", "get_events", "sys.monitoring.get_events")
_publish_builtin(get_local_events, "sys.monitoring", "get_local_events", "sys.monitoring.get_local_events")
_publish_builtin(get_tool, "sys.monitoring", "get_tool", "sys.monitoring.get_tool")
_publish_builtin(register_callback, "sys.monitoring", "register_callback", "sys.monitoring.register_callback")
_publish_builtin(restart_events, "sys.monitoring", "restart_events", "sys.monitoring.restart_events")
_publish_builtin(set_events, "sys.monitoring", "set_events", "sys.monitoring.set_events")
_publish_builtin(set_local_events, "sys.monitoring", "set_local_events", "sys.monitoring.set_local_events")
_publish_builtin(use_tool_id, "sys.monitoring", "use_tool_id", "sys.monitoring.use_tool_id")
_publish_builtin(_all_events, "sys.monitoring", "_all_events", "sys.monitoring._all_events")
for _function in (clear_tool_id, free_tool_id, get_events, get_local_events, get_tool, register_callback,
                  restart_events, set_events, set_local_events, use_tool_id, _all_events):
    setattr(monitoring, _function.__name__, _function)
del _function


# ------------------------------------------------- frames of compiled code

class _CompiledFrame:
    """What a debugger sets in every frame that it walks over. In a frame of
    compiled code it does nothing, as that gives no events."""

    @property
    def f_trace(self):
        return getattr(self, "_f_trace", None)

    @f_trace.setter
    def f_trace(self, value):
        self._f_trace = value

    @f_trace.deleter
    def f_trace(self):
        self._f_trace = None

    @property
    def f_trace_lines(self):
        return getattr(self, "_f_trace_lines", True)

    @f_trace_lines.setter
    def f_trace_lines(self, value):
        self._f_trace_lines = value

    @property
    def f_trace_opcodes(self):
        return getattr(self, "_f_trace_opcodes", False)

    @f_trace_opcodes.setter
    def f_trace_opcodes(self, value):
        self._f_trace_opcodes = value


if _NATIVE and _frames is not None:
    _set_class_attribute(_frames._FrameType, "f_trace", _CompiledFrame.f_trace)
    _add_class_method(_frames._FrameType, "f_trace", _CompiledFrame.f_trace)
    _set_class_attribute(_frames._FrameType, "f_trace_lines", _CompiledFrame.f_trace_lines)
    _add_class_method(_frames._FrameType, "f_trace_lines", _CompiledFrame.f_trace_lines)
    _set_class_attribute(_frames._FrameType, "f_trace_opcodes", _CompiledFrame.f_trace_opcodes)
    _add_class_method(_frames._FrameType, "f_trace_opcodes", _CompiledFrame.f_trace_opcodes)
