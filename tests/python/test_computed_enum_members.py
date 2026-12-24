"""Enums whose members are not all literals.

``A = 1 << 0``, ``A = (3.0, 4.0)`` with an ``__init__``, ``auto()`` with a
``_generate_next_value_``: enum_class_bodies makes such a class statement
report what it binds, and pcc/stdlib/enum.py builds the members when the
statement runs. A module that has only enums of literals expands them itself
(intenum_classes) and needs no ``enum`` at run time.
"""
from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_import_scan import (
    _source_expands_every_enum,
    _source_import_discovery_text,
)
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.test_unproven_receiver_field_access import _run_both, _write


_HELPERS = '''
def attempt(tag, f):
    try:
        print(tag, f())
    except Exception as e:
        print(tag, type(e).__name__, str(e).split(" at 0x")[0])


def look(c):
    print("==", c, c.__name__, type(c) is type)
    attempt("list", lambda: [m.name for m in c])
    attempt("values", lambda: [m.value for m in c])
    attempt("repr", lambda: [repr(m) for m in c])
    attempt("str", lambda: [str(m) for m in c])
    attempt("fmt", lambda: [f"{m}|{m!r:>3}" for m in c])
    attempt("len", lambda: len(c))
    attempt("map", lambda: sorted(c.__members__))
    attempt("byname", lambda: c["A"])
    attempt("byvalue", lambda: c(c.A.value) is c.A)
    attempt("bad", lambda: c("nope"))
    attempt("badname", lambda: c["nope"])
    attempt("isinst", lambda: isinstance(c.A, c))
    attempt("type", lambda: type(c.A) is c)
    attempt("set", lambda: setattr(c, "A", 5))
    attempt("del", lambda: delattr(c, "A"))
    attempt("in", lambda: (c.A in c, c.A.value in c, "nope" in c))
    attempt("hash", lambda: {m: m.name for m in c}[c.A])
'''

_FORMS = _HELPERS + '''
from enum import Enum, IntEnum, auto
import enum as kinds


def f(x):
    return x


def look_reversed(c):
    print([m.name for m in reversed(c)], c.A in list(reversed(c)))


class Planet(Enum):
    """The planets."""
    A = (3.0, 4.0)
    EARTH = (f(1.0), 2.0)

    def __init__(self, mass, radius):
        self.mass = mass
        self.radius = radius

    @property
    def area(self):
        return self.mass * self.radius

    @classmethod
    def heaviest(cls):
        return max(cls, key=lambda planet: planet.mass)


look(Planet)
look_reversed(Planet)
print(Planet.EARTH.area, Planet.heaviest(), Planet.__doc__)


class Bits(IntEnum):
    A = 1 << 0
    B = 1 << 1
    C = A | B
    D = B


look(Bits)
look_reversed(Bits)
print(Bits.A + 1, Bits.D is Bits.B, Bits.C > Bits.A, f"{Bits.B:03d}")


class Text(str, kinds.Enum):
    A = f("a") + "!"
    B = A.upper()


look(Text)
print(Text.A == "a!", Text.B.lower())


class Tens(Enum):
    A = 1
    B = 2

    def __new__(cls, value):
        member = object.__new__(cls)
        member._value_ = value * 10
        return member


look(Tens)


class Named(kinds.Enum):
    def _generate_next_value_(name, start, count, last_values):
        return name.lower() + str(count)
    A = kinds.auto()
    B = kinds.auto()


look(Named)


def tag(name, start, count, last_values):
    return "tag " + name


class Tagged(Enum):
    _generate_next_value_ = tag
    A = auto()
    B = auto()

    def _lookup(cls, value):
        return cls.B
    _missing_ = classmethod(_lookup)


look(Tagged)


class Kind(Enum):
    def label(self):
        return "kind " + self.name


class Special(Kind):
    A = f(1)
    B = C = f(2)
    (D, E), F = (3, 4), 5


look(Special)
print(Special.A.label(), Special.C is Special.B, isinstance(Special.A, Kind))
'''

