"""Making instances of classes that inherit from list, tuple, dict and set."""
import abc
import collections
import copy
import enum
import gc
import threading
import typing
import weakref


class Items(list):
    pass


class Pair(tuple):
    pass


class Table(dict):
    pass


class Names(set):
    pass


class Fixed(frozenset):
    pass


class Text(str):
    pass


class Data(bytes):
    pass


KINDS = (Items, Pair, Table, Names)


def shown(work, *arguments, **named):
    try:
        result = work(*arguments, **named)
    except BaseException as error:
        return type(error).__name__ + ": " + str(error)
    if isinstance(result, (set, frozenset)):
        return type(result).__name__ + " " + repr(sorted(result, key=repr))
    return type(result).__name__ + " " + repr(result)


def counted(limit):
    for index in range(limit):
        yield index


def broken(limit):
    for index in range(limit):
        yield index
    raise LookupError("source failed after " + str(limit))


class Iterable:
    def __init__(self, items):
        self.items = items

    def __iter__(self):
        return iter(self.items)


class Indexed:
    def __getitem__(self, index):
        if index > 2:
            raise IndexError(index)
        return index * 10


class Hinted(Iterable):
    def __len__(self):
        raise ZeroDivisionError("length")


class Mapping:
    def keys(self):
        return ["k", "l"]

    def __getitem__(self, key):
        if type(key) is int:
            raise IndexError(key)
        return key * 2


class BadKeys:
    def keys(self):
        raise OSError("no keys")


class Upper(dict):
    def keys(self):
        return [key for key in dict.keys(self)][:1]

    def __getitem__(self, key):
        return "seen " + str(dict.__getitem__(self, key))


class Backward(list):
    def __iter__(self):
        return reversed([value for value in list.__iter__(self)])


class Picky(set):
    def __iter__(self):
        return iter(["own iterator"])


class Sized(list):
    def __len__(self):
        print("asked for its length")
        return list.__len__(self)


class Shift(tuple):
    def __iter__(self):
        return iter([value + 1 for value in tuple.__iter__(self)])


print("-- every kind of argument")
SOURCES = [
    ("list", lambda: [3, 1, 2]), ("tuple", lambda: (3, 1, 2)), ("empty", lambda: []), ("str", lambda: "héy"),
    ("bytes", lambda: b"ab"), ("range", lambda: range(4)), ("set", lambda: {7}), ("frozenset", lambda: frozenset([8])),
    ("dict", lambda: {"a": 1, "b": 2}), ("pairs", lambda: [("a", 1), ["b", 2]]), ("views", lambda: {"a": 1}.items()),
    ("generator", lambda: counted(3)), ("failing", lambda: broken(2)), ("iterable", lambda: Iterable([1, 2])),
    ("indexed", lambda: Indexed()), ("hinted", lambda: Hinted([1, 2])), ("mapping", lambda: Mapping()),
    ("bad keys", lambda: BadKeys()), ("upper", lambda: Upper(a=1, b=2)), ("backward", lambda: Backward([1, 2, 3])),
    ("shift", lambda: Shift((1, 2))), ("none", lambda: None), ("int", lambda: 5), ("big", lambda: 1 << 80),
    ("type", lambda: int), ("unhashable", lambda: [[1], [2]]), ("short pair", lambda: [(1,)]),
    ("items", lambda: Items([1, 2])), ("pair", lambda: Pair((1, 2))), ("table", lambda: Table(q=1)),
    ("names", lambda: Names([4])), ("fixed", lambda: Fixed([5])), ("picky", lambda: Picky([6])),
    ("sized", lambda: Sized([6, 7])), ("text", lambda: Text("xy")), ("data", lambda: Data(b"xy")),
    ("empty items", lambda: Items()), ("empty table", lambda: Table()), ("empty pair", lambda: Pair()), ("deque", lambda: collections.deque([1, 2])),
    ("ordered", lambda: collections.OrderedDict(z=1, y=2)), ("counter", lambda: collections.Counter("aab")),
]
for label, make in SOURCES:
    print(label, [shown(kind, make()) for kind in KINDS])


