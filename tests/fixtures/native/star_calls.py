"""Calls with * and **: what each callable receives, when each operand is
iterated, which error comes first and who keeps the arguments."""

import functools

log = []


def note(name, value):
    log.append(name)
    return value


def shown(call):
    del log[:]
    try:
        result = call()
    except BaseException as error:
        result = type(error).__name__ + ": " + str(error)
    return result, list(log)


class Fixed(tuple):
    pass


class Loud(tuple):
    def __iter__(self):
        log.append("Loud.__iter__")
        return iter((7, 8, 9))


class Items:
    def __init__(self, count, name="items"):
        self.count = count
        self.name = name

    def __iter__(self):
        log.append(self.name + " starts")
        for index in range(self.count):
            log.append(self.name + str(index))
            yield index
        log.append(self.name + " ends")


class Old:
    def __getitem__(self, index):
        if index > 2:
            raise IndexError(index)
        return index * 10


class Broken:
    def __iter__(self):
        raise ValueError("broken iterator")


class Keys:
    def __init__(self, **items):
        self.items = items

    def keys(self):
        log.append("keys()")
        return list(self.items)

    def __getitem__(self, name):
        log.append("[" + repr(name) + "]")
        return self.items[name]


class Mapped(dict):
    def keys(self):
        log.append("Mapped.keys")
        return ["c"]

    def __getitem__(self, name):
        return "from getitem"


class Name(str):
    pass


def nothing():
    return "nothing"


def three(a, b, c):
    return a, b, c


def defaults(a, b=2, c=3):
    return a, b, c


def only(a, *, b, c="c"):
    return a, b, c


def positional(a, b, /, c=3):
    return a, b, c


def stars(*items):
    return items


def names(**items):
    return items


def both(*items, **names):
    return items, names


def mixed(a, b=2, *items, c=3, **names):
    return a, b, items, c, names


def eight(a, b, c, d, e, f, g, h):
    return a, b, c, d, e, f, g, h


def ten(a, b, c, d, e, f, g, h, i, j=10):
    return a, b, c, d, e, f, g, h, i, j


def generate(*items, **names):
    for item in items:
        yield item
    for name in names:
        yield name, names[name]


class Base:
    def __init__(self, x=1, y=2, *rest, z=3):
        self.seen = (x, y, rest, z)

    def add(self, a, b=2, *rest, c=3):
        return self.seen[0], a, b, rest, c

    def plain(self, a, b):
        return a, b

    def none(self):
        return "none"

    @classmethod
    def made(cls, a, b=2, **names):
        return cls.__name__, a, b, names

    @staticmethod
    def fixed(a, b=2):
        return a, b

    def __call__(self, *items, **names):
        return "called", items, names


class Child(Base):
    def __init__(self, *items, **names):
        super().__init__(*items, **names)

    def add(self, *items, **names):
        return "child", super().add(*items, **names)


class New:
    def __new__(cls, *items, **names):
        self = super().__new__(cls)
        self.made = items, names
        return self


class Error(Exception):
    def __init__(self, *items, **names):
        super().__init__(*items)
        self.names = names


def decorated(function):
    @functools.wraps(function)
    def wrapper(*items, **names):
        return function(*items, **names)
    return wrapper


wrapped = decorated(mixed)
TUPLE = (1, 2, 3)
LIST = [1, 2, 3]
DICT = {"a": 1, "b": 2, "c": 3}


def what_arrives():
    sources = {
        "tuple": (1, 2, 3), "list": [1, 2, 3], "fixed": Fixed((1, 2, 3)), "loud": Loud((1, 2, 3)), "range": range(3),
        "str": "xyz", "bytes": b"xyz", "set": {4}, "dict": {"p": 1, "q": 2, "r": 3}, "old": Old(), "items": Items(3),
        "empty tuple": (), "empty list": [], "one": (1,), "two": (1, 2), "four": (1, 2, 3, 4), "wide": tuple(range(12)),
    }
    for kind, source in sources.items():
        for function in (three, defaults, stars, both, mixed, positional, nothing, eight, ten, wrapped):
            print(kind, function.__name__, *shown(lambda: function(*source)))
    for source in (map(str, (1, 2, 3)), iter([1, 2, 3]), (n for n in range(3)), zip("ab", "cd")):
        print(type(source).__name__, stars(*source))
    print(three(*TUPLE), three(*LIST), three(**DICT), stars(*DICT))


def what_keywords_arrive():
    sources = {
        "dict": {"a": 1, "b": 2, "c": 3}, "empty": {}, "some": {"b": 5, "c": 6}, "more": {"a": 1, "b": 2, "c": 3, "d": 4},
        "other": {"a": 1, "zz": 2}, "keys": Keys(a=1, b=2, c=3), "mapped": Mapped(a=1, c=2), "named": {Name("a"): 1, "b": 2, "c": 3},
        "int": {1: 2}, "mixed": {"a": 1, 2: 3}, "nine": {c: c for c in "abcdefghi"}, "none": None, "list": [1], "number": 5,
    }
    for kind, source in sources.items():
        for function in (three, defaults, only, names, both, mixed, positional, nothing, eight, ten, wrapped):
            print(kind, function.__name__, *shown(lambda: function(**source)))
            print(kind, function.__name__, 9, *shown(lambda: function(9, **source)))
            print(kind, function.__name__, "*", *shown(lambda: function(*(8,), **source)))


