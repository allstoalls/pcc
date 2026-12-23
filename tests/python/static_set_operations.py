"""Set operations behind a ``set`` annotation, and annotated assignments of
builtin subclass instances. CPython and pcc must print the same."""
import typing as T
from collections import Counter, OrderedDict, defaultdict


class P(set):
    pass


class Shift(set):
    def add(self, x):
        super().add(x + 100)

    def discard(self, x):
        print("discard", x)

    def update(self, *others):
        print("update", others)

    def union(self, *others):
        return "union"

    def issubset(self, other):
        return False

    def __len__(self):
        return 55

    def __contains__(self, x):
        return x == "in"

    def __iter__(self):
        return iter("xy")


def s_add(v: set):
    v.add(1)
    v.add(1)
    return len(v)


def s_sorted(v: set): return sorted(v)
def s_in(v: set): return 1 in v, 101 in v, "in" in v
def s_for(v: set): return sorted([str(x) for x in v]), bool(v)
def s_union(v: set): return v.union({7})
def s_tests(v: set): return v.issubset({1, 2, 101}), v.issuperset({1}), v.isdisjoint({9})
def s_new(v: set): return v.intersection([1]), v.difference({1}), v.symmetric_difference([2])


def s_change(v: set):
    v.update([1, 2], (5, 6))
    v.discard(6)
    v.difference_update([2])
    v.symmetric_difference_update({4, 5})
    v.intersection_update([1, 5])


def s_remove(v: set):
    v.remove(1)
    v.discard(77)
    v.remove(77)


def s_pop(v: set): return v.pop()


def s_clear(v: set):
    v.clear()
    v.pop()


class Dict(dict):
    def __missing__(self, key):
        return "?" + key

    def total(self):
        return "total", len(self)


class List(list):
    def total(self):
        return sum(self)


class Tuple(tuple):
    def total(self):
        return self[0]


class Str(str):
    def upper(self):
        return "UP"


class Bytes(bytes):
    pass


rules: T.Dict[str, T.List[int]] = defaultdict(list)


class Holder:
    shared: dict = OrderedDict()

    def __init__(self) -> None:
        self.rules: T.Dict[str, T.List[int]] = defaultdict(list)
        self.items: T.List[int] = List([1, 2])
        self.names: T.Set[str] = P()
        self.pair: T.Tuple[int, int] = Tuple((4, 5))
        self.text: str = Str("abc")
        self.raw: bytes = Bytes(b"xy")


class Appends(list):
    def append(self, x):
        list.append(self, x + 100)

    def __setitem__(self, i, value):
        list.__setitem__(self, i, value * 2)

    def __iter__(self):
        return iter("ab")


def unbound(l, s):
    l.append(5)
    list.append(l, 6)
    l[0] = 4
    print(list.__len__(l), list.__getitem__(l, -1), list(list.__iter__(l)), list.sort(l), list.pop(l, 0))
    print(list.__add__(l, [1]), list.__contains__(l, 6), list.__delitem__(l, 0), list.copy(l))
    print(set.__len__(s), set.__contains__(s, 5), set.__or__(s, {7}) == {1, 7}, set.pop(s), set.update(s, [9]))
    for wrong in (lambda: list.append({}, 1), lambda: set.add([], 1)):
        try:
            wrong()
        except TypeError as error:
            print(error)


def total(a: list, b: dict, c: tuple): return a.total(), b.total(), c.total()


def assigned() -> dict:
    d: dict = Dict(a=1)
    d["b"] = 2
    c: T.Dict[str, int] = Counter("hello")
    c["z"] += 3
    items: list = List()
    items.append(7)
    items += [8]
    if isinstance(items, List):
        print(items.total())
    names: set = P([3])
    names.add(4)
    text: str = Str("q")
    print(d["nope"], len(d), sorted(d), c["l"], c["none"], c["z"], type(c).__name__)
    print(items, items[0], items[-1], len(items), items.total(), type(items).__name__)
    print(len(names), 3 in names, sorted(names), text.upper(), text + "w", len(text))
    return d


for operation in (s_add, s_sorted, s_in, s_for, s_union, s_tests, s_new, s_change, s_remove, s_pop, s_clear):
    for kind in (set, P, Shift):
        value = kind([1])
        try:
            shown = repr(operation(value))
        except Exception as error:
            shown = type(error).__name__ + " " + repr(error.args)
        print(operation.__name__, kind.__name__, shown, sorted(set.__iter__(value)))

h = Holder()
h.rules["a"].append(1)
h.rules["a"].append(2)
rules["g"].append(9)
h.shared["s"] = 1
h.names.add("n")
print(dict(h.rules), type(h.rules).__name__, h.rules["new"], dict(rules), dict(h.shared), h.names)
print(h.items, h.items[1], h.items.total(), sum(h.items), [x for x in h.items])
print(h.pair[1], h.pair.total(), len(h.pair), h.text.upper(), h.text[1], h.text == "abc", h.raw[0], len(h.raw))
print(type(assigned()).__name__, total(List([1]), Dict(), Tuple((3,))))
unbound(Appends([3, 1]), Shift([1]))
unbound([3, 1], {1})
