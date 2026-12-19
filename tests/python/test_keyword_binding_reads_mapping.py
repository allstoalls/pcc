"""Keyword binding reads the call's keywords instead of copying them.

`_bind_signature` copied the keywords dict into a fresh `remaining` dict,
deleted each keyword as a formal took it, and reported whatever was left as
unexpected. For a signature without a `**kwargs` formal nothing ever reads
the leftovers, so binding looks each formal up in the call's own mapping and
counts the keywords it took; a count short of the mapping's size is the
same unexpected-keyword error. In `node.kw(i, y=1)` the copy, the deletes and
the copy's deallocation were about a third of each call.

The program checks the outcomes the copy used to decide: duplicate,
unexpected and positional-only keywords, missing arguments, keyword-only
formals, defaults, a `**kwargs` formal (which still receives its own dict),
and that a caller's mapping is never changed by a call. A dataclass default
factory runs application code during binding; one that grows the splatted
mapping must not turn the call's own keywords into an unexpected keyword.
"""

from __future__ import annotations

import subprocess
import sys

import pytest


_PROGRAM = '''\
from dataclasses import dataclass, field


shared = {"a": 1}


def grow():
    shared["late"] = 1
    return []


@dataclass
class D:
    a: int
    items: list = field(default_factory=grow)
    b: int = 2


class Node:
    def kw(self, x, y=0, *, z=5):
        return (x, y, z)

    def pos(self, a, /, b=1):
        return (a, b)

    def var(self, x, **rest):
        rest["seen"] = True
        return (x, sorted(rest.items()))


def plain(a, b=2, *, c=3):
    return (a, b, c)


def make():
    return Node()


def report(label, fn):
    try:
        print(label, fn())
    except TypeError as e:
        print(label, "TypeError", e)


n = make()
mapping = {"y": 7}
extra = {"q": 1}
report("kw", lambda: n.kw(1, y=2))
report("kw-default", lambda: n.kw(1))
report("kw-only", lambda: n.kw(1, z=9))
report("kw-all", lambda: n.kw(x=1, y=2, z=3))
report("kw-splat", lambda: n.kw(1, **mapping))
report("dup", lambda: n.kw(1, x=2))
report("dup-splat", lambda: n.kw(1, **{"x": 2}))
report("unexpected", lambda: n.kw(1, w=2))
report("unexpected-after-match", lambda: n.kw(1, y=2, w=3))
report("missing", lambda: n.kw(y=2))
report("posonly-as-keyword", lambda: n.pos(a=1))
report("posonly", lambda: n.pos(1, b=2))
report("varkw", lambda: n.var(1, y=2, z=3))
report("varkw-splat", lambda: n.var(1, **extra))
report("varkw-dup", lambda: n.var(1, x=2))
report("plain", lambda: plain(1, c=4))
report("plain-splat", lambda: plain(**{"a": 1, "c": 4}))
report("plain-dup", lambda: plain(1, a=1))
report("plain-unexpected", lambda: plain(1, d=1))
report("factory", lambda: D(**shared))
print("shared", sorted(shared))
try:
    D(**shared)
except TypeError:
    print("factory-again TypeError")
print("mappings", mapping, extra)
total = 0
for i in range(1000):
    total += n.kw(i, y=1)[0] + n.kw(i, z=i)[2] + plain(i, b=i)[1]
print("total", total)
'''


@pytest.mark.integration
def test_keyword_binding_semantic_parity(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "keywords.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    reference = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True,
        timeout=60, check=True,
    )
    output = tmp_path / "keywords"
    python_program_compiler(
        str(source), str(output), backend="self",
        runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on",
    )
    actual = subprocess.run([str(output)], capture_output=True, text=True, timeout=60)
    assert (actual.returncode, actual.stderr) == (0, "")
    assert actual.stdout.splitlines() == reference.stdout.splitlines()


def test_str_subclass_keyword_names_keep_identity(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "keyword_names.py"
    source.write_text('''
class Name(str):
    pass

class Options:
    def __init__(self, base, dtype, ndim, mode):
        self.values = (base, dtype, ndim, mode)

def bind(dtype, *, mode):
    return dtype, mode

def keep(**values):
    return next(iter(values))

def main():
    mode = Name("mode")
    options = {"dtype": 7, Name("ndim"): 3, mode: "c"}
    print(Options(1, **options).values)
    print(bind(4, **{mode: "abc"}))
    print(keep(**{mode: 9}) is mode)
    items = [1, 2, 3]
    items.sort(**{Name("reverse"): True})
    print(items)
    print(ImportError("missing", **{Name("name"): "target"}).name)
    try:
        bind(**{Name("unexpected"): 2})
    except TypeError as error:
        print(str(error))
    try:
        bind(0, **{Name("dtype"): 2, mode: "a"})
    except TypeError as error:
        print(str(error))
    try:
        keep(**{7: 9})
    except TypeError as error:
        print(str(error))

main()
''', encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, check=True, timeout=15)
    output = tmp_path / "keyword_names"
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    actual = subprocess.run([str(output)], capture_output=True, timeout=20)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, reference.stderr)
