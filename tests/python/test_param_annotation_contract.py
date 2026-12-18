"""Builtin parameter annotations are contracts in compiled code.

docs/python-howto.md section 1: a parameter annotated with one builtin type
admits an instance of that type or of a subclass, and the body keeps its
exact-type fast paths. A subclass instance runs with full Python semantics:
its class's overrides answer method calls, ``len``, ``==``/``!=``, ``in``,
subscripts and iteration, and a subclass without overrides answers by the
value it holds. Any other value raises TypeError at the call.

Where the body expects the builtin's result, an override's result is
converted: a comparison's to its truth, an int operation's through
``__index__``. ``CONTRACT_CHECK`` shows both; an operation's result that
the body only returns stays the override's own, as in CPython.

``PROGRAM`` prints the same lines under CPython and a pcc build: it passes
only values the annotations admit. ``CONTRACT_CHECK`` runs in the native
build only, because CPython runs those calls unchecked.
"""

import os
import subprocess
import sys

import pytest


PROGRAM = r'''
class Plain(str):
    pass


class Text(str):
    def upper(self):
        return "Text.upper"

    def __len__(self):
        return 99

    def split(self, sep=None, maxsplit=-1):
        return ["Text.split"]

    def startswith(self, prefix, *rest):
        return prefix == "zz"

    def find(self, sub, *rest):
        return 42

    def __eq__(self, other):
        return other == "EQ"

    def __hash__(self):
        return 7

    def __contains__(self, item):
        return item == "IN"

    def __str__(self):
        return "Text.str"

    def __format__(self, spec):
        return "Text.format"

    def splitlines(self, keepends=False):
        return ["Text.lines"]

    def strip(self, chars=None):
        return "Text.strip"

    def ljust(self, width, fill=" "):
        return "Text.ljust"

    def join(self, items):
        return "Text.join"


class Reversed(str):
    def __iter__(self):
        return iter(["it1", "it2"])

    def __getitem__(self, index):
        return "z"

    def __contains__(self, item):
        return item == "q"


def methods(s: str) -> list:
    return [s.upper(), s.split(), s.startswith("zz"), s.startswith("a"), s.find("b"),
            s.splitlines(), s.strip(), s.ljust(9), s.join(["x", "y"]), s.lower()]


def operators(s: str) -> list:
    return [len(s), s == "EQ", s == "abc", s != "EQ", "IN" in s, "b" in s, s + "!", s[0],
            s[1:], s < "b", s * 2, str(s), f"{s}", "%s" % s, "-".join([s, s])]


def keyed(s: str) -> list:
    table = {"abc": 1}
    return [hash(s) == hash("abc"), table.get(s), s in table, sorted({s: 1})]


def walk(s: str) -> list:
    out = []
    for ch in s:
        out.append(ch)
    return [out, [c for c in s]]


def project(s: str, chars: str) -> list:
    return [s[0] == "z", s[1] != "b", s[0] in "xyz", s[1] in chars, s[0] not in chars]


def show(s: str) -> None:
    print(s)


for value in ("abc", Plain("abc"), Text("abc"), Reversed("abc")):
    name = type(value).__name__
    print(name, methods(value))
    print(name, operators(value))
    print(name, keyed(value))
    print(name, walk(value))
    print(name, project(value, "qb"), project("abc", Reversed("qb")))
    show(value)


class Count(int):
    pass


class Shifted(int):
    def __add__(self, other):
        return Shifted(int(self) + 100)

    def __radd__(self, other):
        return 500

    def __lt__(self, other):
        return int(self) > 100

    def __eq__(self, other):
        return other == 42

    def __hash__(self):
        return 1

    def __mul__(self, other):
        return 1000

    def bit_length(self):
        return 77


def arithmetic(x: int) -> list:
    return [x + 1, 1 + x, x - 1, x * 2, x // 2, x % 2, -x, x & 1, x | 8, x ^ 1, x << 2,
            x >> 1, x ** 2, x / 2, abs(x), x.bit_length(), x.bit_count()]


def ordering(x: int, y: int) -> list:
    return [x < 5, x <= 3, x == 3, x != 3, x > y, x >= y, x == y, 3 < x, x == 42]


def as_index(x: int) -> list:
    total = 0
    for i in range(x):
        total += i
    return [total, [10, 20, 30, 40][x], "abcdef"[x], str(x), int(x), float(x)]


def divide(x: int, y: int) -> object:
    try:
        return x // y
    except ZeroDivisionError as error:
        return "ZeroDivisionError " + str(error)


for value in (3, Count(3), Shifted(3), True):
    name = type(value).__name__
    print(name, arithmetic(value))
    print(name, ordering(value, Count(2)))
    print(name, as_index(value), divide(value, Count(0)), divide(value, 2))
print(arithmetic(2 ** 70)[:5], ordering(2 ** 70, 2 ** 71))
'''