print("-- the same sources elsewhere")
for label, make in SOURCES:
    if isinstance(make(), (list, tuple, dict, set, frozenset, str, bytes)):
        print(label, [shown(kind, make()) for kind in (list, tuple, dict, set)])
        grown = [0]
        grown.extend(make())
        print(grown, shown(lambda: {**make()}), shown(lambda: [*make()]), shown(lambda: dict(**make())))
twice = Items([1, 2])
twice.extend(twice)
print(twice, [*twice, 3], tuple(Pair(fixed := (1, 2))) is fixed, shown(lambda: {} | Upper(a=1)))


print("-- sources that are read directly, and sources asked for a length")


class PickyFixed(frozenset):
    def __iter__(self):
        return iter(["own iterator"])


class SizedTuple(tuple):
    def __len__(self):
        print("asked for its length")
        return tuple.__len__(self)


class Estimated(Iterable):
    def __length_hint__(self):
        print("asked for an estimate")
        return 2


def given(*arguments, **named):
    return arguments, named


def changed(name, source):
    target = {1, 6}
    getattr(target, name)(source)
    return target


for kind in (Picky, PickyFixed):
    source = kind([6, 7])
    print(kind.__name__, [shown(work) for work in (
        lambda: set(source), lambda: frozenset(source), lambda: list(source), lambda: {*source}, lambda: {0, *source},
        lambda: {1}.union(source), lambda: {1}.union([2], source), lambda: {1} | source, lambda: source | {1},
        lambda: {6, 1}.intersection(source), lambda: {6, 1}.intersection([6, 1], source), lambda: {6, 1} & source,
        lambda: {6, 1}.difference(source), lambda: {6, 1}.difference([1], source), lambda: {6, 1} - source,
        lambda: {6, 1}.symmetric_difference(source), lambda: {6, 1} ^ source, lambda: {6}.issubset(source),
        lambda: {6, 7}.issuperset(source), lambda: {6}.isdisjoint(source), lambda: {6, 7} == source, lambda: {6} <= source,
        lambda: source.update(source), lambda: source.copy(), lambda: kind(source))])
    print([shown(changed, name, source) for name in (
        "update", "difference_update", "intersection_update", "symmetric_difference_update")])
upper = Upper(a=1, b=2)
print([shown(work) for work in (
    lambda: dict(upper), lambda: {**upper}, lambda: given(**upper), lambda: given(x=1, **upper), lambda: given(a=1, **upper),
    lambda: given(**{"z": 1}, **upper), lambda: dict(**upper), lambda: dict({}, **upper), lambda: "{a}".format(**upper),
    lambda: "{a}".format_map(upper), lambda: {} | upper, lambda: Table(upper), lambda: Table(**upper), lambda: Names(upper))])
for source in (Sized([1, 2]), SizedTuple((1, 2)), Estimated([1, 2]), Indexed()):
    for work in (lambda: list(source), lambda: tuple(source), lambda: set(source), lambda: sorted(source),
                 lambda: [*source], lambda: [0, *source], lambda: [*source, 0], lambda: (*source,), lambda: (0, *source),
                 lambda: {*source}, lambda: given(*source), lambda: given(0, *source), lambda: given(*source, 0),
                 lambda: given(*source, **{}), lambda: given(0, *source, x=1), lambda: Items(source), lambda: Pair(source),
                 lambda: Names(source), lambda: Items([*source]), lambda: bytes(source), lambda: [].extend(source)):
        print(shown(work))
data = Data(b"xy")
print([shown(work) for work in (
    lambda: list(data), lambda: tuple(data), lambda: set(data), lambda: sum(data), lambda: max(data), lambda: bytes(data),
    lambda: list(iter(data)), lambda: data[0], lambda: len(data), lambda: data.upper(), lambda: data + b"z", lambda: Data(5),
    lambda: Data("é", "utf-8"), lambda: Data(), lambda: Data(data), lambda: Data("é"))])


print("-- shapes of the call")


