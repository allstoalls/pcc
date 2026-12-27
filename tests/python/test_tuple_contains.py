"""``in`` on a tuple answers by equality for every sort of item, as CPython does."""

from __future__ import annotations

import subprocess
import sys

PROGRAM = '''
class Name(str):
    pass


class Loud(str):
    def __eq__(self, other):
        print("asked", str(self), other)
        return str(self) == "yes"

    __hash__ = str.__hash__


class Anything:
    def __eq__(self, other):
        print("equal to", other)
        return True


class Fails:
    def __eq__(self, other):
        raise ValueError("no answer")


def has(items, item):
    try:
        return item in items
    except ValueError as error:
        return str(error)


def lacks(items, item):
    return item not in items


def built(*parts):
    return "".join(parts)


big = 10 ** 30
words = ("alpha", "beta", "", None, "gam" + built("m", "a"), "naïve")
for item in ("alpha", built("al", "pha"), "alphb", "alph", "", built(), "gamma", "naïve", built("na", "ïve"), "naive", None, 0, 1, True, big):
    print(repr(item), has(words, item), lacks(words, item))
numbers = (0, 7, -1, 4611686018427387904, None)
for item in (0, 7, 8, -1, 4611686018427387904, 4611686018427387903, False, True, 0.0, 7.0, 7.5, "7", big):
    print(repr(item), has(numbers, item))
mixed = (1.0, True, 5, "x", big, Name("name"), b"raw", (1, 2))
for item in (1, 5, 5.0, "x", "name", Name("name"), Name("x"), 10 ** 30, b"raw", (1, 2), (1, 3), "raw", 2):
    print(repr(item), has(mixed, item))
print(has((3, "q", Anything(), 4), 3), has((3, "q", Anything(), 4), 4), has((3, "q", Anything(), 4), "z"))
print(has((3, Fails(), "end"), 3), has((3, Fails(), "end"), "end"))
print(has((Loud("no"), Loud("yes")), "other"), has(("no",), Loud("no")), has(("no",), Loud("yes")))
print(has((), "a"), has((), 1), has((None,), None), has((None,), 0), has((None,), ""))
'''


def test_a_tuple_has_what_it_has_in_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "contains.py", tmp_path / "contains.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout == expected.stdout
