"""Truth tests that ask a str about a literal decide as CPython's do.

``x == "("``, ``x != ""`` and ``x.startswith("br ")`` are compared in place
when ``x`` is an exact str in a local name; everything else -- a subclass, a
number, an object with its own ``__eq__`` or ``startswith`` -- answers itself,
once, and may raise or give an object that is no bool.
"""

from __future__ import annotations

import contextlib
import io
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python

LITERALS = ["", "a", "ab", "abc", "abcd", "abcde", "abcdef", "abcdefg", "abcdefgh", "abcdefghi", "abcdefghijklmnop", "abcdefghijklmnopq",
            "é", "日本", "a\0b", "\0", "\U0001f600x", " = phi "]

HEAD = '''
class Text(str):
    def __eq__(self, other):
        print("Text.__eq__", str.__str__(self), other)
        return str.__eq__(self, other)
    def __ne__(self, other):
        print("Text.__ne__")
        return str.__ne__(self, other)
    __hash__ = str.__hash__
    def startswith(self, prefix, *more):
        print("Text.startswith", prefix)
        return Truth(str.startswith(self, prefix))


class Truth:
    def __init__(self, value):
        self.value = value
    def __bool__(self):
        print("asked", self.value)
        if self.value is None:
            raise ValueError("no truth")
        return self.value


class Odd:
    def __init__(self, answer):
        self.answer = answer
    def __eq__(self, other):
        print("Odd.__eq__", other)
        return self.answer
    def __ne__(self, other):
        return [] if self.answer else [1]
    def startswith(self, prefix):
        if self.answer == 3:
            raise KeyError(prefix)
        return self.answer
    def endswith(self, suffix):
        return Truth(None)
    def __contains__(self, item):
        print("Odd.__contains__", item)
        return self.answer


def contained(ask, value):
    """The error of ``in`` comes after what was asked before it."""
    if isinstance(value, (str, Odd)):
        attempt(ask, value)
    elif value is not None:
        attempt(ask, [value, "ab", ""])


def attempt(ask, value):
    try:
        print(ask.__name__, ask(value))
    except Exception as error:
        print(ask.__name__, type(error).__name__, error)
'''

BODY = '''

def ask_NUMBER(x):
    seen = []
    if x == LITERAL:
        seen.append("==")
    if x != LITERAL:
        seen.append("!=")
    if LITERAL == x and not x == "zz":
        seen.append("and not")
    while x != LITERAL:
        seen.append("while")
        break
    seen.append("yes" if x == LITERAL else "no")
    seen.append([y for y in (1, 2) if x == LITERAL or y == 2])
    kept = x == LITERAL
    seen.append(kept)
    if LITERAL in x:
        seen.append("in")
    if x not in LITERAL and LITERAL not in x:
        seen.append("not in")
    seen.append(x in LITERAL)
    seen.append(bool(x != LITERAL))
    return seen


def among_NUMBER(x):
    if x in LITERAL and not (x not in LITERAL):
        return "in"
    return "not in"


def starts_NUMBER(x):
    seen = []
    if x.startswith(LITERAL) or x.endswith(LITERAL):
        seen.append("some")
    if x.startswith(LITERAL) and x.endswith(LITERAL):
        seen.append("both")
    if not x.startswith(LITERAL):
        seen.append("not")
    seen.append("yes" if x.endswith(LITERAL) else "no")
    kept = x.startswith(LITERAL)
    if kept:
        seen.append("kept")
    return seen


def typed_NUMBER(x: str) -> int:
    count = 0
    if x == LITERAL:
        count += 1
    if x.startswith(LITERAL):
        count += 10
    if x.endswith(LITERAL) and x != LITERAL:
        count += 100
    return count
'''

TAIL = '''

VALUES = [VALUES_HERE, 5, 2 ** 70, None, True, 1.5, b"ab", ("a",), Truth(True)]
for number in range(COUNT):
    for value in VALUES:
        contained(ASK[number], value)
        attempt(AMONG[number], value)
        attempt(STARTS[number], value)
        if isinstance(value, str):
            attempt(TYPED[number], value)
    for value in ("", "ab", "abcdefgh", "abcdefghijklmnop"):
        attempt(ASK[number], Text(value))
        attempt(STARTS[number], Text(value))
        attempt(TYPED[number], Text(value))
    for answer in (True, False, None, 0, 3, "", "x"):
        attempt(ASK[number], Odd(answer))
        attempt(STARTS[number], Odd(answer))


def rebinds(x):
    """The name changes in the other operands."""
    count = 0
    if x == "a" or (x := "b") == "b" and x == "b" or x == "c":
        count += 1
    if x == "b":
        count += 10
    del x
    try:
        if x == "b":
            count += 100
    except UnboundLocalError as error:
        print(error)
    return count


print(rebinds("a"), rebinds("q"))


def outer(x):
    def inner():
        nonlocal x
        x = x + "c"
        return x == "abc"
    first = x == "ab"
    return first, inner(), x == "abc", x.startswith("abc")


def gives(x):
    while not x.startswith("aaa"):
        yield x == "a", x == "aa"
        x = x + "a"
    yield x.endswith("a")


print(outer("ab"), list(gives("")))
'''


def program(literals):
    parts = [HEAD]
    for number, literal in enumerate(literals):
        parts.append(BODY.replace("NUMBER", str(number)).replace("LITERAL", repr(literal)))
    count = len(literals)
    values = ", ".join(repr(value) for value in dict.fromkeys(
        [text + more for text in literals for more in ("", "x")] + ["x" + text for text in literals] + [text[:-1] + "z" for text in literals if text]
        + ["b" + text[1:] for text in literals if len(text) > 1]))
    names = lambda stem: "[" + ", ".join(f"{stem}_{number}" for number in range(count)) + "]"
    return "".join(parts) + f"\n\nASK, AMONG, STARTS, TYPED = {names('ask')}, {names('among')}, {names('starts')}, {names('typed')}\n" + TAIL.replace(
        "COUNT", str(count)).replace("VALUES_HERE", values)


@pytest.mark.parametrize("part", range(3))
def test_text_tests_decide_as_cpython(tmp_path, pcc_runtime_archive, part):
    text = program(LITERALS[part::3])
    source, binary = tmp_path / "text_tests.py", tmp_path / "text_tests"
    source.write_text(text, encoding="utf-8")
    expected = io.StringIO()
    with contextlib.redirect_stdout(expected):
        exec(compile(text, str(source), "exec"), {"__name__": "__main__"})  # noqa: S102
    compile_python(str(source), str(binary), runtime_archive=pcc_runtime_archive)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.splitlines() == expected.getvalue().splitlines()
