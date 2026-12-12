"""Native-compilable core of :mod:`collections.abc`.

The classes provide the ordinary Python mixin methods used by native package
modules.  Structural/virtual-subclass registration is a separate runtime
surface; these classes do not claim CPython's complete ABC registry behavior.
"""
from __future__ import annotations


class _Missing:
    pass


_MISSING = _Missing()


class Callable:
    pass


class Hashable:
    pass


class Iterable:
    pass


class Iterator(Iterable):
    pass


class Sized:
    pass


class Container:
    pass


class Collection(Iterable):
    pass


class Sequence(Collection):
    @classmethod
    def register(cls, subclass):
        """Accepted and returned, as ABCMeta.register does.  pcc keeps no
        virtual-subclass registry, so isinstance() does not see it."""
        return subclass

    def __iter__(self):
        index = 0
        while index < len(self):
            yield self[index]
            index += 1

    def __contains__(self, value):
        for item in self:
            if item == value:
                return True
        return False

    def __reversed__(self):
        index = len(self) - 1
        while index >= 0:
            yield self[index]
            index -= 1

    def index(self, value):
        index = 0
        for item in self:
            if item == value:
                return index
            index += 1
        raise ValueError("sequence.index(x): x not in sequence")

    def count(self, value):
        total = 0
        for item in self:
            if item == value:
                total += 1
        return total


class Mapping(Collection):
    @classmethod
    def register(cls, subclass):
        """Accepted and returned, as ABCMeta.register does.  pcc keeps no
        virtual-subclass registry, so isinstance() does not see it."""
        return subclass

    def __eq__(self, other):
        if not hasattr(other, "keys"):
            return NotImplemented
        if len(self) != len(other):
            return False
        for key in self:
            if key not in other:
                return False
            if self[key] != other[key]:
                return False
        return True

    def __ne__(self, other):
        equal = self.__eq__(other)
        if equal is NotImplemented:
            return equal
        return not equal

    def get(self, key, default=None):
        for candidate in self:
            if candidate == key:
                return self[key]
        return default

    def __contains__(self, key):
        for candidate in self:
            if candidate == key:
                return True
        return False

    def keys(self):
        result = []
        for key in self:
            result.append(key)
        return result

    def items(self):
        result = []
        for key in self:
            result.append((key, self[key]))
        return result

    def values(self):
        result = []
        for key in self:
            result.append(self[key])
        return result


class MutableSequence(Sequence):
    def append(self, value):
        self.insert(len(self), value)

    def clear(self):
        while len(self) > 0:
            self.pop()

    def reverse(self):
        size = len(self)
        index = 0
        while index < size // 2:
            other = size - index - 1
            value = self[index]
            self[index] = self[other]
            self[other] = value
            index += 1

    def extend(self, values):
        if values is self:
            values = list(values)
        for value in values:
            self.append(value)

    def pop(self, index=-1):
        value = self[index]
        del self[index]
        return value

    def remove(self, value):
        del self[self.index(value)]

    def __iadd__(self, values):
        self.extend(values)
        return self


class MutableMapping(Mapping):
    def pop(self, key, default=_MISSING):
        if key in self:
            value = self[key]
            del self[key]
            return value
        if default is _MISSING:
            raise KeyError(key)
        return default

    def popitem(self):
        for key in self:
            value = self[key]
            del self[key]
            return (key, value)
        raise KeyError("popitem(): mapping is empty")

    def clear(self):
        for key in list(self):
            del self[key]

    def update(self, other=(), **kwds):
        if hasattr(other, "keys"):
            for key in other.keys():
                self[key] = other[key]
        else:
            for key, value in other:
                self[key] = value
        for key in kwds:
            self[key] = kwds[key]

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        self[key] = default
        return default


class Buffer:
    pass
