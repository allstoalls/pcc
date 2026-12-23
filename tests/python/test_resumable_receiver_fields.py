"""A resumable method finds its receiver's fields by their slot.

A generator body and a parking method's body are lowered as a resume function
that takes its parameters from the frame. The receiver came back from there
without its class, so every ``self.field`` in such a body was an attribute
lookup by name, several times the instructions of a slot read. The receiver now
keeps its class as an expectation, except where the body can bind ``self`` to
something else: the runtime checks the object's own class before it uses the
slot, because a function borrowed from the class can be given any object.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.python.pcc1_gate import repo_root


PROGRAM = '''import weakref
import pcc.virtual_thread as virtual_thread


class Counter:
    limit = 3

    def __init__(self, n):
        self.n = n
        self.name = "x"
        self.other = None
        self.items = [1, 2]
        self.big = 1 << 70

    @property
    def twice(self):
        return self.n * 2

    def label(self):
        return "Counter"

    def gen(self):
        while self.n < 6:
            yield self.n, self.name, self.other is None, self.twice, self.label(), self.limit
            self.n += 1
            self.other = self if self.other is None else None
            self.items.append(self.n)
        yield self.items, self.big

    def parks(self, k):
        total = 0
        for i in range(k):
            virtual_thread.yield_now()
            total += self.n + len(self.items) + self.big
        return total, self.name


class Sub(Counter):
    limit = 9

    def __init__(self, n):
        super().__init__(n)
        self.extra = "e"

    @property
    def twice(self):
        return self.n * 200

    def label(self):
        return "Sub"


class Loop:
    def __init__(self, tag, next_one):
        self.tag = tag
        self.next_one = next_one

    def walk(self):
        while self is not None:
            yield self.tag
            self = self.next_one

    def walrus(self):
        yield self.tag
        while (self := self.next_one) is not None:
            yield self.tag

    def captured(self):
        def tag():
            return self.tag
        yield tag()
        yield self.tag

    def rebinds(self, other):
        def change():
            nonlocal self
            self = other
        yield self.tag
        change()
        yield self.tag

    def unpack(self):
        yield self.tag
        self, tag = self.next_one, "t"
        yield self.tag, tag

    def tags(self):
        yield self.tag, self.kind()
        self.tag = 5
        yield self.tag, self.next_one

    def kind(self):
        return "loop"

    def loop_target(self, many):
        for self in many:
            yield self.tag


class Alien:
    def __init__(self):
        self.zero = 0
        self.tag = "alien"
        self.next_one = None

    tags = Loop.tags

    def kind(self):
        return "alien"


class Missing:
    def __init__(self, full):
        self.a = 1
        if full:
            self.b = 2

    def gen(self):
        yield self.a
        yield self.b

    def parks(self):
        virtual_thread.yield_now()
        return self.b


class Dyn:
    def __init__(self):
        self.real = 1

    def __getattr__(self, name):
        return "getattr:" + name

    def gen(self):
        yield self.real
        yield self.nothing
        del self.real
        yield self.real


class Slots:
    __slots__ = ("a", "b")

    def __init__(self):
        self.a = 5

    def gen(self):
        yield self.a
        self.b = 7
        yield self.b
        del self.a
        try:
            yield self.a
        except AttributeError as e:
            yield type(e).__name__


class Node:
    def __init__(self, v):
        self.__v = v
        self.kids = []

    def walk(self):
        yield self.__v
        for k in self.kids:
            yield from k.walk()


def main():
    print(list(Counter(4).gen()))
    print([str(x)[:60] for x in Sub(4).gen()][-1], [x[3:] for x in list(Sub(4).gen())[:2]])
    with virtual_thread.scope() as tasks:
        first = tasks.spawn(Counter(4).parks, 3)
        second = tasks.spawn(Sub(4).parks, 2)
    print(first.result())
    print(second.result())
    chain = Loop("a", Loop("b", Loop("c", None)))
    print(list(chain.walk()), list(chain.walrus()), list(chain.captured()))
    print(list(chain.rebinds(Alien())), list(chain.unpack()), list(chain.loop_target([Alien(), chain])))
    alien = Alien()
    print(list(Loop.walk(alien)), list(Loop.tags(alien)), list(Alien().tags()), alien.zero, alien.tag)
    print(list(Missing(True).gen()))
    try:
        for x in Missing(False).gen():
            print(x)
    except AttributeError as e:
        print(e)
    try:
        with virtual_thread.scope() as tasks:
            tasks.spawn(Missing(False).parks)
    except AttributeError as e:
        print(e)
    print(list(Dyn().gen()))
    print(list(Slots().gen()))
    root = Node(1)
    root.kids = [Node(2), Node(3)]
    root.kids[0].kids.append(Node(4))
    print(list(root.walk()))
    item = Counter(5)
    held = Alien()
    dropped = weakref.ref(item), weakref.ref(held)
    item.name = held
    for _ in range(50):
        item.n = 5
        for _x in item.gen():
            pass
        item.items[:] = [1]
        item.other = None
        _x = None
    print([ref() is None for ref in dropped])
    item = held = None
    print([ref() is None for ref in dropped])


main()
'''

# What CPython prints for the program, with threads run in turn.
EXPECTED = """\
[(4, 'x', True, 8, 'Counter', 3), (5, 'x', False, 10, 'Counter', 3), ([1, 2, 5, 6], 1180591620717411303424)]
([1, 2, 5, 6], 1180591620717411303424) [(800, 'Sub', 9), (1000, 'Sub', 9)]
(3541774862152233910290, 'x')
(2361183241434822606860, 'x')
['a', 'b', 'c'] ['a', 'b', 'c'] ['a', 'a']
['a', 'alien'] ['a', ('b', 't')] ['alien', 'a']
['alien'] [('alien', 'alien'), (5, None)] [('alien', 'alien'), (5, None)] 0 5
[1, 2]
1
'Missing' object has no attribute 'b'
'Missing' object has no attribute 'b'
[1, 'getattr:nothing', 'getattr:real']
[5, 7, 'AttributeError']
[1, 2, 4, 3]
[False, False]
[True, True]
"""


SHAPES = """
import pcc.virtual_thread as vt
class Item:
    def __init__(self):
        self.field = 1
    def probe(self, other):
