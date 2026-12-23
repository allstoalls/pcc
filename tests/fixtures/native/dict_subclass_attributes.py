"""The items of a dict, list or set subclass are not attributes.

They live beside the instance's __dict__: vars() does not show them, and
assigning or deleting __dict__ leaves them alone. Copies and pickles carry
both, the items through the class's own methods.
"""

import collections
import copy
import pickle


class Table(dict):
    pass


class Named(dict):
    def __init__(self, name="none", **items):
        super().__init__(**items)
        self.name = name


class Slotted(dict):
    __slots__ = ("tag",)


class Loud(dict):
    def __setitem__(self, key, value):
        print("set", key, value)
        super().__setitem__(key, value)


class Row(list):
    pass


class LoudRow(list):
    def append(self, item):
        print("append", item)
        super().append(item)


class Tags(set):
    pass


class LoudTable(dict):
    def __getstate__(self):
        print("getstate")
        return {"kept": True}

    def __setstate__(self, state):
        print("setstate", state, len(self))

    def items(self):
        print("items")
        return super().items()

    def __deepcopy__(self, memo):
        print("deepcopy")
        return self


class Extended(list):
    def append(self, item):
        print("append", item)
        super().append(item)

    def extend(self, items):
        items = list(items)
        print("extend", items)
        super().extend(items)


class Reduced:
    def __init__(self, *args):
        print("init", args)
        self.args = args

    def __reduce__(self):
        print("reduce")
        return Reduced, self.args, {"more": [self]}, iter([1, 2]), iter([("k", 3)])

    def append(self, item):
        print("append", item, sorted(vars(self)))

    def __setitem__(self, key, value):
        print("set", key, value, sorted(vars(self)))


def show(label, value):
    print(label, value, sorted(vars(value).items()), type(value).__name__)


def attributes():
    t = Table(a=1)
    show("new", t)
    t.x = 1
    show("attribute", t)
    print(t.__dict__ is t.__dict__, list(t.__dict__), "x" in t, "a" in t.__dict__)
    t.__dict__ = {"m": 1}
    show("assigned", t)
    t["b"] = 2
    del t.__dict__
    show("deleted", t)
    t.__dict__["y"] = [3]
    print(t.y, len(t), t)
    n = Named("n", k=1)
    show("fields", n)
    n.__dict__ = {"other": 5}
    show("fields assigned", n)
    print(hasattr(n, "name"), n["k"])
    r = Row([1, 2])
    r.color = "red"
    show("list", r)
    r.__dict__ = {}
    r.append(3)
    show("list assigned", r)
    s = Tags([1])
    s.owner = "me"
    show("set", s)
    s.__dict__ = {"owner": "you"}
    s.add(2)
    show("set assigned", s)
    try:
        vars(Slotted())
    except TypeError as error:
        print("TypeError", error)
    d = Slotted(a=1)
    d.tag = "t"
    print(d, d.tag, hasattr(d, "__dict__"))


def copies():
    inner = [1]
    n = Named("n", k=inner)
    n.extra = inner
    for label, c in (("copy", copy.copy(n)), ("deepcopy", copy.deepcopy(n)),
                     ("pickle", pickle.loads(pickle.dumps(n)))):
        show(label, c)
        print(c is n, c == n, c["k"] is inner, c.extra is inner, c.extra is c["k"])
        c["new"] = 1
        c.name = "changed"
    show("source", n)

    d = Slotted(a=inner)
    d.tag = inner
    for label, c in (("copy", copy.copy(d)), ("deepcopy", copy.deepcopy(d)),
                     ("pickle", pickle.loads(pickle.dumps(d)))):
        print(label, c, c.tag, type(c).__name__, c["a"] is inner, c.tag is c["a"])
        c["new"] = 1
    print("source", d)
    empty = copy.copy(Slotted())
    print(empty, hasattr(empty, "tag"))

    r = Row([inner, inner])
    r.color = inner
    for label, c in (("copy", copy.copy(r)), ("deepcopy", copy.deepcopy(r)),
                     ("pickle", pickle.loads(pickle.dumps(r)))):
        show(label, c)
        print(c[0] is c[1], c[0] is inner, c.color is c[0])
        c.append(2)
    show("source", r)

    s = Tags([(1, 2)])
    s.owner = inner
    for label, c in (("copy", copy.copy(s)), ("deepcopy", copy.deepcopy(s)),
                     ("pickle", pickle.loads(pickle.dumps(s)))):
        show(label, c)
        print(c.owner is inner, c == s)
        c.add(5)
    show("source", s)


