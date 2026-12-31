"""Subscripts, stores, membership and addition that a class inherits from a builtin type."""
import collections
import enum
import gc
import os
import threading
import time


class Table(dict):
    pass


class Items(list):
    pass


class Pair(tuple):
    pass


class Text(str):
    pass


class Data(bytes):
    pass


class Buffer(bytearray):
    pass


class Names(set):
    pass


class Fixed(frozenset):
    pass


class Number(int):
    pass


class Real(float):
    pass


def shown(work, *arguments):
    try:
        result = work(*arguments)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)
    return type(result).__name__ + " " + repr(result)


def item(value, key):
    return value[key]


def store(value, key, new):
    value[key] = new
    return value


def remove(value, key):
    del value[key]
    return value


def has(value, key):
    return key in value


def add(left, right):
    return left + right


class Index:
    def __index__(self):
        return 1

    def __repr__(self):
        return "Index()"


KEYS = (0, 1, -1, 7, -9, True, 10 ** 30, 1.0, "a", None, [], Index(), slice(None), slice(1, None), slice(None, None, -1))


def every_kind():
    print("subscripts")
    for make, content in ((Table, {0: "zero", 1: "one", "a": "letter", None: "none"}), (Items, [10, 11, 12]),
                          (Pair, (10, 11, 12)), (Text, "xyz"), (Data, b"xyz"), (Buffer, b"xyz"), (Names, {1}),
                          (Number, 5)):
        for key in KEYS:
            print(make.__name__, shown(item, make(content), key), "|", shown(has, make(content), key))
        for key in KEYS:
            print(" ", shown(store, make(content), key, 65), "|", shown(remove, make(content), key))
    print(shown(store, Items([1, 2, 3]), slice(0, 2), "ab"), shown(store, Buffer(b"abc"), slice(0, 2), b"Z"))
    print(shown(store, Buffer(b"abc"), 0, 256), shown(store, Buffer(b"abc"), 0, "a"))
    for container in (Names({1, frozenset({2})}), Fixed({1, frozenset({2})})):
        print([shown(has, container, key) for key in (1, 2, {2}, frozenset({2}), [], 1.0)])
    for container in (Text("abc"), Data(b"abc"), Buffer(b"abc")):
        print([shown(has, container, key) for key in ("b", Text("bc"), "", b"b", Data(b"bc"), 98, 300, None)])
    print([type(make(value)[:]).__name__ for make, value in ((Items, [1]), (Pair, (1,)), (Text, "a"), (Data, b"a"))])


def additions():
    print("addition")
    values = [Number(5), Real(1.5), Number(10 ** 30), Items([1]), Pair((1,)), Text("t"), Data(b"d"), Buffer(b"b"),
              5, 2.5, True, 10 ** 30, [2], (2,), "u", b"e", bytearray(b"f"), None, 1j, Table({1: 2}), Names({1})]
    for left in values:
        print([shown(add, left, right) for right in values])
    empty = Items()
    joined = empty + []
    joined.append(1)
    print(empty, joined, type(joined).__name__)
    left = Items([1, 2])
    joined = left + []
    joined.append(3)
    print(left, joined)
    total = Number(1)
    total += 1
    more = Items([1])
    alias = more
    more += [2]
    print(type(total).__name__, total, type(more).__name__, more, alias is more)
    print(sum([Number(1), Number(2)]), sum([Items([1]), Items([2])], []))
    refused()


class Declines:
    def __init__(self, seen):
        self.seen = seen

    def __radd__(self, other):
        self.seen.append(type(other).__name__)
        return NotImplemented


class Meta(type):
    def __radd__(cls, other):
        return cls.__name__ + " answers"


class Made(metaclass=Meta):
    pass


class DecliningRight(list):
    def __radd__(self, other):
        return NotImplemented


class DecliningItems(list):
    def __add__(self, other):
        return NotImplemented


def refused():
    seen = []
    for left in ([1], (1,), "a", b"a", bytearray(b"a"), Items([1]), Pair((1,)), Text("a"), Data(b"a"), 1, Number(1),
                 {}, None, DecliningItems([1])):
        print(shown(add, left, Declines(seen)), shown(add, left, object()))
    print(seen)
    print(shown(add, Items(), Declines(seen)), shown(add, Items(), 1), shown(add, Text(), Declines(seen)), len(seen))
    for left in ([1], Items([1]), Text("a"), Data(b"a"), Number(1)):
        print(shown(add, left, Meta), shown(add, left, Made), shown(add, left, Table))
    print(shown(add, [1], DecliningRight([2])), shown(add, Items([1]), DecliningRight([2])), shown(add, DecliningRight([2]), [1]))
    print(shown(add, DecliningItems([1]), [2]), shown(add, DecliningItems([1]), Items([2])), shown(add, [2], DecliningItems([1])))
    print(shown(add, b"a", memoryview(b"bc")), shown(add, bytearray(b"a"), memoryview(b"bc")), shown(add, Data(b"a"), memoryview(b"bc")))
    for value in ((1,), "a", b"a", 5, None, frozenset(), range(3), Declines(seen), Number(5)):
        print([shown(store, value, key, 1) for key in (1, 10 ** 30, Index(), "a")])
        print([shown(remove, value, key) for key in (1, 10 ** 30, Index(), "a")])
    print(shown(item, b"xyz", 7), shown(item, Data(b"xyz"), 7), shown(item, bytearray(b"xyz"), 7))


