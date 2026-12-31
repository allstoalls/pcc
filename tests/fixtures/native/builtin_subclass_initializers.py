"""Subclasses of list, dict and set with their own __init__."""
import abc
import gc
import threading
import typing
import weakref
from collections import Counter, OrderedDict, defaultdict


def show(label, call):
    try:
        result = call()
    except BaseException as error:
        print(label, "->", type(error).__name__, error)
        return None
    print(label, "=", repr(result))
    return result


class Items(list):
    def __init__(self, items):
        super().__init__(items)


class Table(dict):
    def __init__(self, items):
        super().__init__(items)


class Names(set):
    def __init__(self, items):
        super().__init__(items)


class AnyItems(list):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class AnyTable(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class AnyNames(set):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class Named(dict):
    def __init__(self, items):
        super().__init__(items, x=1, y=[2])


class Empty(list):
    def __init__(self, note):
        super().__init__()
        self.note = note


class EmptyTable(dict):
    def __init__(self, note):
        super().__init__()
        self.note = note


class EmptyNames(set):
    def __init__(self, note):
        super().__init__()
        self.note = note


class Direct(list):
    def __init__(self, items):
        list.__init__(self, items)


class DirectTable(dict):
    def __init__(self, items, **more):
        dict.__init__(self, items, **more)


class DirectNames(set):
    def __init__(self, items):
        set.__init__(self, items)


def sources():
    print(show("list of list", lambda: Items([1, 2, 3])))
    print(show("list of tuple", lambda: Items((1, 2))))
    print(show("list of str", lambda: Items("abc")))
    print(show("list of range", lambda: Items(range(4))))
    print(show("list of generator", lambda: Items(n * n for n in range(4))))
    print(show("list of dict", lambda: Items({"a": 1, "b": 2})))
    print(show("list of itself", lambda: Items(Items([1, 2]))))
    show("list of int", lambda: Items(5))
    show("list of None", lambda: Items(None))
    print(show("dict of dict", lambda: Table({"a": 1})))
    print(show("dict of pairs", lambda: Table([("a", 1), ["b", 2], "cd"])))
    print(show("dict of itself", lambda: Table(Table({"a": 1}))))
    print(show("dict of OrderedDict", lambda: Table(OrderedDict([("z", 1), ("a", 2)]))))
    print(show("dict of defaultdict", lambda: Table(defaultdict(int, {"q": 3}))))
    show("dict of int", lambda: Table(5))
    show("dict of short pair", lambda: Table([("a",)]))
    show("dict of long pair", lambda: Table([("a", 1), ("b", 2, 3)]))
    show("dict of ints", lambda: Table([1, 2]))
    show("dict of unhashable", lambda: Table([([], 1)]))
    print(sorted(show("set of list", lambda: Names([3]))))
    print(sorted(Names([3, 1, 3, 2])))
    print(sorted(Names(Names([1, 2]))))
    print(sorted(Names({"a": 1, "b": 2})))
    show("set of int", lambda: Names(5))
    show("set of unhashable", lambda: Names([[]]))
    print(Direct([1, 2]), DirectTable({"a": 1}), DirectTable({"a": 1}, b=2), DirectNames([4]))


def counts():
    for cls in (AnyItems, AnyTable, AnyNames):
        name = cls.__name__
        print(show(name + "()", lambda: cls()))
        show(name + "([], [])", lambda: cls([], []))
        show(name + "([], [], [])", lambda: cls([], [], []))
        show(name + "(a=1)", lambda: cls(a=1))
        show(name + "([], a=1)", lambda: cls([], a=1))
        show(name + "(**{})", lambda: cls(**{}))
        show(name + "(5, a=1)", lambda: cls(5, a=1))
        show(name + "([], [], a=1)", lambda: cls([], [], a=1))
    print(Named({"x": 0, "w": 3}), Named([]))
    print(AnyTable({"a": 1}, a=2, b=3), AnyTable([("a", 1)], **{"b": 2, "not a name": 3}))
    show("keys that are no str", lambda: AnyTable({}, **{1: 2}))

    def noisy():
        print("the pairs are read")
        yield ("a", 1)

    show("no str and pairs", lambda: AnyTable(noisy(), **{1: 2}))
    table = AnyTable({"kept": 1})
    show("no str again", lambda: table.__init__(noisy(), **{1: 2}))
    print(table)
    show("no str for dict itself", lambda: dict.__init__(table, noisy(), **{1: 2}))
    print(table)
    print(Empty("n"), Empty("n").note, EmptyTable("m"), EmptyTable("m").note, EmptyNames("s"), EmptyNames("s").note)


def again():
    items = Items([1, 2, 3])
    print(items.__init__([4]), items, items.__init__(()), items)
    table = Table({"a": 1})
    print(table.__init__({"b": 2}), table, table.__init__(()), table)
    names = Names([1, 2])
    print(names.__init__([5]), names, names.__init__(()), names)
    items = AnyItems([1, 2])
    print(items.__init__(), items)
    table = AnyTable(a=1)
    print(table.__init__(), table, table.__init__(b=2), table, table.__init__({"c": 3}, a=4), table)
    names = AnyNames([1])
    print(names.__init__(), names)
    # The value itself is the argument.
    items = Items([1, 2])
    items.__init__(items)
    table = Table({"a": 1})
    table.__init__(table)
    names = Names([1, 2])
    names.__init__(names)
    print(items, table, names)
    exact = [1, 2]
    print(list.__init__(exact, exact), exact, list.__init__(exact, "ab"), exact, list.__init__(exact), exact)
    exact = {"a": 1}
    print(dict.__init__(exact, exact), exact, dict.__init__(exact, b=2), exact, dict.__init__(exact), exact)
    exact = {1, 2}
    print(set.__init__(exact, exact), exact, set.__init__(exact, "a"), exact, set.__init__(exact), exact)
    # A failure keeps what came before it.
    def broken():
        yield ("p", 1)
        yield ("q", 2)
        raise KeyError("stop")
    for value in (Items([0]), Table({"a": 0}), Names([0])):
        show("broken", lambda: value.__init__(broken()))
        print(sorted(value) if isinstance(value, set) else value)
        show("broken twice", lambda: value.__init__(7))
        print(sorted(value) if isinstance(value, set) else value)


def receivers():
    show("list on dict", lambda: list.__init__({}, [1]))
    show("dict on list", lambda: dict.__init__([], {}))
    show("set on list", lambda: set.__init__([], [1]))
    show("set on frozenset", lambda: set.__init__(frozenset([1]), [2]))
    show("list on Table", lambda: list.__init__(Table({}), [1]))
    show("dict on Items", lambda: dict.__init__(Items([]), {}))
    show("set on Items", lambda: set.__init__(Items([]), {}))
    show("list on int", lambda: list.__init__(5, [1]))
    show("list on nothing", lambda: list.__init__())
    show("dict on nothing", lambda: dict.__init__())
    show("set on nothing", lambda: set.__init__())
    show("list on class", lambda: list.__init__(Items, [1]))

    class Frozen(frozenset):
        pass

    frozen = Frozen([1, 2])
    show("set on Frozen", lambda: set.__init__(frozen, [3]))
    print(sorted(frozen))
    show("two for list", lambda: list.__init__([], 1, 2))
    show("two for dict", lambda: dict.__init__({}, 1, 2))
    show("two for set", lambda: set.__init__(set(), 1, 2))
    show("two for Names", lambda: set.__init__(Names([]), 1, 2))
    show("three for list", lambda: list.__init__([], 1, 2, 3))
    show("keyword for list", lambda: list.__init__([], a=1))
    show("keyword for set", lambda: set.__init__(set(), a=1))
    show("two and keyword", lambda: dict.__init__({}, 1, 2, a=1))


class Log:
    def __init__(self, *args, **kwargs):
        print("Log.__init__", args, sorted(kwargs.items()))
        super().__init__(*args, **kwargs)


class LoggedItems(Items, Log):
    pass


class LogList(Log, list):
    def __init__(self, *args):
        super().__init__(*args)
        self.done = len(self)


class LogDict(Log, dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.done = len(self)


class LogSet(Log, set):
    def __init__(self, *args):
        super().__init__(*args)
        self.done = len(self)


class DictThenLog(dict, Log):
    def __init__(self, items):
        super().__init__(items)


class Two(Items):
    def __init__(self, items):
        super().__init__([*items, "two"])


class Three(Two):
    def __init__(self, items):
        super().__init__([*items, "three"])


class TwoTable(Table):
    def __init__(self, items):
        super().__init__(items)
        self["two"] = 2


class Hooked(list):
    """Its own methods are not what list.__init__ uses."""

    def __init__(self, items):
        super().__init__(items)

    def append(self, item):
        raise RuntimeError("append")

    def extend(self, items):
        raise RuntimeError("extend")

    def clear(self):
        raise RuntimeError("clear")


class HookedTable(dict):
    def __init__(self, items, **more):
        super().__init__(items, **more)

    def __setitem__(self, key, value):
        raise RuntimeError("setitem")

    def update(self, *args):
        raise RuntimeError("update")


class HookedNames(set):
    def __init__(self, items):
        super().__init__(items)

    def add(self, item):
        raise RuntimeError("add")

    def update(self, *args):
        raise RuntimeError("update")

    def clear(self):
        raise RuntimeError("clear")


class Backwards(list):
    def __iter__(self):
        return reversed([list.__getitem__(self, n) for n in range(len(self))])


class Shouting(dict):
    def __iter__(self):
        return iter([key.upper() for key in dict.keys(self)])

    def keys(self):
        return [key.upper() for key in dict.keys(self)]

    def __getitem__(self, key):
        return dict.__getitem__(self, key.lower()) * 10


class Quiet(dict):
    def keys(self):
        return ["never"]

    def __getitem__(self, key):
        return "never"


class Mapping:
    def __init__(self):
        self.asked = []

    def keys(self):
        self.asked.append("keys")
        return iter(["k", "l"])

    def __getitem__(self, key):
        self.asked.append(key)
        return key * 2


def families():
    print(LoggedItems([1, 2]))
    value = LogList([1, 2, 3])
    print(value, value.done)
    value = LogDict({"a": 1}, b=2)
    print(value, value.done)
    value = LogSet([1])
    print(value, value.done)
    show("LogList keyword", lambda: Log.__init__(value, a=1))
    print(DictThenLog({"a": 1}))
    print(Two([1]), Three([1]), TwoTable({"a": 1}))
    print([cls.__mro__[1].__name__ for cls in (Two, Three, TwoTable, DictThenLog)])
    print(list(Hooked([1, 2])), dict(HookedTable({"a": 1}, b=2)), sorted(HookedNames([1, 2])))
    hooked = Hooked([1])
    hooked.__init__([2, 3])
    names = HookedNames([1])
    names.__init__([2, 3])
    print(len(hooked), hooked[0], len(names))
    print(Items(Backwards([1, 2, 3])), Names(Backwards([1])), Table(Shouting({"a": 1})), Table(Quiet({"a": 1})))
    print(AnyTable(Shouting({"a": 1}), b=1))
    mapping = Mapping()
    print(Table(mapping), mapping.asked)


class Reentrant(list):
    def __init__(self, items):
        super().__init__(items)


def reentrant():
    made = []

    def watched():
        yield 1
        made[0].append("inside")
        yield 2
        made[0].__init__(["nested"])
        yield 3

    class Early(list):
        def __init__(self, items):
            made.append(self)
            super().__init__(items)

    print(Early(watched()), len(made))
    made.clear()

    def pairs():
        yield ("a", 1)
        made[0]["inside"] = 2
        yield ("b", 3)

    class EarlyTable(dict):
        def __init__(self, items):
            made.append(self)
            super().__init__(items)

    print(EarlyTable(pairs()))

    class Dropped:
        def __init__(self, owner):
            self.owner = owner

        def __del__(self):
            owner = self.owner()
            if owner is not None:
                owner.append("late")

    owner = Reentrant([])
    owner.append(Dropped(weakref.ref(owner)))
    owner.__init__([1, 2])
    gc.collect()
    print(owner)


class Token:
    live = 0

    def __init__(self):
        Token.live += 1

    def __del__(self):
        Token.live -= 1

    def __hash__(self):
        return 1

    def __eq__(self, other):
        return self is other


def owners():
    for make in (lambda: Items([Token(), Token()]), lambda: Table({"a": Token()}), lambda: Names([Token(), Token()]),
                 lambda: AnyTable({Token(): Token()}, b=Token()), lambda: AnyItems([Token()]), lambda: Direct([Token()])):
        value = make()
        live = Token.live
        value.__init__(())
        gc.collect()
        kept = Token.live
        del value
        gc.collect()
        print(live, kept, Token.live)

    def fails():
        yield (Token(), Token())
        raise ValueError("late")

    for cls in (Items, Table, Names, AnyTable, AnyNames):
        show(cls.__name__ + " fails", lambda: cls(fails()))
        gc.collect()
        print(Token.live)
    items = Items([])
    items.append(items)
    ref = weakref.ref(items)
    del items
    gc.collect()
    print(ref())


class Slotted(list):
    __slots__ = ("note",)

    def __init__(self, items, note):
        super().__init__(items)
        self.note = note


class SlottedTable(dict):
    __slots__ = ("note",)

    def __init__(self, items, note):
        super().__init__(items)
        self.note = note


class Explicit(list):
    def __init__(self, items):
        super(Explicit, self).__init__(items)


class ExplicitTable(dict):
    def __init__(self, items):
        super(ExplicitTable, self).__init__(items, z=0)


class Kept(list):
    def __init__(self, items):
        start = super().__init__
        self.answer = start(items)
        self.answers = [start(items) for _ in range(2)]


class Late(list):
    def __init__(self, items):
        self.append("before")
        self.size = len(self)
        super().__init__(items)


class LateTable(dict):
    def __init__(self, items):
        self["before"] = 1
        super().__init__(items)


class LateNames(set):
    def __init__(self, items):
        self.add("before")
        super().__init__(items)


class Returns(list):
    def __init__(self, items):
        return super().__init__(items)


class Bad(list):
    def __init__(self, items):
        super().__init__(items)
        return 5


def forms():
    value = Slotted([1], "s")
    print(value, value.note)
    value = SlottedTable({"a": 1}, "s")
    print(value, value.note)
    print(Explicit([1]), ExplicitTable({"a": 1}), Returns([1]))
    value = Kept([1, 2])
    print(value, value.answer, value.answers)
    value = Late([1])
    print(value, value.size, LateTable({"a": 1}), LateNames([1]))
    show("returns 5", lambda: Bad([1]))
    show("missing", lambda: Items())
    show("too many", lambda: Items([], []))
    show("unknown", lambda: Items([], a=1))


def changed():
    class Base(list):
        pass

    class Child(Base):
        def __init__(self, items):
            super().__init__(items)

    print(Child([1]))

    def init(self, items):
        list.__init__(self, [n * 10 for n in items])

    Base.__init__ = init
    print(Child([1]))
    del Base.__init__
    print(Child([1]))
    first = list.__init__
    print(first is list.__init__, first.__name__, first == list.__init__)
    print([kind.__init__.__qualname__ for kind in (list, dict, set)])


class Abstract(dict, metaclass=abc.ABCMeta):
    def __init__(self, items):
        super().__init__(items)


class Alias(dict[str, int]):
    def __init__(self, items):
        super().__init__(items, alias=1)


class ListAlias(list[int]):
    def __init__(self, items):
        super().__init__(items)


T = typing.TypeVar("T")


class Of(typing.Generic[T], dict):
    def __init__(self, items):
        super().__init__(items)


class ListOf(list, typing.Generic[T]):
    def __init__(self, items):
        super().__init__(items)


class Ordered(OrderedDict):
    def __init__(self, items):
        super().__init__(items, last=1)


class Lists(defaultdict):
    def __init__(self, items):
        super().__init__(list, items)


class Counts(Counter):
    def __init__(self, items):
        super().__init__(items, more=2)


def bases():
    print(Abstract({"a": 1}), Alias({"a": 1}), ListAlias([1]), Of({"a": 1}), ListOf([1]))
    print(dict(Ordered({"a": 1})), dict(Lists({"a": [1]})), Lists({})["new"], dict(Counts("aab")))

    def made(base, label):
        class Local(base):
            def __init__(self, items):
                super().__init__(items)
                self.label = label

        return Local

    for base, items in ((list, [1]), (dict, {"a": 1}), (set, [1]), (Items, [2]), (Table, {"b": 2})):
        value = made(base, base.__name__)(items)
        print(value, value.label)


def threads():
    # One object that several threads fill again keeps whole values only.
    shared = [Items([]), Table({}), Names([])]
    sources = ([1, 2], {"a": 1, "b": 2}, (1, 2))

    def work():
        for _ in range(200):
            for value, items in zip(shared, sources):
                value.__init__(items)

    running = [threading.Thread(target=work) for _ in range(4)]
    for thread in running:
        thread.start()
    for thread in running:
        thread.join()
    print(set(shared[0]) <= {1, 2}, shared[1] == {"a": 1, "b": 2}, set(shared[2]) == {1, 2})


for part in (sources, counts, again, receivers, families, reentrant, owners, forms, changed, bases, threads):
    print("--", part.__name__)
    part()
