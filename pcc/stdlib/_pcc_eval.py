"""The builtins ``compile``, ``eval`` and ``exec`` of a compiled program.

A native program holds no bytecode interpreter. Source text that only exists
at run time is parsed here into an ``ast`` tree (:mod:`_ast_parser`), compiled
into instruction lists (:mod:`_pcc_symbols`, :mod:`_pcc_compile`) and run by
the small stack machine of this module. A code object keeps its instructions,
so running it again does not parse again. Compiled extensions reach the same
code through Py_CompileString and PyEval_EvalCode.

The compile, eval and exec wrappers call ``run_compile``, ``run_eval`` and
``run_exec`` with the builtins' arguments. ``run_source_file`` runs a module's
source file for a source loader's ``exec_module``. Names resolve as in
CPython: the source is module-level code, whose names are looked up in
``locals``, then ``globals``, then ``__builtins__``; a function, lambda or
generator expression in it sees only ``globals`` and its enclosing functions.

For direct calls without explicit namespaces the compiler supplies the module
dictionary and, in an optimized function, a fresh locals snapshot. A call of
``eval``, ``exec``, ``locals`` and the like through a value uses the frame of
the source that makes it. Compiled code has no such frame: an indirect eval
there can still evaluate closed expressions, but name access and nested scopes
need the caller's real namespace.

Running code links a record of its frame between those of the compiled
functions (:mod:`_pcc_frames`), so that ``sys._getframe`` and tracebacks show
the source's frames and none of this module's. An instruction with a negative
number is one that a trace function or sys.monitoring waits for (:mod:`_pcc_watch`).

``compile`` of an ``ast`` tree copies and checks it first (:mod:`_pcc_tree`),
as the nodes stay the caller's.

The ``gi_frame`` of a generator that waits has only its code and first line.
``sys._getframe(n)`` in a compiled function does not count the frames that wait
in ``yield from`` or ``await``; ``f_back`` passes them. The flags that
``compile``, ``eval`` and ``exec`` inherit are those of a source that calls
them, not of compiled code.
"""

from __future__ import annotations

import operator
import os
import sys

import _pcc_frames as _frames
import _weakref
from _pcc_compile import UNBOUND as _UNBOUND
from _pcc_compile import Code as _Code
from _pcc_compile import compile_tree as _compile_tree
from _pcc_frames import described as _described
from _pcc_frames import waiting as _waiting
from pcc.extern import c_obj, c_str, extern

_publish_builtin: "extern" = extern("py_builtin_function_publish_in", (c_obj, c_str, c_str, c_str), c_obj)
_source_cell: "extern" = extern("py_source_cell_of", (c_obj, c_obj), c_obj)
_source_variable: "extern" = extern("py_source_cell_variable", (c_obj,), c_obj)

# The functions that count toward the recursion limit: one in every cycle of calls.
__pcc_recursion_counts__ = (
    "function", "_build_class", "_generate", "_generate_async", "_await", "eval_code", "_handle", "resolve",
    "_evaluate_arguments", "_run_module", "_add_leaves", "_fake_globals",
)

_FILENAME = "<string>"
_NATIVE = sys.implementation.name == "pcc"

# Flags of compile().
_ONLY_AST = 0x400
_OPTIMIZED_AST = 0x8000
_FUTURE_FLAGS = 0x1fe0000

_VARARGS = 4
_VARKEYWORDS = 8
_GENERATOR = 0x20
_COROUTINE = 0x80
_ASYNC_GENERATOR = 0x200

# What the machine answers where it stops before the end of the code.
_YIELD = object()
_DELEGATE = object()
_AWAIT = object()
_END_HANDLER = object()
_RERAISE = object()
_NEW_ERROR = object()

_END = object()


# ------------------------------------------------------------------ operators


def _binary(kind, left, right):
    if kind == 0:
        return left + right
    if kind == 1:
        return left - right
    if kind == 2:
        return left * right
    if kind == 3:
        return left / right
    if kind == 4:
        return left // right
    if kind == 5:
        return left % right
    if kind == 6:
        return left ** right
    if kind == 7:
        return left & right
    if kind == 8:
        return left | right
    if kind == 9:
        return left ^ right
    if kind == 10:
        return left << right
    if kind == 11:
        return left >> right
    return left @ right


def _augmented(kind, value, operand):
    if kind == 0:
        value += operand
    elif kind == 1:
        value -= operand
    elif kind == 2:
        value *= operand
    elif kind == 3:
        value /= operand
    elif kind == 4:
        value //= operand
    elif kind == 5:
        value %= operand
    elif kind == 6:
        value **= operand
    elif kind == 7:
        value &= operand
    elif kind == 8:
        value |= operand
    elif kind == 9:
        value ^= operand
    elif kind == 10:
        value <<= operand
    elif kind == 11:
        value >>= operand
    else:
        value @= operand
    return value


def _compare(kind, left, right):
    if kind == 0:
        return left < right
    if kind == 1:
        return left > right
    if kind == 2:
        return left == right
    if kind == 3:
        return left != right
    if kind == 4:
        return left <= right
    if kind == 5:
        return left >= right
    if kind == 6:
        return left in right
    if kind == 7:
        return left not in right
    if kind == 8:
        return left is right
    return left is not right


def _type_name(value):
    return type(value).__name__


# ------------------------------------------------------------------ frames


class _Frame:
    """One run of a code object."""

    def __init__(self, code, global_names, local_names, builtin_names, fast):
        self.code = code
        self.global_names = global_names
        self.local_names = local_names      # None in a function
        self.builtin_names = builtin_names
        self.fast = fast                    # the slots, see _pcc_compile
        self.stack = []
        self.pc = 0                         # of the next instruction
        self.blocks = None                  # (handler, stack height, level)
        self.handled = None                 # the errors of the active handlers
        self.value = None                   # what a yield or await gives out
        self.again = None                   # (error, traceback) of a bare raise
        # For _pcc_frames.
        self.record = 0                     # the runtime's, while the frame runs
        self.is_suspended = False
        self.generator = None               # a weak reference, once it has one
        self.view = None                    # what a traceback or a debugger needs
        self.module_at_entry = None
        self.function_ref = None

    @property
    def module_name(self):
        if self.function_ref is not None:
            function = self.function_ref()
            if function is not None:
                return function.__module__
        return self.module_at_entry

    @property
    def shown(self):
        """The frame object; the runtime asks for it by this name."""
        return _frames.shown(self)

    def traced(self, pc):
        return _frames.traced(self, pc)


# The version of the events that sys.settrace and sys.monitoring ask for: see
# _pcc_watch. Code that has some of them is of no version.
_version: int = 0


def watched(version: int):
    global _version
    _version = version


def _step(frame, pc):
    import _pcc_watch

    return _pcc_watch.step(frame, pc)


def _begin(frame, event, error=None):
    import _pcc_watch

    _pcc_watch.begin(frame, event, error)


def _raised(frame, error, is_new):
    import _pcc_watch

    _pcc_watch.raised(frame, error, is_new)
    if not frame.code._guarded:
        _pcc_watch.unwound(frame, error)


def _left_handler(frame, error):
    import _pcc_watch

    _pcc_watch.left(frame, error)


def _handled(frame, error, target):
    import _pcc_watch

    _pcc_watch.handled(frame, error, target)


def _unwound(frame, error):
    if frame.code._version != _version:
        import _pcc_watch

        _pcc_watch.unwound(frame, error)


_GENERATORS = frozenset(("generator", "coroutine", "async_generator_asend", "async_generator_athrow"))


def _delegated(frame, is_await):
    """What ``yield from`` or ``await`` takes for ``frame.value``, which becomes
    the generator that the frame waits for."""
    value = frame.value
    frame.value = None
    is_made = type(value).__name__ not in _GENERATORS
    if is_made:
        if not hasattr(type(value), "__await__" if is_await else "__iter__"):
            return value        # an error, soon
        value = type(value).__await__(value) if is_await else iter(value)
    if frame.code._version != _version:
        import _pcc_watch

        value = _pcc_watch.delegated(frame, value)
        is_made = is_await
    # A frame that is not the first to wait for a generator gets an error at once.
    if _waiting.setdefault(id(value), frame) is frame:
        frame.value = value
    return _Iterated(value) if is_made and (is_await or not hasattr(type(value), "__iter__")) else value


def _run(frame: _Frame, level):
    """Run ``frame`` until it returns or yields. ``level`` counts the handlers
    around: each runs inside a real ``except`` clause, so that sys.exc_info(),
    a bare ``raise`` and ``__context__`` are those of the handled error."""
    handled = frame.handled
    while True:
        try:
            if len(handled) <= level:
                return _execute(frame)
            result = _handle(frame, handled[level], level + 1)
            if result is _END_HANDLER:
                del handled[level:]
            elif result is not _NEW_ERROR:
                return result
        except BaseException as error:
            if not _unwind(frame, level, error):
                del handled[level:]
                if not level:
                    _unwound(frame, error)
                raise


def _linked(active, error):
    """The error in the context chain of ``active`` that has ``error`` for its
    context, or None. Raising ``error`` would cut the chain there."""
    slow = active
    moves = False
    while active is not None:
        context = active.__context__
        if context is error:
            return active
        active = context
        if active is slow:
            return None             # the chain is a circle
        if moves:
            slow = slow.__context__
        moves = not moves
    return None


def _before(error):
    """What raising ``error`` changes, for ``_after``. Entering a handler
    changes neither the error nor any chain."""
    active = sys.exception()
    link = None if active is None or active is error else _linked(active, error)
    # Natively the functions of this module are in no traceback.
    return error.__context__, None if _NATIVE else error.__traceback__, link


def _after(error, saved):
    context, traceback, link = saved
    if link is not None:
        link.__context__ = error
    error.__context__ = context
    if not _NATIVE:
        error.__traceback__ = traceback


def _handle(frame: _Frame, error, level):
    saved = _before(error)
    try:
        raise error
    except BaseException:
        _after(error, saved)
        result = _run(frame, level)
        if result is _RERAISE:
            raise
        return result


def _delegate_inside(frame, other):
    """``yield from`` in a handler, whose error the other generator sees."""
    error = frame.handled[-1]
    saved = _before(error)
    try:
        raise error
    except BaseException:
        _after(error, saved)
        return (yield from other)