class Mixin:
    def __getitem__(self, key):
        return ("mixin", key)

    def __contains__(self, key):
        return key == "mixin"

    def __add__(self, other):
        return "mixin add"

    def __radd__(self, other):
        return "mixin radd"


class First(Mixin, dict):
    pass


class Last(dict, Mixin):
    pass


class FirstList(Mixin, list):
    pass


class LastList(list, Mixin):
    pass


class LastNumber(int, Mixin):
    pass


class Counting(dict):
    def __getitem__(self, key):
        return super().__getitem__(key) * 2

    def __setitem__(self, key, value):
        super().__setitem__(key, value + 1)

    def __contains__(self, key):
        return not super().__contains__(key)


class Below(Counting):
    pass


class Closed(dict):
    __contains__ = None
    __getitem__ = None


class Reflected(int):
    def __radd__(self, other):
        return "reflected"


class ReflectedList(list):
    def __radd__(self, other):
        return "reflected list"


class ReflectedText(str):
    def __radd__(self, other):
        return "reflected text"


def overrides():
    print("overrides")
    for make in (First, Last, Counting, Below, Closed):
        value = make({"a": 1})
        print(make.__name__, shown(item, value, "a"), shown(has, value, "a"), shown(has, value, "mixin"),
              shown(store, value, "b", 5), shown(add, value, {}), shown(add, {}, value))
    for make in (FirstList, LastList):
        value = make([1, 2])
        print(make.__name__, shown(item, value, 0), shown(has, value, 1), shown(add, value, [3]), shown(add, [3], value))
    print(shown(add, LastNumber(1), 1), shown(add, 1, LastNumber(1)))
    for left in (1, Number(1), 1.5, Real(1.5), Reflected(1)):
        print(shown(add, left, Reflected(2)), shown(add, Reflected(2), left))
    print(shown(add, [1], ReflectedList([2])), shown(add, Items([1]), ReflectedList([2])),
          shown(add, ReflectedList([2]), [1]))
    print(shown(add, "a", ReflectedText("b")), shown(add, Text("a"), ReflectedText("b")))


def changes_to_a_class():
    print("changes")

    class Base(dict):
        pass

    class Derived(Base):
        pass

    value = Derived({"a": 1})
    numbers = Derived({1: 1})
    print(value["a"], "a" in value)
    Base.__getitem__ = lambda self, key: "patched"
    Base.__contains__ = lambda self, key: False
    print(value["a"], "a" in value, numbers[1])
    Derived.__getitem__ = dict.__getitem__
    print(value["a"], "a" in value)
    del Derived.__getitem__, Base.__getitem__, Base.__contains__
    print(value["a"], "a" in value)
    # A method of the instance does not answer an operator.
    value.__getitem__ = lambda key: "instance"
    print(value["a"])

    class Sum(int):
        pass

    five = Sum(5)
    print(five + 1, 1 + five)
    Sum.__radd__ = lambda self, other: "later"
    print(five + 1, 1 + five, five + five)
    del Sum.__radd__
    print(five + 1, 1 + five)



def another_class():
    print("another class")
    value = Table(a=1)
    print(value["a"], shown(item, value, "b"))
    value.__class__ = Counting
    print(value["a"], "a" in value)
    value.__class__ = Table
    print(value["a"], "a" in value)
    value.note = "kept"
    value.__class__ = Below
    print(value["a"], value.note, type(value).__name__, value)

    class Plain:
        pass

    class Slots(dict):
        __slots__ = ("one",)

    class MoreItems(Items):
        def __getitem__(self, key):
            return "more"

    class Even(int):
        def __add__(self, other):
            return "even"

    class Loudly(str):
        def __contains__(self, key):
            return "loudly"

    class MoreNames(set):
        def __contains__(self, key):
            return False

    class MoreFixed(frozenset):
        pass

    class MorePair(tuple):
        def __getitem__(self, key):
            return "pair"

    values = [Table(a=1), Items([1, 2]), Number(4), Text("text"), Names({1}), Fixed({1}), Pair((1, 2)), Real(1.5),
              Data(b"data"), Buffer(b"buffer"), Plain()]
    for new in (Counting, MoreItems, Even, Loudly, MoreNames, MoreFixed, MorePair, Slots, Plain, dict, int):
        for old in values:
            old_class = type(old)
            try:
                old.__class__ = new
            except TypeError as error:
                print(old_class.__name__, "refused:", error)
            else:
                print(old_class.__name__, "->", type(old).__name__, "" if new is Plain else repr(old))
                if new not in (Plain, Even):
                    print("  ", shown(item, old, 0), shown(has, old, 1))
                if new is Even:
                    print("  ", old + 1, 1 + old)
                old.__class__ = old_class
    print([type(value).__name__ for value in values], values[0]["a"], values[1][0], values[2] + 1, values[6][1])


