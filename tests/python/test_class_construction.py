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


# A base first or last, every kind of metaclass, and abstract classes: object
# alone refuses to make an instance of one.
BASES = '''
from abc import ABCMeta, ABC, abstractmethod
class M(type): pass
class Calls(type):
    def __call__(cls, *args, **named):
        made = super().__call__(*args, **named)
        return ("called", type(made).__name__, args, named)
class New:
    def __new__(cls, *args, **named):
        made = super().__new__(cls, *args)
        made.new = args
        return made
class Init:
    def __init__(self, *args, **named): self.init = (args, named)
def shown(cls, *args, **named):
    try:
        made = cls(*args, **named)
    except (TypeError, ValueError) as error:
        return type(error).__name__, str(error)
    if type(made) is tuple and made[:1] == ("called",): return made
    what = [type(made).__name__, isinstance(made, cls)]
    for name in ("new", "init"): what.append(getattr(made, name, None))
    if isinstance(made, BaseException): what += [made.args, str(made)]
    for kind in (list, tuple, dict, str):
        if isinstance(made, kind): what.append(kind(made))
    if isinstance(made, set): what.append(sorted(made))
    return what
CALLS = (((), {}), (("ab",), {}), ((("k", "v"),), {}), (("a", "b"), {}), ((), {"x": 1}), (("ab",), {"x": 1}), ((b"ab", "ascii"), {}))
for base in (list, tuple, dict, set, str, Exception, KeyError, object):
    for meta in (type, M, ABCMeta, Calls):
        body = {}
        class Abstract(metaclass=ABCMeta):
            @abstractmethod
            def f(self): pass
        kinds = {"Bare": (base,), "NewFirst": (New, base) if base is not object else (New,), "BaseFirst": (base, New) if base is not object else (New,),
                 "InitFirst": (Init, base) if base is not object else (Init,), "Both": (New, Init, base) if base is not object else (New, Init)}
        for name, bases in kinds.items():
            try: cls = meta(name, bases, {})
            except TypeError as error: print(base.__name__, meta.__name__, name, "no class"); continue
            for args, named in CALLS:
                for _ in range(2): print(base.__name__, meta.__name__, name, args, named, shown(cls, *args, **named))
                if len(args) == 1 and not named: print(shown(cls, args[0]))
    if base is not object:
        class Unmade(Abstract, base): pass
        print(base.__name__, "abstract", shown(Unmade), shown(Unmade, "ab"))
        class Made(Unmade):
            def f(self): return 1
        print(base.__name__, "made", shown(Made), shown(Made, "ab"), Made().f())
class Later(Exception): pass
print(shown(Later, 1), shown(Later, 1, 2))
def init(self, *args): self.init = args
Later.__init__ = init
print(shown(Later, 1), shown(Later, 1, 2))
Later.__new__ = lambda cls, *args: Exception.__new__(cls, "other")
print(shown(Later, 1), shown(Later, 1, 2))
del Later.__init__, Later.__new__
print(shown(Later, 1), shown(Later, 1, 2))
'''


def test_a_class_over_a_builtin_is_made_as_in_cpython(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, BASES)


# str reads and refuses the arguments, whoever's class it is.
TEXTS = '''
class Answer:
    def __init__(self, text): self.text = text
    def __str__(self): return self.text
class S(str): pass
for made in (S(Answer(S("sub"))), S(Answer("exact")), S(S("twice")), S(None), S(b"x", "ascii"), str(S("s"))):
    print(type(made).__name__, repr(made))
for call in (lambda: S(Answer(3)), lambda: str.__new__(int, "x"), lambda: str.__new__(S, "x", foo=1)):
    try: print(repr(call()))
    except TypeError as error: print(error)
for a,k in (((),{'x':1}),(('a',),{'object':1}),(('a',),{'x':1,'encoding':2}),((b'a','x'),{'encoding':2}),((1,2,3,4),{}),((b'a',2),{}),((b'a',),{'errors':3}),((1,2,3),{'x':3}),((),{'encoding':'ascii'}),((b'a',),{'encoding':'ascii','errors':'x'}),((),{'object':5}),((),{'errors':'x'}),((3,),{'encoding':'ascii'}),((),{'object':'a','y':1,'encoding':'b'})):
    for c in (str,S):
        try: print(c.__name__,a,k,repr(c(*a,**k)))
        except Exception as e: print(c.__name__,a,k,type(e).__name__,e)
'''


def test_a_str_subclass_takes_the_arguments_of_str(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, TEXTS)