async def _await_inside(frame, other):
    error = frame.handled[-1]
    saved = _before(error)
    try:
        raise error
    except BaseException:
        _after(error, saved)
        return await other


def _unwind(frame: _Frame, level, error):
    """Go to the handler for ``error`` that was set up at ``level``."""
    if frame.code._version != _version and len(frame.handled) > level:
        _left_handler(frame, error)
    blocks = frame.blocks
    while blocks and blocks[-1][2] > level:
        blocks.pop()
    if not blocks or blocks[-1][2] < level:
        return False
    if frame.again is not None:
        if not _NATIVE and frame.again[0] is error:
            # A bare raise leaves the traceback alone.
            error.__traceback__ = frame.again[1]
        frame.again = None
    target, height, _ = blocks.pop()
    del frame.stack[height:]
    frame.stack.append(error)
    if frame.code._version != _version:
        _handled(frame, error, target)
    frame.pc = target
    frame.handled[level:] = [error]
    return True


def _caught(frame, error, is_thrown):
    """Go to the handler for an error that a generator is resumed with.
    ``is_thrown`` is false for one that an awaited object raised."""
    frame.is_suspended = False
    if frame.code._version != _version and (is_thrown or _frames.view(frame).is_thrown):
        _begin(frame, 14, error)
    _frames.trace(error, frame)
    if frame.code._version != _version:
        _raised(frame, error, True)
    if frame.blocks is None:
        return False
    if is_thrown and frame.handled:
        active = frame.handled[-1]
        if active is not error:
            link = _linked(active, error)
            if link is not None:
                link.__context__ = None
            error.__context__ = active
    level = len(frame.handled)
    while level >= 0:
        if _unwind(frame, level, error):
            return True
        level -= 1
    _unwound(frame, error)
    return False


def _start(frame: _Frame):
    code: _Code = frame.code
    _frames.enter(frame)
    try:
        if code._version != _version:
            _begin(frame, 0)
        if not code._guarded:
            return _execute(frame)
        frame.blocks = []
        frame.handled = []
        return _run(frame, 0)
    finally:
        _frames.leave(frame)


def _execute(frame: _Frame):
    """Run instructions up to a return, a yield, the end of a handler or an
    error. The numbers are those of the names in _pcc_compile. An operation
    that ends a statement leaves no object in the variables of this function,
    which would keep it alive."""
    code: _Code = frame.code
    ops: list[int] = code._ops
    args: list[int] = code._args
    consts: list = code._consts
    names: list = code._names
    fast: list = frame.fast
    stack: list = frame.stack
    global_names: dict = frame.global_names
    local_names = frame.local_names
    plain_globals: bool = type(global_names) is dict
    plain_locals: bool = type(local_names) is dict
    pc: int = frame.pc
    try:
        while True:
            op: int = ops[pc]
            if op < 0:
                op = _step(frame, pc)
                if op == 0:
                    pc = frame.view.next
                    continue
                pc = frame.pc - 1
            arg: int = args[pc]
            pc += 1
            frame.pc = pc
            if op == 1:  # LOAD_FAST
                value = fast[arg]
                if value is _UNBOUND:
                    raise _unbound_local(code._slot_names[arg])
                stack.append(value)
            elif op == 2:  # LOAD_CONST
                stack.append(consts[arg])
            elif op == 3:  # LOAD_GLOBAL
                value = global_names.get(names[arg], _END) if plain_globals else _END
                if value is _END or type(value) is _LazyImport:
                    value = _global(frame, names[arg])
                stack.append(value)
            elif op == 4:  # LOAD_NAME
                if plain_locals:
                    value = local_names.get(names[arg], _END)
                else:
                    value = _mapped(local_names, names[arg])
                if value is _END or type(value) is _LazyImport:
                    value = _global(frame, names[arg], True)
                stack.append(value)
            elif op == 5:  # STORE_FAST
                value = None
                fast[arg] = stack.pop()
            elif op == 6:  # STORE_NAME
                value = None
                local_names[names[arg]] = stack.pop()
            elif op == 7:  # LOAD_ATTR
                stack[-1] = getattr(stack[-1], names[arg])
            elif op == 8:  # CALL
                if arg == 1:
                    value = stack.pop()
                    stack[-1] = stack[-1](value)
                elif arg == 0:
                    stack[-1] = stack[-1]()
                elif arg == 2:
                    value = stack.pop()
                    first = stack.pop()
                    stack[-1] = stack[-1](first, value)
                    first = None
                else:
                    values = stack[-arg:]
                    del stack[-arg:]
                    stack[-1] = stack[-1](*values)
                    values = None
            elif op == 9:  # BINARY
                value = stack.pop()
                stack[-1] = _binary(arg, stack[-1], value)
            elif op == 10:  # COMPARE
                value = stack.pop()
                stack[-1] = _compare(arg, stack[-1], value)
            elif op == 11:  # JUMP_IF_FALSE
                if not stack.pop():
                    pc = arg
            elif op == 12:  # JUMP_IF_TRUE
                if stack.pop():
                    pc = arg
            elif op == 13:  # JUMP
                pc = arg
            elif op == 14:  # FOR_ITER
                value = next(stack[-1], _END)
                if value is _END:
                    stack.pop()
                    pc = arg
                else:
                    stack.append(value)
            elif op == 15:  # GET_ITER
                stack[-1] = iter(stack[-1])
            elif op == 16:  # POP
                value = None
                stack.pop()
            elif op == 17:  # SUBSCRIPT
                value = stack.pop()
                stack[-1] = stack[-1][value]
            elif op == 18:  # RETURN
                return stack.pop()
            elif op == 19:  # LOAD_DEREF
                value = fast[arg][0]
                if value is _UNBOUND:
                    raise _unbound_cell(code, arg)
                stack.append(value)
            elif op == 20:  # STORE_DEREF
                value = None
                fast[arg][0] = stack.pop()
            elif op == 21:  # STORE_ATTR
                value = stack.pop()
                setattr(value, names[arg], stack.pop())
                value = None
            elif op == 22:  # STORE_SUBSCRIPT
                key = stack.pop()
                value = stack.pop()
                value[key] = stack.pop()
                value = key = None
            elif op == 23:  # IN_PLACE
                value = stack.pop()
                stack.append(_augmented(arg, stack.pop(), value))
            elif op == 24:  # BUILD_TUPLE
                if arg < 0:
                    stack[-1] = tuple(stack[-1])
                elif arg == 0:
                    stack.append(())
                else:
                    values = stack[-arg:]
                    del stack[-arg:]
                    stack.append(tuple(values))
                    values = None
            elif op == 25:  # BUILD_LIST
                if arg == 0:
                    stack.append([])
                else:
                    values = stack[-arg:]
                    del stack[-arg:]
                    stack.append(values)
                    values = None
            elif op == 26:  # CALL_KEYWORDS
                count, keywords = code._data[arg]
                named = {}
                values = stack[-len(keywords):]
                del stack[-len(keywords):]
                for index in range(len(keywords)):
                    named[keywords[index]] = values[index]
                values = []
                if count:
                    values = stack[-count:]
                    del stack[-count:]
                stack[-1] = stack[-1](*values, **named)
                values = named = None
            elif op == 27:  # DUP
                if arg:
                    stack.append(stack[-2])
                    stack.append(stack[-2])
                else:
                    stack.append(stack[-1])
            elif op == 28:  # UNPACK
                value = stack.pop()
                values = _unpacked(value, arg)
                values.reverse()
                stack.extend(values)
                values = None
            elif op == 29:  # SWAP
                value = stack[-1]
                stack[-1] = stack[-2]
                stack[-2] = value
            elif op == 30:  # ROT_THREE
                stack.insert(len(stack) - 3, stack.pop())
            elif op == 31:  # FALSE_OR_POP
                if stack[-1]:
                    stack.pop()
                else:
                    pc = arg
            elif op == 32:  # TRUE_OR_POP
                if stack[-1]:
                    pc = arg
                else:
                    stack.pop()
            elif op == 33:  # LIST_APPEND
                value = stack.pop()
                stack[-1 - arg].append(value)
            elif op == 34:  # SETUP
                frame.blocks.append((arg, len(stack), len(frame.handled)))
            elif op == 35:  # POP_BLOCK
                frame.blocks.pop()
            elif op == 36 or op == 37 or op == 38:  # YIELD, AWAIT, DELEGATE
                frame.value = stack.pop()
                frame.is_suspended = True
                return _YIELD if op == 36 else _AWAIT if op == 37 else _DELEGATE
            elif op == 39:  # RERAISE
                return _RERAISE
            elif op == 40:  # END_HANDLER
                return _END_HANDLER
            elif op == 41:  # CALL_FRAME
                values = []
                if arg:
                    values = stack[-arg:]
                    del stack[-arg:]
                stack[-1] = _call_in_frame(frame, stack[-1], values)
                values = None
            elif op == 42:  # JUMP_IF_NONE
                if stack.pop() is None:
                    pc = arg
            elif op == 43:  # END_ASYNC_FOR
                if not isinstance(stack[-1], StopAsyncIteration):
                    return _RERAISE
                del stack[-2:]
                return _END_HANDLER
            elif op == 44:  # SETUP_WITH
                frame.blocks.append((arg, len(stack) - 1, len(frame.handled)))
            elif op == 45:  # NOP
                pass
            else:
                value = _OPERATIONS[op - 50](frame, stack, arg)
                if value is not None:
                    return value
    except BaseException as error:
        if frame.again is None:
            _frames.trace(error, frame)
        if code._version != _version:
            _raised(frame, error, frame.again is None)
        raise


# ------------------------------------------------------------------ names


def _not_defined(name):
    return NameError("name '" + name + "' is not defined", name=name)


def _unbound_local(name):
    return UnboundLocalError("cannot access local variable '" + name
                             + "' where it is not associated with a value")


def _unbound_cell(code, slot):
    name = code._slot_names[slot]
    if slot < code._size - len(code._freevars):
        return _unbound_local(name)
    return NameError("cannot access free variable '" + name
                     + "' where it is not associated with a value in enclosing scope")


def _mapped(mapping, name):
    try:
        return mapping[name]
    except KeyError:
        return _END


