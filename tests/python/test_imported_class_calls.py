"""Calls of a class of another module: the instance is made directly while the
name has that class, and by the class object otherwise."""
from __future__ import annotations

from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

from tests.python.cpython_comparison import run_both

DEFS = r'''
import gc, sys
from dataclasses import dataclass, field
LIMIT = object()
LOG = []
class Q:
    def __init__(self, a, b=LIMIT, *, c=()):
        self.a = a; self.b = b; self.c = c
    def show(self): return (self.a, self.b is LIMIT, self.c)
class Plain: pass
class Slots:
    __slots__ = ("x", "y")
    def __init__(self, x: int, y: float = 1.5): self.x = x; self.y = y
class Child(Q):
    pass
class Own(Q):
    def __init__(self, a): super().__init__(a, c="own")
class Fails:
    def __init__(self, a):
        LOG.append(a)
        raise ValueError(a)
class New:
    def __new__(cls, a):
        self = object.__new__(cls); self.seen = ("new", a); return self
    def __init__(self, a): self.a = a
class Meta(type):
    def __call__(cls, *a): return ("meta", a)
class WithMeta(metaclass=Meta): pass
class Err(Exception):
    def __init__(self, a): self.x = a
class Dies:
    def __init__(self, a): self.a = a
    def __del__(self): LOG.append(("del", self.a))
@dataclass
class D:
    a: int
    b: float = 2
    c: bool = False
    d: list = field(default_factory=list)
    e: object = LIMIT
@dataclass(frozen=True, slots=True)
class F:
    a: str
    b: tuple = ()
class Text(str):
    pass
class Number(int):
    def __init__(self, a): self.more = a
def replaced(self, a): self.a = ("replaced", a)
'''

CALLS = r'''
import sys
import defs
from defs import Q, Plain, Slots, Child, Own, Fails, New, WithMeta, Err, Dies, D, F, Text, Number, LOG, LIMIT
from defs import Q as Alias

def note(x):
    LOG.append(x)
    return x

def rebind(x):
    global Q
    Q = Plain
    return x

def simple():
    print(Q(1).show(), Q(1, 2).show(), Q(a=3).show(), Q(1, c=5).show(), Q(c=1, a=2).show(), Alias(7).show())
    print(type(Plain()).__name__, type(Q(1)) is defs.Q, Child(4).show(), type(Child(4)).__name__, Own(5).show())
    s = Slots(3); print(s.x, s.y, Slots(2 ** 70, 3.0).x, Slots(True, 3.0).x, Slots(1, 3.0).y)
    n = New(1); print(n.seen, n.a, WithMeta(1, 2), Err(3).args, Err(3).x)
    d = D(1); print(*[str(x).split(", e=")[0] for x in (d, D(1, True, 2), D(a=True), D(1, d=[3]))], d.e is LIMIT)
    d.d.append(1); print(D(1).d, F("a"), F("a", (1,)), Text("t") + "u", Number(5).more, Number(5) + 1)

def order():
    LOG.clear()
    q = Q(note(1), note(2), c=note(3)); print(q.show(), LOG)
    LOG.clear()
    print(Q(c=note(1), a=note(2)).show(), LOG)

def errors():
    for f in (lambda: Q(), lambda: Q(1, 2, 3), lambda: Q(1, z=2), lambda: Plain(1), lambda: Q(1, a=2), lambda: D(), lambda: Fails(9), lambda: Q(1 // 0)):
        try: print(f())
        except Exception as e: print(type(e).__name__, e)

def nested():
    q = Q(Q(Q(1), Q(2)), [Q(i).a for i in range(3)], c=(lambda: Q(4))())
    print(q.a.a.a, q.a.b.a, q.b, q.c.a)

def gen(n):
    for i in range(n):
        q = Q((yield i), Q(i))
        yield q.a, q.b.a

def deaths():
    LOG.clear()
    Dies(1); Q(Dies(2)); x = Dies([3]); print(LOG); del x; print(LOG)

def work(o):
    for _ in range(100): Q(o, o, c=o); Slots(1); D(1, e=o)
    for _ in range(100):
        try: Fails(o)
        except ValueError: pass
    LOG.clear()

def held(o):
    a = sys.getrefcount(o); b = sys.getrefcount(Q); c = sys.getrefcount(LIMIT)
    return a, b, c

def counts():
    o = object(); work(o); before = held(o)
    work(o); print([x - y for x, y in zip(held(o), before)])

def callee_first():
    r = Q(rebind(1)); print(type(r).__name__, r.a, Q is Plain, type(Q()).__name__)
    try: Q(1)
    except TypeError as e: print(e)
    globals()["Q"] = defs.Q; print(Q(2).show())

def local_name():
    from defs import Q
    print(Q(8).show())
    Q = Own
    print(Q(9).show())

def splat(a, k): print(Q(*a, **k).show())
simple(); order(); errors(); nested()
g = gen(2); print(next(g), g.send("x"), next(g), g.send("y"))
deaths(); counts(); callee_first(); local_name(); splat((1, 2), {"c": 3})
'''

