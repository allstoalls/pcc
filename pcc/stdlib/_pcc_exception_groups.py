"""BaseExceptionGroup, ExceptionGroup and the run-time part of ``except*``.

CPython writes these in C (PEP 654). The compiler imports the two classes into
a module that names them, and turns an ``except*`` statement into ordinary
statements with either private local slots or an ``ExceptStar`` context.
"""
from __future__ import annotations

from _pcc_type_alias import GenericAlias as _GenericAlias

from pcc.extern import c_int64, c_obj, c_void, extern

_set_handled = extern("py_handled_context_set", (c_obj,), c_void)
_classify = extern("py_exc_group_classify", (c_obj,), c_int64)
_mark_layout = extern("py_exc_mark_group_layout", (c_obj,), c_void)
_new_group = extern("py_exc_group_new", (c_obj, c_obj, c_obj), c_obj)
_field = extern("py_exc_group_field", (c_obj, c_int64), c_obj)
_init_exception = extern("py_exc_init", (c_obj, c_int64, c_obj, c_obj), c_int64)
_copy_metadata = extern("py_exc_group_copy_metadata", (c_obj, c_obj), c_void)


def _is_sequence(value):
    """What C's PySequence_Check answers: indexable, and not a dict."""
    kind = type(value)
    if kind is list or kind is tuple:
        return True
    return hasattr(kind, "__getitem__") and not isinstance(value, dict)


def _is_exception_class(value):
    return isinstance(value, type) and issubclass(value, BaseException)


def _matches_by_type(condition):
    """Validate once. Type matches need no closure or per-child Python call."""
    if _is_exception_class(condition):
        return True
    if isinstance(condition, tuple):
        for item in condition:
            if not _is_exception_class(item):
                break
        else:
            return True
    elif callable(condition) and not isinstance(condition, type):
        return False
    raise TypeError("expected an exception type, a tuple of exception types, "
                    "or a callable (other than a class)")


def _subset(group, exceptions):
    """The group ``group`` derives for some of its exceptions, or None."""
    if not exceptions:
        return None
    result = group.derive(exceptions)
    if not isinstance(result, BaseExceptionGroup):
        raise TypeError("derive must return an instance of BaseExceptionGroup")
    _copy_metadata(group, result)
    notes = getattr(group, "__notes__", None)
    if notes is not None and _is_sequence(notes):
        # Each part has its own list, so a note added to one stays there.
        result.__notes__ = list(notes)
    return result


def _split(exc, condition, with_rest):
    """The selected part of ``exc`` and the rest, in traversal order."""
    by_type = _matches_by_type(condition)
    if (isinstance(exc, condition) if by_type else condition(exc)):
        return exc, None
    return _split_group(exc, condition, by_type, with_rest)


def _split_group(group, condition, by_type, with_rest):
    """Visit each child once, descending only into unmatched groups."""
    matched = []
    rest = [] if with_rest else None
    for item in _field(group, 1):
        if (isinstance(item, condition) if by_type else condition(item)):
            matched.append(item)
        elif isinstance(item, BaseExceptionGroup):
            accepted, other = _split_group(item, condition, by_type, with_rest)
            if accepted is not None:
                matched.append(accepted)
            if with_rest and other is not None:
                rest.append(other)
        elif with_rest:
            rest.append(item)
    return _subset(group, matched), _subset(group, rest)