def _direct(names, name):
    """An item of a globals mapping without the methods of a dict subclass."""
    if type(names) is dict:
        return names.get(name, _END)
    if isinstance(names, dict):
        return dict.get(names, name, _END)
    return _mapped(names, name)


def _global(frame, name, direct=False):
    """The value of a name in the globals or the builtins."""
    names = frame.global_names
    value = _direct(names, name) if direct else _mapped(names, name)
    if value is _END:
        value = _mapped(frame.builtin_names, name)
        if value is _END:
            if frame.builtin_names is _default_names[0]:
                value = _rare_builtin(name)
            if value is _END:
                raise _not_defined(name)
    elif type(value) is _LazyImport:
        value = value.resolve()
        _set_global(names, name, value)
    return value



def _snapshot(frame):
    """What locals() gives."""
    if frame.local_names is None or _frames.hides(frame):
        return _frames.variables(frame)
    return frame.local_names


# ------------------------------------------------------------------ builtins that read their caller


def _call_in_frame(frame, function, args):
    kind = _readers.get(id(function))
    if kind is None:
        return function(*args)
    return _read(frame, kind, function, args, {})


def _read(frame, kind, function, args, kwargs):
    """Call a builtin that looks at the block which calls it."""
    count = len(args)
    if kind == "super":
        if count or kwargs:
            return function(*args, **kwargs) if not _NATIVE else _super(*args)
        return _super_of(frame)
    if kind == "globals" or kind == "locals":
        if kwargs:
            raise TypeError(kind + "() takes no keyword arguments")
        if count:
            raise TypeError(kind + "() takes no arguments (" + str(count) + " given)")
        return frame.global_names if kind == "globals" else _snapshot(frame)
    if kind == "vars" or kind == "dir":
        if count or kwargs:
            return function(*args, **kwargs)
        names = _snapshot(frame)
        return names if kind == "vars" else sorted(names.keys())
    if kind == "_getframe":
        return getframe(*args)
    if kind == "type":
        return _made_type(frame, function, args, kwargs)
    inherited = frame.code._flags & _FUTURE_FLAGS
    if kind == "compile":
        return run_compile(args, kwargs, inherited)
    keywords = ("globals", "locals") if kind == "eval" else ("globals", "locals", "closure")
    values = _bound_arguments(kind, args, kwargs, keywords)
    return _evaluate_arguments(kind, values, inherited, frame)


def _made_type(frame, function, args, kwargs):
    """type() with a namespace takes the module from its caller."""
    if len(args) == 3 and isinstance(args[2], dict) and "__module__" not in args[2]:
        module = _direct(frame.global_names, "__name__")
        if module is not _END:
            names = dict(args[2])
            names["__module__"] = module
            return function(args[0], args[1], names, **kwargs)
    return function(*args, **kwargs)


def _super_of(frame):
    """super() without arguments: the class of the method and its first one."""
    code = frame.code
    if not code._argcount:
        raise RuntimeError("super(): no arguments")
    first = frame.fast[0]
    if 0 in code._cells and first is not _UNBOUND:
        first = first[0]
    if first is _UNBOUND:
        raise RuntimeError("super(): arg[0] deleted")
    if "__class__" not in code._freevars:
        raise RuntimeError("super(): __class__ cell not found")
    slot = code._size - len(code._freevars) + code._freevars.index("__class__")
    owner = frame.fast[slot][0]
    if owner is _UNBOUND:
        raise RuntimeError("super(): empty __class__ cell")
    return super(owner, first)


def getframe(depth=0, /):
    """The callable exposed through the sys module to C extensions."""
    return _frames.at(max(0, operator.index(depth)))


# ------------------------------------------------------------------ functions


class _Function:
    """What a call of an interpreted function needs."""

    def __init__(self, code, frame, cells):
        self.code = code
        self.global_names = frame.global_names
        self.builtin_names = frame.builtin_names
        self.cells = cells
        # The parameters that a plain call fills, or -1 if there are others.
        self.count = code._argcount
        if code._kwonly or code._flags & (_VARARGS | _VARKEYWORDS):
            self.count = -1
        self.blank = [_UNBOUND] * (code._size - len(cells) - code._parameters)
        self.reference = None

    @property
    def closure(self):
        """``__closure__``, which the runtime asks for."""
        if not self.cells:
            return None
        return tuple([cell.cell if type(cell) is _GivenCell else _source_cell(cell, _UNBOUND) for cell in self.cells])


def _entered(record: _Function, args, kwargs):
    """The frame of a call."""
    code: _Code = record.code
    if len(args) == record.count and not kwargs:
        fast = list(args)
    else:
        fast = _bound(record.reference(), code, args, kwargs)
    fast.extend(record.blank)
    for slot in code._cells:
        fast[slot] = [fast[slot]]
    fast.extend(record.cells)
    frame = _Frame(code, record.global_names, None, record.builtin_names, fast)
    frame.function_ref = record.reference
    return frame


def _plain_function(record):
    def function(*args, **kwargs):
        return _start(_entered(record, args, kwargs))
    return function


def _generator_function(record):
    def function(*args, **kwargs):
        frame = _entered(record, args, kwargs)
        return _described(_generate(frame), frame)
    return function


def _coroutine_function(record):
    def function(*args, **kwargs):
        frame = _entered(record, args, kwargs)
        return _described(_await(frame), frame)
    return function


def _async_generator_function(record):
    def function(*args, **kwargs):
        frame = _entered(record, args, kwargs)
        return _frames.described_async(_generate_async(frame), frame)
    return function


def _given_out(frame):
    """The value of a yield, which only the receiver keeps from then on."""
    value = frame.value
    frame.value = None
    return value


def _generate(frame):
    result = _start(frame)
    while True:
        try:
            if result is _YIELD:
                sent = yield _given_out(frame)
            elif result is _DELEGATE:
                try:
                    sent = yield from (_delegate_inside(frame, _delegated(frame, False)) if frame.handled
                                       else _delegated(frame, False))
                finally:
                    _waiting.pop(id(frame.value), None)
            else:
                return result
            frame.stack.append(sent)
            if result is _YIELD and frame.code._version != _version:
                _frames.view(frame).is_resumed = True
        except BaseException as error:
            if not _caught(frame, error, result is _YIELD):
                raise
        result = _resume(frame)


async def _await(frame):
    result = _start(frame)
    while result is _AWAIT:
        try:
            try:
                frame.stack.append(await (_await_inside(frame, _delegated(frame, True)) if frame.handled
                                          else _delegated(frame, True)))
            finally:
                _waiting.pop(id(frame.value), None)
        except BaseException as error:
            if not _caught(frame, error, False):
                raise
        result = _resume(frame)
    return result


async def _generate_async(frame):
    result = _start(frame)
    while True:
        try:
            if result is _AWAIT:
                try:
                    sent = await (_await_inside(frame, _delegated(frame, True)) if frame.handled
                                  else _delegated(frame, True))
                finally:
                    _waiting.pop(id(frame.value), None)
            elif result is _YIELD:
                sent = yield _given_out(frame)
            else:
                return
            frame.stack.append(sent)
            if result is _YIELD and frame.code._version != _version:
                _frames.view(frame).is_resumed = True
        except BaseException as error:
            if not _caught(frame, error, result is _YIELD):
                raise
        result = _resume(frame)


def _resume(frame: _Frame):
    frame.value = None
    frame.is_suspended = False
    _frames.enter(frame)
    try:
        if frame.code._version != _version:
            _begin(frame, 1)
        return _execute(frame) if frame.blocks is None else _run(frame, 0)
    finally:
        _frames.leave(frame)


def _introduce(function, record):
    code = record.code
    record.reference = _weakref.ref(function)
    _frames.show_code(function, code)
    function.__name__ = code._name
    function.__qualname__ = code._qualname
    function.__module__ = record.global_names.get("__name__")


def _make_function(frame, stack, arg):
    code = frame.code
    place, flags, count = code._data[arg]
    code = code._consts[place]
    cells = []
    if count:
        cells = stack[-count:]
        del stack[-count:]
    record = _Function(code, frame, cells)
    kind = code._flags & (_GENERATOR | _COROUTINE | _ASYNC_GENERATOR)
    if not kind:
        function = _plain_function(record)
    elif kind == _GENERATOR:
        function = _generator_function(record)
    elif kind == _COROUTINE:
        function = _coroutine_function(record)
    else:
        function = _async_generator_function(record)
    _introduce(function, record)
    function.__doc__ = code._consts[0] if code._flags & 0x4000000 else None
    if flags & 4:
        function.__annotate__ = stack.pop()
    if flags & 2:
        function.__kwdefaults__ = stack.pop()
    if flags & 1:
        function.__defaults__ = stack.pop()
    stack.append(function)


def _listed(names):
    quoted = ["'" + name + "'" for name in names]
    if len(quoted) == 1:
        return quoted[0]
    if len(quoted) == 2:
        return quoted[0] + " and " + quoted[1]
    return ", ".join(quoted[:-1]) + ", and " + quoted[-1]


def _missing(function, kind, names):
    plural = "" if len(names) == 1 else "s"
    return TypeError(function.__qualname__ + "() missing " + str(len(names)) + " required " + kind
                     + " argument" + plural + ": " + _listed(names))


def _too_many(function, code, given, fast):
    count = code._argcount
    required = count - len(function.__defaults__ or ())
    if required < count:
        expected = "from " + str(max(required, 0)) + " to " + str(count)
        plural = "s"
    else:
        expected = str(count)
        plural = "" if count == 1 else "s"
    named = 0
    for index in range(count, count + code._kwonly):
        if fast[index] is not _UNBOUND:
            named += 1
    detail = ""
    if named:
        detail = (" positional argument" + ("" if given == 1 else "s") + " (and " + str(named)
                  + " keyword-only argument" + ("" if named == 1 else "s") + ")")
    verb = " was given" if given == 1 and not named else " were given"
    return TypeError(function.__qualname__ + "() takes " + expected + " positional argument" + plural
                     + " but " + str(given) + detail + verb)


