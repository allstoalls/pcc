"""``dataclasses.field`` options and field inspection in compiled programs.

``compare=False``, ``repr=False``, ``init=False`` and ``kw_only=True`` were
accepted and ignored, and ``is_dataclass`` answered False for every compiled
dataclass, so ``fields`` was empty. Both were silent.
"""
from __future__ import annotations

import os
import subprocess
import sys

LIBRARY = '''\
from dataclasses import dataclass, field
import dataclasses as dc


def fresh():
    print("factory runs")
    return ["made"]


@dataclass
class Base:
    x: int
    line: int = field(default=0, compare=False)
    note: str = field(default="n", repr=False)
    total: int = field(init=False, default=7)
    seen: list = field(init=False, default_factory=fresh)
    late: int = field(init=False)


@dataclass(frozen=True, slots=True)
class Node:
    name: str
    args: tuple = ()
    line: int = dc.field(default=0, compare=False)


@dataclass(kw_only=True)
class Keywords:
    a: int
    b: int = 2


@dataclass
class Mixed:
    p: int
    k: int = field(kw_only=True)
    q: list = field(default_factory=list)
    never: int = field(default=1, hash=False, compare=True)
'''

PROGRAM = '''\
from dataclasses import asdict, astuple, dataclass, field, fields, is_dataclass
from collections import namedtuple
from fieldlib import Base, Keywords, Mixed, Node


def attempt(label, action):
    try:
        shown = repr(action())
    except (AttributeError, TypeError) as error:
        shown = type(error).__name__
    print(label, shown)


@dataclass
class Child(Base):
    more: int = field(default=5, kw_only=True)
    total: int = 9


@dataclass
class Local:
    x: int
    line: int = field(default=0, compare=False)
    hidden: str = field(default="h", repr=False)
    total: int = field(init=False, default=7)
    parts: list = field(init=False, default_factory=list)

    def __post_init__(self):
        self.total += self.x


@dataclass(order=True)
class Ordered:
    tag: str = field(compare=False)
    rank: int = 0


@dataclass(unsafe_hash=True)
class Hashed:
    a: int
    b: int = field(default=0, hash=False)
    c: int = field(default=0, compare=False)


@dataclass
class MixedChild(Mixed):
    r: int = 4


@dataclass
class Empty:
    pass


class Plain(Local):
    pass


@dataclass
class Tree:
    name: str
    children: list
    table: dict
    pair: tuple


Pair = namedtuple("Pair", "left right")


def describe(cls):
    return [(f.name, f.init, f.repr, f.compare, f.hash, f.kw_only) for f in fields(cls)]


for cls in (Base, Child, Local, Node, Keywords, Mixed, MixedChild, Ordered, Hashed, Empty, Plain, Tree):
    print(cls.__name__, describe(cls), getattr(cls, "__match_args__", None))
b, c = Base(1, 2), Base(1, 3)
b.late = c.late = 0
print(b == c, b, b.total, b.seen, b.seen is c.seen, b.note)
attempt("late", lambda: Base(1).late)
attempt("too many", lambda: Base(1, 2, "a", 4))
attempt("init false", lambda: Base(1, total=3))
child = Child(1, 2, "note", more=8)
child.late = 3
print(child, child.total, Child(1, 2, "n", 10).total)
attempt("child positional", lambda: Child(1, 2, "n", 10, 11))
print(Local(1, 2) == Local(1, 3), Local(1, 2) == Local(2, 2), Local(4, 5), Local(1).hidden, Local(1).parts)
print(Node("f", (1,), 3) == Node("f", (1,), 9), hash(Node("f", (), 3)) == hash(Node("f", (), 9)))
print(len({Node("f", (), 3), Node("f", (), 4), Node("g")}), Node("f", line=5))
print(Keywords(a=1), Keywords(b=3, a=1))
attempt("keyword only", lambda: Keywords(1))
attempt("keyword missing", lambda: Keywords(b=1))
print(Mixed(1, k=2), Mixed(1, [3], k=2), Mixed(1, [3], 4, k=2), MixedChild(1, [0], 5, 6, k=2))
attempt("mixed missing", lambda: Mixed(1))
attempt("mixed child", lambda: MixedChild(1))
print(Ordered("b", 1) < Ordered("a", 2), Ordered("b", 1) <= Ordered("a", 1), Ordered("z", 3) == Ordered("y", 3))
print(hash(Hashed(1, 2, 3)) == hash(Hashed(1, 5, 6)), Hashed(1, 2, 3) == Hashed(1, 2, 6), Hashed(1, 2) == Hashed(1, 3))
values = [b, Base, Node("f"), Plain(1), Plain, Empty, Empty(), 3, int, "s", None, (1, 2), [b], len, type]
print([is_dataclass(value) for value in values])
attempt("fields of int", lambda: fields(3))
attempt("fields of class", lambda: fields(int))
attempt("asdict of class", lambda: asdict(Empty))


def children(node):
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, (tuple, list)):
            stack.extend(item)
        elif is_dataclass(item):
            yield item
            stack.extend(getattr(item, part.name) for part in fields(item))


print([item.name for item in children(Node("f", (Node("x"), Node("y", (Node("z"),)))))])
leaf = Tree("leaf", [], {}, ())
tree = Tree("top", [leaf, 1], {"a": leaf}, Pair(leaf, {2}))
flat = asdict(tree)
print(flat)
print(astuple(tree))
print(flat["children"] is tree.children, flat["pair"].right is tree.pair.right, asdict(Empty()), astuple(Empty()))
print(asdict(Node("f"), dict_factory=lambda pairs: [name for name, _ in pairs]), astuple(Node("f"), tuple_factory=list))
'''