_RULES = _HELPERS + '''
from enum import Enum, IntEnum, auto
import enum as kinds
import sys


def f(x): return x


def early():
    class P(Enum):
        A = f(1)
        A = f(2)


def clash():
    class P(Enum):
        A = f(1)
        def A(self): pass


def clash2():
    class P(Enum):
        def A(self): pass
        A = f(1)


def reserved():
    class P(Enum):
        A = f(1)
        _nope_ = 3


def order():
    class P(Enum):
        _order_ = "B A"
        A = f(1)
        B = f(2)


def extend():
    class P(Enum):
        A = f(1)
    class Q(P):
        B = 2


def unsortable():
    class P(Enum):
        A = f("x")
        B = f(3)
        C = auto()


def noinc():
    class P(Enum):
        A = f("x")
        B = auto()


def lategen():
    class P(Enum):
        A = auto()
        def _generate_next_value_(name, start, count, last): return name


def raises():
    class P(Enum):
        A = 1 // f(0)


def badinit():
    class P(Enum):
        A = f((1, 2))
        def __init__(self, x): pass

for g in (early, clash, clash2, reserved, order, extend, unsortable, noinc, lategen, raises, badinit):
    attempt(g.__name__, g)


class Cond(Enum):
    A = f(1)
    if sys.maxsize > 5:
        B = auto()
    else:
        X = auto()
    C = auto()


look(Cond)


class Loop(Enum):
    _ignore_ = ["i", "n"]
    A = f(0)
    n = 3
    for i in range(n):
        pass
    B = auto()


look(Loop)
attempt("ignored", lambda: Loop.n)


class Pair(Enum):
    A = auto(), "x"
    B = auto(), "y"


look(Pair)


class Float(float, Enum):
    A = f(1.5)
    B = 2


look(Float)
print(Float.A + 1, Float.B == 2.0)


class Mixin:
    kind = "mix"
    def shout(self): return self.name + "!"


class M(Mixin, Enum):
    A = f(1)
    B = f(2)


look(M)
print(M.A.shout(), M.A.kind, M.B.kind)


class IntE(int, Enum):
    A = f(3)
    B = f(4)


look(IntE)
print(IntE.A + IntE.B, IntE.A < IntE.B, max(IntE), sorted(IntE, reverse=True))


class New(int, Enum):
    A = (1, "one")
    B = (2, "two")
    def __new__(cls, v, label):
        o = int.__new__(cls, v)
        o._value_ = v
        o.label = label
        return o


look(New)
print(New.A.label, New.B.label, New(2) is New.B, New.A + 1)


class Eq(Enum):
    A = f(1)
    B = f(2)
    def __eq__(self, other): return self.value == other
    def __hash__(self): return 7


print(Eq.A == 1, Eq.A == 2, hash(Eq.B))


class Missing(IntEnum):
    A = f(1)
    @classmethod
    def _missing_(cls, value):
        if value == 9: return cls.A
        if value == 8: return 8
        if value == 7: raise KeyError(value)
        if value == 6: raise ValueError("six")
        return None


for v in (9, 8, 7, 6, 5):
    attempt(v, lambda: Missing(v))


class Lst(Enum):
    A = [1]
    B = [1]
    C = {}


print(Lst.B is Lst.A, Lst([1]), [1] in Lst, [2] in Lst, list(Lst))


class Fn(Enum):
    A = f(1)
    helper = f
    other = lambda x: x
    T = int


print(list(Fn), Fn.helper(3))


class Outer:
    class In(Enum):
        A = f(1)
        B = f(2)
    default = In.A


look(Outer.In)
print(Outer.default)


class Priv(Enum):
    A = f(1)
    __hidden = 5
    _shown = 6
    @classmethod
    def peek(cls): return cls.__hidden


print(list(Priv), Priv.peek())


def generic(x, m=Cond.B):
    match x:
        case Cond.A: return "a", m
        case Cond.B: return "b", m
    return None


print(generic(Cond.A), generic(Cond.B), generic(3))
print(Cond.A.B, Cond.A != Cond.B, Cond.A == 1, bool(Cond.A), bool(Loop.A))


class Gen(Enum):
    @staticmethod
    def _generate_next_value_(name, start, count, last):
        return (name.lower(), start, count, list(last))
    A = B = auto()
    if True:
        C = D = auto()
    E = F = f([3])


look(Gen)
print(list(Gen.__members__.items()))


def wrap(fn):
    def inner(self): return "w" + fn(self)
    return inner


class Deco(Enum):
    A = f(1)
    class Inner:
        x = 4
    @wrap
    def m(self): return "one"
    @wrap
    def m(self): return "two"
    def m2(self): return 1
    def m2(self): return 2


print(list(Deco), Deco.A.m(), Deco.A.m2(), Deco.Inner.x)


def later():
    class Q(Late):
        A = f(1)
    return Q


class Late(Enum):
    def hi(self): return "hi " + self.name


print(later().A.hi())
print(f"{Missing.A:03d}", format(Missing.A, "x"))
import copy
print(copy.copy(Cond.A) is Cond.A, copy.deepcopy([Cond.B])[0] is Cond.B)
Cond.A.note = 3
print(Cond.A.note)
attempt("readonly", lambda: setattr(Cond.A, "value", 4) and None)
'''

