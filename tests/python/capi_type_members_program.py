"""Special methods of C types read by name, and Python classes over them."""
import typeprobe
from typeprobe import Base, Child, Partial, Mixin, Both, Front, Bare


def show(label, call):
    try:
        value = call()
    except Exception as error:
        print(label, type(error).__name__ + ":", error)
    else:
        print(label, value)


def direct(a, b):
    show(" __repr__", lambda: a.__repr__())
    show(" __str__", lambda: a.__str__())
    show(" __add__", lambda: a.__add__(b))
    show(" __radd__", lambda: a.__radd__(b))
    show(" __pow__", lambda: a.__pow__(b))
    show(" __neg__", lambda: a.__neg__())
    show(" __bool__", lambda: a.__bool__())
    show(" __int__", lambda: a.__int__())
    show(" __float__", lambda: a.__float__())
    show(" __index__", lambda: a.__index__())
    show(" __iadd__", lambda: a.__iadd__(b))
    show(" __floordiv__", lambda: a.__floordiv__(b))
    show(" __matmul__", lambda: a.__matmul__(b))
    show(" __len__", lambda: a.__len__())
    show(" __getitem__", lambda: a.__getitem__(1))
    show(" __setitem__", lambda: a.__setitem__(1, 2))
    show(" __contains__", lambda: a.__contains__(3))
    show(" __iter__", lambda: list(a.__iter__()))
    show(" __call__", lambda: a.__call__(1, y=2))
    show(" __eq__", lambda: a.__eq__(b))
    show(" __lt__", lambda: a.__lt__(b))
    show(" __getattribute__", lambda: a.__getattribute__("twice"))
    show(" __setattr__", lambda: (a.__setattr__("twice", 8), a.twice))
    show(" no args", lambda: a.__add__())
    show(" many args", lambda: a.__neg__(1))


def through_type(kind):
    show(" type repr", lambda: kind.__repr__(kind(3)))
    show(" type add", lambda: kind.__add__(kind(3), 4))
    show(" type method", lambda: kind.method(kind(3), 1))
    show(" type make", lambda: kind.make(1))
    show(" type plain", lambda: kind.plain(1))
    show(" type new", lambda: kind.__new__(kind, 5))
    show(" type doc", lambda: kind.__doc__)
    show(" type wrong", lambda: kind.__add__(1, 2))
    show(" type wrong method", lambda: kind.method(1, 2))
    show(" type name", lambda: (kind.__name__, kind.__qualname__, kind.__module__))
    show(" type base", lambda: (kind.__base__, kind.__bases__, kind.__mro__))
    show(" type mro", lambda: kind.mro())
    show(" type subclasses", lambda: sorted(c.__name__ for c in kind.__subclasses__()))
    show(" type missing", lambda: kind.nothing)
    show(" type set", lambda: setattr(kind, "extra_name", 1))
    show(" type del", lambda: delattr(kind, "method"))
    show(" type getattr", lambda: getattr(kind, "nothing", "fallback"))
    show(" type hasattr", lambda: [hasattr(kind, name) for name in (
        "__add__", "__len__", "__getitem__", "__iter__", "__call__", "method", "nothing", "__hash__", "__array__")])


def descriptors():
    for name in ("__add__", "__repr__", "__new__", "method", "make", "plain", "twice", "value", "link"):
        show(" kind " + name, lambda: type(Base.__dict__[name]).__name__)
    show(" name", lambda: (Base.__add__.__name__, Base.__add__.__qualname__, Base.__add__.__objclass__))
    show(" doc", lambda: Base.__add__.__doc__)
    show(" repr", lambda: repr(Base.__add__))
    show(" repr method", lambda: repr(Base.method))
    show(" repr getset", lambda: repr(Base.__dict__["twice"]))
    show(" repr member", lambda: repr(Base.__dict__["value"]))
    show(" getset doc", lambda: Base.__dict__["twice"].__doc__)
    show(" get", lambda: Base.__dict__["twice"].__get__(Base(4), Base))
    show(" get none", lambda: Base.__dict__["twice"].__get__(None, Base) is Base.__dict__["twice"])
    show(" set", lambda: Base.__dict__["twice"].__set__(Base(4), 6))
    show(" member get", lambda: Base.__dict__["value"].__get__(Base(4)))
    show(" same", lambda: Base.__add__ is Base.__add__)
    show(" inherited", lambda: Child.__add__ is Base.__add__)
    show(" own names", lambda: sorted(n for n in Base.__dict__ if not n.startswith("__")))
    show(" own special", lambda: sorted(n for n in Partial.__dict__ if n.startswith("__")))
    show(" child names", lambda: sorted(Child.__dict__))