REPLACED = r'''
import defs
from defs import Q as Shared
FLAG = 1
class Twice:
    def __init__(self, a): self.a = ("first", a)
first = Twice
class Twice:
    def __init__(self, a, b=2): self.a = ("second", a, b)
if FLAG:
    class Cond:
        def __init__(self, a): self.a = ("yes", a)
else:
    class Cond:
        def __init__(self, a): self.a = ("no", a)
def wrap(c): return lambda *a: ("wrapped", c(*a).a)
class Wrapped:
    def __init__(self, a): self.a = a
Wrapped = wrap(Wrapped)
def deco(c):
    class Other(c):
        def __init__(self, a): super().__init__(a); self.more = 1
    return Other
@deco
class Decorated:
    def __init__(self, a): self.a = a
def patch(c):
    def __init__(self, a): self.a = ("patched", a)
    c.__init__ = __init__
    return c
@patch
class Patched:
    def __init__(self, a): self.a = a
class Later:
    def __init__(self, a): self.a = a
def _later(self, a): self.a = ("later", a)
Later.__init__ = _later
class Hooked:
    def __init_subclass__(cls): cls.__init__ = _later
class Below(Hooked):
    def __init__(self, a): self.a = a
class Gone:
    def __init__(self, a): self.a = a
keep = Gone
del Gone
class Typed:
    n: int
    def __init__(self, n: int, s: str = "s", f: float = 1.0, b: bool = False): self.n = n; self.s = s; self.f = f; self.b = b
class Sub(defs.Q):
    def __init__(self, *a, **k): super().__init__(*a, **k); self.sub = 1
class Abstract:
    def __new__(cls, *a):
        if cls is Abstract: return 5
        return object.__new__(cls)
    def __init__(self, a=3): self.a = a
class Concrete(Abstract): pass
'''

CALLS_OF_REPLACED = r'''
import defs, defs2
import defs as d3
from defs2 import Twice, first, Cond, Wrapped, Decorated, Patched, Later, Below, Typed, Sub, Abstract, Concrete, Shared, keep
def go():
    print(Twice(1).a, first(1).a, Cond(1).a, Wrapped(1), Decorated(1).more, Patched(1).a, Later(1).a, Below(1).a, keep(2).a)
    print(defs2.Twice(1).a, defs2.first(1).a, defs2.Cond(1).a, defs2.Wrapped(1), defs2.Decorated(1).more, defs2.Patched(1).a, defs2.Later(1).a, defs2.Below(1).a)
    for t in (Typed(1), Typed(2, "x", 2.5, True), Typed(2 ** 70, b=True), defs2.Typed(3), defs2.Typed(3, f=4.0)):
        print(t.n, t.s, t.f, t.b)
    print(Sub(1, c=2).show(), defs2.Sub(1).sub, Abstract(1), Concrete(1).a, defs2.Abstract(), defs2.Concrete().a, Shared(1).show(), defs2.Shared(2).show())
    print(defs.Q(1).show(), d3.Q(2, c=3).show(), defs.D(1).b, defs.F("x").b, defs.Plain().__class__.__name__)
    try: defs2.Gone(1)
    except AttributeError as e: print(e)
    for f in (lambda: defs.Q(), lambda: defs.Q(1, z=3), lambda: defs.Fails(3)):
        try: f()
        except Exception as e: print(type(e).__name__, e)
def swap():
    old = defs.Q
    defs.Q = defs.Plain
    print(type(defs.Q()).__name__, type(Shared(1)).__name__, type(defs2.Shared(1)).__name__)
    try: defs.Q(1)
    except TypeError as e: print(e)
    defs.Q = old
    print(defs.Q(1).show())
def Q(x): return ("function Q", x)
def mixed(): print(Q(1), defs.Q(2).a)
class D:
    def __init__(self): self.own = 1
def own(): print(D().own, defs.D(5).a)
go(); swap(); mixed(); own()
'''


def test_an_imported_class_is_called_as_the_class_object_is(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, CALLS, defs=DEFS)


def test_a_class_with_another_constructor_or_binding(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, CALLS_OF_REPLACED, defs=DEFS, defs2=REPLACED)


def test_which_classes_make_plain_instances(tmp_path):
    from pcc.frontends.python.codegen.class_override_index import makes_plain_instances
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    others = "import defs\nfrom defs2 import Sub\ndefs.Child.__init__ = len\nsetattr(Sub, '__new__', len)\n"
    sources = []
    for name, text in (("defs", DEFS), ("defs2", REPLACED.replace("Later.__init__ = _later\n", "")), ("others", others)):
        source = tmp_path / (name + ".py")
        source.write_text(text, encoding="utf-8")
        sources.append(str(source))
    _modules, exports, _derived = build_closed_world_context(sources, ["defs", "defs2", "others"])
    plain = {
        module: {name for name, record in exports[module].items()
                 if isinstance(record, dict) and record.get("kind") == "class"
                 and makes_plain_instances(exports, module, name)}
        for module in ("defs", "defs2")
    }
    assert plain["defs"] == {"Q", "Plain", "Slots", "Own", "Fails", "New", "Dies", "D", "F"}
    # ``patch`` stores an __init__, in no class that the text names.
    assert plain["defs2"] == {"Shared"}
