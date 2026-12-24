"""What the dataclasses module knows of a compiled class, and the classes it makes at run time."""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

pytestmark = pytest.mark.integration

OPTIONS = '''
from dataclasses import dataclass, field, fields
@dataclass(slots=True)
class P:
    "doc"
    x: int
    y: int = 2
    z: list = field(default_factory=list)
    w: int = field(default=7, init=False)
p = P(1)
print(p, P.__slots__, hasattr(p, "__dict__"), P.__doc__)
try: p.w2 = 3
except AttributeError as e: print(e)
print([(f.name, f.default if f.default is not None else 0, f.init) for f in fields(P) if f.name in "yw"])
@dataclass(slots=True, frozen=True)
class F:
    a: int = 3
print(F(), F.__slots__, [f.name for f in fields(F)], type(F.a).__name__, hash(F()) == hash(F(3)))
try: F().a = 3
except Exception as e: print(type(e).__name__, e)
@dataclass(slots=True, weakref_slot=True)
class Q(P):
    q: int = field(default=5, kw_only=True)
print(Q(1, q=3), Q.__slots__, Q(4))
import weakref
r = Q(1); print(weakref.ref(r)() is r)
import dataclasses as dc
from dataclasses import dataclass as D
@dc.dataclass(order=True)
class A:
    x: int
    y: str = dc.field(default="a", metadata={"k": 1}, doc="the y")
    z: list = dc.field(default_factory=list, repr=False, compare=False)
@D
class B(A):
    k: dc.InitVar[int] = 3
    def __post_init__(self, k): self.x += k
print(A(1), B(1), A(1) < A(2), B(1, k=5))
for f in dc.fields(B): print(f.name, f.type, f.default is dc.MISSING, f.default_factory is dc.MISSING, f.metadata, f.doc, f.repr, f.compare, f.hash, f.kw_only, f._field_type)
print(dc.fields(A)[1])
print(dc.fields(A)[2].default_factory is list, type(dc.fields(A)[0]).__name__, isinstance(dc.fields(A)[0], dc.Field))
import copy
print(dc.replace(A(1), x=4), copy.replace(A(1), x=5))
print(dc.asdict(A(1, z=[A(2)])), dc.astuple(A(1, z=[A(2)])))
'''

MADE = '''
from dataclasses import make_dataclass, field, fields, dataclass, is_dataclass, asdict, FrozenInstanceError, InitVar, KW_ONLY
import inspect
C = make_dataclass("C", [("x", int), ("y", int, 2), ("z", list, field(default_factory=list))])
c = C(1)
print(c, C(1) == C(1), C.__match_args__, inspect.signature(C), C.__doc__, C.__name__, C.__module__)
for call in (lambda: C(), lambda: C(1, 2, 3, 4), lambda: C(1, q=2), lambda: C(1, x=1)):
    try: call()
    except TypeError as e: print(e)
print(c.z is C(1).z, asdict(c), is_dataclass(C), is_dataclass(3), hash(3))
try: hash(c)
except TypeError as e: print(e)
@dataclass
class Base:
    a: int
    b: int = 1
E = make_dataclass("E", ["n", ("m", int, field(default=4, metadata={"u": 1}))], bases=(Base,), namespace={"total": lambda self: self.a + self.m}, kw_only=True)
e = E(1, n=2); print(e, e.total(), [f.name for f in fields(E)], fields(E)[3].metadata["u"])
G = make_dataclass("G", [("x", int)], frozen=True, order=True)
print(G(1) < G(2), hash(G(1)) == hash(G(1)), sorted([G(3), G(1)]))
try: G(1).x = 3
except FrozenInstanceError as err: print(err)
S = make_dataclass("S", [("x", int), ("y", int, 3)], slots=True)
print(S(1), S.__slots__, hasattr(S(1), "__dict__"))
for bad in (["a", "a"], ["1a"], ["class"], [("a", int, 3), ("b", int)], [("a", list, [])]):
    try: make_dataclass("X", bad)
    except (TypeError, ValueError) as err: print(type(err).__name__, err)
from dataclasses import dataclass, field, fields, InitVar, KW_ONLY
from typing import ClassVar
def plain(cls): return dataclass(cls)
frozen = dataclass(frozen=True)
@plain
class A:
    x: int
    y: int = 2
    n: ClassVar[int] = 5
    _: KW_ONLY
    z: InitVar[int] = 4
    w: str = "s"
    def __post_init__(self, z): self.x += z
@frozen
class B:
    x: int
    def __hash__(self): return 7
print(A(1), A(1, z=0, w="t"), [f.name for f in fields(A)], B(2), hash(B(2)), A.__match_args__)
class N:
    k: int
    t: int = 1
N2 = dataclass(N); print(N2 is N, N(4))
'''

GENERATED = '''
import dataclasses as dc
@dc.dataclass
class N:
    v: int
    kids: list = dc.field(default_factory=list)
n = N(1); n.kids.append(n); print(n)
class S(N): pass
print(S(2), [f.type for f in dc.fields(N)])
from dataclasses import dataclass
try:
    @dataclass
    class A:
        a: list = []
except ValueError as e: print(e)
try:
    @dataclass
    class A:
        a: int = 1
        b: dict = dict()
except ValueError as e: print(e)
from dataclasses import fields, dataclass, asdict, astuple, replace, field, MISSING, KW_ONLY
@dataclass(frozen=True, order=True)
class P:
    x: int
    y: int = field(default=2, metadata={"a": 1}, doc="the y")
    _: KW_ONLY
    z: str = "z"
p = P(1, z="q")
print(p, asdict(p), astuple(p), replace(p, x=5), hash(p) == hash(P(1, z="q")), p < P(2))
print(MISSING, KW_ONLY, type(MISSING), [f.metadata for f in fields(P)])
print(fields(P)[1])
from dataclasses import *
@dataclass
class A:
    x: int = 1
    def m(self): return fields(self)[0].type
print(A().m(), fields(A)[0].name, MISSING is fields(A)[0].default_factory)
'''

LIBRARY = '''
from dataclasses import dataclass, field
@dataclass(slots=True)
class Point:
    x: int
    y: int = 7
    tags: list = field(default_factory=list)
@dataclass
class Base:
    a: int = 1
'''

IMPORTER = '''
import library
from library import Point, Base
from dataclasses import dataclass, fields, replace
p = Point(1); print(p, Point(1, 2, [3]), hasattr(p, "__dict__"), Point.__slots__)
@dataclass(slots=True)
class Q(Point):
    z: int = 9
q = Q(4); print(q, q.y, replace(q, y=1), [f.name for f in fields(Q)], Q.__slots__)
q.z = 5; q.tags.append(1); print(q, Q(1))
@dataclass
class C(Base):
    b: str = "b"
print(C(), C(3, b="x"), C() == C(1), library.Point(3))
'''


def run(tmp_path, program, returncode=0):
    source = tmp_path / "program.py"
    source.write_text(program)
    executable = tmp_path / "program"
    compile_python(str(source), str(executable))
    expected = subprocess.run(
        [sys.executable, "-B", str(source)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    result = subprocess.run([str(executable)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert expected.returncode == returncode, expected.stderr
    assert result.returncode == returncode, result.stderr
    assert result.stdout == expected.stdout


@pytest.mark.parametrize("program", [OPTIONS, MADE, GENERATED], ids=["options", "made", "generated"])
def test_dataclasses_match_cpython(tmp_path, program):
    run(tmp_path, program)


def test_a_slotted_dataclass_of_another_module(tmp_path):
    (tmp_path / "library.py").write_text(LIBRARY)
    run(tmp_path, IMPORTER)