def through_methods():
    first = Loud()
    dict.update(first, a=[1], b=2)
    print("copy", copy.copy(first))
    print("deepcopy", copy.deepcopy(first))
    row = LoudRow([1, 2])
    print("copy", copy.copy(row))
    print("deepcopy", copy.deepcopy(row))


def pickled_once():
    table = LoudTable()
    dict.update(table, a=[1], b=2)
    data = pickle.dumps(table)
    print("dumped")
    print(pickle.loads(data), type(pickle.loads(data)).__name__)
    data = pickle.dumps(Extended([1, [2]]))
    print("dumped")
    print(pickle.loads(data))
    tags = Tags([1])
    tags.owner = tags
    again = pickle.loads(pickle.dumps(tags))
    print(again, again.owner is again)
    data = pickle.dumps([Reduced(1, [2])])
    print("dumped")
    made = pickle.loads(data)[0]
    print(made.args, made.more[0] is made)
    made = copy.copy(made)
    print(sorted(vars(made)))


def allocators():
    for cls in (Named, Row, Tags):
        made = cls.__new__(cls, [1])
        print(cls.__name__, hasattr(cls, "__new__"), type(made).__name__, len(made))
    print(Named.__new__ is dict.__new__, Row.__new__ is list.__new__, Tags.__new__ is set.__new__)
    print(dict.__new__(dict, [(1, 2)]), list.__new__(list, [1]), type(dict.__new__(Named)).__name__)
    print(Named(a=1), Row([1]), Tags([1]))
    for make in (lambda: dict.__new__(int), lambda: list.__new__(Named), lambda: set.__new__(3)):
        try:
            make()
        except TypeError as error:
            print(error)


def cycles():
    t = Table()
    t["self"] = t
    t.me = t
    c = copy.deepcopy(t)
    print(c["self"] is c, c.me is c, c is t)
    r = Row()
    r.append(r)
    c = copy.deepcopy(r)
    print(c[0] is c, c is r)


class Saved(dict):
    def __init__(self):
        self.lock = "lock"
        self.kept = 1

    def __getstate__(self):
        return {"kept": self.kept}

    def __setstate__(self, state):
        print("state", state)
        self.__dict__.update(state)
        self.lock = "fresh"


class Plain:
    def __init__(self):
        self.lock = "lock"
        self.kept = [1]

    def __getstate__(self):
        state = self.__dict__.copy()
        del state["lock"]
        return state


class Setter:
    def __init__(self, a):
        self.a = a

    def __setstate__(self, state):
        print("setstate", state)
        self.a = state["a"] + 1


def states():
    s = Saved()
    s["k"] = 1
    s.lock = "held"
    for c in (copy.copy(s), copy.deepcopy(s), pickle.loads(pickle.dumps(s))):
        show("saved", c)
    p = Plain()
    for c in (copy.copy(p), copy.deepcopy(p), pickle.loads(pickle.dumps(p))):
        print(vars(c), c.kept is p.kept)
    for c in (copy.copy(Setter(1)), copy.deepcopy(Setter(1)), pickle.loads(pickle.dumps(Setter(1)))):
        print(vars(c))
    d = Slotted(a=1)
    print(d.__getstate__())
    d.tag = 5
    print(d.__getstate__(), Table(a=1).__getstate__(), Row([1]).__getstate__())


def collections_classes():
    o = collections.OrderedDict(b=1, a=2)
    o.mark = 1
    show("ordered", o)
    show("ordered copy", copy.deepcopy(o))
    c = collections.Counter("abca")
    c.mark = 1
    show("counter", c)
    show("counter copy", copy.copy(c))
    d = collections.defaultdict(list)
    d["k"].append(1)
    print(vars(d) if hasattr(d, "__dict__") else {}, d)
    e = copy.deepcopy(d)
    e["k"].append(2)
    e["n"].append(3)
    print(d, e)


def bases():
    class A:
        def __init__(self):
            self.a = 1

    class Mixed(A, dict):
        pass

    m = Mixed()
    m["k"] = 1
    show("mixed", m)

    class Alias(dict[str, int]):
        pass

    a = Alias(x=1)
    a.y = 2
    show("alias", a)
    made = type("Made", (Named,), {})("n", z=1)
    show("made", made)
    for first, second in ((dict, list), (dict, int), (list, set), (dict, Exception), (list, str)):
        try:
            type("Both", (first, second), {})
        except TypeError as error:
            print("TypeError", error)

    class Shadow(dict):
        def __init__(self):
            super().__init__(real=1)
            self.items = lambda: [("shadow", 2)]

    for key, value in Shadow().items():
        print(key, value)


def main():
    attributes()
    copies()
    through_methods()
    pickled_once()
    allocators()
    cycles()
    states()
    collections_classes()
    bases()


main()