class BaseExceptionGroup(BaseException):
    """A combination of multiple unrelated exceptions."""

    __module__ = "builtins"

    def __new__(cls, *args, **kwargs):
        if cls is not BaseExceptionGroup and cls is not ExceptionGroup:
            if not isinstance(cls, type):
                raise TypeError(f"BaseExceptionGroup.__new__(X): X is not a type object ({type(cls).__name__})")
            if not issubclass(cls, BaseExceptionGroup):
                raise TypeError(f"BaseExceptionGroup.__new__({cls.__name__}): {cls.__name__} "
                                "is not a subtype of BaseExceptionGroup")
        if len(args) != 2:
            raise TypeError("BaseExceptionGroup.__new__() takes exactly 2 arguments "
                            f"({len(args)} given)")
        message, exceptions = args
        if not isinstance(message, str):
            raise TypeError("BaseExceptionGroup.__new__() argument 1 must be str, "
                            f"not {type(message).__name__}")
        kind = type(exceptions)
        plain = kind is list or kind is tuple
        if not plain and not _is_sequence(exceptions):
            raise TypeError("second argument (exceptions) must be a sequence")
        items = tuple(exceptions)
        if not items:
            raise ValueError("second argument (exceptions) must be a non-empty sequence")
        only_exceptions = _classify(items)
        if only_exceptions < 0:
            index = -1 - only_exceptions
            raise ValueError(f"Item {index} of second argument (exceptions) is not an exception")
        if cls is BaseExceptionGroup:
            if only_exceptions:
                cls = ExceptionGroup
        elif not only_exceptions and issubclass(cls, Exception):
            if cls is ExceptionGroup:
                raise TypeError("Cannot nest BaseExceptions in an ExceptionGroup")
            raise TypeError(f"Cannot nest BaseExceptions in {cls.__name__!r}")
        # Only the argument tuple retains the caller's mutable sequence.
        # The group fields never pass through a subclass's attribute hooks.
        shown = None if plain or isinstance(exceptions, (list, tuple)) else repr(exceptions)
        return _new_group(cls, args, (message, items, shown))

    def __init__(self, *args, **kwargs):
        if kwargs:
            raise TypeError(f"{type(self).__name__}() takes no keyword arguments")
        # BaseException's initializer consumes the positional tuple directly.
        # Keep the descriptor's own diagnostic for a bad unbound receiver.
        if _init_exception(self, 0, args, kwargs) == -2:
            BaseException.__init__(self, *args)

    @property
    def message(self):
        """exception message"""
        return _field(self, 0)

    @message.setter
    def message(self, value):
        raise AttributeError("readonly attribute")

    @property
    def exceptions(self):
        """nested exceptions"""
        return _field(self, 1)

    @exceptions.setter
    def exceptions(self, value):
        raise AttributeError("readonly attribute")

    def __str__(self):
        count = len(_field(self, 1))
        return f"{_field(self, 0)} ({count} sub-exception{'s' if count > 1 else ''})"

    def __repr__(self):
        shown = _field(self, 2)
        if shown is None:
            args = self.args
            if len(args) == 2 and isinstance(args[1], list):
                shown = repr(list(_field(self, 1)))
            else:
                shown = repr(_field(self, 1))
        return f"{type(self).__name__}({_field(self, 0)!r}, {shown})"

    def derive(self, *args):
        if len(args) != 1:
            raise TypeError("BaseExceptionGroup.derive() takes exactly one argument "
                            f"({len(args)} given)")
        # This implementation always derives a builtin group. Its __new__
        # validates the sequence, selects the type and sets BaseException.args.
        # Keep group.derive itself dynamic so overrides still see the list.
        return BaseExceptionGroup.__new__(BaseExceptionGroup, _field(self, 0), args[0])

    def split(self, *args):
        if len(args) != 1:
            raise TypeError("BaseExceptionGroup.split() takes exactly one argument "
                            f"({len(args)} given)")
        return _split(self, args[0], True)

    def subgroup(self, *args):
        if len(args) != 1:
            raise TypeError("BaseExceptionGroup.subgroup() takes exactly one argument "
                            f"({len(args)} given)")
        return _split(self, args[0], False)[0]

    @classmethod
    def __class_getitem__(cls, item, /):
        """Exception groups are generic over the type of their contained exceptions"""
        return _GenericAlias(cls, item)


_mark_layout(BaseExceptionGroup)


class ExceptionGroup(BaseExceptionGroup, Exception):
    __module__ = "builtins"


# --- except* -------------------------------------------------------------------

