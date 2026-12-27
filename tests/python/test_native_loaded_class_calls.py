"""Classes called through what names them: a module, another class or an instance."""
from __future__ import annotations

import subprocess
import sys

from pcc.frontends.python.pipeline import compile_python

SHAPES = """
class Point:
    def __init__(self, x, y=0, *rest, tone="plain"):
        self.x, self.y, self.rest, self.tone = x, y, rest, tone

    def __repr__(self):
        return f"{type(self).__name__}({self.x}, {self.y}, {self.rest}, {self.tone})"


class Bare:
    pass


class Counted:
    made = 0

    def __new__(cls, *values):
        cls.made += 1
        return super().__new__(cls)

    def __init__(self, first):
        if first is None:
            raise ValueError("no first")
        self.first = first


class Meta(type):
    def __call__(cls, *values):
        return ("meta", cls.__name__, values)


class Odd(metaclass=Meta):
    pass


class Number(int):
    pass


class Holder:
    Inner = Point
    kind = int

    def make(self, value):
        return self.Inner(value), self.kind("7") + 1, type(self).Inner(value, value)
"""
MAIN = """
import shapes
from shapes import Holder


def said(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


for turn in range(3):
    print(shapes.Point(turn), shapes.Point(turn, 1), shapes.Point(turn, 1, 2, 3), shapes.Point(turn, tone="loud"))
    print(type(shapes.Bare()).__name__, shapes.Counted(turn).first, shapes.Counted.made, shapes.Odd(1, turn), shapes.Number("12") + turn)
    print(Holder().make(turn), Holder.Inner(5, 6))
    print(said(lambda: shapes.Point()), said(lambda: shapes.Counted(None)), said(lambda: shapes.Counted(1, 2)))
shapes.Point = lambda x: ("replaced", x)
print(shapes.Point(4), Holder.Inner(4))
"""


def test_the_classes_make_what_those_of_cpython_make(tmp_path):
    (tmp_path / "shapes.py").write_text(SHAPES, "utf-8")
    source = tmp_path / "program.py"
    source.write_text(MAIN, "utf-8")
    compile_python(str(source), str(tmp_path / "program"), backend="self")
    ours = subprocess.run([str(tmp_path / "program")], capture_output=True, text=True, timeout=60)
    theirs = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert (ours.returncode, ours.stdout, ours.stderr) == (0, theirs.stdout, "")
