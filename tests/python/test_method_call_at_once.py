"""``o.name(args)`` with simple arguments, which one call finds and enters, does what CPython does."""

from tests.python.cpython_comparison import run_both

SOURCE = '''
import gc

class A:
    def __init__(self, n=0): self.n = n
    def zero(self): return ("zero", self.n)
    def one(self, a): return ("one", self.n, a)
    def two(self, a, b): return ("two", a, b)
    def three(self, a, b, c): return ("three", a, b, c)
    def default(self, a, b=5): return ("default", a, b)
    def star(self, *a): return ("star", a)
    def keyword(self, a, *, z=1): return ("keyword", a, z)
    @staticmethod
    def alone(*a): return ("alone", a)
    @classmethod
    def of_class(cls, *a): return (cls.__name__, a)
    @property
    def got(self): return lambda *a: ("got", a)
    def fails(self, a): raise ValueError("fails with %s" % a)
    def deep(self, n): return 0 if n == 0 else 1 + self.deep(n - 1)

class B(A):
    def one(self, a): return ("B.one", super().one(a))
    def __getattr__(self, name):
        if name == "made": return lambda *a: ("made", a)
        raise AttributeError("no " + name)

class Counted:
    live = 0
    def __init__(self, n): self.n = n; Counted.live += 1
    def __del__(self): Counted.live -= 1; print("gone", self.n)
    def give(self): return Counted(self.n + 1)
    def me(self): return self

def calls(o, x, y):
    return [o.zero(), o.one(x), o.two(x, y), o.three(x, y, None), o.default(x), o.default(x, y), o.star(), o.star(x, 1, "s"),
            o.keyword(x), o.alone(), o.alone(x), o.of_class(x, y), o.got(x), o.one(True), o.one(10**30), o.one(-5)]
for o in (A(1), B(2), A(3)): print(calls(o, "x", 2.5))
def made(o, x): return o.made(x), o.made()
print(made(B(1), 1))

def one(o, x): return o.one(x)
a = A(9)
print(one(a, 1))
a.one = lambda v: ("own", v)
print(one(a, 1))
del a.one
print(one(a, 1))
A.one = lambda self, a: ("new", a)
print(one(a, 1), one(B(1), 2))

def builtins(s, l, d, x):
    l.append(x); l.insert(0, x); l.extend("ab")
    return s.upper(), s.split(), l, l.count(x), l.pop(), d.get(x), d.setdefault(x, 5), s.join("xyz")
print(builtins("hello", [1], {"a": 1}, 2))

def place(error):
    lines, at = [], error.__traceback__
    while at is not None:
        lines.append(at.tb_lineno); at = at.tb_next
    return type(error).__name__, str(error), lines
def errors(o, x):
    try: o.missing(x)
    except AttributeError as error: print(place(error))
    try: o.zero(x)
    except (TypeError, AttributeError) as error: print(place(error))
    try: o.one()
    except (TypeError, AttributeError) as error: print(place(error))
    try: o.fails(x)
    except (ValueError, AttributeError) as error: print(place(error))
errors(A(1), 5); errors(B(1), "q"); errors(5, 6); errors(None, None)
def unbound(o, flag):
    if flag: v = 1
    try: o.missing(v)
    except (AttributeError, UnboundLocalError) as error: print(type(error).__name__, error)
unbound(A(), 0); unbound(A(), 1)
def argument_later(o):
    def side(): print("side"); return 1
    try: o.missing(side())
    except AttributeError as error: print("lookup first", error)
argument_later(A())

def chain(n):
    d = Counted(n)
    e = d.give().give().me()
    print(e.n, Counted.live)
    d = d.give()
    print(d.n, Counted.live)
chain(10)
def unused(d): d.give(); d.me(); print("after")
unused(Counted(20))
print(Counted.live, A().deep(500))

class Drops:
    def go(self, x):
        del Drops.go
        gc.collect()
        return x
def go(o, x): return o.go(x)
print(go(Drops(), "kept"))
try: go(Drops(), 1)
except AttributeError as error: print(error)

def captured(o, x):
    def inner():
        nonlocal x
        x = 5
        return o.two(x, x)
    return o.two(x, x), inner(), o.two(x, x)
print(captured(A(3), 4))
def generated(o, x):
    yield o.two(x, x)
    yield o.zero()
print(list(generated(A(3), 4)))
def loop(o, n):
    total = 0
    for i in range(n):
        s = o.two(i, total)
        total += s[1] - i + 1
        o.zero()
    return total
print(loop(A(), 20000))
'''


def test_method_calls_do_what_cpython_does(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, SOURCE)
