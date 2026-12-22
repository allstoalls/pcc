"""Operations on values typed ``list`` and ``dict``, over subclasses of both.

test_builtin_subclass_static_types.py compiles this program and compares what
it prints with CPython. Each ``l_`` function runs on every list class and each
``d_`` function on every dict class.
"""
from collections import OrderedDict, defaultdict, Counter


class L(list):
    pass


class Loud(list):
    def __iter__(self): return iter([7, 8])
    def __getitem__(self, i): return ("item", i)
    def __setitem__(self, i, v): print("setitem", i, v); super().__setitem__(i, v)
    def __delitem__(self, i): print("delitem", i); super().__delitem__(i)
    def __len__(self): return 5
    def __contains__(self, v): print("contains"); return True
    def __add__(self, o): return "added"
    def __mul__(self, o): return "multiplied"
    def append(self, v): print("append", v); super().append(v)
    def extend(self, v): print("extend"); super().extend(v)
    def insert(self, i, v): print("insert"); super().insert(i, v)
    def pop(self, *a): print("pop", a); return super().pop(*a)
    def remove(self, v): print("remove"); super().remove(v)
    def clear(self): print("clear"); super().clear()
    def index(self, *a): print("index", a); return super().index(*a)
    def count(self, v): print("count"); return super().count(v)
    def reverse(self): print("reverse"); super().reverse()
    def copy(self): print("copy"); return super().copy()
    def sort(self, **k): print("sort", sorted(k)); super().sort(**k)


class Endless(list):
    def __iter__(self):
        n = 0
        while True:
            yield n
            n += 1


class Bad(list):
    def __iter__(self): raise ValueError("no iteration")


class Unbound(list):
    def append(self, v): super().append(v + 1)
    def __getitem__(self, i): return super().__getitem__(i) * 10


def plain(t):
    return repr(t)


def l_for(t: list):
    n = []
    for x in t:
        n.append(x)
        if len(n) > 5:
            return n
    return n
def l_ints(t: list[int]):
    n = 0
    for x in t:
        n += x
        if n > 50: return "stop"
    return n
def l_strs(t: list[str]): return [x + "s" for x in t]
def l_comp(t: list): return [x for x in t], {x for x in t}, {x: 1 for x in t}
def l_gen(t: list): return list(x for x in t)
def l_genfn(t: list):
    def g():
        for x in t:
            yield x
    return list(g())
def l_pairs(t: list):
    out = []
    for a, b in t:
        out.append((a, b))
    return out, [a for a, b in t]
def l_enum(t: list):
    out = []
    for i, x in enumerate(t):
        out.append((i, x))
    for x, y in zip(t, t):
        out.append((x, y))
    return out
def l_rev(t: list):
    out = []
    for x in reversed(t):
        out.append(x)
    return out
def l_grow(t: list):
    n = 0
    for x in t:
        n += 1
        if n < 4:
            t.append(x)
    return n, plain(t)
def l_get(t: list): return t[0], t[-1]
def l_miss(t: list): return t[9]
def l_var(t: list, i: int = 1): return t[i]
def l_cut(t: list): return t[0:1], t[::-1]
def l_store(t: list):
    t[0] = 9
    return plain(t)
def l_smiss(t: list):
    t[7] = 9
def l_aug(t: list):
    t[0] += 1
    return plain(t)
def l_sstore(t: list):
    t[0:1] = [5, 6]
    return plain(t)
def l_del(t: list):
    del t[0]
    return plain(t)
def l_dels(t: list):
    del t[0:1]
    return plain(t)
def l_append(t: list):
    t.append(3)
    return plain(t)
def l_extend(t: list):
    t.extend([4])
    return plain(t)
def l_iadd(t: list):
    t += [4]
    return plain(t)
def l_insert(t: list):
    t.insert(0, 4)
    return plain(t)
def l_pop(t: list): return t.pop(), t.pop(0), plain(t)
def l_remove(t: list):
    t.remove(1)
    return plain(t)