def mixtures():
    i, j, two, d = 4, 5, (1, 2), {"b": 6, "c": 7}
    e = {"w": 8}
    print(mixed(i, *two), mixed(*two, i), mixed(*two, *two), mixed(i, *two, j), mixed(*two, *[i], *range(2)))
    print(mixed(i, *two, c=j), mixed(*two, c=j, **e), mixed(*two, **e, c=j), mixed(i, **d), mixed(a=i, **d), mixed(**d, a=i))
    print(both(i, *two, j, *two, x=i, **d, y=j, **e), both(*two, *two, *two, *two, *two), both(**d, **e), both(*(), **{}))
    print(shown(lambda: mixed(i, a=i, **d)), shown(lambda: mixed(b=i, **d)), shown(lambda: mixed(**d, b=i)), shown(lambda: both(**d, **d)))
    print(shown(lambda: three(*two, **{"c": 1, "b": 2})), shown(lambda: three(*two, c=i, **{"c": 1})), shown(lambda: three(*two, *two)))
    print(shown(lambda: nothing(*two)), shown(lambda: nothing(**e)), shown(lambda: three(*5)), shown(lambda: three(*None)), shown(lambda: three(1, *5)))


def order():
    print(shown(lambda: both(*note("s", Items(2)), **note("m", Keys(a=1)))))
    print(shown(lambda: both(note("p", 1), *note("s", Items(2)), **note("m", Keys(a=1)))))
    print(shown(lambda: both(*note("s", Items(2, "first")), note("p", 1), *note("t", Items(1, "second")), k=note("k", 3), **note("m", Keys(a=1)))))
    print(shown(lambda: both(**note("m", Keys(a=1)), k=note("k", 3), **note("n", Keys(b=1)))))
    print(shown(lambda: both(k=note("k", 3), *note("s", Items(1)), **note("m", Keys(a=1)))))
    print(shown(lambda: both(*note("s", 5), **note("m", Keys(a=1)))), shown(lambda: both(1, *note("s", 5), **note("m", Keys(a=1)))))
    print(shown(lambda: both(*note("s", Broken()), **note("m", 6))), shown(lambda: both(*note("s", Items(1)), **note("m", 6))))
    print(shown(lambda: both(a=note("a", 1), **note("m", {"a": 2}), b=note("b", 3))))
    print(shown(lambda: note("f", 5)(*note("s", Items(2)), **note("m", Keys(a=1)))))
    print(shown(lambda: nothing(*note("s", Items(2)))), shown(lambda: three(*note("s", Items(3, "x")), *note("t", Broken()))))
    grown = [1, 2]
    print(both(*grown, grown.append(3)), both(*grown, a=grown.append(4)), both(0, *grown, a=grown.append(5)))
    changed = {"a": 1}
    print(both(**changed, b=changed.update(a=2)), changed)


def methods():
    o, two, d = Base(0), (1, 2), {"b": 6, "c": 7}
    for o in (Base(0), Child(0, 1, 2, z=9)):
        print(o.seen, o.add(*two), o.add(*two, *two), o.add(1, **d), o.add(*(1,), **d), o.add(a=1, **d), o.plain(*two), o.none(*(), **{}))
        print(o.made(*two), o.made(*two, **{"x": 1}), type(o).made(*two), o.fixed(*two), type(o).fixed(*[3]), o(*two), o(*two, **d), o(**d), o(*[]))
        print(Base.add(o, *two), Base.add(*(o, 1)), shown(lambda: o.plain(*(1, 2, 3))), shown(lambda: o.plain(**d)), shown(lambda: o.none(*two)))
        kept = o.add
        print(kept(*two), kept(1, **d), kept(*range(5)), shown(lambda: kept(**d)))
    print(Base(*two).seen, Base(**{"y": 1, "z": 2}).seen, Base(*range(4), **{"z": 5}).seen, Child(*two, **{"z": 2}).seen, New(*two, **d).made)
    print(shown(lambda: Base(*two, **{"x": 1})), shown(lambda: Base(**{"q": 1})), shown(lambda: Child(**{"q": 1})))
    error = Error(*two, **d)
    print(error.args, error.names, Error(*[]).args, ValueError(*two).args, shown(lambda: ValueError(**d)))


