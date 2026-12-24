"""``__getattr__`` answers after a descriptor or property raised AttributeError."""
class Fails:
    """A non-data descriptor that raises."""
    def __get__(self, instance, owner=None):
        raise AttributeError("nondata")
class DataFails(Fails):
    def __set__(self, instance, value): pass
class ValueFails:
    def __get__(self, instance, owner=None):
        raise ValueError("other")
class A:
    plain = Fails(); data = DataFails(); other = ValueFails()
    def __init__(self): self.x = 1
    @property
    def prop(self): return self.missing_inside
    @property
    def raises(self): raise AttributeError("raises")
    @property
    def key(self): raise KeyError("k")
    @property
    def fine(self): return 7
    def __getattr__(self, name): return "answered " + name
class B(A):
    def inner(self): return self.prop, self.raises, self.fine
class Base:
    @property
    def prop(self): raise AttributeError("base prop")
    def read(self): return self.prop
class Sub(Base):
    def __getattr__(self, name): return "sub " + name
class Own:
    def __getattribute__(self, name):
        if name == "a": raise AttributeError("own")
        return object.__getattribute__(self, name)
    @property
    def b(self): raise AttributeError("b")
    def __getattr__(self, name): return "own " + name
class Typed:
    @property
    def size(self) -> int: raise AttributeError("size")
    def __getattr__(self, name): return 11
def show(call):
    try: print(call())
    except Exception as e: print(type(e).__name__, e, e.__context__)
for kind in (A, B):
    a = kind()
    for _ in range(2):
        for n in ("plain", "data", "other", "prop", "raises", "key", "fine", "x", "nope"):
            show(lambda: getattr(a, n))
    show(lambda: a.prop); show(lambda: a.raises); show(lambda: a.key); show(lambda: a.fine); show(lambda: a.plain); show(lambda: a.data)
show(lambda: B().inner())
show(lambda: Sub().read()); show(lambda: Base().read()); show(lambda: Sub().prop)
def read(b: Base): return b.prop
show(lambda: read(Sub())); show(lambda: read(Base()))
o = Own(); show(lambda: o.a); show(lambda: o.b); show(lambda: o.c)
t = Typed(); show(lambda: t.size); show(lambda: t.size + 1)
show(lambda: hasattr(A(), "raises")); show(lambda: hasattr(Base(), "prop"))
show(lambda: A().raises.upper()); show(lambda: A().prop())
class M(type):
    @property
    def mp(cls): raise AttributeError("mp")
    def __getattr__(cls, name): return "meta " + name
class C(metaclass=M): pass
show(lambda: C.mp); show(lambda: C.other)
