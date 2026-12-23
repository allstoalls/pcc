"""The abstract base classes of :mod:`collections.abc`.

isinstance() and issubclass() accept three kinds of class, as in CPython: one
that inherits from the ABC, one passed to ``register``, and, for the ABCs with
a ``__subclasshook__``, one that defines the ABC's methods. The other methods
are the mixins a subclass inherits.

Two things are pcc's own. pcc has no separate mappingproxy type for a class
namespace, so types.MappingProxyType alone is registered as a Mapping. And the
namespaces of some builtin types do not list their special methods;
``_check_methods`` knows those.
"""
from __future__ import annotations

import sys
from abc import ABCMeta, abstractmethod
from types import GenericAlias, MappingProxyType

__all__ = [
    "Awaitable", "Coroutine", "AsyncIterable", "AsyncIterator", "AsyncGenerator",
    "Hashable", "Iterable", "Iterator", "Generator", "Reversible", "Sized",
    "Container", "Callable", "Collection", "Set", "MutableSet", "Mapping",
    "MutableMapping", "MappingView", "KeysView", "ItemsView", "ValuesView",
    "Sequence", "MutableSequence", "Buffer",
]

_MISSING = object()


# --- the builtin types without a name of their own ---------------------------

def _plain_function():
    pass


def _plain_generator():
    yield


async def _plain_coroutine():
    pass


async def _plain_async_generator():
    yield


class _WithMethod:
    def method(self):
        pass


def _coroutine_type():
    coroutine = _plain_coroutine()
    found = type(coroutine)
    coroutine.close()
    return found


_function = type(_plain_function)
_method = type(_WithMethod().method)
_builtin_function = type(len)
_generator = type(_plain_generator())
_coroutine = _coroutine_type()
_async_generator = type(_plain_async_generator())

_dict_keys = type({}.keys())
_dict_values = type({}.values())
_dict_items = type({}.items())

_ITERATORS = (
    type(iter(b"")), type(iter(bytearray())), type(iter({}.keys())),
    type(iter({}.values())), type(iter({}.items())), type(iter([])),
    type(iter(reversed([]))), type(iter(range(0))), type(iter(range(1 << 1000))),
    type(iter(set())), type(iter("")), type(iter(())), type(iter(zip())),
)

_CONTAINER = ("__len__", "__iter__", "__contains__")
_ITERATOR = ("__iter__", "__next__")


def _builtin_methods():
    """Builtin type -> the special methods its namespace leaves out. A name
    with "-" in front is one CPython sets to None there."""
    table = {
        object: ("__hash__",),
        type: ("__hash__", "__call__"),
        type(None): ("__hash__",),
        complex: ("__hash__",),
        slice: ("__hash__",),
        list: _CONTAINER + ("__reversed__", "-__hash__"),
        dict: _CONTAINER + ("__reversed__", "-__hash__"),
        set: _CONTAINER + ("-__hash__",),
        frozenset: _CONTAINER + ("__hash__",),
        _dict_keys: _CONTAINER + ("__reversed__", "-__hash__"),
        _dict_items: _CONTAINER + ("__reversed__", "-__hash__"),
        _dict_values: ("__len__", "__iter__", "__reversed__"),
        _function: ("__call__",),
        _method: ("__call__", "__hash__"),
        _builtin_function: ("__call__", "__hash__"),
        _generator: _ITERATOR + ("send", "throw", "close"),
        _coroutine: ("__await__", "send", "throw", "close"),
        _async_generator: ("__aiter__", "__anext__", "asend", "athrow", "aclose"),
        map: _ITERATOR,
        filter: _ITERATOR,
        zip: _ITERATOR,
        enumerate: _ITERATOR,
        reversed: _ITERATOR,
        staticmethod: ("__call__",),
    }
    for iterator in _ITERATORS:
        if iterator not in table:
            table[iterator] = _ITERATOR
    return table


_BUILTIN_METHODS = _builtin_methods()


def _resolution_order(cls):
    """``cls.__mro__``. pcc leaves dict out of that of a dict subclass."""
    order = cls.__mro__
    if dict not in order and issubclass(cls, dict):
        return order[:-1] + (dict, object)
    return order


def _check_methods(cls, *names):
    """True when every name is defined for ``cls`` and none is None there."""
    order = _resolution_order(cls)
    for name in names:
        for base in order:
            namespace = base.__dict__
            if name in namespace:
                if namespace[name] is None:
                    return NotImplemented
                break
            builtin = _BUILTIN_METHODS.get(base, ())
            if name in builtin:
                break
            if "-" + name in builtin:
                return NotImplemented
            if name in _ITERATOR and base.__module__ == "_io":
                # The builtin file types.
                break
        else:
            return NotImplemented
    return True