class Derived(Base):
    """derived"""
    def __new__(cls, value, note="none"):
        self = super().__new__(cls, value)
        self.note = note
        return self

    def __init__(self, value, note="none"):
        self.seen = [value, note]

    @property
    def shown(self):
        return "shown " + self.note

    @classmethod
    def build(cls, value):
        return cls(value, "built")

    @staticmethod
    def helper(x):
        return x + 1

    def method(self, *args):
        return ("derived", super().method(*args))

    def __repr__(self):
        return "D" + super().__repr__()

    def __len__(self):
        return 40 + super().__len__()

    def __add__(self, other):
        return ("add", super().__add__(other))

    def __radd__(self, other):
        return ("radd", other)

    def __getitem__(self, key):
        if isinstance(key, int) and key > 2:
            raise IndexError(key)
        return ("item", key)

    def __call__(self, *args, **kwargs):
        return ("call", args, kwargs)

    def __contains__(self, key):
        return key == "in"

    def __bool__(self):
        return False

    def __index__(self):
        return 11


class Quiet(Derived):
    __hash__ = None

    def __eq__(self, other):
        return NotImplemented

    def __getattr__(self, name):
        if name.startswith("auto_"):
            return name[5:]
        raise AttributeError(name)


class Plain:
    def method(self, *args):
        return ("plain", args)

    def extra(self):
        return "plain extra"


class Mixed(Plain, Child):
    def extra(self):
        return ("mixed", super().extra())


class Iterates(Base):
    def __iter__(self):
        return iter([7, 8])

    def __setattr__(self, name, value):
        super().__setattr__(name, ("wrapped", value) if name == "tag" else value)

    def __getattribute__(self, name):
        if name == "magic":
            return "magic value"
        return super().__getattribute__(name)

    def __delattr__(self, name):
        print("deleting", name)
        super().__delattr__(name)


def subclass():
    a = Derived(3, "hi")
    show(" fields", lambda: (a.note, a.seen, a.value, a.twice))
    show(" dict", lambda: a.__dict__)
    show(" vars", lambda: vars(a))
    show(" property", lambda: a.shown)
    show(" build", lambda: (Derived.build(5).note, a.build(6).value, a.helper(1), Derived.helper(2)))
    show(" method", lambda: a.method(1))
    show(" repr", lambda: (repr(a), str(a), f"{a}"))
    show(" len", lambda: len(a))
    show(" add", lambda: a + 1)
    show(" radd", lambda: 1 + a)
    show(" sub", lambda: a - 1)
    show(" item", lambda: a["k"])
    show(" call", lambda: a(1, k=2))
    show(" in", lambda: ("in" in a, "out" in a))
    show(" bool", lambda: bool(a))
    show(" index", lambda: [10, 20][a - 0 and 0] if False else list(range(12))[a])
    show(" iter", lambda: list(a))
    show(" set new", lambda: (setattr(a, "fresh", 1), a.fresh))
    show(" del", lambda: (delattr(a, "fresh"), hasattr(a, "fresh")))
    show(" del missing", lambda: delattr(a, "fresh"))
    show(" missing", lambda: a.fresh)
    show(" getattr", lambda: getattr(a, "fresh", 5))
    show(" property set", lambda: setattr(a, "shown", 5))
    show(" isinstance", lambda: (isinstance(a, Base), isinstance(a, Derived), isinstance(a, Child), issubclass(Derived, Base)))
    show(" type", lambda: (type(a).__name__, type(a).__bases__, [c.__name__ for c in type(a).__mro__]))
    show(" doc", lambda: Derived.__doc__)
    show(" module", lambda: (Derived.__module__, Derived.__qualname__))
    q = Quiet(4)
    show(" quiet", lambda: (q.auto_name, q == q, q == 1, q != 1))
    show(" quiet hash", lambda: hash(q))
    show(" quiet missing", lambda: q.other)
    show(" quiet repr", lambda: repr(q))
    m = Mixed(2)
    show(" mixed", lambda: (m.method(1), m.extra(), m.value, m + 1))
    show(" mixed mro", lambda: [c.__name__ for c in Mixed.__mro__])
    i = Iterates(2)
    show(" iterates", lambda: (list(i), i.magic, i.twice))
    show(" tag", lambda: (setattr(i, "tag", 1), i.tag))
    show(" del tag", lambda: (delattr(i, "tag"), hasattr(i, "tag")))
    Derived.added = lambda self: ("added", self.value)
    show(" added", lambda: a.added())
    Derived.__sub__ = lambda self, other: "new sub"
    show(" new sub", lambda: a - 1)
    del Derived.__sub__
    show(" old sub", lambda: a - 1)
    show(" class set", lambda: (setattr(Derived, "flag", 3), Derived.flag, a.flag))
    show(" class del", lambda: delattr(Derived, "unknown"))
    show(" object new", lambda: object.__new__(Derived))
    show(" base new", lambda: Base.__new__(Bare))
    show(" base new child", lambda: Base.__new__(Child, 3))
    show(" bare new", lambda: object.__new__(Bare) is not None)
    show(" object get", lambda: object.__getattribute__(a, "value"))
    show(" object set", lambda: (object.__setattr__(a, "note", "set"), a.note))
    show(" super type", lambda: super(Derived, a).method(2))
    show(" super repr", lambda: super(Derived, a).__repr__())
    show(" super missing", lambda: super(Derived, a).unknown)


for kind in (Base, Child, Partial, Both, Front):
    print("==", kind.__name__)
    direct(kind(3), 2)
    direct(kind(3), Base(4))
    through_type(kind)
print("== descriptors")
descriptors()
print("== subclass")
subclass()
