"""The builtin ``frozendict`` of CPython 3.15 (PEP 814).

A module that names ``frozendict`` without binding it imports the class from
here (pcc.frontends.python.frozendict_builtin). An instance keeps its items in
one ordinary dict that nothing hands out for writing.
"""

import sys
from pcc.extern import c_int64, c_obj, extern

_get_ident = extern("py_threading_get_ident", (), c_int64)
_finish_type = extern("py_frozendict_type_init", (c_obj,), c_int64)


def _alias(cls, item):
    from _pcc_type_alias import GenericAlias

    return GenericAlias(cls, item)


def _refused_key(error):
    """``error``, naming this type when it is dict's refusal of a key."""
    text = str(error)
    refusal = " as a dict key ("
    if text.startswith("cannot use ") and refusal in text:
        return TypeError(text.replace(refusal, " as a frozendict key (", 1))
    return error


class frozendict:
    """frozendict() -> new empty immutable dictionary
frozendict(mapping) -> new immutable dictionary initialized from a mapping
    object's (key, value) pairs
frozendict(iterable) -> new immutable dictionary initialized as if via:
    d = {}
    for k, v in iterable:
        d[k] = v
    d = frozendict(d)
frozendict(**kwargs) -> new immutable dictionary initialized with the name=value
    pairs in the keyword argument list.  For example:  frozendict(one=1, two=2)"""

    __slots__ = ("__items", "__hash")

    def __new__(cls, /, *args, **kwargs):
        if len(args) > 1:
            raise TypeError(cls.__name__ + " expected at most 1 argument, got " + str(len(args)))
        # The binder gives every call its own **kwargs dict, including
        # calls with no keywords. Use its empty table for a shallow copy
        # without ever sharing the caller's mutable mapping.
        items: dict = kwargs
        if args:
            source = args[0]
            if type(source) is dict and not kwargs:
                items.update(source)
            else:
                if cls is frozendict and type(source) is frozendict and not kwargs:
                    return source
                if isinstance(source, frozendict):
                    items = dict(source.__items)
                elif isinstance(source, dict):
                    items = dict(source)
                else:
                    try:
                        items = dict(source)
                    except TypeError as error:
                        raise _refused_key(error) from None
                if kwargs:
                    items.update(kwargs)
        self = object.__new__(cls)
        self.__items = items
        self.__hash = None
        return self

    def __getitem__(self, key):
        try:
            items: dict = self.__items
            return items[key]
        except KeyError:
            missing = getattr(type(self), "__missing__", None)
            if missing is None:
                raise
        except TypeError as error:
            raise _refused_key(error) from None
        return missing(self, key)

    def __contains__(self, key):
        try:
            return key in self.__items
        except TypeError as error:
            raise _refused_key(error) from None

    def __len__(self):
        return len(self.__items)

    def __iter__(self):
        return iter(self.__items)

    def __reversed__(self):
        return reversed(self.__items)

    def __repr__(self):
        text = _items_repr(self, self.__items) if self.__items else ""
        return type(self).__name__ + "(" + text + ")"

    def __hash__(self):
        if self.__hash is None:
            for value in self.__items.values():
                hash(value)
            self.__hash = hash(frozenset(self.__items.items()))
        return self.__hash

    def __eq__(self, other):
        if isinstance(other, frozendict):
            return self.__items == other.__items
        if isinstance(other, dict):
            return self.__items == other
        return NotImplemented

    def __ne__(self, other):
        equal = self.__eq__(other)
        return equal if equal is NotImplemented else not equal

    def __or__(self, other):
        if isinstance(other, frozendict):
            return frozendict(self.__items | other.__items)
        if isinstance(other, dict):
            merged = dict(self.__items)
            merged.update(other)
            return frozendict(merged)
        return NotImplemented

    def __ror__(self, other):
        if isinstance(other, dict):
            merged = dict(other)
            merged.update(self.__items)
            return merged
        return NotImplemented

    def __getnewargs__(self):
        return (dict(self.__items),)

    def get(self, key, default=None, /):
        """Return the value for key if key is in the dictionary, else default."""
        try:
            return self.__items.get(key, default)
        except TypeError as error:
            raise _refused_key(error) from None

    def keys(self):
        """Return a set-like object providing a view on the dict's keys."""
        return self.__items.keys()

    def values(self):
        """Return an object providing a view on the dict's values."""
        return self.__items.values()

    def items(self):
        """Return a set-like object providing a view on the dict's items."""
        return self.__items.items()

    def copy(self):
        """Return a shallow copy of the frozendict."""
        if type(self) is frozendict:
            return self
        return frozendict(self.__items)

    @classmethod
    def fromkeys(cls, iterable, value=None, /):
        """Create a new frozendict with keys from iterable and values set to value."""
        try:
            items = dict.fromkeys(iterable, value)
        except TypeError as error:
            raise _refused_key(error) from None
        return cls(items)

    __class_getitem__ = classmethod(_alias)


# What each thread is formatting: a frozendict met inside itself is "{...}".
_formatting = {}


def _items_repr(value, items):
    thread = _get_ident()
    active = _formatting.setdefault(thread, [])
    for entry in active:
        if entry is value:
            return "{...}"
    active.append(value)
    try:
        return repr(items)
    finally:
        active.pop()
        if not active:
            _formatting.pop(thread, None)


frozendict.__module__ = "builtins"
if _finish_type(frozendict) != 0:
    raise SystemError("frozendict type was not initialized")
# collections.abc registers the class itself when it runs after this module.
# A program that never imports it does not pay for it.
_abc = sys.modules.get("collections.abc")
if _abc is not None:
    _abc.Mapping.register(frozendict)