def l_clear(t: list):
    t.clear()
    return plain(t)
def l_index(t: list): return t.index(2), t.count(2), t.index(2, 1)
def l_reverse(t: list):
    t.reverse()
    return plain(t)
def l_copy(t: list): return type(t.copy()).__name__, plain(t.copy())
def l_sort(t: list):
    t.append(0)
    t.sort()
    return plain(t)
def l_sortk(t: list):
    t.sort(key=lambda v: -v)
    return plain(t)
def l_sortr(t: list):
    t.sort(reverse=True)
    return plain(t)
def l_len(t: list): return len(t), bool(t)
def l_in(t: list): return 1 in t, 9 in t
def l_add(t: list): return t + [1], t * 2, 2 * t
def l_eq(t: list): return t == [1, 2], t != [1, 2], [1, 2] == t, t < [3]
def l_unpack(t: list):
    a, b = t
    return a, b
def l_star(t: list):
    a, *b = t
    return a, b
def l_splat(t: list): return [*t], (*t,), {*t}, max(*t)
def l_conv(t: list): return list(t), tuple(t), set(t), sorted(t), sum(t), max(t), min(t), any(t), all(t)
def l_str(t: list[str]): return ",".join(t)
def l_map(t: list): return list(map(str, t)), list(filter(None, t))
def l_repr(t: list): return repr(t), str(t), f"{t}"
def l_isin(t):
    if isinstance(t, list):
        t.append(5)
        return [x for x in t], t[0]


class OD(dict):
    pass


class Noisy(dict):
    def __iter__(self): return iter(["i"])
    def __getitem__(self, k): return ("item", k)
    def __setitem__(self, k, v): print("setitem", k, v); super().__setitem__(k, v)
    def __delitem__(self, k): print("delitem", k); super().__delitem__(k)
    def __len__(self): return 5
    def __contains__(self, k): print("contains"); return True
    def get(self, k, d=None): print("get", k, d); return super().get(k, d)
    def pop(self, k, *d): print("pop", k, d); return super().pop(k, *d)
    def popitem(self): print("popitem"); return super().popitem()
    def setdefault(self, k, d=None): print("setdefault"); return super().setdefault(k, d)
    def update(self, *a, **k): print("update"); super().update(*a, **k)
    def keys(self): print("keys"); return ["k"]
    def values(self): print("values"); return ["v"]
    def items(self): print("items"); return [("i", 1)]
    def clear(self): print("clear"); super().clear()
    def copy(self): print("copy"); return super().copy()


class Missing(dict):
    def __missing__(self, k): return "missing " + str(k)


def pd(t): return repr(t)


def d_get(t: dict): return t["a"]
def d_miss(t: dict): return t["zz"]
def d_var(t: dict, k: str = "a"): return t[k]
def d_gets(t: dict): return t.get("a"), t.get("z"), t.get("z", 4)
def d_set(t: dict):
    t["b"] = 2
    return pd(t)
def d_aug(t: dict[str, int]):
    t["a"] += 2
    return pd(t)
def d_del(t: dict):
    del t["a"]
    return pd(t)
def d_dmiss(t: dict):
    del t["zz"]
def d_for(t: dict):
    out = []
    for k in t:
        out.append(k)
    return out
def d_comp(t: dict): return [k for k in t], {k for k in t}, {k: 1 for k in t}
def d_items(t: dict):
    out = []
    for k, v in t.items():
        out.append((k, v))
    return out, [k for k, v in t.items()], {v: k for k, v in t.items()}
def d_vals(t: dict):
    out = []
    for v in t.values():
        out.append(v)
    for k in t.keys():
        out.append(k)
    return out, [v for v in t.values()], [k for k in t.keys()]