def builtins():
    items, two, d, pair = (3, 1, 2), (1, 2), {"b": 6, "c": 7}, ("ab", "cd")
    print(max(*items), min(*items), max(*[4, 5]), max(*["abc"]), max(*items, key=lambda n: -n), shown(lambda: max(*())), shown(lambda: max(*(1,))))
    print("{} {}".format(*two), "{1} {0}".format(*two), "{b} {c}".format(**d), "{} {b}".format(*two, **d), "{0}{1}{0}".format(*"xy"), "{}-{}".format(1, *(2,)))
    print("{} {}".format(*(n for n in two)), "{} {}".format(*{"p": 1, "q": 2}), "{}".format(*Items(1)), "{0[0]}".format(*[[5]]))
    print(shown(lambda: "{} {}".format(*(1,))), shown(lambda: "{} {}".format(*[])), shown(lambda: "{}".format(*5)), shown(lambda: "{a}".format(**{"b": 1})))
    print(dict(**d), dict(*[[("a", 1)]], **d), dict(*[{"a": 1}]), list(zip(*(two, two))), list(zip(*[pair])), list(map(*[str, two])), list(range(*two)))
    print(isinstance(*(1, int)), getattr(*(1, "real")), sum(*[[1, 2], 5]), pow(*(2, 5)), int(*("11", 2)), str(*(b"x", "ascii")), list(*[two]), tuple(*["ab"]))
    print(sorted(*[items], **{"reverse": True}), "a,b".split(*[","]), ["a"].index(*["a"]), set(*["a"]), slice(*items), complex(*two), divmod(*(7, 2)))
    print("-".join(*[pair]), "x".ljust(*(4, ".")), [1, 2].count(*(1,)), {"a": 1}.get(*("b", 2)), b"ab".replace(*(b"a", b"c")), (1, 2).index(*(2,)))
    print(*items), print(*items, **{"sep": "-"}), print(*"ab", sep="", end="!\n")
    print(functools.partial(three, *two)(3), functools.partial(mixed, **d)(1), functools.partial(*(three, 1))(*two))
    print(list(generate(*two, **d)), [*stars(*two)], (lambda *a, **k: (a, k))(*two, **d), (lambda a, b: a - b)(*two))


class Tracked:
    alive = 0

    def __init__(self, name):
        self.name = name
        Tracked.alive += 1

    def __del__(self):
        Tracked.alive -= 1


HOLDER = {}


def clears(*items, **names):
    HOLDER["list"].clear()
    HOLDER["dict"].clear()
    return [item.name for item in items], [(name, names[name].name) for name in names], Tracked.alive


def clears_formals(a, b, c=None, *, d=None):
    HOLDER["list"].clear()
    HOLDER["dict"].clear()
    return a.name, b.name, d and d.name, Tracked.alive


class Cleared:
    def __init__(self, a, b, d=None):
        HOLDER["list"].clear()
        HOLDER["dict"].clear()
        self.seen = a.name, b.name, d and d.name, Tracked.alive

    def method(self, a, b, d=None):
        HOLDER["list"].clear()
        HOLDER["dict"].clear()
        return a.name, b.name, d and d.name, Tracked.alive


def owners():
    """A callee that empties the list and the dict keeps its arguments."""
    def fill():
        HOLDER["list"] = [Tracked("p"), Tracked("q")]
        HOLDER["dict"] = {"d": Tracked("r")}

    o = None
    for call in (
        lambda: clears(*HOLDER["list"], **HOLDER["dict"]), lambda: clears(*HOLDER["list"]), lambda: clears(**HOLDER["dict"]),
        lambda: clears_formals(*HOLDER["list"], **HOLDER["dict"]), lambda: clears_formals(*HOLDER["list"]),
        lambda: clears_formals(HOLDER["list"][0], *HOLDER["list"][1:], **HOLDER["dict"]),
        lambda: Cleared(*HOLDER["list"], **HOLDER["dict"]).seen, lambda: Cleared(*HOLDER["list"]).seen,
        lambda: o.method(*HOLDER["list"], **HOLDER["dict"]), lambda: o.method(*HOLDER["list"]),
    ):
        fill()
        o = Cleared(*HOLDER["list"])
        fill()
        print(call(), Tracked.alive)
    made = tuple(Tracked(str(n)) for n in range(3))
    print(stars(*made) == made, Tracked.alive)
    made = [n.name for n in stars(*made)]
    print(made, Tracked.alive)
    print(shown(lambda: three(*[Tracked("x"), Tracked("y")])), Tracked.alive)
    print(shown(lambda: three(**{"a": Tracked("x"), "q": Tracked("y")})), Tracked.alive)


def rebinding():
    items = (1, 2)
    names = {"k": 1}
    print(both(*items, (items := (5, 6)), *items), items)
    print(both(*items, a=(items := 3), **names, **(names := {"z": 2})), items, names)
    items = [1]
    print(both(*items, *(items := [2, 3]), *items))


def deep(depth, *items, **names):
    return (len(items), names) if depth == 0 else deep(depth - 1, *items, **names)


def inside_generator(items, names):
    yield both(*items, **names)
    received = yield three(*items)
    yield both(*received, *items, k=(yield "k"), **names)


what_arrives()
what_keywords_arrive()
mixtures()
order()
methods()
builtins()
owners()
rebinding()
print(deep(40, *range(6), a=1, b=2))
machine = inside_generator((1, 2, 3), {"x": 1})
print(next(machine), next(machine), machine.send([7]), machine.send(8))