def _bound(function, code, arguments, keywords):
    """The parameters' slots for a call, or CPython's error."""
    names = code._varnames
    count = code._argcount
    total = count + code._kwonly
    given = len(arguments)
    fast = list(arguments[:count])
    fast.extend([_UNBOUND] * (total - len(fast)))
    if code._flags & _VARARGS:
        fast.append(tuple(arguments[count:]))
    extra = None
    if code._flags & _VARKEYWORDS:
        extra = {}
        fast.append(extra)
    for name in keywords:
        slot = -1
        for index in range(code._posonly, total):
            if names[index] == name:
                slot = index
                break
        if slot < 0:
            if extra is None:
                raise _unexpected(function, code, name, keywords)
            extra[name] = keywords[name]
        elif fast[slot] is not _UNBOUND:
            raise TypeError(function.__qualname__ + "() got multiple values for argument '" + name + "'")
        else:
            fast[slot] = keywords[name]
    if given > count and not code._flags & _VARARGS:
        raise _too_many(function, code, given, fast)
    if given < count:
        defaults = function.__defaults__ or ()
        first = count - len(defaults)
        missing = []
        for index in range(given, count):
            if fast[index] is _UNBOUND:
                if index >= first:
                    fast[index] = defaults[index - first]
                else:
                    missing.append(names[index])
        if missing:
            raise _missing(function, "positional", missing)
    if total > count:
        defaults = function.__kwdefaults__ or {}
        missing = []
        for index in range(count, total):
            if fast[index] is _UNBOUND:
                if names[index] in defaults:
                    fast[index] = defaults[names[index]]
                else:
                    missing.append(names[index])
        if missing:
            raise _missing(function, "keyword-only", missing)
    return fast


def _unexpected(function, code, name, keywords):
    misplaced = [known for known in code._varnames[:code._posonly] if known in keywords]
    if misplaced:
        return TypeError(function.__qualname__ + "() got some positional-only arguments passed as "
                         "keyword arguments: '" + ", ".join(misplaced) + "'")
    message = function.__qualname__ + "() got an unexpected keyword argument '" + name + "'"
    closest = _closest(name, code._varnames[code._posonly:code._argcount + code._kwonly])
    if closest is not None:
        message += ". Did you mean '" + closest + "'?"
    return TypeError(message)


def _closest(wrong, names):
    """The name that CPython suggests for ``wrong``."""
    best = None
    limit = -1
    if len(names) > 750 or len(wrong) > 40:
        return None
    for name in names:
        most = (len(wrong) + len(name) + 3) * 2 // 6
        if limit >= 0:
            most = min(most, limit - 1)
        distance = _distance(wrong, name, most)
        if name != wrong and distance <= most and (limit < 0 or distance < limit):
            best = name
            limit = distance
    return best


def _distance(first, second, most):
    """The edits between two names; a changed letter case costs half."""
    if first == second:
        return 0
    row = [2 * index for index in range(len(second) + 1)]
    for left in range(len(first)):
        diagonal = row[0]
        row[0] = 2 * (left + 1)
        lowest = row[0]
        for right in range(len(second)):
            cost = 0
            if first[left] != second[right]:
                cost = 1 if first[left].lower() == second[right].lower() else 2
            value = min(diagonal + cost, row[right] + 2, row[right + 1] + 2)
            diagonal = row[right + 1]
            row[right + 1] = value
            lowest = min(lowest, value)
        if lowest > most:
            return most + 1
    return row[-1]


# ------------------------------------------------------------------ the other operations


def _match_error(frame, stack, arg):
    expected = stack.pop()
    error = stack[-1]
    if type(error) is expected:
        stack.append(True)
        return
    choices = expected if isinstance(expected, tuple) else (expected,)
    for choice in choices:
        if not _is_error_class(choice):
            raise TypeError("catching classes that do not inherit from BaseException is not allowed")
    stack.append(_is_caught(error, choices))


def _is_error_class(value):
    return isinstance(value, type) and issubclass(value, BaseException)


def _is_caught(error, choices):
    bases = type(error).__mro__
    for choice in choices:
        if choice in bases:
            return True
    return False


def _build_dict(frame, stack, arg):
    found = {}
    if arg:
        values = stack[-2 * arg:]
        del stack[-2 * arg:]
        for index in range(arg):
            found[values[2 * index]] = values[2 * index + 1]
    stack.append(found)


def _build_set(frame, stack, arg):
    found = set()
    if arg:
        values = stack[-arg:]
        del stack[-arg:]
        for value in values:
            found.add(value)
    stack.append(found)


def _map_add(frame, stack, arg):
    value = stack.pop()
    key = stack.pop()
    stack[-1 - arg][key] = value


def _set_add(frame, stack, arg):
    value = stack.pop()
    stack[-1 - arg].add(value)


def _list_extend(frame, stack, arg):
    value = stack.pop()
    try:
        iterator = iter(value)
    except TypeError:
        kind = type(value)
        if hasattr(kind, "__iter__") or hasattr(kind, "__getitem__"):
            raise
        iterator = None
    if iterator is None:
        raise TypeError("Value after * must be an iterable, not " + _type_name(value))
    stack[-1 - arg].extend(iterator)


def _set_update(frame, stack, arg):
    value = stack.pop()
    stack[-1 - arg].update(value)


def _dict_update(frame, stack, arg):
    mapping = stack.pop()
    if not hasattr(mapping, "keys"):
        raise TypeError("'" + _type_name(mapping) + "' object is not a mapping")
    stack[-1 - arg].update(mapping)


def _dict_merge(frame, stack, arg):
    """Add the ``**`` argument of a call. Below it are the function, the list
    of positional arguments and the dictionary of the others."""
    mapping = stack.pop()
    if not hasattr(mapping, "keys"):
        raise TypeError("Value after ** must be a mapping, not " + _type_name(mapping))
    found = stack[-1]
    for name in mapping.keys():
        if name in found:
            if not isinstance(name, str):
                raise TypeError("keywords must be strings")
            raise TypeError(_callable_text(stack[-3]) + " got multiple values for keyword argument '"
                            + name + "'")
        found[name] = mapping[name]


def _callable_text(function):
    """How CPython names a callable in the errors of its arguments."""
    if type(function) is tuple:
        return "__build_class__()"
    qualname = getattr(function, "__qualname__", None)
    if qualname is None:
        return str(function)
    module = getattr(function, "__module__", None)
    if module is None or module == "builtins":
        return qualname + "()"
    return str(module) + "." + qualname + "()"


def _call_unpacked(frame, stack, arg):
    keywords = stack.pop()
    values = stack.pop()
    for name in keywords:
        if not isinstance(name, str):
            raise TypeError("keywords must be strings")
    stack[-1] = stack[-1](*values, **keywords)


def _load_cell(frame, stack, arg):
    stack.append(frame.fast[arg])


def _make_cell(frame, stack, arg):
    frame.fast[arg] = [_UNBOUND]


def _clear_fast(frame, stack, arg):
    fast = frame.fast
    for slot in frame.code._data[arg]:
        fast[slot] = _UNBOUND


def _unary(frame, stack, arg):
    value = stack.pop()
    stack.append(-value if arg == 0 else not value if arg == 1 else ~value if arg == 2 else +value)


def _convert(frame, stack, arg):
    value = stack[-1]
    stack[-1] = repr(value) if arg == 114 else str(value) if arg == 115 else ascii(value)


def _format(frame, stack, arg):
    specification = stack.pop() if arg else ""
    value = stack.pop()
    if specification or type(value) is not str:
        value = format(value, specification)
    stack.append(value)


def _make_interpolation(frame, stack, arg):
    from _templatelib import _interpolation

    text, conversion, formatted = frame.code._data[arg]
    specification = stack.pop() if formatted else ""
    stack[-1] = _interpolation(stack[-1], text, conversion, specification)


def _make_template(frame, stack, arg):
    from _templatelib import _template

    interpolations = stack.pop()
    stack[-1] = _template(stack[-1], interpolations)


def _join(frame, stack, arg):
    if not arg:
        stack.append("")
        return
    values = stack[-arg:]
    del stack[-arg:]
    stack.append("".join(values))


def _build_slice(frame, stack, arg):
    step = stack.pop()
    stop = stack.pop()
    stack.append(slice(stack.pop(), stop, step))


def _iterated(value):
    try:
        return iter(value)
    except TypeError:
        kind = type(value)
        if hasattr(kind, "__iter__") or hasattr(kind, "__getitem__"):
            raise
    raise TypeError("cannot unpack non-iterable " + _type_name(value) + " object")


def _unpacked(value, count):
    if type(value) is tuple and len(value) == count:
        return list(value)
    iterator = _iterated(value)
    found = []
    for item in iterator:
        if len(found) == count:
            message = "too many values to unpack (expected " + str(count)
            if type(value) is list or type(value) is tuple or type(value) is dict:
                message += ", got " + str(len(value))
            raise ValueError(message + ")")
        found.append(item)
    if len(found) < count:
        raise ValueError("not enough values to unpack (expected " + str(count) + ", got "
                         + str(len(found)) + ")")
    return found


def _unpack_star(frame, stack, arg):
    before, after = frame.code._data[arg]
    iterator = iter(_iterated(stack.pop()))
    values = []
    if before:
        for value in iterator:
            values.append(value)
            if len(values) == before:
                break
    rest = list(iterator) if len(values) == before else []
    stop = len(rest) - after
    if len(values) < before or stop < 0:
        raise ValueError("not enough values to unpack (expected at least " + str(before + after)
                         + ", got " + str(len(values) + len(rest)) + ")")
    values.append(rest[:stop])
    values.extend(rest[stop:])
    values.reverse()
    stack.extend(values)


def _raise(frame, stack, arg):
    if arg == 0:
        error = sys.exception()
        if error is not None:
            frame.again = (error, None if _NATIVE else error.__traceback__)
        raise
    if arg == 1:
        raise stack.pop()
    if arg == 2:
        cause = stack.pop()
        raise stack.pop() from cause
    # What is left of a group after the except* clauses.
    error = stack.pop()
    context = error.__context__
    frame.again = (error, None if _NATIVE else error.__traceback__)
    try:
        raise error
    except BaseException:
        error.__context__ = context
        raise


def _delete_fast(frame, stack, arg):
    if frame.fast[arg] is _UNBOUND:
        raise _unbound_local(frame.code._slot_names[arg])
    frame.fast[arg] = _UNBOUND


def _delete_name(frame, stack, arg):
    name = frame.code._names[arg]
    try:
        del frame.local_names[name]
        return
    except Exception:
        pass
    raise _not_defined(name)