def _check_star_type(kind):
    items = kind if isinstance(kind, tuple) else (kind,)
    for item in items:
        if not _is_exception_class(item):
            raise TypeError("catching classes that do not inherit from "
                            "BaseException is not allowed")
    for item in items:
        if issubclass(item, BaseExceptionGroup):
            raise TypeError("catching ExceptionGroup with except* is not allowed. "
                            "Use except instead.")


def _leaf_ids(exc, found):
    if isinstance(exc, BaseExceptionGroup):
        for item in _field(exc, 1):
            _leaf_ids(item, found)
    else:
        found.add(id(exc))


def _same_metadata(first, second):
    return (getattr(first, "__notes__", None) is getattr(second, "__notes__", None)
            and first.__traceback__ is second.__traceback__
            and first.__cause__ is second.__cause__
            and first.__context__ is second.__context__)


def _star_match(rest, kind):
    """Select one clause. Even an exhausted remainder must validate its type."""
    _check_star_type(kind)
    if rest is None:
        return None, None
    if isinstance(rest, kind):
        matched = rest
        if not isinstance(rest, BaseExceptionGroup):
            matched = BaseExceptionGroup("", (rest,))
        pair = matched, None
    elif isinstance(rest, BaseExceptionGroup):
        pair = rest.split(kind)
        if type(pair) is not tuple:
            raise TypeError(f"{type(rest).__name__}.split must return a tuple, "
                            f"not {type(pair).__name__}")
        size = len(pair)
        if size < 2:
            raise TypeError(f"{type(rest).__name__}.split must return a 2-tuple, "
                            f"got tuple of size {size}")
        # CPython requires an exact tuple but ignores extra items.
        if size != 2:
            pair = pair[0], pair[1]
        matched = pair[0]
    else:
        return None, rest
    if matched is not None:
        _set_handled(matched)
    return pair


def _star_leave(original):
    _set_handled(original)


def _star_add(pending, exc):
    if pending is None:
        return [exc]
    pending.append(exc)
    return pending


def _star_finish(original, rest, pending):
    # The scalar path only materializes the merge context when some
    # exception was raised or a subgroup remains unhandled.
    context = ExceptStar(original)
    context.rest = rest
    context.raised = pending
    return context.finish()


class ExceptStar:
    """One execution of an ``except*`` statement's handlers.

    ``match`` selects what a clause handles and makes it the exception being
    handled; ``leave`` ends the clause. ``finish`` combines what the clauses
    raised with what none of them handled, makes that the exception being
    handled for a bare ``raise``, and returns whether there is any.
    """

    __slots__ = ("original", "rest", "raised", "matched")

    def __init__(self, exc):
        self.original = exc
        self.rest = exc
        self.raised = None
        self.matched = None

    def match(self, kind):
        self.matched, self.rest = _star_match(self.rest, kind)
        return self.matched is not None

    def add(self, exc):
        self.raised = _star_add(self.raised, exc)

    def leave(self):
        self.matched = None
        _set_handled(self.original)

    def finish(self):
        if self.raised is None and self.rest is None:
            return False
        result = self._remaining()
        self.rest = None
        self.raised = None
        if result is None:
            return False
        _set_handled(result)
        return True

    def _remaining(self):
        original = self.original
        found = [] if self.raised is None else self.raised
        if self.rest is not None:
            found.append(self.rest)
        if not found:
            return None
        if not isinstance(original, BaseExceptionGroup):
            # A lone exception, wrapped for its clause: only one clause can
            # have run, so there is at most one exception to raise.
            return found[0]
        raised = []
        reraised = set()
        for exc in found:
            if _same_metadata(exc, original):
                _leaf_ids(exc, reraised)
            else:
                raised.append(exc)
        if reraised:
            kept = _split(original, lambda exc: id(exc) in reraised, False)[0]
            if kept is not None:
                raised.append(kept)
        if len(raised) == 1:
            return raised[0]
        return BaseExceptionGroup("", raised) if raised else None