def calls(kind, value):
    one = (value,)
    nothing = ()
    yield shown(lambda: kind())
    yield shown(lambda: kind(value))
    yield shown(lambda: kind(*one))
    yield shown(lambda: kind(*nothing))
    yield shown(lambda: kind(*nothing, **{}))
    yield shown(lambda: kind(value, **{}))
    yield shown(lambda: kind(value, value))
    yield shown(lambda: kind(value, value, value))
    yield shown(lambda: kind(a=1))
    yield shown(lambda: kind(value, a=1, b=2))
    yield shown(lambda: kind(**{"a": 1, "b": 2}))
    yield shown(lambda: kind(value, **{"a": 1}))
    yield shown(lambda: kind(*one, c=3, **{"a": 1}))
    yield shown(lambda: kind(iterable=value))
    yield shown(lambda: kind(**{1: 2}))
    yield shown(lambda: type(kind())(value))
    yield shown(lambda: kind.__call__(value))
    yield shown(lambda: type.__call__(kind, value))
    yield shown(lambda: list(map(kind, [value, value])))
    yield shown(lambda: kind.__new__(kind))
    yield shown(lambda: kind.__new__(kind, value))


for kind, value in zip(KINDS, ([1, 2], (1, 2), {"v": 0}, [1])):
    for index, line in enumerate(calls(kind, value)):
        print(kind.__name__, index, line)


print("-- identity and independence")
source = [1, 2]
made = Items(source)
source.append(3)
made.append(4)
print(source, made, type(made).__mro__[1].__name__, len(made), made == [1, 2, 4])
fixed = (1, 2)
pair = Pair(fixed)
print(pair == fixed, pair is fixed, hash(pair) == hash(fixed), tuple(pair) == fixed, Pair(pair) is pair)
mapping = {"a": [1]}
table = Table(mapping)
mapping["b"] = 2
table["a"].append(5)
table["c"] = 3
print(mapping, table, list(table), Table(table) == table)
again = Table(a=1, b=2)
again.update(c=3)
print(again, list(again.items()), again.pop("a"), again)
key = "na" + "me"
print(Table({key: 1}, name=2), Table([(1, "a"), (1.0, "b"), (True, "c")]))


print("-- attributes, slots, weak references")
for kind in KINDS:
    value = kind()
    value.note = kind.__name__
    print(value.note, vars(value), shown(lambda: weakref.ref(value)() is value))


class SlottedList(list):
    __slots__ = ("mark",)


class SlottedTuple(tuple):
    __slots__ = ()


class SlottedDict(dict):
    __slots__ = ("mark", "other")


slotted = SlottedList([1, 2])
slotted.mark = "m"
print(slotted, slotted.mark, shown(setattr, slotted, "else_", 1))
slotted = SlottedDict(a=1)
slotted.other = "o"
print(slotted, slotted.other, shown(getattr, slotted, "mark"), SlottedTuple([1]), SlottedTuple())


print("-- deeper and wider classes")


class Mixin:
    kind = "mixin"

    def total(self):
        return len(self)


class Child(Items):
    pass


class GrandChild(Child):
    def double(self):
        return GrandChild(list(self) + list(self))


class Mixed(Mixin, list):
    pass


class MixedAfter(tuple, Mixin):
    pass


class Starter:
    def __init__(self, *arguments, **named):
        self.started = (arguments, sorted(named))


class StartFirst(Starter, list):
    pass


class StartLast(list, Starter):
    pass


class StartFirstDict(Starter, dict):
    pass


class StartFirstTuple(Starter, tuple):
    pass


class Newer:
    def __new__(cls, *arguments):
        value = super().__new__(cls)
        value.newer = len(arguments)
        return value


class NewFirst(Newer, list):
    pass


class NewLast(list, Newer):
    pass


class NewLastTuple(tuple, Newer):
    pass


class NewLastDict(dict, Newer):
    pass


class NewLastNumber(int, Newer):
    pass


class NewLastText(str, Newer):
    pass


class NewLastPlainMeta(set, Newer, metaclass=type("Kind", (type,), {})):
    pass


class StartLastTuple(tuple, Starter):
    pass


