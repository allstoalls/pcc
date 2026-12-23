"""``%(key)s`` reads its values from any object with items."""

from collections import Counter, OrderedDict, defaultdict


class Pair(tuple):
    pass


class Default(dict):
    def __missing__(self, key):
        return "missing " + key


class Doubled:
    def __getitem__(self, key):
        return key * 2


class Broken:
    def __getitem__(self, key):
        raise LookupError("no " + key)


class Plain:
    pass


for form, value in (
    ("%s-%s", Pair((1, 2))), ("%(a)s", Default(a=1)), ("%(b)s", Default(a=1)), ("%(a)d|%(a)05.1f", OrderedDict(a=1)),
    ("%(a)s", Counter("aab")), ("%(z)s", Counter("aab")), ("%(a)s", defaultdict(int)), ("%(a)s %(b)r", Doubled()),
    ("%(a)s", Broken()), ("%(a)s", Plain()), ("%(a)s", 3), ("%(a)s", (1,)), ("%(a)s", [1]), ("%(a)s", "abc"),
    ("%(a)s", {}), ("%(a)s %s", {"a": 1}), ("%s", {"a": 1}), ("%s", Default(a=1)),
    ("no field", Doubled()), ("no field", [1]), ("no field", {}), ("no field", b"abc"), ("no field", 3),
    ("no field", "abc"), ("no field", ()), ("no field", (1,)),
):
    try:
        print(form, type(value).__name__, "->", form % value)
    except Exception as error:
        print(form, type(value).__name__, "!!", type(error).__name__, error)

print(b"%(a)s" % {b"a": b"x"}, b"%(a)s" % OrderedDict({b"a": b"x"}))
