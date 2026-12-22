"""keys(), values() and items() of a compiled dict are live views.

They returned a list of the entries at the call: a later insert or delete did
not show, and the results had a list's type, repr and operators.
"""
from __future__ import annotations

import os
import subprocess
import sys

PROGRAM = r'''
import collections


def shown(label, thunk):
    try:
        print(label, thunk())
    except Exception as error:
        print(label, type(error).__name__, error)


def typed_live():
    d: dict[str, int] = {"a": 1, "b": 2}
    keys = d.keys()
    values = d.values()
    items = d.items()
    print(keys, values, items, len(keys), len(values), len(items))
    d["c"] = 3
    del d["a"]
    d["b"] = 20
    print(keys, values, items, len(keys), len(values), len(items))
    print("a" in keys, "c" in keys, 20 in values, 1 in values, ("b", 20) in items, ("b", 2) in items)
    print(type(keys).__name__, type(values).__name__, type(items).__name__)
    print(list(keys), list(values), list(items), tuple(values), sorted(items), sorted(keys))
    print([k for k in keys], {v for v in values} == {20, 3}, {k: v for k, v in items})
    print(list(reversed(keys)), list(reversed(values)), list(reversed(items)))
    print(type(iter(keys)).__name__, type(iter(values)).__name__, type(iter(items)).__name__)
    print(type(reversed(keys)).__name__, type(reversed(values)).__name__, type(reversed(items)).__name__)
    d.clear()
    print(keys, values, items, bool(keys), bool(values), not items)
    d["z"] = 9
    print(next(iter(keys)), next(iter(values)), next(iter(items)))


def dynamic(d):
    keys = d.keys()
    values = d.values()
    items = d.items()
    d["new"] = [1]
    print(keys, values, items, len(keys), len(values), len(items))
    for key in keys:
        print("k", key, end=" ")
    for value in values:
        print("v", value, end=" ")
    for key, value in items:
        print("i", key, value, end=" ")
    for pair in items:
        print("p", pair, end=" ")
    print()
    print("new" in keys, [1] in values, ("new", [1]) in items, "new" in items, ("new",) in items)
    keys_method = d.keys
    print(keys_method(), type(keys_method()) is type(keys), type(keys) is type(values))
    print(dict.keys(d), dict.values(d), dict.items(d))


class Sub(dict):
    pass


class Loud(dict):
    def keys(self):
        return ["loud"]

    def values(self):
        return iter((7, 8))

    def items(self):
        return [("x", 0)]


def subclass(d: dict[str, int]):
    print([k for k in d.keys()], [v for v in d.values()], [i for i in d.items()])
    out = []
    for k in d.keys():
        out.append(k)
    for v in d.values():
        out.append(str(v))
    for k, v in d.items():
        out.append(k + str(v))
    for pair in d.items():
        out.append(str(pair))
    print(out, list(d.keys()), list(d.values()), tuple(d.items()), sorted(d.keys()))


def set_operations():
    a = {"x": 1, "y": 2, "z": 3}
    b = {"y": 2, "z": 30, "w": 4}
    ka, kb, ia, ib = a.keys(), b.keys(), a.items(), b.items()
    for name, result in (
        ("and", ka & kb), ("or", ka | kb), ("sub", ka - kb), ("xor", ka ^ kb),
        ("iand", ia & ib), ("isub", ia - ib), ("ixor", ia ^ ib), ("ior", ia | ib),
        ("set and", {"x", "q"} & ka), ("set or", {"q"} | ka), ("set sub", {"x", "q"} - ka),
        ("set xor", {"x", "q"} ^ ka), ("and list", ka & ["x", "q"]), ("list and", ["x", "q"] & ka),
        ("list sub", ["x", "q"] - ka), ("sub list", ka - ["x"]), ("or values", ka | b.values()),
        ("frozen", frozenset(("x",)) & ka), ("typed", a.keys() & b.keys()), ("typed set", a.keys() - {"x"}),
        ("set typed", {"x", "p"} | a.keys()),
    ):
        print(name, type(result).__name__, sorted(result, key=str))
    print(ka == {"x", "y", "z"}, {"x", "y", "z"} == ka, ka == kb, ka != kb, ka == ["x", "y", "z"], ka == a.keys())
    print(ka == frozenset("xyz"), ka < {"x", "y", "z", "t"}, ka <= {"x", "y", "z"}, ka > {"x"}, ka >= {"q"}, {"x"} < ka)
    print(ia == {("x", 1), ("y", 2), ("z", 3)}, ia == ib, ia == a.items(), a.values() == a.values())
    values = a.values()
    print(values == values, values != values)
    print(ka.isdisjoint(kb), ka.isdisjoint(["q"]), ka.isdisjoint({}), ia.isdisjoint(ib), {}.keys().isdisjoint({}.keys()))
    grown = {"q"}
    grown |= ka
    print(sorted(grown))
    grown -= ka
    print(sorted(grown))
    alias = same = {"x", "q"}
    same |= {"r"}
    print(alias is same, len(alias))
    same &= ka
    print(alias is same, sorted(alias, key=str), same)
    same ^= {"x": 1}.keys()
    print(same)
    shown("keys & int", lambda: ka & 3)
    shown("values | set", lambda: values | {1})
    shown("keys < list", lambda: ka < [1])
    shown("hash keys", lambda: hash(ka))
    shown("hash items", lambda: hash(ia))
    print(isinstance(hash(values), int))
    shown("unhashable", lambda: [] in ka)
    shown("unhashable item", lambda: ([], 1) in ia)
    shown("unhashable value", lambda: {"a": []}.items() | {1})
    shown("index", lambda: ka[0])
    shown("add", lambda: ka + kb)


def changed():
    d = {i: str(i) for i in range(4)}

    def grow(view):
        for item in view:
            d[len(d) + 100] = "n"

    for view in (d.keys(), d.values(), d.items()):
        shown("grow", lambda: grow(view))

    def grow_typed():
        for v in d.values():
            d[len(d) + 200] = v

    def shrink_typed():
        for k in d.keys():
            del d[k]

    def items_typed():
        for pair in d.items():
            d.clear()

    def comp():
        return [d.pop(k) for k in d.keys()]

    for thunk in (grow_typed, shrink_typed, comp, items_typed):
        shown(thunk.__name__, thunk)
    e = {"a": 1, "b": 2, "c": 3}
    seen = []
    for v in e.values():
        seen.append(v)
        e["c"] = 30
    print(seen)
    walk = iter(e.values())
    next(walk)
    e["d"] = 4
    shown("next", lambda: next(walk))
    del e["d"]
    shown("next again", lambda: next(walk))
    walk = iter(e.items())
    print(list(walk), list(walk))
    shown("done", lambda: next(walk))
    f = {"a": 1}

    def replaced():
        for i in f.items():
            del f["a"]
            f["a"] = 1

    shown("replaced", replaced)

    def replaced_key():
        for k in f.keys():
            del f["a"]
            f["a"] = 1

    def replaced_plain():
        for k in iter(f):
            del f["a"]
            f["a"] = 1

    shown("replaced key", replaced_key)
    shown("replaced plain", replaced_plain)


def mapping():
    d = {"a": 1}
    proxy = d.keys().mapping
    d["b"] = 2
    print(proxy, len(proxy), proxy["b"], "a" in proxy, list(proxy), proxy.get("z", 5), proxy.get("a"))
    print(type(proxy).__name__, proxy == d, proxy == {"a": 1}, d.values().mapping == d.items().mapping)
    print(proxy.keys(), proxy.values(), proxy.items(), proxy.copy(), list(reversed(proxy)), proxy | {"c": 3})
    shown("store", lambda: proxy.__setitem__("a", 2))
    shown("missing", lambda: proxy["q"])

    def store():
        proxy["a"] = 3

    shown("assign", store)


def recursive():
    d = {}
    d["v"] = d.values()
    print(d["v"], d)
    d["i"] = d.items()
    print(len(repr(d["i"])) > 10)


def consumers():
    d = {"b": 2, "a": 1}
    total = 0
    for i, v in enumerate(d.values()):
        total += i * v
    for k, v in zip(d.keys(), d.values()):
        total += len(k) + v
    print(total, sum(d.values()), min(d.values()), max(d.keys()), any(d.values()), all(d.values()))
    print(",".join(d.keys()), set(d.keys()) == {"a", "b"}, dict(d.items()), frozenset(d.values()))
    print(list(map(str, d.values())), list(filter(None, d.values())), list(enumerate(d.items())), list(zip(d.keys())))
    first, second = d.keys()
    print(first, second, [*d.values(), *d.keys()], (*d.items(),), {*d.values()})
    print(max(d.items(), key=lambda pair: pair[1]), sorted(d.values(), reverse=True), sorted(d.items(), key=lambda p: p[1]))
    out = [0]
    out.extend(d.values())
    out += d.keys()
    print(out, collections.Counter(d.values()), list(collections.deque(d.keys())))
    e = {}
    e.update(d.items())
    print(e, dict.fromkeys(d.keys(), 0), dict(zip(d.values(), d.keys())))
    print([i + v for i, v in enumerate(d.values())], [k for k, v in d.items() if v > 1])
    od = collections.OrderedDict(d)
    print(list(od.keys()), list(od.values()), list(od.items()))


def generator(d: dict[str, int]):
    for v in d.values():
        yield v
    for k in d.keys():
        yield k
    for i in d.items():
        yield i
    yield from d.values()


def temporary():
    for v in {"t": [1, 2]}.values():
        print(v)
    keys = {"only": 1}.keys()
    print(keys, list(keys))
    try:
        keys.extra = 1
    except AttributeError as error:
        print(error)
    shown("make", lambda: type(keys)())
    shown("make items", lambda: type({}.items())({}))


class Slotted:
    __slots__ = ("x",)


def stores():
    def put(o):
        o.extra = 1

    slotted = Slotted()
    for o in (slotted, {}.keys(), {}.values()):
        shown("put", lambda: put(o))
        shown("setattr", lambda: setattr(o, "mapping", 1))
        shown("del", lambda: delattr(o, "extra"))
    shown("unset", lambda: delattr(slotted, "x"))


stores()
typed_live()
dynamic({"a": 1})
dynamic(Sub(a=1))
subclass({"p": 1, "q": 2})
subclass(Sub(p=1, q=2))
subclass(Loud(p=1, q=2))
print(Sub(p=1).keys(), type(Sub().items()).__name__)
set_operations()
changed()
mapping()
recursive()
consumers()
print(list(generator({"g": 1, "h": 2})))
temporary()
'''


def test_dict_views_match_cpython(tmp_path, pcc_runtime_archive):
    program = tmp_path / "program.py"
    program.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "program"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(program)],
        capture_output=True, text=True, timeout=300,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)),
    )
    assert build.returncode == 0, build.stdout + build.stderr
    expected = subprocess.run([sys.executable, str(program)], capture_output=True, text=True, timeout=60)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout) == (0, expected.stdout), actual.stderr
