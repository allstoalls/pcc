"""The argument of an inherited __init__ is the object itself, or an object with its own __iter__ or keys()."""


def show(label, f):
    try:
        print(label, f())
    except Exception as e:
        print(label, type(e).__name__, e)


class IterL(list):
    def __iter__(self):
        print("list iter"); return iter([99])


class IterS(set):
    def __iter__(self):
        print("set iter"); return iter([99])


class IterT(tuple):
    def __iter__(self):
        print("tuple iter"); return iter([99])


class IterF(frozenset):
    def __iter__(self):
        print("frozen iter"); return iter([99])


class KeyD(dict):
    def __iter__(self):
        print("dict iter"); return iter(["z"])
    def keys(self):
        print("dict keys"); return ["z"]
    def __getitem__(self, k):
        print("dict item", k); return 5


class OnlyKeys(dict):
    def keys(self):
        print("only keys"); return ["z"]


class OnlyItem(dict):
    def __getitem__(self, k):
        print("only item", k); return 5


class OnlyIter(dict):
    def __iter__(self):
        print("only iter"); return iter(["z"])


class SL(IterL):
    def __init__(self, items, again=False):
        super(IterL, self).__init__(items)
        if again:
            list.__init__(self, self)
            print("sl", len(self))
            super(IterL, self).extend((1, 2))
            super(IterL, self).extend(self)
            print("sl ext", len(self))
            super(IterL, self).__init__(self)
            print("sl sup", len(self))


class SS(IterS):
    def __init__(self, items, again=False):
        super(IterS, self).__init__(items)
        if again:
            set.__init__(self, self)
            print("ss", len(self))
            super(IterS, self).update((1, 2))
            super(IterS, self).update(self)
            super(IterS, self).__init__(self)
            print("ss sup", len(self))


def make(base, again):
    class D(base):
        def __init__(self, items):
            super().__init__(items)
            if again:
                dict.__init__(self, self)
                super().__init__(self)
                super().update(self)
    D.__name__ = base.__name__
    return D


for again in (False, True):
    show("SL", lambda: len(SL([1, 2], again)))
    show("SS", lambda: len(SS([1, 2], again)))
    for base in (KeyD, OnlyKeys, OnlyItem, OnlyIter, dict):
        show("D " + base.__name__, lambda: sorted(dict.items(make(base, again)({"a": 1}))))

sources = [IterL([1, 2]), IterS([1, 2]), IterT([1, 2]), IterF([1, 2])]
for s in sources:
    show("SL from " + type(s).__name__, lambda: len(SL(s)))
    show("SS from " + type(s).__name__, lambda: len(SS(s)))
for base in (KeyD, OnlyKeys, OnlyItem, OnlyIter):
    for target in (dict, KeyD):
        show("D from " + base.__name__, lambda: sorted(dict.items(make(target, False)(base({"a": 1})))))


class Plain(list):
    def __init__(self, items):
        super().__init__(items)


p = Plain([1, 2, 3])
p.__init__(p)
print(p)
p = Plain([1, 2])
p.extend(p)
print(p)


class PlainS(set):
    def __init__(self, items):
        super().__init__(items)


p = PlainS([1, 2, 3])
p.__init__(p)
print(p)


class PlainD(dict):
    def __init__(self, items):
        super().__init__(items)


p = PlainD({1: 2})
p.__init__(p)
print(p)


class Given(IterL):
    def __new__(cls, items):
        return items if isinstance(items, cls) else super().__new__(cls)


class GivenOwn(Given):
    def __init__(self, items):
        super().__init__(items)


class GivenSet(IterS):
    def __new__(cls, items):
        return items if isinstance(items, cls) else super().__new__(cls)


class GivenTable(KeyD):
    def __new__(cls, items):
        return items if isinstance(items, cls) else super().__new__(cls)


for kind, first in ((Given, [1, 2]), (GivenOwn, [1, 2]), (GivenSet, [1, 2]), (GivenTable, {"a": 1})):
    made = kind(first)
    print(kind.__name__, len(made))
    show("again", lambda: kind(made) is made)
    print(len(made))


class Leaving:
    """Its finalizer puts items into the list that lets it go."""

    def __init__(self, into):
        self.into = into

    def __del__(self):
        self.into.append(7)


items = IterL()
items.append(Leaving(items))
list.__init__(items, items)
print("left", len(items), items[0:])