%s
"""


def _resume_calls(body: str, *names: str):
    """How often the one resume function calls each runtime function."""
    source = SHAPES % "\n".join("        " + line for line in body.splitlines())
    module = infer_module(parse_and_lift(source, "receiver.py", "receiver"))
    text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    resume = re.search(r"^define [^\n]*probe__gen_resume\([^\n]*\{\n.*?^\}", text, re.M | re.S)
    assert resume is not None
    # The slot access of a proven receiver checks no class.
    assert not re.search(r"@py_instance_(?:get|set|assign)_field\(", resume.group(0))
    return [len(re.findall(r"call [^\n]*@" + name + r"\(", resume.group(0))) for name in names]


@pytest.mark.parametrize("body", (
    "yield self.field",
    "vt.yield_now()\nreturn self.field",
))
def test_receiver_field_is_read_from_its_slot(body: str) -> None:
    slot, named = _resume_calls(body, "py_obj_get_declared_field", "py_obj_getattr")
    assert slot >= 1 and named == 0


def test_receiver_field_is_stored_to_its_slot() -> None:
    slot, named = _resume_calls("self.field = 2\nyield 1", "py_obj_set_declared_field", "py_obj_setattr")
    assert slot == 1 and named == 0


@pytest.mark.parametrize("body", (
    "self = other\nyield self.field",
    "yield self.field\nself = other",
    "self, n = other, 1\nyield self.field",
    "for self in other:\n    yield self.field",
    "if (self := other):\n    yield self.field",
    "def change():\n    nonlocal self\n    self = other\nchange()\nyield self.field",
))
def test_rebound_receiver_is_read_by_name(body: str) -> None:
    slot, named = _resume_calls(body, "py_obj_get_declared_field", "py_obj_getattr")
    assert slot == 0 and named >= 1


@pytest.mark.integration
def test_receiver_fields_native(tmp_path: Path) -> None:
    source = tmp_path / "receiver_fields.py"
    source.write_text(PROGRAM, encoding="utf-8")
    executable = tmp_path / "receiver_fields"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_WITH_THREADS", None)
    build = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", str(source), "-o", str(executable)],
        cwd=repo_root(), text=True, capture_output=True, timeout=900, env=env,
    )
    assert build.returncode == 0, build.stderr[-4000:]
    run = subprocess.run([str(executable)], text=True, capture_output=True,
                         timeout=120, env={**env, "PCC_GC_BACKEND": "0"})
    assert run.returncode == 0, run.stderr[-2000:]
    assert run.stdout == EXPECTED
