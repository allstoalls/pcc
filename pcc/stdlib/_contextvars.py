"""Context variables: CPython's C module ``_contextvars``.

A thread's current context is the one of the innermost ``Context.run()``. A
thread outside every ``run()`` gets a context of its own the first time that
it sets or copies something.
"""
from _pcc_type_alias import GenericAlias
from _thread import _forget_nothing, _LocalState, _thread_states, _weakref_new
from pcc.extern import c_int64, c_obj, c_void, extern

# CPython has these functions in C: they are in no traceback, and a signal's
# handler runs before or after one of them, never inside it. One that raised in
# PyContext_Enter() would leave its caller in a context that it cannot exit.
__pcc_builtin_functions__ = True
__pcc_recursion_counts__ = ()

__all__ = ('Context', 'ContextVar', 'Token', 'copy_context')


class _Missing:
    def __repr__(self):
        return "<Token.MISSING>"


# Token.MISSING can itself be a default or a bound value. Keep absence
# distinct until old_value reports it, so reset can restore either state.
_MISSING = object()
_TOKEN_MISSING = _Missing()

# Identifies the calling thread, or the calling virtual thread, whose key is
# below zero.
_thread_key: "extern" = extern("py_threading_state_key", (), c_int64)
_virtual_thread: "extern" = extern("py_virtual_thread_current", (), c_obj)
# Follows each change of the calling thread's current context, or of which one
# it is. The argument keeps what the change took out alive until the call.
_changed: "extern" = extern("py_context_changed", (c_obj,), c_void)

# Thread key -> its current context. A thread's entry goes when the thread
# ends, as the attributes of threading.local() do.
_state = _LocalState((), {}, False)
_current = _state.dicts
# A virtual thread's key -> the weak reference that removes its entry.
_endings = {}


def _forget_with_virtual_thread(key):
    def forget(_):
        _current.pop(key, None)
        _endings.pop(key, None)

    _endings[key] = _weakref_new(_virtual_thread(), forget)


def _current_context():
    key = _thread_key()
    context = _current.get(key)
    if context is None:
        context = Context()
        _current[key] = context
        if key < 0:
            _forget_with_virtual_thread(key)
        else:
            states = _thread_states.get(key)
            if states is not None:
                states.append(_weakref_new(_state, _forget_nothing))
    return context


class Token:
    """What ``ContextVar.set()`` returns, for ``ContextVar.reset()``."""

    MISSING = _TOKEN_MISSING

    def __init__(self, context, var, old_value):
        self._context = context
        self._var = var
        self._old_value = old_value
        self._used = False

    @property
    def var(self):
        return self._var

    @property
    def old_value(self):
        if self._old_value is _MISSING:
            return _TOKEN_MISSING
        return self._old_value

    def __class_getitem__(cls, item, /):
        return GenericAlias(cls, item)

    def __repr__(self):
        used = " used" if self._used else ""
        return f"<Token{used} var={self._var!r} at {id(self):#x}>"

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self._var.reset(self)


class ContextVar:
    def __init__(self, name, *, default=_MISSING):
        if not isinstance(name, str):
            raise TypeError("context variable name must be a str")
        self._name = name
        self._default = default
        _changed(None)

    def __class_getitem__(cls, item, /):
        return GenericAlias(cls, item)

    @property
    def name(self):
        return self._name

    def get(self, default=_MISSING, /):
        context = _current.get(_thread_key())
        if context is not None:
            value = context._data.get(self, _MISSING)
            if value is not _MISSING:
                return value
        if default is not _MISSING:
            return default
        if self._default is not _MISSING:
            return self._default
        raise LookupError(self)

    def set(self, value, /):
        context = _current_context()
        token = Token(context, self, context._data.get(self, _MISSING))
        context._data[self] = value
        _changed(token)
        return token

    def reset(self, token, /):
        if not isinstance(token, Token):
            raise TypeError(f"expected an instance of Token, got {token!r}")
        if token._used:
            raise RuntimeError(f"{token!r} has already been used once")
        if token._var is not self:
            raise ValueError(f"{token!r} was created by a different ContextVar")
        context = _current.get(_thread_key())
        if token._context is not context:
            raise ValueError(f"{token!r} was created in a different Context")
        token._used = True
        if token._old_value is _MISSING:
            removed = context._data.pop(self, None)
        else:
            removed = context._data.get(self)
            context._data[self] = token._old_value
        _changed(removed)

    def __repr__(self):
        default = "" if self._default is _MISSING else f" default={self._default!r}"
        return f"<ContextVar name={self._name!r}{default} at {id(self):#x}>"


class Context:
    def __init__(self):
        self._data = {}
        self._entered = False
        self._previous = None

    def run(self, callable, /, *args, **kwargs):
        previous = self._enter()
        try:
            if kwargs:
                return callable(*args, **kwargs)
            return callable(*args)
        finally:
            self._leave(previous)

    def _enter(self):
        """Make this the thread's context; return the one before it, if any."""
        if self._entered:
            raise RuntimeError(f"cannot enter context: {self!r} is already entered")
        key = _thread_key()
        previous = _current.get(key)
        self._entered = True
        self._previous = previous
        _current[key] = self
        _changed(previous)
        return previous

    def _leave(self, previous):
        self._entered = False
        self._previous = None
        if previous is None:
            _current.pop(_thread_key(), None)
        else:
            _current[_thread_key()] = previous
        _changed(self)

    def _exit(self):
        """PyContext_Exit()."""
        if not self._entered:
            raise RuntimeError(f"cannot exit context: {self!r} has not been entered")
        if _current.get(_thread_key()) is not self:
            raise RuntimeError("cannot exit context: thread state references a different context object")
        self._leave(self._previous)

    def copy(self):
        context = Context()
        context._data = self._data.copy()
        return context

    def get(self, var, default=None, /):
        _check_variable(var)
        return self._data.get(var, default)

    def keys(self):
        return self._data.keys()

    def values(self):
        return self._data.values()

    def items(self):
        return self._data.items()

    def __getitem__(self, var):
        _check_variable(var)
        return self._data[var]

    def __contains__(self, var):
        _check_variable(var)
        return var in self._data

    def __eq__(self, other):
        if not isinstance(other, Context):
            return NotImplemented
        return self._data == other._data

    __hash__ = None

    def __len__(self):
        return len(self._data)

    def __iter__(self):
        return iter(self._data)


def _check_variable(var):
    if not isinstance(var, ContextVar):
        raise TypeError(f"a ContextVar key was expected, got {var!r}")


def copy_context():
    """A copy of the current context."""
    return _current_context().copy()
