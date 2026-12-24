"""super() kept as a value, super() errors and the __class__ cell.

``s = super(B, self)`` and ``super()`` without arguments make super objects
whose attributes follow the MRO after the given class; wrong arguments raise
CPython's TypeError, ``__class__`` reads the defining class in every operand
position, and nested classes call their own bases. A super() call borrows
the defining class; repeating it leaves the class alive. The instance that
super().__new__(cls) returns can be stored straight into a class attribute.
Each program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'super_calls': '''\
import gc
class A:
    k = "A.k"
    live = 0
    def __init__(self, x=0, *, y=1): self.x = x; self.y = y; A.live += 1
    def __del__(self): A.live -= 1
    def who(self, *a): return ("A", self.x, a)
    @classmethod
    def make(cls, v): return cls.__name__, v
    @staticmethod
    def st(v): return v * 2
    @property
    def pr(self): return self.x + 1
    def __len__(self): return 9
class M(A):
    def who(self, *a):
        s = super()
        return ("M",) + s.who(*a)
class B(M):
    k = "B.k"
    def __init__(self, x):
        sup = super(B, self)
        sup.__init__(x, y=5)
        self.sup = None
    def who(self, *a): return "B"
    def parts(self):
        s = super()
        t = super(M, self)
        return s.k, t.who(1), s.who(2, 3), s.make(4), s.st(5), s.pr, type(s), s.__thisclass__, s.__self__ is self, s.__self_class__, isinstance(s, super)
    def bad(self):
        s = super()
        try: s.nope
        except AttributeError as e: return str(e)
    def special(self):
        s = super()
        try: return len(s)
        except TypeError as e: return str(e), s.__len__()
    @classmethod
    def make(cls, v):
        s = super()
        return s.make(v), s.__self__ is cls
    def keep(self): return [super(), super(B, self)]
b = B(3)
for r in b.parts(): print(r)
print(b.bad(), b.special(), B.make(7), b.who(), b.x, b.y)
ks = b.keep(); print(ks[0].who(0), ks[1].pr, getattr(ks[0], "k"), hasattr(ks[0], "zz"))
def outside(o):
    s = super(B, o); return s.who(9), super(M, o).who(8)
print(outside(b))
for f in (lambda: super(A, 5), lambda: super(5, b), lambda: super(B, A(1))):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
def noarg():
    try: s = super()
    except RuntimeError as e: return str(e)
def onearg(a):
    try: s = super()
    except RuntimeError as e: return str(e)
print(noarg(), onearg(1))
def loop():
    for i in range(50): B(i).parts(); B(i).keep(); super(M, B(i)).who(1)
loop(); del ks, b; gc.collect(); print(A.live)
def local(tag):
    class L(A):
        def who(self, *a):
            s = super()
            return tag, s.who(*a), str(__class__), [x for x in (super().pr, s.pr)]
        def later(self):
            q = [super().who(i) for i in range(2)]
            return q, (lambda: super(L, self).who("lam"))()
    return L(3)
o = local("t"); print(o.who(1), o.later())
''',
    'super_objects': '''\
class A:
    def __init__(self, x=0): self.x = x
class B(A):
    def __init__(self, x):
        sup = super(B, self)
        sup.__init__(x)
print(B(4).x)
''',
    'class_cell': '''\
class A:
    def f(self): return [__class__, (__class__, 1), str(__class__), isinstance(self, __class__)]
    def g(self, o): return id(__class__) == id(A), max(__class__, __class__, key=id), o(__class__)
print(A().f(), A().g(repr))
''',
    'nested_class_super': '''\
class Action:
    def __init__(self, option_strings, dest, help=None): self.o = option_strings; self.dest = dest; self.help = help
class Sub(Action):
    class Pseudo(Action):
        def __init__(self, name, aliases, help):
            metavar = dest = name
            if aliases:
                metavar += ' (%s)' % ', '.join(aliases)
            sup = super(Sub.Pseudo, self)
            sup.__init__(option_strings=[], dest=dest, help=help)
            self.metavar = metavar
    def __init__(self): super().__init__([], "x"); self.l = []
    def add(self, n, al):
        c = self.Pseudo(n, al, "h"); self.l.append(c); return c
s = Sub(); c = s.add("add", ["plus", "more"]); print(c.metavar, c.dest, c.help, c.o, isinstance(c, Action), type(c).__qualname__)
''',
    'repeated_super_keeps_the_class': '''\
from typing import Generic, Protocol, TypeVar
T = TypeVar("T")
class Base:
    count = 0
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        Base.count += 1
    def name(self): return "base"
class Mid(Base):
    def name(self): return "mid>" + super().name()
m = Mid()
names = [m.name() for _ in range(500)]
for i in range(300):
    class Leaf(Base): pass
    class Shape(Protocol):
        def area(self) -> float: ...
    class Box(Generic[T]): pass
print(names[-1], len(names), Base.count, Leaf.__name__, Shape._is_protocol, Box.__parameters__)
print(Base.__name__, Mid.__mro__[1].__name__, Generic.__name__, Protocol.__name__)
''',
    'super_new_of_a_known_base': '''\
class Base:
    def __new__(cls, value="0", context=None, *, scale=1):
        self = object.__new__(cls)
        self.value = value, context, scale
        return self
class Middle(Base): pass
class Short(Middle):
    def __new__(cls, value, unit="EUR"):
        self = super().__new__(cls, value)
        self.unit = unit
        return self
class Named(Base):
    def __new__(cls, value): return super(Named, cls).__new__(cls, scale=2, value=value)
class Packed(Base):
    def __new__(cls, *args, **kwargs): return super().__new__(cls, *args, **kwargs)
class Mixin:
    def extra(self): return "extra"
class Mixed(Base, Mixin):
    def __new__(cls, value): return super().__new__(cls, value)
class Other(Base):
    def __new__(cls, value): return super().__new__(Short, value)
class Lower(Short):
    def __new__(cls): return super().__new__(cls, 3, unit="USD")
for cls, args in ((Short, (1,)), (Named, (2,)), (Packed, (3, 4)), (Packed, ()), (Mixed, (5,)), (Other, (6,)), (Lower, ())):
    made = cls(*args)
    print(cls.__name__, type(made).__name__, made.value, getattr(made, "unit", None))
print(Mixed(1).extra(), Short(2, "GBP").unit)
''',
    'super_new_result_stored': '''\
class NotConstant:
    _obj = None
    def __new__(cls):
        if NotConstant._obj is None:
            NotConstant._obj = super().__new__(cls)
        return NotConstant._obj
    def __repr__(self): return "<NOT CONSTANT>"
class Plain:
    def __new__(cls, *args):
        self = super().__new__(cls)
        self.args = args
        return self
class Child(Plain): pass
a = NotConstant()
items = [Plain(i) for i in range(200)]
print(a, a is NotConstant(), type(a).__name__)
print(items[-1].args, type(Child(5)).__name__, Child(6, 7).args)
''',
}


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_super_matches_cpython(tmp_path, name):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / f"{name}.py"
    binary = tmp_path / f"{name}.out"
    source.write_text(_PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    # The provenance probe reports a reference released more often than taken.
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
