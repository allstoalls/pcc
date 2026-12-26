"""isinstance answers again and again from what it learned of the class the first time."""

import subprocess
import sys

PROGRAM = '''
import abc
import collections.abc
import enum


class Base:
    pass


class Child(Base):
    pass


class Other:
    pass


class Text(str):
    pass


class Number(int):
    pass


class Table(dict):
    pass


class Many(Child, Other):
    pass


class Trouble(ValueError):
    pass


class Loose(type):
    def __instancecheck__(cls, value):
        return value == 1 or type.__instancecheck__(cls, value)


class Hooked(metaclass=Loose):
    pass


class Sized(abc.ABC):
    @classmethod
    def __subclasshook__(cls, kind):
        return hasattr(kind, "size")


class HasSize:
    size = 1


class Claims:
    @property
    def __class__(self):
        return Other


class Color(enum.Enum):
    RED = 1


values = [
    None, True, 3, 1 << 80, 2.5, 1j, "s", b"b", bytearray(b"a"), [1], (1,), {1: 2}, {1}, frozenset({1}), Base(), Child(), Other(), Text("t"),
    Number(4), Table(), Many(), Trouble("x"), Hooked(), HasSize(), Color.RED, Base, int, type, len, lambda: 0, iter([]), (i for i in ()), ..., NotImplemented,
    range(3), memoryview(b"m"), Base.__init__,
]
classes = [
    object, type(None), bool, int, float, complex, str, bytes, bytearray, list, tuple, dict, set, frozenset, type, Base, Child, Other, Text, Number, Table,
    Many, Trouble, ValueError, Exception, Hooked, Sized, Color, enum.Enum, collections.abc.Iterable, collections.abc.Hashable, type(...), type(len),
    range, memoryview, (int, str), (Base, (Other, float)), (), int | str, Base | None,
]


def ask():
    return ["".join("1" if isinstance(value, kind) else "0" for kind in classes) for value in values]


first = ask()
for row in first:
    print(row)
print([ask() == first for _ in range(3)])

# A class whose objects claim another one, once the classes are known.
claims = Claims()
print(isinstance(claims, Claims), isinstance(claims, Other), isinstance(claims, Base), ask() == first)

# The MRO of a known class changes.
print(isinstance(Child(), Base), isinstance(Child(), Other))
Child.__bases__ = (Other,)
print(isinstance(Child(), Base), isinstance(Child(), Other), isinstance(Many(), Base))

for call in (lambda: isinstance(1, 1), lambda: isinstance(1, (str, 1)), lambda: isinstance("", (str, 1)), lambda: isinstance(1, [int])):
    try:
        print(call())
    except TypeError as error:
        print("TypeError", error)

nothing = type(None)
print(nothing(), nothing() is None)
for arguments in ((1,), ("X", (), {})):
    try:
        print(nothing(*arguments))
    except TypeError as error:
        print("TypeError", error)
'''


def test_a_known_class_answers_as_the_first_time(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "known.py", tmp_path / "known.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout.splitlines() == expected.stdout.splitlines()