# --- one method, or a few ----------------------------------------------------

class Hashable(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __hash__(self):
        return 0

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Hashable:
            return _check_methods(subclass, "__hash__")
        return NotImplemented


class Awaitable(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __await__(self):
        yield

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Awaitable:
            return _check_methods(subclass, "__await__")
        return NotImplemented

    __class_getitem__ = classmethod(GenericAlias)


def _raise_thrown(typ, val, tb):
    """What throw() without a handler does with its arguments."""
    if val is None:
        if tb is None:
            raise typ
        val = typ()
    if tb is not None:
        val = val.with_traceback(tb)
    raise val


class Coroutine(Awaitable):
    __slots__ = ()

    @abstractmethod
    def send(self, value):
        """Resume with ``value``; return the next yielded value."""
        raise StopIteration

    @abstractmethod
    def throw(self, typ, val=None, tb=None):
        """Raise an exception where the coroutine is suspended."""
        _raise_thrown(typ, val, tb)

    def close(self):
        """Raise GeneratorExit where the coroutine is suspended."""
        try:
            self.throw(GeneratorExit)
        except (GeneratorExit, StopIteration):
            pass
        else:
            raise RuntimeError("coroutine ignored GeneratorExit")

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Coroutine:
            return _check_methods(subclass, "__await__", "send", "throw", "close")
        return NotImplemented


class AsyncIterable(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __aiter__(self):
        return AsyncIterator()

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is AsyncIterable:
            return _check_methods(subclass, "__aiter__")
        return NotImplemented

    __class_getitem__ = classmethod(GenericAlias)


class AsyncIterator(AsyncIterable):
    __slots__ = ()

    @abstractmethod
    async def __anext__(self):
        """Return the next item or raise StopAsyncIteration."""
        raise StopAsyncIteration

    def __aiter__(self):
        return self

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is AsyncIterator:
            return _check_methods(subclass, "__anext__", "__aiter__")
        return NotImplemented


class AsyncGenerator(AsyncIterator):
    __slots__ = ()

    async def __anext__(self):
        """Return the next item or raise StopAsyncIteration."""
        return await self.asend(None)

    @abstractmethod
    async def asend(self, value):
        """Resume with ``value``; return the next yielded value."""
        raise StopAsyncIteration

    @abstractmethod
    async def athrow(self, typ, val=None, tb=None):
        """Raise an exception where the generator is suspended."""
        _raise_thrown(typ, val, tb)

    async def aclose(self):
        """Raise GeneratorExit where the generator is suspended."""
        try:
            await self.athrow(GeneratorExit)
        except (GeneratorExit, StopAsyncIteration):
            pass
        else:
            raise RuntimeError("asynchronous generator ignored GeneratorExit")

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is AsyncGenerator:
            return _check_methods(subclass, "__aiter__", "__anext__", "asend", "athrow", "aclose")
        return NotImplemented


class Iterable(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __iter__(self):
        while False:
            yield None

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Iterable:
            return _check_methods(subclass, "__iter__")
        return NotImplemented

    __class_getitem__ = classmethod(GenericAlias)


class Iterator(Iterable):
    __slots__ = ()

    @abstractmethod
    def __next__(self):
        """Return the next item or raise StopIteration."""
        raise StopIteration

    def __iter__(self):
        return self

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Iterator:
            return _check_methods(subclass, "__iter__", "__next__")
        return NotImplemented


class Reversible(Iterable):
    __slots__ = ()

    @abstractmethod
    def __reversed__(self):
        while False:
            yield None

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Reversible:
            return _check_methods(subclass, "__reversed__", "__iter__")
        return NotImplemented


class Generator(Iterator):
    __slots__ = ()

    def __next__(self):
        """Return the next item or raise StopIteration."""
        return self.send(None)

    @abstractmethod
    def send(self, value):
        """Resume with ``value``; return the next yielded value."""
        raise StopIteration

    @abstractmethod
    def throw(self, typ, val=None, tb=None):
        """Raise an exception where the generator is suspended."""
        _raise_thrown(typ, val, tb)

    def close(self):
        """Raise GeneratorExit where the generator is suspended."""
        try:
            self.throw(GeneratorExit)
        except (GeneratorExit, StopIteration):
            pass
        else:
            raise RuntimeError("generator ignored GeneratorExit")

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Generator:
            return _check_methods(subclass, "__iter__", "__next__", "send", "throw", "close")
        return NotImplemented


class Sized(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __len__(self):
        return 0

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Sized:
            return _check_methods(subclass, "__len__")
        return NotImplemented


class Container(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __contains__(self, value):
        return False

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Container:
            return _check_methods(subclass, "__contains__")
        return NotImplemented

    __class_getitem__ = classmethod(GenericAlias)


class Collection(Sized, Iterable, Container):
    __slots__ = ()

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Collection:
            return _check_methods(subclass, "__len__", "__iter__", "__contains__")
        return NotImplemented


class Buffer(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __buffer__(self, flags):
        raise NotImplementedError

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Buffer:
            return _check_methods(subclass, "__buffer__")
        return NotImplemented


def _is_parameter_expression(value):
    """Whether a value stands for a whole parameter list: ``...``, a list, a
    ParamSpec or typing.Concatenate."""
    if value is Ellipsis or isinstance(value, list):
        return True
    kind = type(value)
    return kind.__module__ == "typing" and kind.__name__ in ("ParamSpec", "_ConcatenateGenericAlias")


class _CallableAlias(GenericAlias):
    """``Callable[[int, str], float]``, whose ``__args__`` is flat."""

    def __init__(self, origin, args):
        if not (isinstance(args, tuple) and len(args) == 2):
            raise TypeError("Callable must be used as Callable[[arg, ...], result].")
        parameters, result = args
        if isinstance(parameters, (tuple, list)):
            args = (*parameters, result)
        elif not _is_parameter_expression(parameters):
            raise TypeError(f"Expected a list of types, an ellipsis, ParamSpec, or Concatenate. Got {parameters}")
        super().__init__(origin, args)

    def __getitem__(self, items):
        flat = super().__getitem__(items).__args__
        if isinstance(flat[0], (tuple, list)):
            return _CallableAlias(Callable, flat)
        return _CallableAlias(Callable, (flat[:-1], flat[-1]))

    def __repr__(self):
        args = self.__args__
        text = super().__repr__()
        if len(args) == 2 and _is_parameter_expression(args[0]):
            return text
        opening = text.index("[")
        last = GenericAlias(Callable, (args[-1],)).__repr__()[opening + 1:]
        inner = GenericAlias(Callable, args[:-1]).__repr__()[opening + 1:-1] if len(args) > 1 else ""
        return text[:opening] + "[[" + inner + "], " + last


class Callable(metaclass=ABCMeta):
    __slots__ = ()

    @abstractmethod
    def __call__(self, *args, **kwds):
        return False

    @classmethod
    def __subclasshook__(cls, subclass):
        if cls is Callable:
            return _check_methods(subclass, "__call__")
        return NotImplemented

    __class_getitem__ = classmethod(_CallableAlias)


# --- sets --------------------------------------------------------------------

class Set(Collection):
    """A finite set: ``__contains__``, ``__iter__`` and ``__len__`` give the
    comparisons and the operators. An operator builds its result with
    ``_from_iterable``, which a class with another constructor overrides."""

    __slots__ = ()

    def __le__(self, other):
        if not isinstance(other, Set):
            return NotImplemented
        if len(self) > len(other):
            return False
        for item in self:
            if item not in other:
                return False
        return True

    def __lt__(self, other):
        if not isinstance(other, Set):
            return NotImplemented
        return len(self) < len(other) and self.__le__(other)

    def __gt__(self, other):
        if not isinstance(other, Set):
            return NotImplemented
        return len(self) > len(other) and self.__ge__(other)

    def __ge__(self, other):
        if not isinstance(other, Set):
            return NotImplemented
        if len(self) < len(other):
            return False
        for item in other:
            if item not in self:
                return False
        return True

    def __eq__(self, other):
        if not isinstance(other, Set):
            return NotImplemented
        return len(self) == len(other) and self.__le__(other)

    @classmethod
    def _from_iterable(cls, items):
        return cls(items)

    def __and__(self, other):
        if not isinstance(other, Iterable):
            return NotImplemented
        return self._from_iterable(item for item in other if item in self)

    __rand__ = __and__

    def isdisjoint(self, other):
        """Whether the two have no item in common."""
        for item in other:
            if item in self:
                return False
        return True

    def __or__(self, other):
        if not isinstance(other, Iterable):
            return NotImplemented
        return self._from_iterable(item for items in (self, other) for item in items)

    __ror__ = __or__

    def __sub__(self, other):
        if not isinstance(other, Set):
            if not isinstance(other, Iterable):
                return NotImplemented
            other = self._from_iterable(other)
        return self._from_iterable(item for item in self if item not in other)

    def __rsub__(self, other):
        if not isinstance(other, Set):
            if not isinstance(other, Iterable):
                return NotImplemented
            other = self._from_iterable(other)
        return self._from_iterable(item for item in other if item not in self)

    def __xor__(self, other):
        if not isinstance(other, Set):
            if not isinstance(other, Iterable):
                return NotImplemented
            other = self._from_iterable(other)
        return (self - other) | (other - self)

    __rxor__ = __xor__

    def _hash(self):
        """The hash of the items, equal to that of a frozenset of them. A
        set type is not hashable on its own: one that never changes can
        define ``__hash__`` with this."""
        largest = sys.maxsize
        mask = 2 * largest + 1
        result = (1927868237 * (len(self) + 1)) & mask
        for item in self:
            one = hash(item)
            result ^= (one ^ (one << 16) ^ 89869747) * 3644798167
            result &= mask
        result ^= (result >> 11) ^ (result >> 25)
        result = (result * 69069 + 907133923) & mask
        if result > largest:
            result -= mask + 1
        if result == -1:
            result = 590923713
        return result


class MutableSet(Set):
    """A set that ``add`` and ``discard`` change."""

    __slots__ = ()

    @abstractmethod
    def add(self, value):
        """Add an item."""
        raise NotImplementedError

    @abstractmethod
    def discard(self, value):
        """Remove an item if it is there."""
        raise NotImplementedError

    def remove(self, value):
        """Remove an item; KeyError if it is not there."""
        if value not in self:
            raise KeyError(value)
        self.discard(value)

    def pop(self):
        """Remove and return some item; KeyError when empty."""
        items = iter(self)
        try:
            value = next(items)
        except StopIteration:
            raise KeyError from None
        self.discard(value)
        return value

    def clear(self):
        """Remove every item."""
        try:
            while True:
                self.pop()
        except KeyError:
            pass

    def __ior__(self, items):
        for value in items:
            self.add(value)
        return self

    def __iand__(self, items):
        for value in self - items:
            self.discard(value)
        return self

    def __ixor__(self, items):
        if items is self:
            self.clear()
        else:
            if not isinstance(items, Set):
                items = self._from_iterable(items)
            for value in items:
                if value in self:
                    self.discard(value)
                else:
                    self.add(value)
        return self

    def __isub__(self, items):
        if items is self:
            self.clear()
        else:
            for value in items:
                self.discard(value)
        return self


# --- mappings ----------------------------------------------------------------

class Mapping(Collection):
    """Keys to values: ``__getitem__``, ``__iter__`` and ``__len__`` give the
    rest."""

    __slots__ = ()

    # A match pattern takes the instances for mappings.
    __abc_tpflags__ = 1 << 6

    @abstractmethod
    def __getitem__(self, key):
        raise KeyError

    def get(self, key, default=None):
        """``self[key]``, or ``default`` when the key is missing."""
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key):
        try:
            self[key]
        except KeyError:
            return False
        else:
            return True

    def keys(self):
        """A set-like view of the keys."""
        return KeysView(self)

    def items(self):
        """A set-like view of the (key, value) pairs."""
        return ItemsView(self)

    def values(self):
        """A view of the values."""
        return ValuesView(self)

    def __eq__(self, other):
        if not isinstance(other, Mapping):
            return NotImplemented
        return dict(self.items()) == dict(other.items())

    __reversed__ = None


class MappingView(Sized):
    __slots__ = ("_mapping",)

    def __init__(self, mapping):
        self._mapping = mapping

    def __len__(self):
        return len(self._mapping)

    def __repr__(self):
        return f"{self.__class__.__name__}({self._mapping!r})"

    __class_getitem__ = classmethod(GenericAlias)


class KeysView(MappingView, Set):
    __slots__ = ()

    @classmethod
    def _from_iterable(cls, items):
        return set(items)

    def __contains__(self, key):
        return key in self._mapping

    def __iter__(self):
        yield from self._mapping


class ItemsView(MappingView, Set):
    __slots__ = ()

    @classmethod
    def _from_iterable(cls, items):
        return set(items)

    def __contains__(self, item):
        key, value = item
        try:
            found = self._mapping[key]
        except KeyError:
            return False
        else:
            return found is value or found == value

    def __iter__(self):
        for key in self._mapping:
            yield (key, self._mapping[key])


class ValuesView(MappingView, Collection):
    __slots__ = ()

    def __contains__(self, value):
        for key in self._mapping:
            found = self._mapping[key]
            if found is value or found == value:
                return True
        return False

    def __iter__(self):
        for key in self._mapping:
            yield self._mapping[key]


class MutableMapping(Mapping):
    """A mapping that ``__setitem__`` and ``__delitem__`` change."""

    __slots__ = ()

    @abstractmethod
    def __setitem__(self, key, value):
        raise KeyError

    @abstractmethod
    def __delitem__(self, key):
        raise KeyError

    def pop(self, key, default=_MISSING):
        """Remove a key and return its value. A missing key gives ``default``,
        or KeyError without one."""
        try:
            value = self[key]
        except KeyError:
            if default is _MISSING:
                raise
            return default
        else:
            del self[key]
            return value

    def popitem(self):
        """Remove and return some (key, value) pair; KeyError when empty."""
        try:
            key = next(iter(self))
        except StopIteration:
            raise KeyError from None
        value = self[key]
        del self[key]
        return key, value

    def clear(self):
        """Remove every key."""
        try:
            while True:
                self.popitem()
        except KeyError:
            pass

    def update(self, other=(), /, **kwds):
        """Set the pairs of a mapping, of an object with keys(), or of an
        iterable of pairs, and then those given as keywords."""
        if isinstance(other, Mapping):
            for key in other:
                self[key] = other[key]
        elif hasattr(other, "keys"):
            for key in other.keys():
                self[key] = other[key]
        else:
            for key, value in other:
                self[key] = value
        for key, value in kwds.items():
            self[key] = value

    def setdefault(self, key, default=None):
        """``self[key]``, setting it to ``default`` first when missing."""
        try:
            return self[key]
        except KeyError:
            self[key] = default
        return default


# --- sequences ---------------------------------------------------------------

class Sequence(Reversible, Collection):
    """Items by position: ``__getitem__`` and ``__len__`` give the rest."""

    __slots__ = ()

    # A match pattern takes the instances for sequences.
    __abc_tpflags__ = 1 << 5

    @abstractmethod
    def __getitem__(self, index):
        raise IndexError

    def __iter__(self):
        index = 0
        try:
            while True:
                value = self[index]
                yield value
                index += 1
        except IndexError:
            return

    def __contains__(self, value):
        for item in self:
            if item is value or item == value:
                return True
        return False

    def __reversed__(self):
        for index in reversed(range(len(self))):
            yield self[index]

    def index(self, value, start=0, stop=None):
        """The first position of ``value``; ValueError if it is not there."""
        if start is not None and start < 0:
            start = max(len(self) + start, 0)
        if stop is not None and stop < 0:
            stop += len(self)
        index = start
        while stop is None or index < stop:
            try:
                item = self[index]
            except IndexError:
                break
            if item is value or item == value:
                return index
            index += 1
        raise ValueError

    def count(self, value):
        """How many items equal ``value``."""
        total = 0
        for item in self:
            if item is value or item == value:
                total += 1
        return total


class MutableSequence(Sequence):
    """A sequence that ``__setitem__``, ``__delitem__`` and ``insert`` change."""

    __slots__ = ()

    @abstractmethod
    def __setitem__(self, index, value):
        raise IndexError

    @abstractmethod
    def __delitem__(self, index):
        raise IndexError

    @abstractmethod
    def insert(self, index, value):
        """Insert ``value`` before position ``index``."""
        raise IndexError

    def append(self, value):
        """Add ``value`` at the end."""
        self.insert(len(self), value)

    def clear(self):
        """Remove every item."""
        try:
            while True:
                self.pop()
        except IndexError:
            pass

    def reverse(self):
        """Reverse the order in place."""
        size = len(self)
        for index in range(size // 2):
            other = size - index - 1
            self[index], self[other] = self[other], self[index]

    def extend(self, values):
        """Add every item of an iterable at the end."""
        if values is self:
            values = list(values)
        for value in values:
            self.append(value)

    def pop(self, index=-1):
        """Remove and return the item at ``index``, by default the last."""
        value = self[index]
        del self[index]
        return value

    def remove(self, value):
        """Remove the first item equal to ``value``."""
        del self[self.index(value)]

    def __iadd__(self, values):
        self.extend(values)
        return self


# --- the builtin types -------------------------------------------------------

Coroutine.register(_coroutine)
AsyncGenerator.register(_async_generator)
for _iterator in _ITERATORS:
    Iterator.register(_iterator)
del _iterator
Generator.register(_generator)
Set.register(frozenset)
MutableSet.register(set)
Mapping.register(MappingProxyType)
MutableMapping.register(dict)
KeysView.register(_dict_keys)
ItemsView.register(_dict_items)
ValuesView.register(_dict_values)
Sequence.register(tuple)
Sequence.register(str)
Sequence.register(bytes)
Sequence.register(range)
Sequence.register(memoryview)
MutableSequence.register(list)
MutableSequence.register(bytearray)