print(Child([1]), GrandChild((1, 2)).double(), Mixed([1, 2]).total(), MixedAfter([1, 2, 3]).total(), Mixed().kind)
value = StartFirst([1, 2], x=3)
print(value, value.started)
value = StartLast([1, 2])
print(value, hasattr(value, "started"), shown(StartLast, [1], x=1))
value = StartFirstDict({"a": 1}, x=3)
print(value, value.started)
value = StartFirstTuple([1, 2])
print(value, value.started, shown(StartFirstTuple, [1], [2]))
value = NewFirst([1, 2])
print(value, value.newer)
value = NewLast([1, 2])
print(value, hasattr(value, "newer"))
for kind, source in ((NewLastTuple, [1]), (NewLastDict, {"a": 1}), (NewLastNumber, 5), (NewLastText, "t"),
                     (NewLastPlainMeta, [1]), (StartLastTuple, [1])):
    value = kind(source)
    print(shown(lambda: value), hasattr(value, "newer"), hasattr(value, "started"))


print("-- initializers and allocators of the program")


class Logged(list):
    def __init__(self, *arguments, tag="none"):
        super().__init__(*arguments)
        self.tag = tag


class Quiet(dict):
    def __init__(self, first, second=2):
        self.first = first
        self["second"] = second


class Returning(list):
    def __init__(self, value):
        return value


class Raising(set):
    def __init__(self, value):
        self.add(value)
        raise ValueError(value)


class Point(tuple):
    def __new__(cls, x, y=0):
        return super().__new__(cls, (x, y))


class PointWithInit(Point):
    def __init__(self, x, y=0):
        self.sum = x + y


class Other(list):
    def __new__(cls, value):
        return value


class Registry(dict):
    def __new__(cls, *arguments, **named):
        value = dict.__new__(cls)
        value["made"] = len(arguments) + len(named)
        return value


print(Logged([1, 2]), Logged([1], tag="t").tag, Logged().tag, shown(Logged, 1), shown(Logged, [1], [2]))
print(Quiet("f"), Quiet("f", 3).first, shown(Quiet), shown(Quiet, 1, 2, 3))
print(shown(Returning, None), shown(Returning, 5), shown(Raising, 7))
print(shown(tuple.__new__, Pair, 1, 2), shown(tuple.__new__, Pair, [1]), shown(tuple.__new__, Pair, x=1),
      shown(tuple.__new__, Pair), shown(tuple.__new__, Pair, 5), shown(tuple.__new__, Items, [1]),
      shown(tuple.__new__, Pair, broken(1)), shown(set.__init__, Names(), 1, 2), shown(list.__init__, Items(), 1, 2))
print(Point(1), Point(1, 2), shown(Point), PointWithInit(3, 4).sum, PointWithInit(3, 4))
print(shown(Other, 5), shown(Other, [1]), Registry({"a": 1}, b=2), Registry())


print("-- allocators of the program before each kind of initializer")
made = []


def allocating(kind, returned=None, base=(), **members):
    """A class over ``kind`` with a ``__new__`` that notes its arguments."""

    class Allocating(kind, *base):
        def __new__(cls, *arguments, **named):
            made.append((cls.__name__, len(arguments), sorted(named)))
            if returned is not None:
                return returned(cls)
            if kind is tuple and len(arguments) == 1:
                return super().__new__(cls, arguments[0])
            return super().__new__(cls)

    for name, member in members.items():
        setattr(Allocating, name, member)
    return Allocating


def starting(self, *arguments, **named):
    self.started = (len(arguments), sorted(named))


class Starting:
    def __init__(self, *arguments, **named):
        self.started = (len(arguments), sorted(named))


for kind, value in ((list, [1, 2]), (tuple, (1, 2)), (dict, {"v": 0}), (set, [1])):
    for case, members in (("inherits", {}), ("assigned", {"__init__": starting}), ("bad", {"__init__": 5})):
        for cls in (allocating(kind, **members), type("Lower", (allocating(kind, **members),), {}),
                    allocating(kind, base=(Starting,), **members), type("Started", (Starting, allocating(kind, **members)), {})):
            print(kind.__name__, case, [list(calls(cls, value)), len(made)], [getattr(made[0], "started", None)])
            made.clear()
            print(getattr(cls(value), "started", "no") if case != "bad" else None, made)
            made.clear()
    held = allocating(kind)(value)
    for given_back in (lambda cls: held, lambda cls: 5, lambda cls: None, lambda cls: kind()):
        print(shown(allocating(kind, given_back), value), shown(allocating(kind, given_back)))
    parent = allocating(kind, lambda cls: child.lower(value))
    child = type("Below", (parent,), {"lower": classmethod(lambda cls, value: kind.__new__(cls, value))})
    print(shown(parent, value), shown(child, value), type(parent(value)).__name__)
    shared = allocating(kind)(value)
    keeper = type("Keeper", (kind,), {"__new__": lambda cls, *arguments: shared})
    print(shown(keeper, value), shown(lambda: keeper(value) is shared))

    def once(cls, *arguments):
        if cls.held is None:
            cls.held = kind.__new__(cls)
        return cls.held

    class Once(kind):
        held = None

        def __new__(cls, *arguments, **named):
            return once(cls)

    first = Once(value)
    print(shown(lambda: first), Once() is first, shown(lambda: first), Once(value, value) is first if kind is tuple else shown(Once, value, value),
          shown(lambda: first), shown(Once, first), shown(lambda: first), shown(Once, a=1), shown(lambda: first))
    made.clear()