def _delete_global(frame, stack, arg):
    name = frame.code._names[arg]
    names = frame.global_names
    if not isinstance(names, dict):
        raise TypeError("frozendict object does not support item deletion")
    # A subclass has no say here, as in CPython.
    if not dict.__contains__(names, name):
        raise _not_defined(name)
    dict.__delitem__(names, name)


def _delete_deref(frame, stack, arg):
    if frame.fast[arg][0] is _UNBOUND:
        raise _unbound_cell(frame.code, arg)
    frame.fast[arg][0] = _UNBOUND


def _delete_attr(frame, stack, arg):
    delattr(stack.pop(), frame.code._names[arg])


def _delete_subscript(frame, stack, arg):
    key = stack.pop()
    del stack.pop()[key]


def _store_global(frame, stack, arg):
    _set_global(frame.global_names, frame.code._names[arg], stack.pop())


def _set_global(names, name, value):
    if type(names) is dict:
        names[name] = value
    elif isinstance(names, dict):
        dict.__setitem__(names, name, value)
    else:
        raise TypeError("frozendict object does not support item assignment")


def _print(frame, stack, arg):
    hook = getattr(sys, "displayhook", None)
    if hook is None:
        raise RuntimeError("lost sys.displayhook")
    hook(stack.pop())


def _load_class_deref(frame, stack, arg):
    """A free variable in a class body or an annotation of one; the class's
    names are on the stack."""
    value = _mapped(stack.pop(), frame.code._slot_names[arg])
    if value is _END:
        value = frame.fast[arg][0]
        if value is _UNBOUND:
            raise _unbound_cell(frame.code, arg)
    stack.append(value)


def _load_class_global(frame, stack, arg):
    name = frame.code._names[arg]
    value = _mapped(stack.pop(), name)
    stack.append(_global(frame, name) if value is _END else value)


def _load_locals(frame, stack, arg):
    stack.append(frame.local_names)


def _assertion_error(frame, stack, arg):
    stack.append(AssertionError)


def _setup_annotations(frame, stack, arg):
    if _mapped(frame.local_names, "__annotations__") is _END:
        frame.local_names["__annotations__"] = {}


def _bind_reader(frame, stack, arg):
    """A builtin that reads its caller, used as a value: a function of this
    module finds the caller itself."""
    function = stack[-1]
    kind = _readers.get(id(function))
    if kind is None or kind == "super" or (_NATIVE and kind != "type"):
        return

    def reader(*args, **kwargs):
        return _read(_caller(kind), kind, function, args, kwargs)

    reader.__name__ = reader.__qualname__ = kind
    reader.__module__ = "sys" if kind == "_getframe" else "builtins"
    stack[-1] = reader


# ------------------------------------------------------------------ imports


def _import_name(frame, stack, arg):
    name, names, level = frame.code._data[arg]
    function = _mapped(frame.builtin_names, "__import__")
    if function is _END:
        raise ImportError("__import__ not found")
    if name == "__future__" and not level:
        # A program holds the modules that its own statements name.
        import __future__
    stack.append(function(name, frame.global_names, frame.local_names, names, level))


def _import_from(frame, stack, arg):
    stack.append(_imported(stack[-1], frame.code._data[arg]))


def _imported(module, name):
    """What ``from module import name`` binds."""
    try:
        return getattr(module, name)
    except AttributeError:
        pass
    owner = getattr(module, "__name__", None)
    if isinstance(owner, str):
        value = sys.modules.get(owner + "." + name)
        if value is not None:
            return value
    shown = owner if isinstance(owner, str) else "<unknown module name>"
    where = getattr(module, "__file__", None)
    message = "cannot import name " + repr(name) + " from "
    if where is not None and getattr(getattr(module, "__spec__", None), "_initializing", False):
        message += "partially initialized module " + repr(shown) + " (most likely due to a circular import)"
    else:
        message += repr(shown)
    message += " (" + ("unknown location" if where is None else str(where)) + ")"
    error = ImportError(message, name=shown, path=where)
    error.name_from = name
    raise error


class _LazyImport:
    """What a name of ``lazy import`` holds until source reads the name."""

    def __init__(self, function, global_names, module, names, level, keeps_package):
        self.function = function
        self.global_names = global_names
        self.module = module
        self.names = names
        self.level = level
        self.keeps_package = keeps_package  # whether "a.b" gives a
        shown = module
        if level:
            package = global_names.get("__package__") or global_names.get("__name__") or ""
            for _ in range(level - 1):
                package = package.rpartition(".")[0]
            shown = package + "." + module if module else package
        self.path = shown
        self.name = shown if names is None else shown + "." + names[0]

    def __repr__(self):
        return "<lazy_import '" + self.name + "'>"

    def resolve(self):
        try:
            value = self.function(self.module, self.global_names, None, self.names, self.level)
            if self.names is not None:
                return _imported(value, self.names[0])
            if not self.keeps_package:
                for part in self.module.split(".")[1:]:
                    value = _imported(value, part)
            return value
        except BaseException as error:
            cause = ImportError("lazy import of '" + self.name + "' raised an exception during resolution")
            raise error from cause


def _lazy_import(frame, stack, arg):
    module, names, level, keeps_package = frame.code._data[arg]
    if frame.local_names is not frame.global_names:
        raise SyntaxError("'lazy import' is only allowed at module level")
    function = _mapped(frame.builtin_names, "__import__")
    if function is _END:
        raise ImportError("__import__ not found")
    value = _LazyImport(function, frame.global_names, module, names, level, keeps_package)
    if names is not None:
        # The name of a module that is there already needs no waiting.
        loaded = sys.modules.get(value.path)
        value = getattr(loaded, "__dict__", {}).get(names[0], value)
    stack.append(value)


def _import_star(frame, stack, arg):
    module = stack.pop()
    exported = getattr(module, "__all__", None)
    names = exported
    if exported is None:
        names = getattr(module, "__dict__", None)
        if names is None:
            raise ImportError("from-import-* object has no __dict__ and no __all__")
        names = list(names)
    for name in names:
        if not isinstance(name, str):
            raise TypeError(("Item in " if exported is not None else "Key in ") + str(module.__name__)
                            + (".__all__" if exported is not None else ".__dict__")
                            + " must be str, not " + _type_name(name))
        if exported is None and name[:1] == "_":
            continue
        frame.local_names[name] = getattr(module, name)


# ------------------------------------------------------------------ with statements


def _special(value, name):
    """A special method, looked up on the type, or None."""
    kind = type(value)
    for base in kind.__mro__:
        found = base.__dict__.get(name, _END)
        if found is not _END:
            bind = getattr(type(found), "__get__", None)
            return found if bind is None else bind(found, value, kind)
    # A type of the runtime may show no such item.
    return getattr(value, name) if hasattr(kind, name) else None


def _enter_with(frame, stack, arg):
    context = stack.pop()
    leave = _special(context, "__exit__")
    enter = _special(context, "__enter__")
    if leave is None or enter is None:
        raise _no_context(context, "the context manager protocol (missed "
                          + ("__exit__" if leave is None else "__enter__") + " method)",
                          "the asynchronous context manager protocol", "async with",
                          "__aenter__", "__aexit__")
    stack.append(leave)
    stack.append(enter())


def _no_context(context, missing, other, statement, enter, leave):
    message = "'" + _type_name(context) + "' object does not support " + missing
    if hasattr(type(context), enter) and hasattr(type(context), leave):
        message += " but it supports " + other + ". Did you mean to use '" + statement + "'?"
    return TypeError(message)


def _exit_with(frame, stack, arg):
    stack.append(stack.pop()(None, None, None))


def _exit_error(frame, stack, arg):
    error = stack[-1]
    stack.append(stack[-2](type(error), error, error.__traceback__))


def _enter_async(frame, stack, arg):
    context = stack.pop()
    leave = _special(context, "__aexit__")
    enter = _special(context, "__aenter__")
    if leave is None or enter is None:
        raise _no_context(context, "the asynchronous context manager protocol (missed "
                          + ("__aexit__" if leave is None else "__aenter__") + " method)",
                          "the context manager protocol", "with", "__enter__", "__exit__")
    stack.append(leave)
    stack.append(_awaitable(enter(), "__aenter__"))


def _awaitable(value, method):
    """The result of a method of an ``async with``, if it can be awaited."""
    kind = type(value)
    if not hasattr(kind, "__await__") and kind.__name__ not in ("coroutine", "generator"):
        raise TypeError("'async with' received an object from " + method
                        + " that does not implement __await__: " + kind.__name__)
    return value


def _exit_async(frame, stack, arg):
    _exit_with(frame, stack, arg)
    stack[-1] = _awaitable(stack[-1], "__aexit__")


def _exit_async_error(frame, stack, arg):
    _exit_error(frame, stack, arg)
    stack[-1] = _awaitable(stack[-1], "__aexit__")


class _Iterated:
    """Gives an iterator that ``__await__`` or ``__iter__`` gave before."""

    def __init__(self, iterator):
        self.iterator = iterator

    def __await__(self):
        return self.iterator

    __iter__ = __await__


def _get_aiter(frame, stack, arg):
    value = stack.pop()
    start = _special(value, "__aiter__")
    if start is None:
        raise TypeError("'async for' requires an object with __aiter__ method, got " + _type_name(value))
    iterator = start()
    if not hasattr(type(iterator), "__anext__"):
        raise TypeError("'async for' received an object from __aiter__ that does not implement __anext__: "
                        + _type_name(iterator))
    stack.append(iterator)


def _get_anext(frame, stack, arg):
    value = _special(stack[-1], "__anext__")()
    kind = type(value)
    if kind.__name__ not in _GENERATORS:
        try:
            iterator = kind.__await__(value)
            iter(iterator)
        except Exception as error:
            raise TypeError("'async for' received an invalid object from __anext__: "
                            + kind.__name__) from error
        value = _Iterated(iterator)
    stack.append(value)


# ------------------------------------------------------------------ classes


class _GivenCell:
    """A cell that the evaluator has not made, in place of a list."""

    def __init__(self, cell=None):
        import types

        self.cell = types.CellType() if cell is None else cell

    def __getitem__(self, index):
        try:
            return self.cell.cell_contents
        except ValueError:
            return _UNBOUND

    def __setitem__(self, index, value):
        if value is _UNBOUND:
            del self.cell.cell_contents
        else:
            self.cell.cell_contents = value


