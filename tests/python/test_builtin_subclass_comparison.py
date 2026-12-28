"""Comparisons that methods written in Python decline (Language Reference 3.3.1).

A subclass of a builtin type whose method returns NotImplemented leaves the
answer to the other operand, and one that has no method of its own to that of
the builtin type. Each method is asked once. ``!=`` goes by ``__eq__`` only
where the class has ``object``'s ``__ne__``.
"""

from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = r'''
import operator

NAMES = ["__lt__", "__le__", "__eq__", "__ne__", "__gt__", "__ge__"]
SIGNS = {"__lt__": operator.lt, "__le__": operator.le, "__eq__": operator.eq, "__ne__": operator.ne, "__gt__": operator.gt, "__ge__": operator.ge}
seen = []


def said(name, answer):
    def method(self, other):
        seen.append(type(self).__name__ + "." + name)
        return answer
    return method


def make(base, title, names, answer=NotImplemented):
    space = {name: said(name, answer) for name in names}
    if "__eq__" in space:
        space["__hash__"] = base.__hash__
    return type(title, (base,), space)


KINDS = [("Same", []), ("No", NAMES), ("NoEq", ["__eq__"]), ("NoNe", ["__ne__"]), ("NoLt", ["__lt__"]), ("NoGt", ["__gt__", "__ne__"]), ("Yes", NAMES)]
BASES = [(str, "a", "b"), (int, 5, 6), (float, 2.5, 3.5), (tuple, (1, 2), (1, 3)), (list, [1], [1, 2]), (bytes, b"a", b"b"),
         (bytearray, b"a", b"b"), (dict, {1: 2}, {1: 3}), (set, {1}, {1, 2}), (frozenset, {1}, {1, 2})]


class Plain:
    pass


def asked(a, b):
    out = []
    for name in NAMES:
        del seen[:]
        try:
            value = SIGNS[name](a, b)
        except TypeError as error:
            value = str(error)
        first = list(seen)
        del seen[:]
        try:
            if name == "__lt__":
                truth = 1 if a < b else 0
            elif name == "__le__":
                truth = 1 if a <= b else 0
            elif name == "__eq__":
                truth = 1 if a == b else 0
            elif name == "__ne__":
                truth = 1 if a != b else 0
            elif name == "__gt__":
                truth = 1 if a > b else 0
            else:
                truth = 1 if a >= b else 0
        except TypeError as error:
            truth = str(error)
        out.append((name, value, first, truth, list(seen)))
    return out


def show(label, a, b):
    print(label)
    for row in asked(a, b):
        print("   ", *row)


plain = [("Plain", Plain())] + [("P" + title, make(object, "P" + title, names, "yes" if title == "Yes" else NotImplemented)()) for title, names in KINDS[1:]]
plain.append(("PSame", make(object, "PSame", ["__eq__"], True)()))
plain.append(("PNoSuch", make(object, "PNoSuch", ["__eq__"], [])()))
others = [("None", None), ("5", 5), ("'a'", "a"), ("(1, 2)", (1, 2)), ("[1]", [1]), ("b'a'", b"a"), ("2.5", 2.5), ("{1}", {1}), ("5j", 5j), ("5.0", 5.0), ("True", True), ("5 + 0j", 5 + 0j), ("frozenset({1})", frozenset({1})), ("bytearray", bytearray(b"a")), ("memoryview", memoryview(b"a"))]

for base, low, high in BASES:
    made = [(title, make(base, title + base.__name__, names, "yes" if title == "Yes" else NotImplemented)) for title, names in KINDS]
    for title, kind in made:
        for value in (low, high):
            show(f"{base.__name__} {base(low)!r} {title} {value!r}", base(low), kind(value))
            show(f"{title} {value!r} {base.__name__} {base(low)!r}", kind(value), base(low))
        one = kind(low)
        show(f"{base.__name__} {title} itself", one, one)
        for other, second in made:
            show(f"{base.__name__} {title} {other}", one, second(high))
        below = make(kind, "Below" + title, ["__eq__", "__lt__"], NotImplemented)
        show(f"{base.__name__} {title} below", one, below(high))
        show(f"{base.__name__} below {title}", below(high), one)
        for label, value in plain + others:
            show(f"{base.__name__} {title} {label}", one, value)
            show(f"{label} {base.__name__} {title}", value, one)
for label, value in plain:
    for other, second in plain + others:
        show(f"{label} {other}", value, second)
        show(f"{other} {label}", second, value)


class Meta(type):
    __lt__, __le__, __eq__, __ne__, __gt__, __ge__ = [said(name, NotImplemented) for name in NAMES]
    __hash__ = type.__hash__


class MetaEq(type):
    __eq__ = said("__eq__", NotImplemented)
    __hash__ = type.__hash__


One = Meta("One", (), {})
Two = MetaEq("Two", (), {})
for a, b in ((One, One), (One, Two), (Two, One), (Two, Two), (One, int), (int, Two), (Two, 5)):
    show("classes", a, b)
print(sorted([make(str, "Noted", ["__lt__"], NotImplemented)(x) for x in "bca"]), max(make(int, "Less", ["__gt__"], NotImplemented)(3), 4))
print(memoryview(b"a") == make(bytes, "Seen", ["__eq__"], NotImplemented)(b"a"), make(bytes, "Seen", [], NotImplemented)(b"a") == memoryview(b"a"))
'''


def test_declined_comparisons_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "declined.py"
    binary = tmp_path / "declined.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr[-2000:]
    assert len(expected.stdout.splitlines()) > 30000
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout.splitlines() == expected.stdout.splitlines()
