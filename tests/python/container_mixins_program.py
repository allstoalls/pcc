import collections.abc as cabc


class Seq(cabc.MutableSequence):
    def __init__(self, items=()):
        self.items = list(items)

    def __getitem__(self, i):
        return self.items[i]

    def __setitem__(self, i, v):
        self.items[i] = v

    def __delitem__(self, i):
        del self.items[i]

    def __len__(self):
        return len(self.items)

    def insert(self, i, v):
        self.items.insert(i, v)


s = Seq([3, 1, 2, 1])
print(list(s), 1 in s, 9 in s, s.index(1), s.index(1, 2), s.count(1), list(reversed(s)))
s.append(5)
s.extend(s)
s += [7]
s.reverse()
s.remove(5)
print(s.items, s.pop(), s.pop(0), len(s))
for call in (lambda: s.index(99), lambda: s.remove(99)):
    try:
        call()
    except ValueError as error:
        print("ValueError", error.args)
s.clear()
print(s.items)


class Map(cabc.MutableMapping):
    def __init__(self, *args, **kw):
        self.d = {}
        self.update(*args, **kw)

    def __getitem__(self, k):
        return self.d[k]

    def __setitem__(self, k, v):
        self.d[k] = v

    def __delitem__(self, k):
        del self.d[k]

    def __iter__(self):
        return iter(self.d)

    def __len__(self):
        return len(self.d)

    def __repr__(self):
        return "Map(%r)" % (self.d,)


m = Map({"a": 1}, b=2)
print(m, m.keys(), m.items(), m.values(), "a" in m, "z" in m, m.get("z", 9), m == {"a": 1, "b": 2}, m != {"a": 1})
print(list(m.keys()), list(m.items()), list(m.values()), ("a", 1) in m.items(), 2 in m.values(), len(m.keys()))
print(sorted(m.keys() | {"c"}), sorted(m.keys() & {"a", "q"}), sorted(m.keys() - {"a"}), sorted(m.keys() ^ {"a", "q"}))
print(m.setdefault("c", 3), m.setdefault("a", 8), m.pop("c"), m.pop("c", None), m.popitem(), m)
m.update([("x", 1), ("y", 2)], z=3)
print(m)
try:
    m.pop("missing")
except KeyError as error:
    print("KeyError", error)
m.clear()
print(m, bool(m))
try:
    m.popitem()
except KeyError as error:
    print("KeyError", error.args)


class S(cabc.MutableSet):
    def __init__(self, items=()):
        self.l = []
        for i in items:
            if i not in self.l:
                self.l.append(i)

    def __contains__(self, v):
        return v in self.l

    def __iter__(self):
        return iter(self.l)

    def __len__(self):
        return len(self.l)

    def add(self, v):
        if v not in self.l:
            self.l.append(v)

    def discard(self, v):
        if v in self.l:
            self.l.remove(v)

    def __repr__(self):
        return "S(%r)" % (self.l,)


a, b = S([1, 2, 3]), S([3, 4])
print(a & b, a | b, a - b, a ^ b, a <= b, S([3]) < a, a > S([1]), a >= a, a == S([3, 2, 1]), a == {1, 2, 3}, a.isdisjoint(b))
print([5] | a, [1, 9] - a, a & [1], a._hash() == hash(frozenset([1, 2, 3])))
a |= [8]
a &= S([1, 8, 9])
a ^= [1, 7]
a -= [8]
print(a, a.pop(), a)
try:
    a.remove(1)
except KeyError as error:
    print("KeyError", error)
b.clear()
print(b)
try:
    cabc.Mapping()
except TypeError as error:
    print(error)


class G(cabc.Generator):
    def __init__(self):
        self.n = 0

    def send(self, value):
        self.n += 1
        if self.n > 3:
            raise StopIteration
        return self.n

    def throw(self, typ, val=None, tb=None):
        raise typ


g = G()
print(list(g), g.close())