def _resolved_bases(bases):
    """The bases after ``__mro_entries__``."""
    found = []
    for base in bases:
        entries = None if isinstance(base, type) else getattr(base, "__mro_entries__", None)
        if entries is None:
            found.append(base)
            continue
        replaced = entries(tuple(bases))
        if not isinstance(replaced, tuple):
            raise TypeError("__mro_entries__ must return a tuple")
        found.extend(replaced)
    return tuple(found)


def _metaclass(kind, bases):
    """The most derived metaclass of ``kind`` and those of the bases."""
    for base in bases:
        other = type(base)
        if issubclass(kind, other):
            continue
        if not issubclass(other, kind):
            raise TypeError("metaclass conflict: the metaclass of a derived class must be a (non-strict) "
                            "subclass of the metaclasses of all its bases")
        kind = other
    return kind


def _body_function(frame, code, cells):
    """The body of a class as a function, for the events of its statement."""
    record = _Function(code, frame, cells)
    function = _plain_function(record)
    _introduce(function, record)
    return function


def _build_class(frame, stack, arg):
    place, name = frame.code._data[arg]
    code = frame.code._consts[place]
    keywords = stack.pop()
    original = tuple(stack.pop())
    cells = stack.pop()
    known = _builtins()
    hook = _mapped(frame.builtin_names, "__build_class__")
    if hook is _END:
        if frame.builtin_names is not known:
            raise NameError("__build_class__ not found")
    elif hook is not known.get("__build_class__"):
        raise NotImplementedError("class statements do not call a replaced __build_class__ yet")
    for key in keywords:
        if not isinstance(key, str):
            raise TypeError("keywords must be strings")
    bases = _resolved_bases(original)
    if "metaclass" in keywords:
        kind = keywords.pop("metaclass")
    else:
        kind = type(bases[0]) if bases else type
    if isinstance(kind, type):
        kind = _metaclass(kind, bases)
    names = {}
    prepare = None if kind is type else getattr(kind, "__prepare__", None)
    if prepare is not None:
        names = prepare(name, bases, **keywords)
        if not _is_mapping(names):
            raise TypeError((kind.__name__ if isinstance(kind, type) else "<metaclass>")
                            + ".__prepare__() must return a mapping, not " + _type_name(names))
    fast = [_UNBOUND] * (code._size - len(cells))
    for slot in code._cells:
        fast[slot] = [_UNBOUND]
        if not _NATIVE and code._slot_names[slot] in ("__class__", "__classdict__"):
            fast[slot] = _GivenCell()
    fast.extend(cells)
    cell, names_cell = _start(_Frame(code, frame.global_names, names, frame.builtin_names, fast))
    if bases != original:
        names["__orig_bases__"] = original
    if names_cell is not None and kind is not type:
        names["__classdictcell__"] = names_cell if _NATIVE else names_cell.cell
    if cell is not None:
        names["__classcell__"] = cell if _NATIVE else cell.cell
    result = kind(name, bases, names, **keywords)
    if isinstance(result, type):
        if names_cell is not None:
            names_cell[0] = result.__dict__
        if cell is not None:
            _check_class_cell(cell[0], name, result)
    stack.append(result)


def _check_class_cell(found, name, result):
    if found is _UNBOUND:
        raise RuntimeError("__class__ not set defining " + repr(name) + " as " + repr(result)
                           + ". Was __classcell__ propagated to type.__new__?")
    if found is not result:
        raise TypeError("__class__ set to " + repr(found) + " defining " + repr(name) + " as " + repr(result))


# ------------------------------------------------------------------ match


def _match_sequence(frame, stack, arg):
    match stack.pop():
        case [*_]:
            stack.append(True)
        case _:
            stack.append(False)


def _match_mapping(frame, stack, arg):
    match stack.pop():
        case {}:
            stack.append(True)
        case _:
            stack.append(False)


def _length(frame, stack, arg):
    stack.append(len(stack.pop()))


def _match_keys(frame, stack, arg):
    keys = stack.pop()
    read = stack.pop().get
    seen = set()
    found = []
    for key in keys:
        if key in seen:
            raise ValueError("mapping pattern checks duplicate key (" + repr(key) + ")")
        seen.add(key)
        value = read(key, _END)
        if value is _END:
            stack.append(None)
            return
        found.append(value)
    stack.append(tuple(found))


def _match_rest(frame, stack, arg):
    keys = stack.pop()
    rest = dict(stack.pop())
    for key in keys:
        del rest[key]
    stack.append(rest)


_MATCHES_ITSELF = (bool, bytearray, bytes, dict, float, frozenset, int, list, set, str, tuple)


def _match_class(frame, stack, arg):
    count, names = frame.code._data[arg]
    kind = stack.pop()
    subject = stack.pop()
    if not isinstance(kind, type):
        raise TypeError("class pattern must refer to a class")
    if not isinstance(subject, kind):
        stack.append(None)
        return
    found = []
    seen = set()
    if count:
        positional = getattr(kind, "__match_args__", None)
        itself = False
        if positional is None:
            positional = ()
            for base in kind.__mro__:
                if base in _MATCHES_ITSELF or _is_frozendict(base):
                    itself = True
        elif not isinstance(positional, tuple):
            raise TypeError(kind.__name__ + ".__match_args__ must be a tuple (got "
                            + _type_name(positional) + ")")
        allowed = 1 if itself else len(positional)
        if allowed < count:
            raise TypeError(kind.__name__ + "() accepts " + str(allowed) + " positional sub-pattern"
                            + ("" if allowed == 1 else "s") + " (" + str(count) + " given)")
        if itself:
            found.append(subject)
        else:
            for name in positional[:count]:
                if not isinstance(name, str):
                    raise TypeError("__match_args__ elements must be strings (got " + _type_name(name) + ")")
            names = positional[:count] + names
    for name in names:
        if name in seen:
            raise TypeError(kind.__name__ + "() got multiple sub-patterns for attribute " + repr(name))
        seen.add(name)
        value = getattr(subject, name, _END)
        if value is _END:
            stack.append(None)
            return
        found.append(value)
    stack.append(tuple(found))


# ------------------------------------------------------------------ except*


def _match_group(frame, stack, arg):
    """Split the errors that are left by a clause's type."""
    expected = stack.pop()
    rest = stack.pop()
    choices = expected if isinstance(expected, tuple) else (expected,)
    for choice in choices:
        if not _is_error_class(choice):
            raise TypeError("catching classes that do not inherit from BaseException is not allowed")
    groups = _groups()
    for choice in choices:
        if issubclass(choice, groups):
            raise TypeError("catching ExceptionGroup with except* is not allowed. Use except instead.")
    matched = None
    if rest is not None:
        if _is_caught(rest, choices):
            matched = rest
            rest = None
            if not isinstance(matched, groups):
                traceback = matched.__traceback__
                matched = groups("", (matched,))
                matched.__traceback__ = traceback
        elif isinstance(rest, groups):
            pair = rest.split(expected)
            if not isinstance(pair, tuple):
                raise TypeError(_type_name(rest) + ".split must return a tuple, not " + _type_name(pair))
            if len(pair) < 2:
                raise TypeError(_type_name(rest) + ".split must return a 2-tuple, got tuple of size "
                                + str(len(pair)))
            matched = pair[0]
            rest = pair[1]
    stack.append(rest)
    stack.append(matched)
    if matched is None:
        return None
    # The clause handles the part that matched.
    frame.handled[-1] = matched
    return _NEW_ERROR


def _collect_group(frame, stack, arg):
    """What an except* statement raises in the end, or None."""
    rest = stack.pop()
    found = stack.pop()
    original = stack.pop()
    if rest is not None:
        found.append(rest)
    groups = _groups()
    result = None
    if found and not isinstance(original, groups):
        result = found[0]
    elif found:
        raised = []
        kept = set()
        for error in found:
            if _same_origin(error, original):
                _add_leaves(error, groups, kept)
            else:
                raised.append(error)
        if kept:
            part = _with_leaves(original, groups, kept)
            if part is not None:
                raised.append(part)
        if len(raised) == 1:
            result = raised[0]
        elif raised:
            result = groups("", raised)
    stack.append(result)


def _same_origin(first, second):
    return (getattr(first, "__notes__", None) is getattr(second, "__notes__", None)
            and first.__traceback__ is second.__traceback__
            and first.__cause__ is second.__cause__
            and first.__context__ is second.__context__)


def _add_leaves(error, groups, found):
    if isinstance(error, groups):
        for item in error.exceptions:
            _add_leaves(item, groups, found)
    else:
        found.add(id(error))


def _with_leaves(group, groups, kept):
    return group.subgroup(lambda error: not isinstance(error, groups) and id(error) in kept)


def _groups():
    return _rare_builtin("BaseExceptionGroup")


# ------------------------------------------------------------------ annotations and type parameters


class _StandIns(dict):
    """The globals of an annotation function that runs without the values of
    its names: of all, or of those that have none in ``frame``."""

    def __init__(self, frame, given):
        self.frame = frame
        self.given = given

    def __missing__(self, name):
        if self.frame is not None:
            try:
                return _global(self.frame, name)
            except NameError:
                pass
        return self.given[name]


def _fake_globals(frame, stack, arg):
    """Whether annotationlib asks an annotation function for its result with
    stand-ins for names (annotationlib._FakeGlobals). That result is left in
    the function's argument."""
    asked = frame.fast[0]
    if asked > 2:
        raise NotImplementedError
    given = None if type(asked) is int else getattr(asked, "_pcc_names", None)
    stack.append(given is not None)
    if given is None:
        return
    every = asked.every
    code = frame.code
    fast = list(frame.fast)
    fast[0] = 2
    slot = code._size - len(code._freevars)
    for name in code._freevars:
        if name == "__classdict__":
            if every:
                fast[slot] = [{}]
        elif every or fast[slot][0] is _UNBOUND:
            fast[slot] = [given[name]]
        slot += 1
    frame.fast[0] = _start(_Frame(code, _StandIns(None if every else frame, given), None, frame.builtin_names, fast))


def _make_type_parameter(frame, stack, arg):
    import _pcc_type_parameters

    kind, bounded, has_default = frame.code._data[arg]
    default = stack.pop() if has_default else None
    bound = stack.pop() if bounded else None
    stack[-1] = _pcc_type_parameters.parameter(
        kind, stack[-1], bound if bounded == 1 else None, bound if bounded == 2 else None, default)


