"""``match`` follows PEP 634 (Python reference 8.6): the forms that are no class pattern.

A guard that fails goes on to the next case with its names bound, ``|`` tries
alternatives, a sequence pattern takes a star and refuses strings, a mapping
pattern keeps the other keys, None and booleans are compared by identity, and
``match a, b:`` looks at a tuple. The program is compiled by pcc, run natively
and compared with CPython.
"""

from __future__ import annotations

import pytest

from pcc.frontends.python import py_parse
from tests.python.test_match_class_patterns import _cpython, _native

PROGRAM = '''from collections import OrderedDict
from dataclasses import dataclass


@dataclass
class P:
    x: int
    y: int


class K:
    red = 3


def show(x, y):
    match x, y:
        case 0, n:
            return ("zero", n)
        case (1, n) if n > 5:
            return ("big", n)
        case 1 | 2, _:
            return "small"
        case [a, *rest], _:
            return ("list", a, rest)
        case {"k": v, **others}, _:
            return ("map", v, others)
        case (P(x=0, y=n) | P(n, 0)), _:
            return ("point", n)
        case str() as s, _:
            return s * 2
        case K.red, _:
            return "red"
        case _ if y == 1:
            return "guard"
    return None


def one(x):
    match x:
        case None:
            return "none"
        case True | False as b:
            return ("bool", b)
        case -1 | 2.5 | "a" "b" | b"q":
            return "literal"
        case 1 + 2j:
            return "complex"
        case []:
            return "empty"
        case [only]:
            return ("one", only)
        case [first, *_, last] if first == last:
            return ("same ends", first)
        case (first, *middle, last):
            return ("ends", first, middle, last)
        case {"a": [p, q], "b": str(t)}:
            return ("nested", p, q, t)
        case {}:
            return "mapping"
        case int(n) if n > 100:
            result = "large"
        case int() | float():
            result = "number"
        case other:
            result = ("other", type(other).__name__)
    return result


def loop(items):
    out = []
    for item in items:
        match item:
            case 0:
                continue
            case n if n == 9:
                break
            case n if n % 2:
                out.append(n)
            case n:
                out.append(-n)
    return out


for args in ((0, 3), (1, 9), (1, 2), (2, 2), ([1, 2, 3], 0), ({"k": 5, "z": 1}, 0), (P(0, 4), 0), (P(5, 0), 0),
             (P(5, 5), 0), ("ab", 0), (3, 0), (7, 1), (7, 7), ([], 0)):
    print(show(*args))
for x in (None, True, False, 1, 0, -1, 2.5, "ab", "a", b"q", 1 + 2j, [], (), [4], (4,), [1, 2, 1], [1, 2, 3, 4], (1, 2),
          {"a": [1, 2], "b": "t"}, {"a": 1}, OrderedDict(), range(3), 101, 7, 8.5, {1}, P(1, 2)):
    print(one(x))
print(loop([1, 2, 0, 3, 4, 9, 5]))
match = [3]
match[0] = 4
print(match)
'''


def test_patterns_agree_with_cpython(tmp_path):
    expected = _cpython(tmp_path, PROGRAM)
    assert "('ends', 1, [2, 3], 4)" in expected
    assert _native(tmp_path, PROGRAM) == expected


@pytest.mark.parametrize("pattern, message", [
    ("*a", "invalid syntax"),
    ("[*a, *b]", "multiple starred names in sequence pattern"),
    ("(*a, 1, *b)", "multiple starred names in sequence pattern"),
])
def test_misplaced_stars_are_refused(pattern, message):
    # CPython's own messages.
    with pytest.raises(py_parse.ParseError, match=message):
        py_parse.parse(f"match x:\n    case {pattern}:\n        pass\n")