class Missing(dict):
    calls = 0

    def __missing__(self, key):
        Missing.calls += 1
        return ("missing", key)


def missing():
    print("missing")
    value = Missing({1: "one"})
    print(value[1], value[2], 2 in value, len(value), Missing.calls)
    print(shown(item, value, []), Missing.calls)
    value.__missing__ = lambda key: "instance"
    print(value[3], dict.__getitem__(value, 4), shown(dict.get, value, 5))
    made = collections.defaultdict(list)
    made["a"].append(1)
    made["a"].append(2)
    print(dict(made), shown(item, collections.defaultdict(None), "x"))
    counted = collections.Counter("abracadabra")
    counted["a"] += 1
    counted["new"] += 1
    print(counted["a"], counted["none"], "none" in counted, sorted(counted.items()), shown(add, counted, counted))
    ordered = collections.OrderedDict()
    for key in "cab":
        ordered[key] = len(ordered)
    del ordered["a"]
    print(list(ordered.items()), "a" in ordered, shown(item, ordered, "a"), shown(remove, ordered, "a"))


class Key:
    """A key whose methods have an effect of their own."""

    def __init__(self, value, act=None):
        self.value = value
        self.act = act

    def __hash__(self):
        return 7

    def __eq__(self, other):
        if self.act is not None:
            act, self.act = self.act, None
            act()
        return isinstance(other, Key) and self.value == other.value


held = {}


class Loud(dict):
    def __del__(self):
        print("released", len(self))


class LoudList(list):
    def __del__(self):
        print("released list", len(self))


def keys_with_effects():
    print("effects")

    def drop():
        held.clear()
        gc.collect()

    for work in (lambda: held["value"][Key(1, drop)], lambda: Key(1, drop) in held["value"],
                 lambda: remove_only(held["value"], Key(1, drop))):
        held["value"] = Loud({Key(1): "one"})
        print(shown(work))
    held["value"] = LoudList([Key(5), Key(1)])
    print(shown(lambda: Key(1, drop) in held["value"]))

    def fail():
        raise ValueError("no comparison")

    value = Missing({Key(1): "one"})
    print(shown(item, value, Key(1, fail)), shown(has, value, Key(1, fail)), shown(store, value, Key(1, fail), 2) != "")
    old = Table(a=LoudList([1]))
    old["a"] = 2
    print(old)


def remove_only(value, key):
    del value[key]


class Color(enum.IntEnum):
    RED = 1
    BLUE = 2


Point = collections.namedtuple("Point", "x y")


def library_types():
    print("library")
    print(Color.RED + 1, 1 + Color.RED, Color.RED + Color.BLUE, Color.RED in {1}, [10, 20, 30][Color.BLUE])
    point = Point(3, 4)
    print(point[0], point[-1], point[:], 3 in point, 9 in point, point + (5,), (5,) + point, shown(item, point, 2),
          shown(item, point, "x"), shown(store, point, 0, 1))
    status = os.stat(".")
    print(status[0] == status.st_mode, len(status), status[-1] == status[9], shown(item, status, 50)[:10],
          len(status + ()), status[0] in status)
    moment = time.gmtime(0)
    print(moment[0], moment[8], shown(item, moment, 9), moment[:3], 1970 in moment, len(moment + (1,)))


def threads():
    shared = Table((number, 0) for number in range(8))
    lock = threading.Lock()

    def work(offset):
        for at in range(2000):
            with lock:
                shared[at & 7] += 1
            if (at + offset) & 7 not in shared:
                raise AssertionError

    running = [threading.Thread(target=work, args=(number,)) for number in range(4)]
    for thread in running:
        thread.start()
    for thread in running:
        thread.join()
    print("threads", shared)


def main():
    every_kind()
    additions()
    overrides()
    changes_to_a_class()
    missing()
    keys_with_effects()
    library_types()
    threads()
    another_class()


main()