def _make_type_alias(frame, stack, arg):
    import _pcc_type_parameters

    value = stack.pop()
    parameters = stack.pop()
    stack[-1] = _pcc_type_parameters.alias(
        stack[-1], parameters, value, frame.global_names.get("__name__"))


def _set_type_parameters(frame, stack, arg):
    function = stack.pop()
    function.__type_params__ = stack[-1]
    stack[-1] = function


def _generic_base(frame, stack, arg):
    import _pcc_type_parameters

    stack[-1] = _pcc_type_parameters.generic(stack[-1])


_OPERATIONS = [
    _match_error, _build_dict, _build_set, _map_add, _set_add, _list_extend, _set_update, _dict_update,
    _dict_merge, _call_unpacked, _make_function, _load_cell, _make_cell, _clear_fast, _unary, _format,
    _join, _build_slice, _unpack_star, _raise, _delete_fast, _delete_name, _delete_global, _delete_deref,
    _delete_attr, _delete_subscript, _store_global, _import_name, _import_from, _import_star, _enter_with,
    _exit_with, _exit_error, _print, _load_class_deref, _load_class_global, _load_locals, _build_class,
    _assertion_error, _setup_annotations, _get_aiter, _get_anext, _enter_async, _exit_async, _exit_async_error,
    _match_sequence, _match_mapping, _match_keys, _match_class, _length, _match_rest, _match_group,
    _collect_group, _make_type_parameter, _make_type_alias, _set_type_parameters, _generic_base, _fake_globals,
    _bind_reader, _lazy_import, _convert, _make_interpolation, _make_template,
]


# ------------------------------------------------------------------ builtins


# What these names are in compiled code when it does not call them directly:
# functions that raise where they would need the local names of their caller.
_compiled_readers = {"globals": globals, "locals": locals, "vars": vars, "dir": dir}


def _caller(name):
    frame = _frames.active()
    if frame is None:
        raise NotImplementedError(name + "() of compiled code is only supported as a direct call")
    return frame


def _globals():
    if _frames.active() is None:
        return _compiled_readers["globals"]()
    return _caller("globals").global_names


def _locals():
    return _snapshot(_caller("locals"))


def _vars(*args):
    if len(args) > 1:
        raise TypeError("vars expected at most 1 argument, got " + str(len(args)))
    return vars(args[0]) if args else _snapshot(_caller("vars"))


def _dir(*args):
    if len(args) > 1:
        raise TypeError("dir expected at most 1 argument, got " + str(len(args)))
    return dir(args[0]) if args else sorted(_snapshot(_caller("dir")).keys())


def _super(*args):
    if not args:
        return _super_of(_caller("super"))
    if len(args) != 2:
        raise NotImplementedError("super() takes a class and an object here")
    return super(args[0], args[1])


def _compile(*args, **kwargs):
    frame = _frames.active()
    if frame is None:
        return run_compile(args, kwargs)
    return _read(frame, "compile", None, args, kwargs)


def _eval(*args, **kwargs):
    frame = _frames.active()
    if frame is None:
        return run_eval(args, kwargs)
    return _read(frame, "eval", None, args, kwargs)


def _exec(*args, **kwargs):
    frame = _frames.active()
    if frame is None:
        return run_exec(args, kwargs)
    return _read(frame, "exec", None, args, kwargs)


_globals.__name__ = _globals.__qualname__ = "globals"
_locals.__name__ = _locals.__qualname__ = "locals"
_vars.__name__ = _vars.__qualname__ = "vars"
_dir.__name__ = _dir.__qualname__ = "dir"
_compile.__name__ = _compile.__qualname__ = "compile"
_eval.__name__ = _eval.__qualname__ = "eval"
_exec.__name__ = _exec.__qualname__ = "exec"
if _NATIVE:
    _publish_builtin(_globals, "builtins", "globals", "source.globals")
    _publish_builtin(_locals, "builtins", "locals", "source.locals")
    _publish_builtin(_vars, "builtins", "vars", "source.vars")
    _publish_builtin(_dir, "builtins", "dir", "source.dir")
    _publish_builtin(_compile, "builtins", "compile", "source.compile")
    _publish_builtin(_eval, "builtins", "eval", "source.eval")
    _publish_builtin(_exec, "builtins", "exec", "source.exec")


# The builtins of the source, once it needs them.
_default_names = [None]
# id(function) -> name, for the builtins that read their caller.
_readers = {}


def _builtins():
    names = _default_names[0]
    if names is None:
        import builtins

        names = builtins.__dict__
        own = {"globals": _globals, "locals": _locals, "vars": _vars, "dir": _dir, "super": _super,
               "compile": _compile, "eval": _eval, "exec": _exec}
        if _NATIVE:
            for name in own:
                # A program that replaced one of them keeps its own.
                if name not in names or names[name] is _compiled_readers.get(name):
                    names[name] = own[name]
        else:
            for name in own:
                _readers[id(names[name])] = name
            names = dict(names)
            for name in ("compile", "eval", "exec"):
                names[name] = own[name]
        for name in own:
            _readers[id(names[name])] = name
        _readers[id(type)] = "type"
        _readers[id(getframe)] = "_getframe"
        _readers[id(_system_getframe)] = "_getframe"
        _default_names[0] = names
    return names


_system_getframe = sys._getframe


def _rare_builtin(name):
    """A builtin that is written in Python and imported when source names it."""
    names = _builtins()
    if name in names:
        return names[name]
    if name == "BaseExceptionGroup" or name == "ExceptionGroup":
        import _pcc_exception_groups

        value = getattr(_pcc_exception_groups, name)
    elif name == "aiter":
        value = aiter
    elif name == "anext":
        value = anext
    elif name == "_IncompleteInputError":
        import _pcc_incomplete

        value = _pcc_incomplete._IncompleteInputError
    else:
        return _END
    names[name] = value
    return value


def _builtin_names(global_names):
    """The builtins that source with these globals sees."""
    names = _direct(global_names, "__builtins__")
    if type(names) is dict:
        return names
    return _builtin_mapping(names)


def _builtin_mapping(names):
    if names is _END:
        return _builtins()
    if isinstance(names, type(sys)):
        names = names.__dict__
        if names is _builtins():
            return names
    return names


# ------------------------------------------------------------------ entry points


def _checked_source(source, name):
    if isinstance(source, str):
        return source
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if name == "compile":
        import _ast

        if isinstance(source, _ast.AST):
            return source
        raise TypeError("compile() arg 1 must be a string, bytes or AST object")
    raise TypeError(name + "() arg 1 must be a string, bytes or code object")


def _compiled(source, filename, mode, flags=0, optimize=-1, module=None):
    from _ast_parser import give_warning, parse_source, place_of
    import _ast

    def warn(message, node):
        place = place_of(filename, node)
        if give_warning(message, filename, place[1], module):
            raise SyntaxError(message, place)

    if optimize < 0:
        optimize = sys.flags.optimize
    if isinstance(source, _ast.AST):
        from _ast_parser import future_flags
        from _pcc_tree import checked

        tree = checked(source, mode)
        future_flags(tree, filename)
    else:
        tree = parse_source(source, filename, mode, flags, module)
    return _compile_tree(tree, filename, flags, optimize, warn)


def _tree(source, filename, mode, flags, optimize, module, version):
    """The tree for PyCF_ONLY_AST: of a source, or a copy of another tree."""
    from _ast_parser import FUTURE_ANNOTATIONS, future_flags, parse_source
    import _ast

    if isinstance(source, _ast.AST):
        from _pcc_tree import checked

        tree = checked(source, mode)
        found, _ = future_flags(tree, filename)
    else:
        tree = parse_source(source, filename, mode, flags, module, version)
        found, _ = future_flags(tree, filename)
    if optimize < 0:
        optimize = sys.flags.optimize
    folds = flags & _OPTIMIZED_AST == _OPTIMIZED_AST
    if folds or optimize >= 2:
        from _pcc_tree import optimized

        optimized(tree, optimize, folds, bool((flags | found) & FUTURE_ANNOTATIONS))
    return tree


def compile_string(source, filename, start):
    """Py_CompileString: ``start`` is Py_single_input, Py_file_input or Py_eval_input."""
    if start not in (256, 257, 258):
        raise ValueError("compile_string() takes Py_single_input, Py_file_input or Py_eval_input")
    mode = "single" if start == 256 else "exec" if start == 257 else "eval"
    return _compiled(_checked_source(source, "compile"), filename, mode)


_COMPILE_PARAMETERS = (
    "source", "filename", "mode", "flags", "dont_inherit", "optimize", "module", "_feature_version",
)


def _compile_int(value):
    value = operator.index(value)
    if value < -2147483648 or value > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return value


def run_compile(args, kwargs, inherited=0):
    """Bind CPython's compile arguments before parsing. ``inherited`` are the
    __future__ flags of the calling source."""
    count = len(args)
    total = count + len(kwargs)
    if total > 8:
        raise TypeError("compile() takes at most 8 arguments (" + str(total) + " given)")
    if count > 6:
        raise TypeError("compile() takes at most 6 positional arguments (" + str(count) + " given)")
    values = [None, None, None, 0, False, -1, None, -1]
    for index in range(count):
        values[index] = args[index]
    for index in range(count, 3):
        name = _COMPILE_PARAMETERS[index]
        if name not in kwargs:
            raise TypeError("compile() missing required argument '" + name
                            + "' (pos " + str(index + 1) + ")")
    for name in kwargs:
        if name not in _COMPILE_PARAMETERS:
            raise TypeError("compile() got an unexpected keyword argument '" + name + "'")
        position = _COMPILE_PARAMETERS.index(name)
        if position < count:
            raise TypeError("argument for compile() given by name ('" + name
                            + "') and position (" + str(position + 1) + ")")
        values[position] = kwargs[name]
    filename = os.fsdecode(values[1])
    if "\0" in filename:
        raise ValueError("embedded null character")
    mode = values[2]
    if not isinstance(mode, str):
        raise TypeError("compile() argument 'mode' must be str, not "
                        + ("None" if mode is None else _type_name(mode)))
    if "\0" in mode:
        raise ValueError("embedded null character")
    flags = _compile_int(values[3])
    # The truth conversion can itself call user code or raise.
    dont_inherit = bool(values[4])
    optimize = _compile_int(values[5])
    module = values[6]
    if module is not None and not isinstance(module, str):
        raise TypeError("compile() argument 'module' must be str or None, not " + _type_name(module))
    feature_version = _compile_int(values[7])
    if flags & ~0x1fef610:
        raise ValueError("compile(): unrecognised flags")
    if optimize < -1 or optimize > 2:
        raise ValueError("compile(): invalid optimize value")
    if not dont_inherit:
        flags |= inherited
    only_ast = bool(flags & _ONLY_AST)
    if mode == "func_type":
        if not only_ast:
            raise ValueError("compile() mode 'func_type' requires flag PyCF_ONLY_AST")
    elif mode not in ("exec", "eval", "single"):
        raise ValueError("compile() mode must be 'exec', 'eval', 'single' or 'func_type'" if only_ast
                         else "compile() mode must be 'exec', 'eval' or 'single'")
    source = _checked_source(values[0], "compile")
    if only_ast:
        version = feature_version if feature_version >= 0 else sys.version_info[1]
        return _tree(source, filename, mode, flags, optimize, module, version)
    return _compiled(source, filename, mode, flags, optimize, module)