class Quick(list):
    def __new__(cls, first, second=2, *, tag="t"):
        value = list.__new__(cls)
        value.tag = (first, second, tag)
        return value

    def __init__(self, first, second=2, *, tag="t"):
        self.extend((first, second))


class Replacing(dict):
    def __new__(cls, *arguments):
        Replacing.__init__ = starting
        return dict.__new__(cls)


class Failing(tuple):
    def __new__(cls, value):
        raise LookupError(value)


print(Quick(1), Quick(1, 3).tag, Quick(1, tag="u").tag, Quick(second=4, first=3), shown(Quick), shown(Quick, 1, 2, 3))
print(Quick(*(1, 2), **{"tag": 5}).tag, [Quick(index)[0] for index in range(3)], list(map(Quick, [1, 2])))
print(shown(Replacing, {"a": 1}), Replacing({"a": 1}).started, shown(Failing, 1))
del Replacing.__init__
print(shown(Replacing, {"a": 1}), Replacing().started)


print("-- classes that change")


class Changing(list):
    pass


class ChangingChild(Changing):
    pass


def both(value):
    return shown(Changing, value) + " / " + shown(ChangingChild, value)


def loud(self, value=()):
    list.__init__(self, value)
    self.append("loud")


for _ in range(2):
    print(both([1]))
    Changing.__init__ = loud
    print(both([1]))
    del Changing.__init__
    print(both([1]))
    Changing.__new__ = lambda cls, *arguments: list.__new__(cls)
    print(both([1]))
    ChangingChild.__init__ = lambda self, value: None
    print(both([1]))
    del ChangingChild.__init__
    del Changing.__new__
    print(both([1]))
Changing.__init__ = list.__init__
print(both([1]))
Changing.__init__ = object.__init__
print(shown(Changing), both([1]))
Changing.__init__ = staticmethod(lambda *arguments: None)
print(both([1]))
del Changing.__init__


class Rebased(Items):
    pass


print(shown(Rebased, [1]))
Rebased.__bases__ = (Logged,)
print(shown(Rebased, [1]), Rebased([1], tag="moved").tag)


print("-- a source that changes the class")
calls_seen = []


def late(self, *arguments, **named):
    calls_seen.append(("late", type(self).__name__, len(arguments), sorted(named)))


class Late:
    def __init__(self, target, replacement):
        self.target = target
        self.replacement = replacement

    def __iter__(self):
        self.target.__init__ = self.replacement
        return iter([1, 2])


class Touching:
    def __iter__(self):
        Late.touched = True
        return iter([3])


def make(kind, arguments):
    return kind(*arguments)


for kind in (Pair, Items, Names):
    for replacement in (late, staticmethod(lambda *arguments: calls_seen.append(len(arguments))), 5,
                        lambda self, value: 7, tuple.__init__, object.__init__):
        print(kind.__name__, shown(lambda: kind(Late(kind, replacement))), calls_seen)
        calls_seen.clear()
        del kind.__init__
        print(kind.__name__, shown(make, kind, (Late(kind, replacement),)), calls_seen)
        calls_seen.clear()
        del kind.__init__
        print(shown(kind, [1]), shown(kind, Touching()), calls_seen)


print("-- metaclasses and abstract classes")


class Meta(type):
    def __call__(cls, *arguments, **named):
        return ("called", cls.__name__, arguments, sorted(named))


