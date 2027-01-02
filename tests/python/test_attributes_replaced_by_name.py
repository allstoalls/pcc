"""Methods, constructors, functions and variables that code replaces by name."""
from __future__ import annotations

from pathlib import Path
import re

import pytest

import pcc
from pcc.frontends.python.named_attribute_writes import BY_NAME, named_attribute_writes
from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

CLASSES = r'''
class Q:
    def __init__(self, a): self.a = a
    def m(self): return ("m", self.a)
    def n(self): return ("n", self.a)
    @staticmethod
    def s(x): return ("s", x)
    @classmethod
    def c(cls, x): return ("c", cls.__name__, x)
class R(Q):
    def __init__(self, a):
        super().__init__(a)
        self.b = a
    def m(self): return ("R", super().m(), Q.n(self))
def make(): return Q(1)
def made(): return R(2)
def call(q: Q): return q.m(), q.n()
def statics(): return Q.s(1), Q.c(2), R.s(3), R.c(4)
def plain(x): return ("plain", x)
def uses(x): return plain(x)
'''

# The store is in swap and in patch, and the name is beside the owner where they are called.
SWAP_IN_CLASSES = r'''
import defs
import sys
class patch:
    """What patch does."""
    def __init__(self, path, value):
        owner, _, self.name = path.rpartition(".")
        found = sys.modules[owner.partition(".")[0]]
        for part in owner.split(".")[1:]: found = getattr(found, part)
        self.owner = found; self.value = value
    def __enter__(self): self.old = vars(self.owner)[self.name]; setattr(self.owner, self.name, self.value)
    def __exit__(self, *error): setattr(self.owner, self.name, self.old)
    @staticmethod
    def object(owner, name, value):
        made = patch("sys.path", value); made.owner = owner; made.name = name
        return made
    @staticmethod
    def multiple(owner, **names):
        for name in names: return patch.object(owner, name, names[name])
def other(self, a): self.a = ("other", a)
def fresh(name):
    def f(*args): return (name, [a for a in args if isinstance(a, int)])
    return f
def swap(target, name, value):
    old = target.__dict__[name]
    setattr(target, name, value)
    return old
def show(label):
    q = defs.make(); r = defs.made()
    print(label, q.a, r.a, defs.call(q), defs.call(r), defs.statics(), defs.uses(1))
class Own:
    def __init__(self, a): self.a = a
    def m(self): return ("own m", self.a)
    def twice(self): return self.m(), self.m()
def own(): return Own(5).a, Own(6).m(), Own(7).twice()
def local(x): return ("local", x)
def calls(): return local(3)
show("start")
old = swap(defs.Q, "m", fresh("new m")); show("m"); swap(defs.Q, "m", old); show("back")
old = swap(defs.Q, "__init__", other); show("init"); swap(defs.Q, "__init__", old); show("back")
old = swap(defs.Q, "s", staticmethod(fresh("new s"))); show("s"); swap(defs.Q, "s", old)
old = swap(defs.Q, "c", fresh("new c")); show("c"); swap(defs.Q, "c", old)
old = swap(defs, "plain", fresh("new plain")); show("plain"); swap(defs, "plain", old); show("back")
print(own(), calls())
with patch.object(Own, "m", fresh("patched")): print(own())
with patch.object(Own, "__init__", other): print(own())
with patch("defs.Q.n", fresh("patched n")), patch("defs.plain", lambda x: ("patched plain", x)): show("patch")
with patch("__main__.local", fresh("patched local")): print(calls())
with patch(__name__ + ".local", fresh("patched local")): print(calls())
with patch.multiple(defs, plain=fresh("multiple")): show("multiple")
print(own(), calls()); show("end")
'''

STORE = r'''
from enum import IntEnum
LIMIT = 3
ratio = 1.5
name: str = "store"
count = 0
table = {"a": 1}
class Item:
    def __init__(self, n): self.n = n
    def text(self): return "item " + str(self.n)
class Color(IntEnum):
    RED = 1
    BLUE = 2
def add(x): return x + LIMIT
def each(n):
    for i in range(n): yield i * LIMIT
async def later(x): return x + 1
def total(n): return sum(each(n)), add(n)
def halves(x): return x * ratio
def label(): return name + "!"
def bump():
    global count
    count += 1
    return count
def item(n): return Item(n).text()
def red(): return Color.RED.name, int(Color.BLUE)
def start():
    async def run(): return await later(1)
    try: run().send(None)
    except StopIteration as done: return done.value
def look(k): return table[k]
def clear():
    global ratio
    del ratio
def again(n): return n if n == 0 else again(n - 1)
def key(x, f=add): return f(x)
ONCE = add(1)
squares = [add(i) for i in range(3)]
'''