def test_field_options(tmp_path, pcc_runtime_archive):
    (tmp_path / "fieldlib.py").write_text(LIBRARY, encoding="utf-8")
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


def test_hash_option_is_evaluated_when_the_class_is_defined(tmp_path, pcc_runtime_archive):
    """dataclasses.field takes hash from the class body and defaults None to compare."""
    (tmp_path / "model.py").write_text(
        """\
import dataclasses as dc
import os

events = []

def choose():
    events.append("choose")
    return "INCLUDE_FIELD" in os.environ

def inherit():
    events.append("inherit")
    return None

@dc.dataclass(unsafe_hash=True)
class Row:
    left: int
    middle: int = dc.field(init=False, compare=False, hash=choose(), repr=False)
    right: int = dc.field(hash=inherit())
    hidden: int = dc.field(default=1, compare=False, hash=inherit())

    def __post_init__(self):
        self.middle = 5
""",
        encoding="utf-8",
    )
    source = tmp_path / "main.py"
    source.write_text(
        """\
from dataclasses import dataclass, field, fields
from model import Row, events
import os

@dataclass(unsafe_hash=True)
class Child(Row):
    last: int = 11

enabled = "INCLUDE_FIELD" in os.environ
os.environ["INCLUDE_FIELD"] = "changed"
for cls in (Row, Child):
    obj = cls(2, 7)
    expected = (2, 5, 7) if enabled else (2, 7)
    if cls is Child:
        expected += (11,)
    print(hash(obj) == hash(expected), hash(cls(2, 7)) == hash(expected))
    options = fields(cls)
    print(options[1].hash, options[2].hash, options[3].hash)
print(events)

order = []
def note(label, value):
    order.append(label)
    return value

@dataclass(slots=True, frozen=True)
class Frozen:
    key: int
    option: int = field(default=note("default", 13), hash=note("hash", enabled),
                        metadata=note("metadata", {"id": 3}))
    missing: int = field(init=False, hash=note("skip", False), repr=False)

obj = Frozen(3)
print(hash(obj) == hash((3, 13) if enabled else (3,)), fields(obj)[1].metadata["id"])
print(order)
""",
        encoding="utf-8",
    )
    binary = tmp_path / "app"
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    env.pop("INCLUDE_FIELD", None)
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(source)],
        capture_output=True, text=True, timeout=300, env=env, check=False,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    for enabled in (False, True):
        if enabled:
            env["INCLUDE_FIELD"] = "1"
        ran = subprocess.run([str(binary)], env=env, capture_output=True, text=True, timeout=30, check=False)
        assert ran.returncode == 0, ran.stderr
        assert ran.stdout.splitlines() == [
            "True True", f"{enabled} None None",
            "True True", f"{enabled} None None",
            "['choose', 'inherit', 'inherit']",
            "True 3",
            "['default', 'hash', 'metadata', 'skip']",
        ]
