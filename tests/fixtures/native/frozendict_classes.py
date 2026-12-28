"""Subclasses of frozendict, and frozendict in patterns and annotations."""

import collections.abc as abc
import copy


def attempt(label, call):
    try:
        print(label, "->", call())
    except Exception as error:
        print(label, "!!", type(error).__name__, error)


f = frozendict({"b": 1}, a=2)


class Named(frozendict):
    pass


class Counted(frozendict):
    def __new__(cls, *args, **names):
        self = super().__new__(cls, *args, **names)
        self.count = len(self)
        return self

    def __init__(self, *args, **names):
        print("init", args, names)

    def __missing__(self, key):
        return "missing " + key


named = Named(a=1)
named.extra = 5
counted = Counted(a=1)
extra = {}
source = {"item": 4}
copied = Counted(source, **extra)
source.clear()
assert extra == {} and copied.count == 1 and copied["item"] == 4
assert copied["absent"] == "missing absent"
print(named, Named(), counted, counted.count, named.extra, vars(named), Named.__mro__, Named.__base__)
print(type(named | {"q": 1}), type(named.copy()), named.copy(), type(Named.fromkeys("a")), Named.fromkeys("a"))
print(hash(named) == hash(frozendict(a=1)), named == {"a": 1}, named == frozendict(a=1), frozendict(named))
print(counted["q"], counted.get("q"), counted["a"], isinstance(counted, abc.Mapping))
print(type(copy.copy(named)), type(copy.deepcopy(Named(a=[1]))), Named in frozendict.__subclasses__())
attempt("subclass attribute", lambda: named.foo)

for value in (f, named, {"a": 1}, frozendict()):
    match value:
        case {"b": found, **rest}:
            print("mapping", found, rest, type(rest))
        case frozendict(a=_):
            print("unreachable")
        case frozendict() as whole:
            print("frozendict", whole)
        case dict(whole):
            print("dict", whole)
match f:
    case dict():
        print("a dict?")
    case frozendict(whole):
        print("itself", whole)


def annotated(value: frozendict = frozendict(k=1)) -> frozendict:
    return value


names: frozendict[str, int] = annotated()
print(names, annotated(f), annotated.__annotations__)
print(dir(frozendict))
print([name for name in dir(f) if not name.startswith("_")])
print([kind.__name__ for kind in (type(iter(f)), type(f.keys()))])
