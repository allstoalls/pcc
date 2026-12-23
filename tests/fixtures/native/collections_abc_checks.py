"""Which values and classes each class of collections.abc accepts."""
import collections
import collections.abc
import io
import sys
import types
from collections.abc import (
    AsyncGenerator, AsyncIterable, AsyncIterator, Awaitable, Buffer, Callable,
    Collection, Container, Coroutine, Generator, Hashable, ItemsView, Iterable,
    Iterator, KeysView, Mapping, MappingView, MutableMapping, MutableSequence,
    MutableSet, Reversible, Sequence, Set, Sized, ValuesView,
)

NAMES = sorted(collections.abc.__all__)
CLASSES = [getattr(collections.abc, name) for name in NAMES]
print(len(NAMES), " ".join(NAMES))


def generator():
    yield 1


async def coroutine():
    return 1


async def async_generator():
    yield 1


class Plain:
    pass


class WithEq:
    def __eq__(self, other):
        return True


class Loop:
    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def __contains__(self, value):
        return False


class NotLoop(Loop):
    __iter__ = None
    __hash__ = None


class Step:
    def __iter__(self):
        return self

    def __next__(self):
        raise StopIteration


class Task:
    def __await__(self):
        yield

    def send(self, value):
        pass

    def throw(self, typ, val=None, tb=None):
        pass

    def close(self):
        pass


class Stream:
    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class Call:
    def __call__(self):
        pass


class Bytes:
    def __buffer__(self, flags):
        return memoryview(b"x")


class MyList(list):
    pass


class MyDict(dict):
    pass


class MyInt(int):
    pass


waiting = coroutine()
VALUES = [
    None, True, 1, 1.5, 2j, "a", b"a", bytearray(b"a"), memoryview(b"a"), (1,), [1],
    {1: 2}, {1}, frozenset({1}), range(3), slice(1), ..., NotImplemented,
    {}.keys(), {}.values(), {}.items(),
    iter([]), iter(()), iter(""), iter(b""), iter(bytearray()), iter({}), iter({}.values()),
    iter({}.items()), iter(set()), iter(range(2)), reversed([]), zip(), enumerate([]),
    map(len, []), filter(None, []), generator(), waiting, async_generator(),
    generator, len, [].append, lambda: 0, int, type, object, Plain,
    Plain(), WithEq(), Loop(), NotLoop(), Step(), Task(), Stream(), Call(), Bytes(),
    MyList(), MyDict(), MyInt(), ValueError(), io.StringIO(), io.BytesIO(),
    collections.OrderedDict(), collections.defaultdict(int), collections.Counter(),
    collections.namedtuple("Point", "x y")(1, 2), types.SimpleNamespace(), sys,
    sys.stdout,
]
for value in VALUES:
    found = []
    for name, cls in zip(NAMES, CLASSES):
        if isinstance(value, cls) != issubclass(type(value), cls):
            print("differ", type(value).__name__, name)
        if isinstance(value, cls):
            found.append(name)
    print(type(value).__name__, " ".join(found))
waiting.close()

for cls, name in zip(CLASSES, NAMES):
    print(name, [c.__name__ for c in cls.__mro__],
          sorted(cls.__abstractmethods__), cls.__module__)
print(sum(issubclass(a, b) for a in CLASSES for b in CLASSES))
print([name for name, cls in zip(NAMES, CLASSES) if isinstance(types.MappingProxyType({}), cls)])