def d_views(t: dict): return list(t.keys()), list(t.values()), list(t.items())
def d_len(t: dict): return len(t), bool(t)
def d_in(t: dict): return "a" in t, "q" in t, "q" not in t
def d_pop(t: dict): return t.pop("a"), t.pop("q", 3), pd(t)
def d_popmiss(t: dict): return t.pop("q")
def d_popitem(t: dict): return t.popitem(), pd(t)
def d_setdef(t: dict): return t.setdefault("a", 5), t.setdefault("n", 6), pd(t)
def d_update(t: dict):
    t.update({"u": 1})
    t.update(w=2)
    return pd(t)
def d_clear(t: dict):
    t.clear()
    return pd(t)
def d_copy(t: dict): return type(t.copy()).__name__, pd(t.copy())
def d_eq(t: dict): return t == {"a": 1}, t != {"a": 1}, {"a": 1} == t
def d_or(t: dict): return pd(t | {"b": 1})
def d_ior(t: dict):
    t |= {"b": 1}
    return pd(t)
def d_splat(t: dict): return {**t}, [*t], dict(t), list(t), sorted(t)
def d_call(t: dict):
    def f(**k): return k
    return f(**t)
def d_change(t: dict):
    for k in t:
        t[k + "x"] = 1
def d_isin(t):
    if isinstance(t, dict):
        t["m"] = 3
        return [k for k in t], t["m"]


def pairs(): return L([(1, 2), (3, 4)])


LISTS = {
    "list": lambda: [1, 2], "L": lambda: L([1, 2]), "Loud": lambda: Loud([1, 2]),
    "Endless": lambda: Endless([1, 2]), "Bad": lambda: Bad([1, 2]), "Unbound": lambda: Unbound([1, 2]),
}
DICTS = {
    "dict": lambda: dict(a=1), "OD": lambda: OD(a=1), "Noisy": lambda: Noisy(a=1),
    "Missing": lambda: Missing(a=1), "OrderedDict": lambda: OrderedDict(a=1),
    "defaultdict": lambda: defaultdict(int, a=1), "Counter": lambda: Counter("a"),
}
LIST_OPERATIONS = [
    l_for, l_ints, l_strs, l_comp, l_gen, l_genfn, l_pairs, l_enum, l_rev, l_grow, l_get, l_miss, l_var,
    l_cut, l_store, l_smiss, l_aug, l_sstore, l_del, l_dels, l_append, l_extend, l_iadd, l_insert,
    l_pop, l_remove, l_clear, l_index, l_reverse, l_copy, l_sort, l_sortk, l_sortr, l_len, l_in, l_add,
    l_eq, l_unpack, l_star, l_splat, l_conv, l_str, l_map, l_repr, l_isin,
]
DICT_OPERATIONS = [
    d_get, d_miss, d_var, d_gets, d_set, d_aug, d_del, d_dmiss, d_for, d_comp, d_items, d_vals, d_views,
    d_len, d_in, d_pop, d_popmiss, d_popitem, d_setdef, d_update, d_clear, d_copy, d_eq, d_or, d_ior,
    d_splat, d_call, d_change, d_isin,
]
# These read the whole iterator, which never ends.
WHOLE = (
    "l_comp", "l_gen", "l_genfn", "l_strs", "l_enum", "l_splat", "l_conv", "l_star", "l_map", "l_eq",
    "l_grow", "l_isin",
)


def run(operation, kind, make):
    try:
        shown = repr(operation(make()))
    except Exception as error:
        shown = type(error).__name__ + " " + str(error)
    print(operation.__name__, kind, shown)


for operation in LIST_OPERATIONS:
    name = operation.__name__
    for kind, make in LISTS.items():
        if name in ("l_strs", "l_str"):
            make = lambda: L(["p", "q"])
        elif name == "l_pairs" and kind in ("list", "L"):
            make = pairs
        if kind != "Endless" or name not in WHOLE:
            run(operation, kind, make)
for operation in DICT_OPERATIONS:
    for kind, make in DICTS.items():
        # OrderedDict looks one key ahead, so growing it in a loop may not raise.
        if kind != "OrderedDict" or operation.__name__ != "d_change":
            run(operation, kind, make)