class Metered(list, metaclass=Meta):
    pass


class PlainMeta(type):
    pass


class UnderPlainMeta(dict, metaclass=PlainMeta):
    pass


class Abstract(list, metaclass=abc.ABCMeta):
    @abc.abstractmethod
    def missing(self):
        pass


class Concrete(Abstract):
    def missing(self):
        return "here"


print(Metered([1], x=2), UnderPlainMeta(a=1), Concrete([1, 2]), Concrete([1]).missing())


print("-- other builtin and library classes")
Record = collections.namedtuple("Record", "x y")


class RecordChild(Record):
    pass


class Typed(typing.NamedTuple):
    x: int
    y: str = "d"


class TypedChild(Typed):
    def swap(self):
        return (self.y, self.x)


class Ordered(collections.OrderedDict):
    pass


class Default(collections.defaultdict):
    pass


class Tally(collections.Counter):
    pass


class Shade(tuple, enum.Enum):
    DARK = (0, 0)
    LIGHT = (1, 1)


class Generic(list[int]):
    pass


class GenericDict(dict[str, int]):
    pass


T = typing.TypeVar("T")


class Box(list, typing.Generic[T]):
    pass


print(RecordChild(1, 2), shown(RecordChild, [1, 2]), RecordChild(y=1, x=2).x, RecordChild._make([3, 4]))
print(Typed(1), TypedChild(1, "s").swap(), shown(TypedChild))
print(Ordered(b=1, a=2), Ordered([("z", 1)]), Default(list, a=1)["n"], Tally("aab"), Tally(a=3))
print(Shade((1, 1)), Shade.DARK.value, Generic([1]), GenericDict(a=1), Box([1, 2]), Box[int]([3]))


class Fielded(dict):
    size: int = 3

    def __missing__(self, key):
        return "missing " + str(key)


print(Fielded(a=1)["b"], Fielded().size, Fielded({"b": 2})["b"])


print("-- finalizers")
seen = []


class Dying(list):
    def __del__(self):
        seen.append(("list", list(self)))


class DyingDict(dict):
    def __del__(self):
        seen.append(("dict", dict(self)))


class DyingTuple(tuple):
    def __del__(self):
        seen.append(("tuple", tuple(self)))


class DyingSet(set):
    def __del__(self):
        seen.append(("set", sorted(self)))


for kind, bad in ((Dying, broken(2)), (DyingTuple, broken(2)), (DyingSet, broken(2)),
                  (DyingDict, iter([("a", 1), ("b", 2), 3])), (Dying, 5), (DyingTuple, 5), (DyingDict, 5)):
    print(kind.__name__, shown(kind, bad))
    gc.collect()
    print(seen)
    seen.clear()
for kind in (Dying, DyingTuple, DyingDict, DyingSet):
    print(shown(kind, [], []), seen)
    seen.clear()
    print(shown(kind, x=1), seen)
    seen.clear()
    print(shown(lambda: kind(**{1: 2})), seen)
    seen.clear()
for kind, good in ((Dying, [1]), (DyingTuple, [1]), (DyingSet, [1]), (DyingDict, {"a": 1})):
    kind(good)
    kind()
    print(seen)
    seen.clear()


print("-- sources that reach back")


class Nested(list):
    def __iter__(self):
        yield Items([1])
        gc.collect()
        yield Table(a=Pair([2]))


print(Items(Nested()), Pair(Nested()), Names([Pair([1]), Pair([1]), Pair([2])]) == {(1,), (2,)})


class Keyed:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        gc.collect()
        return hash(self.value)

    def __eq__(self, other):
        return self.value == other.value


print(len(Table([(Keyed(1), 1), (Keyed(1), 2), (Keyed(2), 3)])), len(Names([Keyed(1), Keyed(1), Keyed(2)])))
loop = Items([1])
loop.append(loop)
print(loop, Items(loop))
holder = weakref.ref(loop)
del loop
gc.collect()
print(holder() is None)


def deep(count):
    value = Pair()
    for _ in range(count):
        value = Pair([value])
    return value


print(len(repr(deep(20))))


print("-- instances that nothing filled")


class Blank:
    def __init__(self, *arguments):
        self.arguments = arguments


class BlankItems(Blank, list):
    pass


