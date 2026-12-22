"""ClassVar, InitVar, KW_ONLY, replace() and generated docstrings, compiled.

``ClassVar`` made an ordinary field, ``InitVar`` and ``KW_ONLY`` did not exist,
``replace()`` copied the instance without running ``__post_init__`` and a
dataclass had no docstring. The reprs named the class without its scope.
"""
from __future__ import annotations

import os
import subprocess
import sys

LIBRARY = '''\
from dataclasses import dataclass, field, InitVar, KW_ONLY
from typing import ClassVar, Optional
import typing as t


class Unit:
    pass


@dataclass
class Shape:
    name: str
    scale: InitVar[int]
    count: ClassVar[int] = 3
    _: KW_ONLY
    size: int = 0
    parts: list[int] = field(default_factory=list)

    def __post_init__(self, scale):
        print("post", self.name, scale)
        self.size = self.size * scale


@dataclass
class WithDefault:
    a: int
    factor: InitVar[int] = 10
    unit: Optional[Unit] = None
    b: int = field(init=False, default=0)

    def __post_init__(self, factor):
        self.b = self.a * factor


@dataclass(frozen=True)
class Point:
    x: int
    y: int = 0
    tag: t.Any = "p"
'''

PROGRAM = '''\
import dataclasses
import dataclasses as dc
from dataclasses import InitVar, KW_ONLY, dataclass, field, fields, replace
from typing import ClassVar
import typing
from dclib import Point, Shape, Unit, WithDefault


def attempt(label, action):
    try:
        shown = repr(action())
    except (AttributeError, TypeError, ValueError) as error:
        shown = type(error).__name__ + ": " + str(error)
    print(label, shown)


@dataclass
class Counted:
    total: ClassVar[int] = 0
    label: typing.ClassVar = "c"
    seen: "ClassVar[list]" = []
    declared: ClassVar[str]
    x: int = 1

    def __post_init__(self):
        Counted.total += 1


@dataclass
class Options:
    path: str
    _: dc.KW_ONLY
    quiet: bool = False
    level: int
    first: str = field(default="f", kw_only=False)


@dataclass
class Child(Shape):
    extra: int = 5


@dataclass
class Hide(Counted):
    x: ClassVar[int] = 7
    y: int = 2


@dataclass
class Chain(WithDefault):
    more: InitVar[str] = "m"
    kept: str = ""

    def __post_init__(self, factor, more):
        super().__post_init__(factor)
        self.kept = more


@dataclass
class Documented:
    """Mine."""
    x: int


@dataclass
class Own:
    x: int

    def __init__(self, v):
        self.x = v


@dataclass
class Texts:
    a: int | None
    b: dict[str, list[int]] = field(default_factory=dict)
    c: "Unit" = None
    d: Unit = None
    e: Point = Point(1)
    f: tuple[int, ...] = (1, 2)
    g: typing.Optional[typing.Any] = None
    h: list[typing.Any] = field(default_factory=list)
    i: str = field(default="q'", kw_only=True)
    j: Counted = None


@dataclass
class Empty:
    pass


class Plain(Counted):
    pass


class PlainPoint(Point):
    pass


@dataclass(order=True)
class Node:
    v: int
    kids: list = field(default_factory=list, compare=False)
    total: int = field(init=False, default=0)

    def __post_init__(self):
        print("node post", self.v)
        self.total = self.v * 2


def local():
    @dataclass
    class Inner:
        z: int = 1

    return Inner()


def show(cls):
    print(cls.__name__, [(f.name, f.init, f.kw_only) for f in fields(cls)], cls.__match_args__)


for cls in (Counted, Options, Shape, Child, Hide, WithDefault, Chain, Texts, Empty, Plain, Node, Point):
    show(cls)
    print(cls.__doc__)
print(Documented.__doc__, Own.__doc__, PlainPoint.__doc__, Point(3).__doc__)
c = Counted(4)
print(c, Counted.total, c.total, Counted.label, Counted.seen, hasattr(Counted, "declared"))
print(Plain(2), PlainPoint(1), PlainPoint(1) == Point(1), local())
attempt("options", lambda: Options("p", level=2))
attempt("options first", lambda: Options("p", "one", level=2, quiet=True))
attempt("options positional", lambda: Options("p", "one", True, 1))
attempt("options missing", lambda: Options("p"))
s = Shape("s", 3, size=2)
print(s, s.count, hasattr(s, "scale"), Shape.count)
attempt("shape missing", lambda: Shape("s"))
attempt("child", lambda: Child("c", 2, 9, size=4, parts=[1]))
print(Hide(8), Hide.x, Hide(8).x)
w = WithDefault(2)
print(w, WithDefault(2, 5), WithDefault(3, factor=1), w.factor)
print(Chain(2), Chain(2, 3, None, "z", "kk"), Chain(4, more="q"))
attempt("replace", lambda: replace(Node(3), v=5))
attempt("replace qualified", lambda: dataclasses.replace(Node(3, [1]), kids=[2]))
attempt("replace init false", lambda: replace(Node(3), total=5))
attempt("replace unknown", lambda: replace(Node(3), nope=5))
attempt("replace initvar", lambda: replace(s, size=5))
attempt("replace initvar given", lambda: replace(s, scale=2, size=5))
attempt("replace initvar default", lambda: replace(w, a=7))
attempt("replace frozen", lambda: replace(Point(1, 2), y=9))
attempt("replace plain", lambda: replace(3))
attempt("replace class", lambda: replace(Point))
attempt("replace object", lambda: replace(Unit()))
attempt("replace subclass", lambda: replace(PlainPoint(1, 2), y=9))
changes = {"x": 6}
attempt("replace dict", lambda: replace(Point(1, 2), **changes))
print(changes)
again = replace
attempt("replace value", lambda: again(Point(1, 2), x=0))
attempt("replace value initvar", lambda: again(s, size=1))
attempt("replace value false", lambda: again(Node(1), total=1))
print(InitVar[int], InitVar[list[int]], dc.InitVar is InitVar, KW_ONLY is dc.KW_ONLY)


@dataclass
class OwnFull:
    x: int

    def __init__(self, a, /, b: int = -3, *rest: str, c="x'y", d=1_000, e: "Unit | None" = None, f=1.50, **more):
        self.x = b


@dataclass
class OwnEmpty:
    x: int = 1

    def __init__(self):
        pass


@dataclass
class OwnKeyword:
    x: int

    def __init__(self, /, v: list[int], *, w: Counted, flag: bool = True):
        self.x = 2


print(OwnFull.__doc__, OwnEmpty.__doc__, OwnKeyword.__doc__)
'''


def test_pseudo_fields_and_replace(tmp_path, pcc_runtime_archive):
    (tmp_path / "dclib.py").write_text(LIBRARY, encoding="utf-8")
    program = tmp_path / "program.py"
    program.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "program"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(program)],
        capture_output=True, text=True, timeout=300,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)),
    )
    assert build.returncode == 0, build.stdout + build.stderr
    expected = subprocess.run([sys.executable, str(program)], capture_output=True, text=True, timeout=60)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout) == (0, expected.stdout), actual.stderr
