"""The builtin frozendict: an immutable, hashable mapping that is not a dict."""

import builtins
import collections.abc as abc
import copy


def attempt(label, call):
    try:
        print(label, "->", call())
    except Exception as error:
        print(label, "!!", type(error).__name__, error)


f = frozendict({"b": 1}, a=2)
print(f, repr(f), str(frozendict()), type(f), frozendict.__mro__, frozendict.__module__)
print(frozendict.__name__, frozendict.__qualname__, frozendict.__base__, builtins.frozendict is frozendict)
print(frozendict.__doc__)
print(f == {"b": 1, "a": 2}, {"b": 1, "a": 2} == f, f == frozendict(a=2, b=1), f != {}, f == 3, f != f)
print(isinstance(f, dict), isinstance(f, frozendict), issubclass(frozendict, dict))
print([isinstance(f, kind) for kind in (abc.Mapping, abc.MutableMapping, abc.Hashable, abc.Reversible,
                                        abc.Collection, abc.Sequence)])

# Construction.
print(frozendict([("a", 1), ("a", 2)]), frozendict({"a": 1}, a=5), frozendict(zip("ab", range(2))))
print(frozendict(x for x in [("k", 1)]), frozendict(**{"one": 1}), frozendict(frozendict(z=0), y=1))
print(frozendict(f) is f, f.copy() is f, frozendict(f, c=3), copy.copy(f) is f, copy.deepcopy(f) == f)
print(frozendict.fromkeys("ab"), frozendict.fromkeys("ab", 1), f.fromkeys([1, 2], 0))
source = {"n": 1}
taken = frozendict(source)
source["n"] = 2
print(taken, source)

# The positional copy and an unpacked empty mapping both have private tables.
shared = []
source = {"b": shared, "a": 1}
empty = {}
plain = frozendict(source)
unpacked = frozendict(source, **empty)
assert empty == {} and plain is not unpacked
empty["b"] = 99
source.clear()
shared.append(7)
assert list(plain) == list(unpacked) == ["b", "a"]
assert plain["b"] is shared and unpacked["b"] is shared
assert frozendict(plain) is plain and plain.copy() is plain
overridden = frozendict(plain, b=0, c=3)
assert list(overridden.items()) == [("b", 0), ("a", 1), ("c", 3)]
detached = plain.__getnewargs__()[0]
detached.clear()
assert plain["a"] == 1 and unpacked["a"] == 1

# Preserve dictionary order across tombstones and keep the new hash private.
original = {"first": 1, "removed": 2, "third": 3}
del original["removed"]
original["last"] = 4
snapshot = frozendict(original)
original.clear()
assert list(snapshot.items()) == [("first", 1), ("third", 3), ("last", 4)]
assert hash(snapshot) == hash(frozendict(last=4, third=3, first=1))


class Custom(frozendict):
    def __new__(cls, source):
        print("custom", len(source))
        return frozendict(source, extra=2)


print(Custom({"one": 1}))

attempt("int", lambda: frozendict(1))
attempt("ints", lambda: frozendict([1]))
attempt("two", lambda: frozendict({}, {}))
attempt("triples", lambda: frozendict([(1, 2, 3)]))
attempt("list key", lambda: frozendict([([], 1)]))
attempt("fromkeys list", lambda: frozendict.fromkeys([[]]))

# Reading.
print(f["a"], f.get("b"), f.get("q"), f.get("q", 5), len(f), bool(f), bool(frozendict()))
print("a" in f, "z" in f, list(f), list(reversed(f)), sorted(f), [*f], tuple(f.items()))
print(f.keys(), f.values(), f.items(), f.keys() & {"a"}, f.items() == {"a": 2, "b": 1}.items())
print(f.__contains__("a"), f.__len__(), f.__getitem__("b"), frozendict.get(f, "a"), f.__getnewargs__())
first, second = f.items()
print(first, second)
attempt("missing", lambda: f["zz"])
attempt("unhashable in", lambda: [] in f)
attempt("unhashable item", lambda: f[[]])

# Immutable.


def store():
    f["a"] = 1


def remove():
    del f["a"]


def attribute():
    f.x = 1


for call in (store, remove, attribute):
    attempt(call.__name__, call)
for name in ("update", "pop", "popitem", "clear", "setdefault", "__setitem__", "__delitem__", "__ior__", "x"):
    print(name, hasattr(f, name), hasattr(frozendict, name))
attempt("no attribute", lambda: f.update)

# Hash and equality.
for value in (f, frozendict(), frozendict({1: "x", (1, 2): 3.5}), frozendict(a=frozendict(b=1))):
    print(hash(value) == hash(frozenset(value.items())), hash(value) == hash(frozendict(dict(value))))
print({f: 1}[frozendict(a=2, b=1)], len({f, frozendict(a=2, b=1), frozendict()}))
attempt("unhashable value", lambda: hash(frozendict(a=[])))
attempt("order", lambda: f < f)

# Union.
print(f | {"z": 1}, {"z": 1} | f, f | f, f | frozendict(a=9), type({} | f), type(f | {}))
attempt("or int", lambda: f | 3)
attempt("int or", lambda: 3 | f)
print(f.__or__(3), f.__eq__(3), f.__ne__(3))
grown = f
grown |= {"n": 1}
print(grown, f)

# As a mapping.


def keywords(**names):
    return names


print(keywords(**f), {**f, "c": 3}, dict(f), dict(**f), dict(f, a=0))
target = {}
target.update(f)
target |= frozendict(q=1)
print(target)
print("%(a)s" % f, "{a}".format(**f), "{a}".format_map(f))
print(frozendict[str, int], frozendict({1: frozendict(a=1)}))

# A value it holds may hold it.
items = []
loop = frozendict(a=items)
items.append(loop)
print(loop, items)
