"""A call of a class makes the instance as in CPython, whatever its bases, metaclass and initializer are.

The runtime keeps how a class makes an instance and leaves the general call out
where it knows enough (pcc/proof/class_making.py). The program calls exceptions,
subclasses of str, classes with a metaclass and dataclasses with every shape of
arguments, before and after a change of the class.
"""
from __future__ import annotations

from tests.python.cpython_comparison import run_both

PROGRAM = r'''
import abc, enum
from dataclasses import dataclass, field
def shown(f):
    try: return f()
    except BaseException as e: return type(e).__name__, str(e)
class E0(Exception): pass
class E1(Exception):
    def __init__(self, msg, code=5):
        self.code = code
class E2(Exception):
    def __init__(self, msg, *, code=5):
        super().__init__(msg, code)
        self.code = code
class E3(E2): pass
class E4(ValueError, KeyError): pass
class E5(KeyError): pass
class E6(OSError): pass
class E7(OSError):
    def __init__(self, a, b): self.a = a
class E8(StopIteration): pass
class E9(ImportError): pass
class E10(AttributeError): pass
class E11(SystemExit): pass
class E12(UnicodeError): pass
class E13(ExceptionGroup): pass
class E14(BaseException): pass
class E15(Exception):
    def __new__(cls, *a):
        self = super().__new__(cls, "from new"); self.n = a; return self
class E16(E15): pass
class E17(Exception): __slots__ = ("s",)
class E18(Exception):
    def __str__(self): return "shown " + repr(self.args)
class E19(NameError): pass
class Mix: 
    def __init__(self, *a, **k): self.mixed = (a, k)
class E21(Mix, Exception): pass
class E22(Exception, Mix): pass
def looks(e):
    if not isinstance(e, BaseException): return e
    return (type(e).__name__, e.args, str(e), repr(e), sorted(k for k in vars(e)) if hasattr(e, "__dict__") else None,
            e.__cause__, e.__context__, e.__suppress_context__, e.__traceback__)
kinds = [E0, E1, E2, E3, E4, E5, E6, E7, E8, E9, E10, E11, E12, E14, E15, E16, E17, E18, E19, E21, E22]
for K in kinds:
    for call in (lambda: K(), lambda: K("x"), lambda: K(("t",)), lambda: K("x", 2), lambda: K(1, 2, 3), lambda: K(None),
                 lambda: K("x", code=9), lambda: K(code=1), lambda: K(*("a", "b")), lambda: K(*(), **{}), lambda: K(**{"msg": "m"})):
        print(K.__name__, looks(shown(call)))
print(looks(shown(lambda: E13("m", [ValueError(1)]))))
t = (1, 2)
e = E0(*t); print(e.args == t, len(E0(1, 2).args))
value = [1]; e = E0(value); print(e.args[0] is value)
E0.__init__ = lambda self, *a: setattr(self, "later", a)
print(looks(E0(4)), E0(4).later)
del E0.__init__
print(looks(E0(4)))
E0.__new__ = lambda cls, *a: "other"
print(E0(4))
del E0.__new__
try: raise E0("a") from E2("b")
except E0 as e: print(repr(e.__cause__), e.args, e.__traceback__ is not None)
class Meta(type): pass
class Calls(type):
    def __call__(cls, *a): return ("called", a)
class M1(metaclass=Meta):
    def __init__(self, a, b=2, *r, k=None): self.v = (a, b, r, k)
class M2(metaclass=Calls):
    def __init__(self, a): self.v = a
class M3(M1): pass
class M4(metaclass=Meta): pass
class M5(Exception, metaclass=Meta): pass
for call in (lambda: M1(1).v, lambda: M1(1, 2, 3, k=4).v, lambda: M1().v, lambda: M2(3), lambda: M3(5).v, lambda: M4(), lambda: M4(1), lambda: M5(1, 2).args):
    r = shown(call); print(r if isinstance(r, tuple) else type(r).__name__)
Meta.__call__ = lambda cls, *a: ("meta", a)
print(M1(1), M4())
del Meta.__call__
print(M1(1).v)
class A(abc.ABC):
    @abc.abstractmethod
    def f(self): ...
    def __init__(self, x): self.x = x
class B(A):
    def f(self): return self.x
print(shown(lambda: A(1)), B(2).f(), shown(lambda: B()))
class Color(enum.Enum): R = 1; G = 2
print(Color(1), Color(2) is Color.G, shown(lambda: Color(3)))
class T0(str): pass
class T1(str):
    def __init__(self, v, extra=None): self.extra = extra
class T2(str):
    def __new__(cls, v): return super().__new__(cls, v.upper())
class T3(T0):
    def __init__(self, *a): self.a = a
for K in (T0, T1, T2, T3):
    for call in (lambda: K(), lambda: K("x"), lambda: K("x", 2), lambda: K(b"q", "ascii"), lambda: K(7), lambda: K(object="o"), lambda: K("x", extra=1), lambda: K(b"q", encoding="ascii")):
        r = shown(call); print(K.__name__, type(r).__name__, r if isinstance(r, str) else r[0], getattr(r, "extra", "-"), getattr(r, "a", "-"))
class N0(int): pass
class N1(float): pass
class N2(tuple): pass
class N3(list): pass
class N4(dict): pass
class N5(bytes): pass
class N6(set): pass
class N7(frozenset): pass
print(N0(3), N0("7"), N1(2.5), N2([1, 2]), N3("ab"), N4(a=1), N4([(1, 2)]), N5(b"x"), N6([1]), N7([2]), N0(), N2(), N3())
@dataclass
class D:
    a: int
    b: str = "q"
    c: list = field(default_factory=list)
    d: dict = field(default_factory=dict)
print(D(1), D(1, "z"), D(1, c=[3]), D(b=2, a=1), shown(lambda: D()), shown(lambda: D(1, 2, 3, 4, 5)), D(*[1, 2]), D(1).c is not D(1).c)
@dataclass(frozen=True)
class F:
    a: int
    b: int = 0
    def __post_init__(self): object.__setattr__(self, "s", self.a + self.b)
print(F(1).s, F(1, b=5), F(1) == F(1), hash(F(1)) == hash(F(1)))
class P: pass
class Q(P):
    def __init__(self): self.q = 1
for call in (lambda: P(), lambda: P(1), lambda: Q().q, lambda: Q(1), lambda: P(a=1)):
    r = shown(call); print(r if isinstance(r, tuple) else type(r).__name__)
def make(k):
    class Local(Exception):
        def __init__(self, v): self.v = v + k
    return Local
print(make(2)(3).v, make(5)(3).v, make(1)(1).args)
class Bad(Exception):
    def __init__(self, v): return 5
class Worse(Exception):
    def __init__(self, v): raise RuntimeError("no " + v)
print(shown(lambda: Bad(1)), shown(lambda: Worse("w")))
'''


def test_classes_make_the_instances_that_cpython_makes(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, PROGRAM)