class BlankTable(Blank, dict):
    pass


class BlankNames(Blank, set):
    pass


class Asked:
    """Notes who asks for the reflected method, and declines."""

    def __init__(self):
        self.seen = []

    def __radd__(self, other):
        self.seen.append(type(other).__name__)
        return NotImplemented

    __ror__ = __rsub__ = __rmul__ = __rand__ = __gt__ = __eq__ = __radd__


OPERATORS = {
    "+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b, "|": lambda a, b: a | b, "&": lambda a, b: a & b,
    "<": lambda a, b: a < b, "==": lambda a, b: a == b, "in": lambda a, b: a in b,
}
for cls in (Items, Table, Names, BlankItems, BlankTable, BlankNames):
    for how in (lambda: cls(), lambda: cls.__new__(cls)):
        for sign, operator in OPERATORS.items():
            asked = Asked()
            print(cls.__name__, sign, shown(operator, how(), asked), asked.seen)
            print([(shown(operator, how(), other), shown(operator, other, how())) for other in ([], {}, set(), (), 2, how())])
        print([shown(ask, how()) for ask in (len, bool, repr, list, sorted, sum, copy.copy, lambda value: [*value], lambda value: value == value)])

print("-- a set as the key of a set")


class Hashed(set):
    def __hash__(self):
        return 7


class Unhashed(set):
    def __hash__(self):
        raise TypeError("no hash")


class Broken(set):
    def __hash__(self):
        raise ValueError("broken")


for cls in (set, Names, BlankNames, Hashed, Unhashed, Broken, frozenset):
    for owner in (set, frozenset, Names):
        box = owner([frozenset(), frozenset([1]), 7])
        print(cls.__name__, owner.__name__, [shown(owner.__contains__, box, cls(inside)) for inside in ([], [1], [1, 2])],
              [shown(ask, box, cls([1])) for ask in (lambda a, b: b in a, lambda a, b: a.issuperset([b]))])
        if owner is not frozenset:
            print([(shown(ask, cls([1])), len(box)) for ask in (box.discard, box.remove, box.add)])

print("-- copies")
for value in (Items([1, [2]]), Pair((1, [2])), Table(a=[1]), Names([1])):
    value.extra = "e"
    for duplicate in (copy.copy(value), copy.deepcopy(value)):
        print(type(duplicate).__name__, duplicate == value, duplicate.extra, duplicate is value)


print("-- threads")
failures = []


class ThreadChanging(list):
    pass


def build(number):
    try:
        for index in range(400):
            rows = [number, index]
            if Items(rows) != rows or Pair(rows) != tuple(rows) or Table(n=number, i=index)["i"] != index:
                failures.append((number, index))
            if Names(rows) != set(rows) or len(ThreadChanging(rows)) not in (2, 3):
                failures.append((number, index))
    except Exception as error:
        failures.append(repr(error))


def change():
    for _ in range(200):
        ThreadChanging.__init__ = loud
        del ThreadChanging.__init__


workers = [threading.Thread(target=build, args=(number,)) for number in range(4)] + [threading.Thread(target=change)]
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
print(failures)
print(ThreadChanging([1]), Items([1]), Pair([1]), Table(a=1))


def seen(self, *args):
    """The ``__init__`` that another thread gives a class and takes away.
    Every instance is made by that one or by the builtin type's."""
    self.changed = True


class LosesList(list):
    pass


class LosesDict(dict):
    pass


class LosesSet(set):
    pass


class LosesImport(ImportError):
    pass


for cls, given, filled in ((LosesList, [1, 2], lambda made: len(made) == 2), (LosesDict, {1: 2}, lambda made: len(made) == 1),
                           (LosesSet, [1, 2], lambda made: len(made) == 2), (LosesImport, "text", lambda made: made.msg == "text")):
    finished, wrong = [], []

    def make():
        for _ in range(3000):
            made = cls(given)
            if filled(made) == hasattr(made, "changed"):
                wrong.append(made)
        finished.append(1)

    def lose():
        while len(finished) < 3:
            cls.__init__ = seen
            del cls.__init__

    workers = [threading.Thread(target=make) for _ in range(3)] + [threading.Thread(target=lose)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    print(cls.__name__, len(wrong), len(finished))