_DEFINITIONS = '''"""Definitions."""
import enum


def bit(n):
    return 1 << n


class Mode(enum.Enum):
    """The modes."""
    READ = bit(0)
    WRITE = bit(1)
    BOTH = READ | WRITE

    def writes(self):
        return bool(self.value & Mode.WRITE.value)

    @classmethod
    def default(cls):
        return cls.READ


class Level(enum.IntEnum):
    LOW = bit(2)
    HIGH = bit(3)


class Plain(enum.Enum):
    ONE = 1


DEFAULT = Mode.BOTH
TABLE = {Mode.READ: "r", Mode.WRITE: "w"}
'''

_USES = '''
import lib


def pick(mode=Mode.READ, level: Level = Level.LOW):
    if mode is Mode.WRITE:
        return "w"
    if mode == Mode.BOTH and level > Level.LOW:
        return level + 1
    return TABLE.get(mode)


class Holder:
    mode = Mode.WRITE

    def __init__(self):
        self.level = Level.HIGH


print(Mode, Mode.READ, repr(lib.Mode.BOTH), lib.Mode.WRITE.value, Mode.__doc__, Mode.__module__)
print(pick(), pick(Mode.WRITE), pick(Mode.BOTH, Level.HIGH), pick(DEFAULT), DEFAULT is Mode.BOTH)
print([m.name for m in Mode], [int(x) for x in Level], len(Mode), Mode(2), Mode["BOTH"].writes())
print(Holder.mode, Holder().level, Holder().level.name, Holder().mode.writes(), Mode.default())
print(Plain.ONE, Plain.ONE.value, type(Mode.READ) is Mode, isinstance(Level.LOW, int))
print(sorted(Level, reverse=True), sum(Level), {m.value: m for m in Mode}[3], f"{Level.LOW:03d}")
try:
    Mode.READ = 3
except AttributeError as error:
    print(error)
try:
    Mode(99)
except ValueError as error:
    print(error)
'''


def _class(source):
    module = parse_and_lift(source + "\n", "probe.py", "probe")
    found = []
    for statement in module.body:
        if isinstance(statement, pa.ClassDef) and statement.name == "P":
            found.append(statement)
    return found[-1]


def _builds_members(statement):
    for item in statement.body:
        if isinstance(item, pa.Assign) and isinstance(item.targets[0], pa.Name):
            if item.targets[0].ident == "_pcc_members_":
                return True
    return False


@pytest.mark.parametrize("source", (
    "from enum import Enum\nclass P(Enum): x = 1 << 0",
    "import enum\nclass P(enum.Enum): x = compute()",
    "import enum as en\nclass P(en.IntEnum): x = compute()",
    "from enum import Enum as E\nclass P(float, E): x = 1",
    "from enum import Enum\n@wrap\nclass P(Enum): x = 1",
    "from enum import Enum\nclass P(Enum):\n    x = 1\n    def __init__(self, v): pass",
    "from enum import Enum\nclass P(Enum):\n    if flag:\n        x = 1",
    "from enum import Enum\nclass B(Enum): pass\nclass P(B): x = compute()",
    # Several imports that all bind the one meaning.
    "from enum import Enum\nfrom enum import Enum\nclass P(Enum): x = compute()",
    "try:\n    from enum import Enum\nexcept ImportError:\n    from enum import Enum\n"
    "class P(Enum): x = compute()",
))
def test_a_computed_enum_builds_its_members_at_run_time(source):
    assert _builds_members(_class(source))
    assert not _source_expands_every_enum(source + "\n")