def eval_code(code, global_names, local_names, closure=()):
    """Run a code object: PyEval_EvalCode and what eval() and exec() do."""
    if type(code) is not _Code:
        raise TypeError("PyEval_EvalCode requires a code object")
    if type(global_names) is not dict and not _is_globals(global_names):
        raise TypeError("globals must be a dict or a frozendict")
    if local_names is None:
        local_names = global_names
    if type(local_names) is not dict and not _is_mapping(local_names):
        raise TypeError("locals must be a mapping")
    # Module-level code usually has neither slots nor cells. Keep a fresh
    # list for every activation, including frames retained by user code.
    if code._size == 0 and not closure:
        fast = []
    else:
        fast = [_UNBOUND] * (code._size - len(code._freevars))
        for slot in code._cells:
            fast[slot] = [_UNBOUND]
        fast.extend(closure)
    if code._flags & 1:
        local_names = None
    frame = _Frame(code, global_names, local_names, _builtin_names(global_names), fast)
    module = _direct(global_names, "__name__")
    if module is not _END:
        frame.module_at_entry = module
    kind = code._flags & (_GENERATOR | _COROUTINE | _ASYNC_GENERATOR)
    if kind == _COROUTINE:
        return _described(_await(frame), frame)
    if kind == _GENERATOR:
        return _described(_generate(frame), frame)
    if kind:
        return _frames.described_async(_generate_async(frame), frame)
    return _start(frame)


def _needs_globals(name):
    raise NotImplementedError(
        name + "() without a globals dictionary is not supported yet; "
        "pass the namespaces")


def _module_that_calls(name):
    """The globals of the compiled module whose body calls eval or exec as a
    value, ``getattr(builtins, "exec")(source)``. A compiled function does not
    have its local names."""
    frame = sys._getframe(0)
    while frame is not None and frame.f_globals is globals():
        frame = frame.f_back
    if frame is None or frame.f_code.co_name != "<module>":
        _needs_globals(name)
    return frame.f_globals


def _is_closed(code):
    """Whether an expression can run without namespaces: it names nothing and
    calls nothing that could look at its caller."""
    return not code._names and not code._size and 60 not in code._ops and -60 not in code._ops


def _evaluate(source, global_names, local_names, inherited=0):
    return _evaluate_arguments("eval", (source, global_names, local_names), inherited)


def _check_namespaces(name, global_names, local_names):
    if name == "eval":
        if local_names is not None and not _is_mapping(local_names):
            raise TypeError("locals must be a mapping")
        if global_names is not None and not _is_globals(global_names):
            raise TypeError("globals must be a real dict or a frozendict; try eval(expr, {}, mapping)"
                            if _is_mapping(global_names) else "globals must be a dict or a frozendict")
    else:
        if global_names is None:
            _needs_globals("exec")
        if not _is_globals(global_names):
            raise TypeError("exec() globals must be a dict or a frozendict, not " + _type_name(global_names))
        if local_names is not None and not _is_mapping(local_names):
            raise TypeError("locals must be a mapping or None, not " + _type_name(local_names))


def _evaluate_arguments(name, values, inherited=0, frame=None):
    """Positional arguments can be used directly. Keywords are bound first."""
    count = len(values)
    source = values[0]
    global_names = values[1] if count > 1 else None
    local_names = values[2] if count > 2 else None
    closure = values[3] if count > 3 else None
    if global_names is None:
        if frame is None:
            frame = _frames.active()
        if frame is not None:
            global_names = frame.global_names
            if local_names is None:
                local_names = _snapshot(frame)
        elif name == "exec":
            global_names = _module_that_calls(name)
    if type(global_names) is not dict or (local_names is not None and type(local_names) is not dict):
        _check_namespaces(name, global_names, local_names)
    if type(global_names) is dict:
        if "__builtins__" not in global_names:
            global_names["__builtins__"] = _builtins()
    elif isinstance(global_names, dict):
        if not dict.__contains__(global_names, "__builtins__"):
            _set_global(global_names, "__builtins__", _builtins())
    elif global_names is not None and "__builtins__" not in global_names:
        raise TypeError("cannot assign __builtins__ to frozendict globals")
    cells = ()
    if type(source) is _Code:
        code = source
        if name == "eval":
            if code._freevars:
                raise TypeError("code object passed to eval() may not contain free variables")
        elif not code._freevars:
            if closure is not None:
                raise TypeError("cannot use a closure with this code object")
        elif type(closure) is not tuple or len(closure) != len(code._freevars) or not _are_cells(closure):
            raise TypeError("code object requires a closure of exactly length " + str(len(code._freevars)))
        else:
            cells = [_variable(cell) for cell in closure]
        closed = False
    else:
        if closure is not None:
            raise TypeError("closure can only be used when source is a code object")
        source = _checked_source(source, name)
        if name == "eval":
            source = source.lstrip(" \t" if isinstance(source, str) else b" \t")
        module = None if global_names is None else _direct(global_names, "__name__")
        code = _compiled(source, _FILENAME, name, inherited,
                         module=module if isinstance(module, str) else None)
        closed = global_names is None and _is_closed(code)
    if closed:
        global_names = {}
    elif global_names is None:
        global_names = _module_that_calls(name)
        if "__builtins__" not in global_names:
            global_names["__builtins__"] = _builtins()
    result = eval_code(code, global_names, local_names, cells)
    return result if name == "eval" else None


def _are_cells(values):
    from types import CellType

    for value in values:
        if type(value) is not CellType:
            return False
    return True


def _variable(cell):
    """The list that holds the variable of ``cell``, or what stands for it."""
    held = _source_variable(cell) if _NATIVE else None
    return _GivenCell(cell) if held is None else held


def run_source_file(source, filename, namespace):
    """Run the bytes of a module's source file in the module's namespace."""
    if "__builtins__" not in namespace:
        namespace["__builtins__"] = _builtins()
    eval_code(_compiled(source, filename, "exec"), namespace, namespace)


def _bound_arguments(name, args, kwargs, keywords):
    """The source and the optional arguments ``keywords`` name, bound as
    CPython binds them."""
    count = len(args)
    if count < 1:
        raise TypeError(name + "() takes at least 1 positional argument (0 given)")
    if count + len(kwargs) > 1 + len(keywords):
        raise TypeError(name + "() takes at most " + str(1 + len(keywords))
                        + " arguments (" + str(count + len(kwargs)) + " given)")
    if count > 3:
        raise TypeError(name + "() takes at most 3 positional arguments (" + str(count) + " given)")
    if not kwargs:
        return args
    values = [args[0], None, None, None]
    for index in range(1, count):
        values[index] = args[index]
    for keyword in kwargs:
        if keyword not in keywords:
            raise TypeError(name + "() got an unexpected keyword argument '"
                            + keyword + "'")
        position = keywords.index(keyword) + 1
        if position < count:
            raise TypeError("argument for " + name + "() given by name ('" + keyword
                            + "') and position (" + str(position + 1) + ")")
        values[position] = kwargs[keyword]
    return values


def _is_mapping(value):
    """What CPython takes for a mapping: also a list, which then refuses names."""
    return isinstance(value, dict) or hasattr(type(value), "__getitem__")


def _is_frozendict(kind):
    # The module of the type is not loaded in a program that does not name it.
    return kind.__name__ == "frozendict" and kind.__module__ == "builtins"


def _is_globals(value):
    if isinstance(value, dict):
        return True
    for base in type(value).__mro__:
        if _is_frozendict(base):
            return True
    return False


def _plain_module(code: _Code) -> bool:
    return (code._size == 0 and not code._freevars
            and not code._flags & (1 | _GENERATOR | _COROUTINE | _ASYNC_GENERATOR))


def _run_module(code: _Code, namespace: dict):
    """Two positional arguments already bind an ordinary module and its
    globals. Preserve both dictionary operations in their original order.
    In particular a callback can replace the builtins between executions.
    """
    if "__builtins__" not in namespace:
        namespace["__builtins__"] = _builtins()
    names = namespace.get("__builtins__", _END)
    if type(names) is not dict:
        names = _builtin_mapping(names)
    frame = _Frame(code, namespace, namespace, names, [])
    module = namespace.get("__name__", _END)
    if module is not _END:
        frame.module_at_entry = module
    return _start(frame)


def run_in_namespace(name, source, namespace):
    """Two positional arguments, already bound in source order."""
    if type(source) is _Code and type(namespace) is dict and _plain_module(source):
        return _run_module(source, namespace)
    return _evaluate_arguments(name, (source, namespace))


def run_eval(args, kwargs):
    if len(args) == 2 and not kwargs:
        return run_in_namespace("eval", args[0], args[1])
    return _evaluate_arguments("eval", _bound_arguments("eval", args, kwargs, ("globals", "locals")))


def run_exec(args, kwargs):
    if len(args) == 2 and not kwargs:
        run_in_namespace("exec", args[0], args[1])
        return None
    _evaluate_arguments(
        "exec", _bound_arguments("exec", args, kwargs, ("globals", "locals", "closure")))