CONTRACT_CHECK = r'''
def shout(text: str) -> str:
    return text.upper()


def count(n: int) -> int:
    return n + 1


def first(items: list) -> object:
    return items[0]


def optional(text: str = None) -> object:
    return text


def scale(x: float) -> str:
    return type(x).__name__


class Wordy(int):
    def __mul__(self, other):
        return "Wordy.mul"

    def __lt__(self, other):
        return "Wordy.lt"


def double(x: int) -> object:
    try:
        return x * 2
    except TypeError as error:
        return "TypeError " + str(error)


def below(x: int) -> object:
    return x < 5


def stored(x: int) -> object:
    try:
        y = x * 2
        return y + 1
    except TypeError as error:
        return "TypeError " + str(error)


for call in (lambda: shout(5), lambda: shout(None), lambda: shout(b"x"),
             lambda: count(1.5), lambda: count("1"), lambda: first((1,)),
             lambda: first({1: 2})):
    try:
        call()
        print("no error")
    except TypeError as error:
        print("TypeError", error)
print(optional(), optional("x"), scale(2), count(True), first([7]))
print(double(Wordy(3)), below(Wordy(3)), double(4))
print(stored(Wordy(3)), stored(4))
'''

CONTRACT_EXPECTED = """\
TypeError shout() argument 'text' must be str, not int
TypeError shout() argument 'text' must be str, not NoneType
TypeError shout() argument 'text' must be str, not bytes
TypeError count() argument 'n' must be int, not float
TypeError count() argument 'n' must be int, not str
TypeError first() argument 'items' must be list, not tuple
TypeError first() argument 'items' must be list, not dict
None x float 2 7
Wordy.mul True 8
TypeError 'str' object cannot be interpreted as an integer 9
"""


def _reference_output(tmp_path):
    source = tmp_path / "reference.py"
    source.write_text(PROGRAM, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=20,
    )
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout


def test_param_annotation_contract_cpython_reference(tmp_path):
    assert sys.implementation.name == "cpython", "reference requires real CPython"
    output = _reference_output(tmp_path)
    assert output.startswith("str ['ABC', ['abc'], False, True, 1, ")
    assert "Text [99, True, False, True, True, False, " in output
    assert "Reversed [['it1', 'it2'], ['it1', 'it2']]" in output


@pytest.mark.integration
def test_param_annotation_contract_native(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    expected = _reference_output(tmp_path)
    source = tmp_path / "param_contract.py"
    source.write_text(PROGRAM + CONTRACT_CHECK, encoding="utf-8")
    output = tmp_path / "param-contract"
    python_program_compiler(
        str(source), str(output), backend="self", ir_scaffold_mode="on",
        runtime_archive=str(pcc_runtime_archive),
    )
    result = subprocess.run(
        [str(output)], cwd=tmp_path, capture_output=True, text=True, timeout=20,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0, expected + CONTRACT_EXPECTED, "",
    )
