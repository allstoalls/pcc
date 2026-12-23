"""The bytes pickle writes for each protocol, and what reading them back gives."""
import collections
import pickle


class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y


class Slots:
    __slots__ = ("a", "b")

    def __init__(self, a):
        self.a = a


class Args:
    def __new__(cls, value):
        made = object.__new__(cls)
        made.value = value
        return made

    def __getnewargs__(self):
        return (self.value,)


class State:
    def __init__(self):
        self.kept = 1
        self.dropped = 2

    def __getstate__(self):
        return {"kept": self.kept}

    def __setstate__(self, state):
        self.kept = state["kept"] + 1


class Reduced:
    def __init__(self, first, second):
        self.pair = first, second

    def __reduce__(self):
        return Reduced, self.pair


class Error(Exception):
    pass


class Outer:
    class Inner:
        pass


def function(value):
    return value


class Derived(Point):
    def __reduce_ex__(self, protocol):
        reduced = super().__reduce_ex__(protocol)
        return (reduced[0], reduced[1], dict(reduced[2], y="replaced"))


class Closed:
    def __init__(self):
        self.handle = (x for x in ())


recursive = []
recursive.append(recursive)
looped = {}
looped["me"] = looped
nested = ([],)
nested[0].append(nested)
point = Point(1, [2, 3])
VALUES = [
    None, True, False, 0, 255, 256, 65535, 65536, -1, 2**31 - 1, 2**31, -(2**31), 2**63, -(2**100), 2**2100,
    0.0, -1.5, 1e300, float("inf"), 1.5j,
    b"", b"abc", b"x" * 300, b"y" * 70000, bytearray(b"q" * 10), bytearray(b"z" * 70000),
    "", "abc", "\xe9\n\\\r\0\x1a", "\u4e2d\U0001f600" * 100, "s" * 70000,
    (), (1,), (1, 2), (1, 2, 3), (1, 2, 3, 4), [], [1], [1] * 2500, {}, {1: 2}, {str(i): i for i in range(2100)},
    set(), {1}, frozenset(), frozenset([3]), recursive, looped, nested,
    point, [point, point], Slots(4), Args(5), State(), Reduced(1, "b"),
    Error("a", 1), ValueError("x"), KeyError(3), OSError(2, "no", "name"),
    int, dict, type, Point, Outer.Inner, function, len, type(None), Ellipsis, NotImplemented,
    range(1, 9, 2), slice(1, None, 2),
    collections.OrderedDict([("a", 1)]), collections.deque([1, 2], 3), collections.defaultdict(list, {1: [2]}),
]


def checksum(data):
    total = 0
    for byte in data:
        total = (total * 131 + byte) % 4294967291
    return total


def show(data):
    if len(data) <= 160:
        return data.hex()
    return f"{len(data)} bytes, {checksum(data)}"


def attempt(action, *args):
    try:
        return action(*args)
    except Exception as error:
        return f"{type(error).__name__}: {error} {getattr(error, '__notes__', [])}"


def dumped(value, protocol):
    return show(pickle.dumps(value, protocol))


def again(value, protocol):
    return show(pickle.dumps(pickle.loads(pickle.dumps(value, protocol)), protocol))


def main():
    for index, value in enumerate(VALUES):
        for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
            print(index, protocol, attempt(dumped, value, protocol))
            print(index, protocol, attempt(again, value, protocol))
    made = pickle.loads(pickle.dumps(point))
    print(type(made) is Point, made.x, made.y, made.y is point.y)
    made = pickle.loads(pickle.dumps(recursive))
    print(made[0] is made, pickle.loads(pickle.dumps(State())).kept, pickle.loads(pickle.dumps(Slots(4))).a)
    made = pickle.loads(pickle.dumps(Derived(1, 2), 2))
    print(type(made).__name__, made.x, made.y, Point(1, 2).__reduce_ex__(2)[1:3], Slots(4).__reduce_ex__(4)[2])
    buffers = []
    data = pickle.dumps(pickle.PickleBuffer(bytearray(b"outside")), 5, buffer_callback=buffers.append)
    print(data.hex(), len(buffers), bytes(pickle.loads(data, buffers=[b"other"])))
    print(show(pickle.dumps(pickle.PickleBuffer(b"inside"), 5)), show(pickle.dumps(pickle.PickleBuffer(bytearray(b"inside")), 5)))
    print(attempt(dumped, pickle.PickleBuffer(b""), 4), attempt(pickle.loads, data))
    print(attempt(dumped, Closed(), 5), attempt(dumped, Outer.Inner(), 2), sep="\n")
    print(attempt(pickle.loads, b""), attempt(pickle.loads, b"\x80\x09."), sep="\n")
    print(attempt(pickle.loads, "text"), attempt(pickle.dumps, 1, 9), sep="\n")
    for cut in (b"\x80", b"\x80\x04", b"K", b"K\x01", b"X\x05\0\0\0ab", b"I12", b"cbuil",
                b"\x80\x04\x95\x05\0\0\0\0\0\0\0K", b"\x80\x04\x95\x01\0\0\0\0\0\0\0K\x01."):
        print(attempt(pickle.loads, cut))


main()
