import itertools
import iterprobe


def numbers():
    yield 1
    yield 2


def broken():
    yield 1
    raise KeyError("stop")


class Own:
    def __init__(self):
        self.left = 3

    def __iter__(self):
        return self

    def __next__(self):
        if self.left == 0:
            raise StopIteration
        self.left -= 1
        return self.left


class Indexed:
    def __getitem__(self, index):
        if index == 2:
            raise IndexError
        return index * 10


for name, value in (("generator", numbers()), ("list", [1, 2]), ("tuple", (3, 4)), ("str", "ab"), ("bytes", b"ab"),
                    ("bytearray", bytearray(b"cd")), ("dict", {"a": 1}), ("keys", {"a": 1}.keys()), ("set", {7}),
                    ("frozenset", frozenset([8])), ("range", range(3)), ("zip", zip([1], [2])), ("map", map(abs, [-1])),
                    ("filter", filter(None, [0, 1])), ("enumerate", enumerate("x")), ("reversed", reversed([1, 2])),
                    ("cycle", itertools.cycle([1, 2])), ("count", itertools.count(3)), ("chain", itertools.chain([1], [2])),
                    ("own", Own()), ("indexed", Indexed()), ("calls", iter(Own().__next__, 0)), ("memoryview", memoryview(b"ef")),
                    ("genexp", (n * n for n in [1, 2]))):
    print(name, iterprobe.walk(value))
try:
    iterprobe.walk(broken())
except KeyError as error:
    print("KeyError", error)


class Vector:
    label = "vector"

    def __init__(self, *values):
        self.values = list(values)

    def __len__(self):
        return len(self.values)

    def __getitem__(self, index):
        return self.values[index]

    def __add__(self, other):
        return ("add", len(self), other)

    def __radd__(self, other):
        return ("radd", len(self), other)

    def __eq__(self, other):
        return "same" if self is other else NotImplemented

    def __repr__(self):
        return "Vector" + repr(self.values)

    def __call__(self, *arguments):
        return ("called", arguments)


class Mixin:
    def __index__(self):
        return 5

    def __contains__(self, value):
        return True


class Both(Mixin, Vector):
    def __hash__(self):
        return 77

    def __str__(self):
        return "both"


class Plain:
    pass


class Table(dict):
    def __getitem__(self, key):
        return ("own", key)


class Row(list):
    def __add__(self, other):
        return ("row", other)


class Hidden(Vector):
    __contains__ = None
    __hash__ = Vector.__hash__


def shown(value):
    print(type(value).__name__, " ".join(name + "=" + str(int(flag)) for name, flag in iterprobe.slots(value).items()))


for value in (Vector(1, 2), Both(3, 4), Plain(), Table(a=1), Row([5, 6]), Hidden(1, 1), ValueError("x"), len, Plain, "s", 3, 2.5, None):
    shown(value)
print(iterprobe.use(Vector(1, 2)))
print(iterprobe.use(Both(3, 4)))
print(iterprobe.use(Table({1: 2})))
print(iterprobe.use(Row([5, 6])))
print(iterprobe.use(ValueError("text"))[:2])


class Later:
    pass


class Below(Later):
    pass


low = Below()
shown(low)
Later.__len__ = lambda self: 4
Later.__call__ = lambda self, *rest: rest
shown(low)
del Later.__call__
shown(low)
