"""``str()`` and ``repr()`` of an instance call its class's method as CPython does.

Language Reference 3.3.1 (``object.__str__``, ``object.__repr__``) and the
special method lookup rule (3.3.12): the method is looked up on the type, not
the instance; ``object.__str__`` falls back to ``__repr__``; a result that
is not a str raises TypeError; ``str``/``repr`` run inside f-strings,
``%`` formatting, ``format``, ``print`` and container reprs.

py_user_str_dispatch and py_user_repr_dispatch answer a native instance from
a per-class selection record: a plain function is called through its vector
entry, a class with no such method answers absence directly, and anything
else (a function whose signature has no vector match, a builtin) keeps the
named protocol. The program covers inheritance, a repr-only class, default
arguments, non-str results, an exception from the method, recursion, a
method installed, replaced and deleted at run time, an instance attribute
that must not be used, a str subclass, an exception subclass, a pending
exception during the call and a dataclass repr.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = '''from dataclasses import dataclass


class Plain:
    def __init__(self, n):
        self.n = n

    def __str__(self):
        return "Plain<" + str(self.n) + ">"

    def __repr__(self):
        return "Plain(" + repr(self.n) + ")"


class Child(Plain):
    pass


class ReprOnly:
    def __repr__(self):
        return "ReprOnly()"


class Defaulted:
    def __str__(self, suffix="!"):
        return "defaulted" + suffix

    def __repr__(self, depth=0):
        return "Defaulted(" + str(depth) + ")"


class Bad:
    def __str__(self):
        return 42

    def __repr__(self):
        return None


class Raising:
    def __str__(self):
        raise ValueError("no text")


class Recursive:
    def __repr__(self):
        return repr(self)


class Late:
    pass


class Tag(str):
    def __str__(self):
        return "tag:" + str.__str__(self)


class MyError(Exception):
    def __str__(self):
        return "my error " + repr(self.args)


@dataclass
class Point:
    x: int
    y: int


def late_str(self):
    return "late"


def show(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, type(error).__name__)


def main() -> None:
    items = [Plain(1), Child(2), ReprOnly(), Defaulted(), Point(3, 4)]
    for item in items:
        print(str(item), repr(item), f"{item}|{item!r}", "%s %r" % (item, item), format(item, ""))
    print([Plain(5), Child(6)], (Plain(7),), {"k": Child(8)})
    print(*items)
    show("bad str", lambda: str(Bad()))
    show("bad repr", lambda: repr(Bad()))
    show("raising", lambda: str(Raising()))
    show("recursive", lambda: repr(Recursive()))
    late = Late()
    plain_text = str(late)
    print(plain_text.startswith("<") and "Late object" in plain_text)
    Late.__str__ = late_str
    print(str(late))
    del Late.__str__
    print(str(late) == plain_text)
    inst = Plain(9)
    inst.__str__ = lambda: "instance attribute"
    print(str(inst))
    Plain.__str__ = lambda self: "replaced " + str(self.n)
    print(str(inst), str(Child(10)))
    print(str(Tag("x")), repr(Tag("y")))
    print(str(MyError(1, 2)))
    try:
        raise ValueError("pending")
    except ValueError:
        print(str(Plain(11)), repr(Child(12)))
    total = 0
    for index in range(1000):
        total += len(str(Point(index, index)))
    print(total)


main()
'''

EXPECTED = '''Plain<1> Plain(1) Plain<1>|Plain(1) Plain<1> Plain(1) Plain<1>
Plain<2> Plain(2) Plain<2>|Plain(2) Plain<2> Plain(2) Plain<2>
ReprOnly() ReprOnly() ReprOnly()|ReprOnly() ReprOnly() ReprOnly() ReprOnly()
defaulted! Defaulted(0) defaulted!|Defaulted(0) defaulted! Defaulted(0) defaulted!
Point(x=3, y=4) Point(x=3, y=4) Point(x=3, y=4)|Point(x=3, y=4) Point(x=3, y=4) Point(x=3, y=4) Point(x=3, y=4)
[Plain(5), Plain(6)] (Plain(7),) {'k': Plain(8)}
Plain<1> Plain<2> ReprOnly() defaulted! Point(x=3, y=4)
bad str TypeError
bad repr TypeError
raising ValueError
recursive RecursionError
True
late
True
Plain<9>
replaced 9 replaced 10
tag:x 'y'
my error (1, 2)
replaced 11 Plain(12)
18780
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "instance_text_dispatch.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_instance_text_dispatch_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "instance_text_dispatch.py"
    binary = tmp_path / "instance_text_dispatch"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