@pytest.mark.parametrize("source", (
    "from enum import Enum\nEnum = object\nclass P(Enum): x = compute()",
    "from enum import IntEnum as Enum\nfrom enum import Enum\nclass P(Enum): x = compute()",
    "class Enum: pass\nclass P(Enum): x = compute()",
    "from kinds import Enum\nclass P(Enum): x = compute()",
))
def test_other_bases_do_not(source):
    assert not _builds_members(_class(source))
    assert not _source_expands_every_enum(source + "\n")


@pytest.mark.parametrize("source", (
    "from enum import Enum\nclass P(Enum): x = 1",
    "from enum import Enum, auto\nclass P(Enum):\n    x = auto()\n    y = auto()",
    "import os, enum as e\nclass P(e.IntEnum): x = 1",
    "from enum import (\n    Enum,\n    auto,\n)\nclass P(Enum): x = 1",
))
def test_a_module_of_literal_enums_does_not_import_enum(source):
    source += "\n"
    assert not _builds_members(_class(source))
    assert _source_expands_every_enum(source)
    text = _source_import_discovery_text(source)
    assert "enum" not in text
    assert len(text.splitlines()) == len(source.splitlines())
    assert ("import os" in text) == ("import os" in source)


@pytest.mark.parametrize("rest", (
    "class Q(Enum): x = compute()",
    "print(isinstance(P.x, Enum))",
    "def f(kind=Enum): return kind",
    "__all__ = ['P', 'Enum']",
    "from enum import unique",
    "class Q(str, Enum): x = 3",
))
def test_one_other_use_gives_every_enum_of_the_module_the_real_class(rest):
    source = "from enum import Enum\nclass P(Enum): x = 1\n" + rest + "\n"
    assert _builds_members(_class(source))
    assert not _source_expands_every_enum(source)
    assert "from enum import Enum" in _source_import_discovery_text(source)


def test_a_function_reads_the_enum_names_of_its_scope():
    source = (
        "from enum import Enum\n"
        "def make():\n    class P(Enum): x = compute()\n    return P\n"
        "def other(Enum):\n    class P(Enum): x = compute()\n    return P\n"
    )
    made = []
    for statement in parse_and_lift(source, "probe.py", "probe").body:
        if isinstance(statement, pa.FuncDef):
            made.append(_builds_members(statement.body[0]))
    assert made == [True, False]


def test_the_compiler_does_not_depend_on_enum():
    root = Path(__file__).resolve().parents[2]
    listed = subprocess.run(["git", "ls-files", "pcc"], cwd=root, capture_output=True, text=True, check=True)
    # The standard library is not the compiler: pstats has enums of its own.
    named = [root / name for name in listed.stdout.splitlines()
             if name.endswith(".py") and not name.startswith("pcc/stdlib/")]
    assert len(named) > 1000
    users = []
    for path in named:
        if path.exists():
            text = path.read_text(encoding="utf-8")
            if "enum" in text and any(line.split()[:2] in (["import", "enum"], ["from", "enum"])
                                      for line in _source_import_discovery_text(text).splitlines()):
                users.append(str(path))
    assert users == []


@pytest.mark.integration
@pytest.mark.parametrize("program", (_FORMS, _RULES), ids=("forms", "rules"))
def test_members_match_cpython(tmp_path, threaded_pcc_runtime_archive, program):
    _run_both(tmp_path, _write(tmp_path, "same", program, ""), threaded_pcc_runtime_archive,
              ("enum",))


@pytest.mark.integration
def test_members_of_an_imported_enum_match_cpython(tmp_path, threaded_pcc_runtime_archive):
    names = _write(tmp_path, "imported", _USES, _DEFINITIONS, "Mode, Level, Plain, DEFAULT, TABLE")
    _run_both(tmp_path, names, threaded_pcc_runtime_archive, ("enum",))
