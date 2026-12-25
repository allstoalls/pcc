# Functions that CPython has in C: they do not bind as methods and have no code.
import binascii, functools, heapq, inspect, math, operator, struct, types, zlib


class Uses:
    add = operator.add
    root = math.sqrt
    size = struct.calcsize
    length = len
    fold = functools.reduce

    def run(self):
        return self.add(1, 2), self.root(4), self.size("<i"), self.length("ab"), self.fold(self.add, [1, 2, 3])


print(Uses().run(), Uses().add(3, 4), Uses.add is operator.add)


class Text(Uses):
    concat = staticmethod(operator.concat)

    def run(self):
        for part in ("a", "b"):
            yield self.concat(part, self.add(part, "."))


print(list(Text().run()))
for function in (operator.add, math.sqrt, heapq.heappush, zlib.crc32, binascii.hexlify, struct.pack, functools.reduce, functools.cmp_to_key):
    print(type(function).__name__, function, isinstance(function, types.FunctionType), inspect.isbuiltin(function),
          hasattr(function, "__code__"), hasattr(function, "__globals__"), hasattr(function, "__get__"), function.__name__, function.__qualname__)
for function in (operator.add, math.sqrt, heapq.heappush, zlib.crc32, operator.length_hint):
    print(function.__text_signature__, inspect.signature(function))
for call in (lambda: operator.add(1), lambda: heapq.heappush([], 1, 2), lambda: math.sqrt(x=1)):
    try:
        call()
    except TypeError as error:
        print(error)
try:
    operator.add.mark = 1
except AttributeError as error:
    print(error)


class Pair(tuple):
    # Every member of a builtin type loads from the type.
    def __getattribute__(self, name):
        if name in tuple.__dict__:
            raise AttributeError(name)
        return tuple.__getattribute__(self, name)

    @property
    def first(self):
        return tuple.__getitem__(self, 0)


pair = Pair((5, 6))
print(pair.first, tuple.__len__(pair), tuple.index(pair, 6), range.__len__(range(4)), memoryview.tobytes(memoryview(b"ab")))
for call in (lambda: pair.count, lambda: tuple.nothing(pair), lambda: tuple.count()):
    try:
        call()
    except (AttributeError, TypeError) as error:
        print(type(error).__name__, error)


# A class has a __call__ of its own from type; its instances do not.
def called(value):
    return hasattr(value, "__call__"), callable(value)


print([called(value) for value in (False, 1, "a", None, 1.5, [], (), {}, b"", Uses(), Uses, called, len, pair)])
