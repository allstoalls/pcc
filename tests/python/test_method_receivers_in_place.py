"""A method call reads its receiver in the local that holds it.

Nothing a call runs reaches a private local, so its slot keeps the receiver
alive throughout (pcc/proof/operand_owner.py). An assignment expression in an
argument can bind the name to something else: such a call holds its receiver
in a root of its own, as does one on a module global, which user code can
rebind.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

PROGRAM = '''import weakref

events = []


class Link:
    def __init__(self, name, after=None):
        self.name = name
        self.after = after

    def __del__(self):
        events.append("del " + self.name)

    def next(self):
        return self.after

    def show(self, *values, **named):
        return self.name, values, sorted(named)

    def same(self, other):
        return self is other

    @property
    def label(self):
        return "<" + self.name + ">"

    def fail(self, value):
        raise ValueError(self.name, value)


class Other:
    def show(self, *values, **named):
        return "other", len(values), sorted(named)


def rebound_by_an_argument():
    link = Link("first")
    print(link.show((link := Link("second")).name))
    print(link.name, events)
    print(link.show(1, key=(link := Link("third")).name), link.name, events)
    print(link.show([(link := Link("item" + str(i))).name for i in range(3)]), link.name, events)
    print(link.show(link.show((link := Other()).show())), type(link).__name__, events)


def rebound_by_a_closure():
    link = Link("cell")

    def drop():
        nonlocal link
        link = None
        return len(events)

    before = len(events)
    print(link.show(drop() - before), link, events[-1])


def walk():
    head = Link("a", Link("b", Link("c")))
    count = 0
    while head is not None:
        count += len(head.name)
        head = head.next()
    print(count, events[-3:])


def itself():
    link = Link("itself")
    print(link.same(link), link.same(None), link.label, link.name)
    try:
        link.missing(link)
    except AttributeError as error:
        print(error)
    try:
        link.fail(link.name)
    except ValueError as error:
        print(error, link.name)
    print(getattr(link, "name"))


def unbound(flag):
    if flag:
        link = Link("bound")
    try:
        return link.show(flag)
    except UnboundLocalError as error:
        return str(error)


def replaced(link: Link):
    seen = link.show(1)
    link = Other()
    return seen, link.show(1, 2)


def steps(link):
    for index in range(2):
        yield link.show(index)
        link = Link("step" + str(index))
    yield link.name


def dead_after_the_call():
    link = Link("weak")
    seen = weakref.ref(link)
    print(link.show(seen() is link), seen() is link)
    link = None
    print(seen(), events[-1])


rebound_by_an_argument()
rebound_by_a_closure()
walk()
itself()
print(unbound(True), unbound(False))
print(replaced(Link("given")), events[-1])
print(list(steps(Link("start"))), events[-3:])
dead_after_the_call()
print(events)

class Holder:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        events.append("gone " + self.name)

    def replace_global(self, *more):
        global shared
        shared = None
        filler = [str(i) * 3 for i in range(200)]
        return self.name + "/" + str(len(filler)) + "/" + str(len(events))


def churn(rounds):
    # Collections run inside the calls; only the local keeps each receiver.
    total = 0
    for index in range(rounds):
        link = Link("x", Holder(str(index)))
        link.after.other = link
        total += len(link.show(index, [index] * 8)[1]) + len(link.next().name)
        other: Link = Link("y")
        total += other.same(link) + other.same(other)
    return total


shared = Holder("shared")
print(shared.replace_global(), shared, events[-1])
shared = Holder("again")
print(shared.replace_global([1], key) if (key := 2) else None, shared, events[-1])
print(churn(3000))
'''

SHAPES = '''
def loaded(link):
    link = link or None
    return link.show(1, 2)


def checked(tree):
    held = Tree(tree)
    return held.size(1) + held.size(2)


def rebinding(link):
    link = link or None
    return link.show((link := None))


def nested(link):
    link = link or None
    return link.show([(link := i) for i in range(3)])


def keyword(link):
    link = link or None
    return link.show(1, key=(link := None))


def cell(link):
    link = link or None
    def drop():
        nonlocal link
        link = None
    return link.show(drop())


class Tree:
    def __init__(self, total):
        self.total = total

    def size(self, extra):
        return self.total + extra


print(checked(1), Tree(2).size(3))
'''


@pytest.mark.integration
def test_receivers_live_as_long_as_in_cpython(tmp_path: Path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "receivers.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "receivers"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for settings in ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                     {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"}):
        ran = subprocess.run([str(binary)], env=dict(os.environ, **settings),
                             capture_output=True, text=True, timeout=120)
        assert ran.returncode == 0, (settings, ran.stderr[-2000:])
        assert ran.stdout == expected.stdout, settings


def test_only_a_call_that_can_rebind_the_name_copies_the_receiver(tmp_path: Path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "shapes.py"
    source.write_text(SHAPES, encoding="utf-8")
    out = tmp_path / "shapes.ll"
    compile_python(str(source), str(out), emit_llvm_only=True, backend="self", ir_scaffold_mode="on")
    text = out.read_text(encoding="utf-8")

    def copies(name):
        body = re.search(r"^define [^\n]*@user_shapes_" + name + r"\(.*?^}", text, re.M | re.S)
        assert body is not None, name
        assert "method." in body.group(), name
        return re.search(r"%method\.\w+\.(?:checked\.|callable\.)?receiver[\w.]* = alloca", body.group()) is not None

    assert [copies(name) for name in ("loaded", "checked")] == [False, False]
    assert [copies(name) for name in ("rebinding", "nested", "keyword", "cell")] == [True] * 4