SWAP_IN_MODULE = r'''
import store
import store as shop
from store import add, LIMIT, Item
def put(o, n, v): setattr(o, n, v)
def show(label): print(label, store.total(3), store.halves(2), store.label(), store.item(2), store.red(), store.start(), store.look("a"), store.key(1), store.again(2), shop.LIMIT, store.LIMIT)
show("start")
put(store, "LIMIT", 10); show("limit"); print(LIMIT, store.ONCE, store.squares)
put(shop, "LIMIT", 2.5); show("float limit")
put(store, "LIMIT", 3)
put(store, "ratio", "ab"); show("ratio")
put(store, "name", "other"); show("name")
print(store.bump(), store.count); put(store, "count", 10); print(store.bump(), store.count)
store.count = 20; print(store.bump())
class Fake:
    def __init__(self, n): self.n = -n
    def text(self): return "fake " + str(self.n)
put(store, "Item", Fake); show("class"); print(Item(1).text(), store.Item(1).text(), isinstance(Item(1), store.Item))
put(store, "add", lambda x: [x]); show("add"); print(add(1), store.add(1))
put(store, "each", lambda n: [n, n]); show("each")
put(store, "Color", Item); 
try: show("color")
except AttributeError as error: print(error)
class Color2:
    class RED: name = "red2"
    BLUE = 7
put(store, "Color", Color2); show("color")
async def soon(x): return x * 10
put(store, "later", soon); show("later")
put(store, "table", {"a": "b"}); show("table")
put(store, "again", lambda n: "again"); print(store.again(3))
store.clear()
try: store.halves(1)
except NameError as error: print(error)
put(store, "ratio", 2); print(store.halves(1.5))
delattr(store, "LIMIT")
try: store.add(1); store.total(1)
except NameError as error: print(error)
print(hasattr(store, "LIMIT"), "ratio" in vars(store), "LIMIT" in vars(store))
'''

LIBRARY = r'''
import time, os, json
def stamp(): return time.time() > 5
def where(): return os.getcwd() == "x"
def text(v): return json.dumps(v)
class Holder:
    limit = 3
    size: int = 4
    @property
    def half(self): return self.limit / 2
    def get(self): return self.limit
    def sized(self): return self.size + 1
def swap(o, n, v): setattr(o, n, v)
print(stamp(), where(), text([1]))
swap(time, "time", lambda: 1); print(stamp())
swap(os, "getcwd", lambda: "x"); print(where())
swap(json, "dumps", lambda v: "dumped"); print(text([1]))
h = Holder()
swap(Holder, "limit", 10); print(h.get(), h.half)
swap(Holder, "half", property(lambda self: "new half")); print(h.half)
swap(Holder, "size", "big")
try: print(h.sized())
except TypeError as e: print(e)
'''


def test_replaced_methods_and_constructors_are_called(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, SWAP_IN_CLASSES, defs=CLASSES)


def test_replaced_names_of_a_module_are_read(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, SWAP_IN_MODULE, store=STORE)


def test_replaced_functions_of_the_library_and_class_attributes(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, LIBRARY)


@pytest.mark.parametrize("text, found", [
    ('patch.object(Store, "load", fake)', ("shop.Store", "load")),
    ("swap(cart , 'total')", ("shop.cart", "total")),
    ('patch("shop.cart.total")', ("shop.cart", "total")),
    ('patch("__main__.Store.load")', ("app.Store", "load")),
    ('patch(__name__ + ".run")', ("app", "run")),
    ('swap(sys.modules[__name__], "run", other)', ("app", "run")),
    ('patch.multiple(Store, load=make(1, 2), save=fake)', ("shop.Store", "save")),
    ('patch.multiple("shop.cart", total=fake)', ("shop.cart", "total")),
    ('getattr(Store, "load")', None),
    ('hasattr(cart, "total")', None),
    ('say(words, "load")', None),
    ('say("load")', None),
])
def test_calls_that_name_an_attribute(text, found):
    names = {"Store": "shop.Store", "cart": "shop.cart", "sys": "sys"}
    plain = [write for write in named_attribute_writes(text, "app", names) if write[0][0] != "*"]
    assert found in plain if found else plain == []


def test_no_text_of_the_compiler_replaces_a_name_of_the_compiler():
    """Such a name has no export but its place in the namespace, and Stage1
    needs the exports of the classes that generate code."""
    root = Path(pcc.__file__).parent
    texts = {
        ".".join(path.relative_to(root.parent).with_suffix("").parts): path.read_text("utf-8")
        for path in root.rglob("*.py")
    }
    replaced = [
        (module, path[1:], name)
        for module, text in texts.items()
        for path, name in named_attribute_writes(text, module, {})
        if path.startswith(BY_NAME + "pcc.frontends.")
        and re.search(rf"(?m)^(class|def|async def) {name}\b|^{name}\b.*=", texts.get(path[1:], ""))
    ]
    assert replaced == []
