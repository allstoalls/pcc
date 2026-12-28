"""The methods of builtin types on receivers of unknown type, called with their arguments in slots, with CPython as the oracle."""

from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = r'''
import gc


class Text(str):
    pass


class Data(bytes):
    pass


class Number(int):
    pass


class Index:
    def __init__(self, value):
        self.value = value

    def __index__(self):
        return self.value


def attempt(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def show(name, *results):
    print(name, *[repr(result) for result in results])


def searches(name, r, a, b, c):
    show(name + " search", r.find(a), r.find(a, 1), r.find(a, 1, 3), r.rfind(a), r.count(a), r.count(a, 2), r.startswith(a), r.startswith(a, 2),
         r.startswith((b, a)), r.startswith((b, a), 1, 4), r.startswith(()), r.endswith(b), r.endswith((a, b), 0, 9), r.startswith(a, None, None))
    show(name + " index", attempt(lambda: r.index(a)), attempt(lambda: r.index(c)), attempt(lambda: r.rindex(c, 1)), attempt(lambda: r.index(a, Index(1))))
    show(name + " parts", r.split(a), r.split(a, 1), r.split(), r.split(None, 1), r.split(maxsplit=1), r.split(a, maxsplit=1), r.split(sep=a),
         r.rsplit(a, 1), r.partition(a), r.rpartition(a), r.splitlines(), r.splitlines(True), r.splitlines(keepends=True))
    show(name + " shape", r.center(12), r.center(12, b), r.ljust(11, b), r.rjust(11), r.zfill(12), r.expandtabs(), r.expandtabs(3), r.expandtabs(tabsize=2),
         r.strip(), r.strip(a), r.strip(None), r.lstrip(a), r.rstrip(b))
    show(name + " new", r.replace(a, b), r.replace(a, b, 1), r.replace(a, b, count=1), r.removeprefix(a), r.removesuffix(b), r.upper(), r.lower(),
         r.title(), r.swapcase(), r.capitalize(), a.join([r, b]), r.isalpha(), r.isdigit(), r.islower(), r.isspace())
    for wrong in (lambda: r.find(), lambda: r.find(a, 1, 2, 3), lambda: r.find(1.5), lambda: r.startswith(1), lambda: r.startswith((a, 1)), lambda: r.split(a, 1, 2),
                  lambda: r.split(1), lambda: r.replace(a), lambda: r.replace(1, 2), lambda: r.center(), lambda: r.center("x"), lambda: r.center(9, 1),
                  lambda: r.zfill(1.5), lambda: r.join(5), lambda: r.join([1]), lambda: r.upper(1), lambda: r.find(x=1), lambda: r.expandtabs(size=1),
                  lambda: r.strip(1), lambda: r.partition(1), lambda: r.nothing(1), lambda: r.splitlines(1, 2), lambda: r.removeprefix()):
        print(name, attempt(wrong))


def texts(r, a, b, c):
    searches(type(r).__name__, r, a, b, c)
    show("text", r.encode(), r.encode("ascii"), r.encode("latin-1", "strict"), r.encode(encoding="utf-8"), r.encode(errors="ignore"),
         r.format(1, x=2), r.translate({97: "z"}), r.casefold(), r.isidentifier(), r.isprintable(), attempt(lambda: r.encode("nothing")),
         attempt(lambda: r.encode(1)), attempt(lambda: "{} {}".format(r)), r.format_map({"a": 1}))


def datas(r, a, b, c):
    searches(type(r).__name__, r, a, b, c)
    show("data", r.decode(), r.decode("latin-1"), r.decode("utf-8", "ignore"), r.decode(encoding="ascii"), r.decode(errors="strict"), r.hex(), r.hex("-"), r.hex("-", 2),
         r.hex(sep=":", bytes_per_sep=-2), r.translate(None, a), r.translate(bytes(range(256))), r.translate(None, delete=a), attempt(lambda: r.decode("nothing")),
         attempt(lambda: r.decode(1)), attempt(lambda: r.hex("--")), attempt(lambda: r.hex(1)), r.fromhex("61 62"), r.maketrans(b"a", b"b")[97],
         r.find(98), r.count(98), attempt(lambda: r.find(300)))


def changes(r):
    before = r
    show("append", r.append(65), r, attempt(lambda: r.append(256)), attempt(lambda: r.append("x")), attempt(lambda: r.append()), attempt(lambda: r.append(1, 2)),
         r.append(Index(66)), r.append(True), r)
    show("pop", r.pop(), r.pop(0), r.pop(-1), r.pop(Index(0)), attempt(lambda: r.pop(99)), attempt(lambda: r.pop("x")), attempt(lambda: r.pop(1, 2)), r)
    show("extend", r.extend(b"xyz"), r.extend([1, 2]), r.extend(iter((3, 4))), r.extend(r), attempt(lambda: r.extend([1, 300])), attempt(lambda: r.extend(5)), r)
    show("insert", r.insert(0, 7), r.insert(-1, 8), r.insert(99, 9), attempt(lambda: r.insert(0)), attempt(lambda: r.insert(0, 999)), r)
    show("reverse", r.reverse(), r, r.remove(7), attempt(lambda: r.remove(77)), r.copy(), r.copy() is r, attempt(lambda: r.reverse(1)))
    append, pop, find = r.append, r.pop, r.find
    show("bound", append(1), pop(), find(b"y"), append.__name__, append.__self__ is r, attempt(lambda: append()))
    show("clear", r.clear(), r, attempt(lambda: r.pop()), before is r)
    with memoryview(r) as view:
        show("exported", len(view))
    r.extend(b"abc")
    view = memoryview(r)
    show("kept", attempt(lambda: r.append(1)), attempt(lambda: r.pop()), bytes(r))
    view.release()
    show("released", r.append(1), bytes(r))


def numbers(i, f, z):
    show("int", i.bit_length(), i.bit_count(), i.to_bytes(4, "big"), i.to_bytes(4, "little"), i.to_bytes(4), i.to_bytes(length=9, byteorder="little", signed=True),
         i.as_integer_ratio(), i.conjugate(), i.is_integer(), i.__add__(1), i.__pow__(2, 7), i.__eq__(i), i.__round__(-1), i.__format__("x"),
         attempt(lambda: i.to_bytes(0, "big")), attempt(lambda: i.to_bytes(4, "middle")), attempt(lambda: i.to_bytes(4, 5)), attempt(lambda: i.to_bytes(4, "big", True)),
         attempt(lambda: i.to_bytes(-1, "big")), attempt(lambda: i.bit_length(1)), attempt(lambda: i.to_bytes("x")), attempt(lambda: i.to_bytes(4, "big", nothing=1)))
    show("float", f.is_integer(), f.hex(), f.as_integer_ratio(), f.conjugate(), f.__add__(1), f.__round__(1), attempt(lambda: f.hex(1)), f.fromhex("0x1p3"))
    show("complex", z.conjugate(), z.__add__(1), z.__abs__(), attempt(lambda: z.conjugate(1)))


def views(v):
    show("view", v.tobytes(), v.tobytes("C"), v.tolist(), v.hex(), v.hex(":"), v.hex(sep="-", bytes_per_sep=2), v.cast("b").tolist(), v.cast("B", [2, 3]).shape,
         v.count(98), v.index(98), attempt(lambda: v.index(98, 3)), v.toreadonly().readonly, attempt(lambda: v.tobytes(1, 2)), attempt(lambda: v.cast()), v.__len__(),
         v.__getitem__(1))
    v.__setitem__(0, 120)
    show("view after", v.tolist(), v.release(), attempt(lambda: v.tolist()))


def words():
    total = 0
    for value in (0, 1, -1, 127, 128, -128, -129, 255, 256, 65535, -32768, 2 ** 31 - 1, 2 ** 31, -2 ** 31, 2 ** 32 - 1, 2 ** 61, 2 ** 62 - 1, 2 ** 62, -2 ** 62, -2 ** 62 - 1,
                  2 ** 63 - 1, 2 ** 63, -2 ** 63, 2 ** 64 - 1, -2 ** 64, 2 ** 70 + 5):
        for length in range(0, 12):
            for order in ("big", "little"):
                for signed in (False, True):
                    made = attempt(lambda: value.to_bytes(length, order, signed=signed))
                    if isinstance(made, bytes):
                        back = int.from_bytes(made, order, signed=signed)
                        assert back == value, (value, length, order, signed, made, back)
                        assert value.to_bytes(Index(length), order, signed=1 if signed else 0) == made
                        made = made.hex()
                    total = (total * 31 + sum(ord(letter) for letter in made)) % 1000000007
    for length in range(0, 11):
        for first in (0, 1, 127, 128, 255):
            row = bytes([(first + 37 * at) % 256 for at in range(length)])
            for order in ("big", "little"):
                for signed in (False, True):
                    read = int.from_bytes(row, order, signed=signed)
                    assert read == int.from_bytes(bytearray(row), order, signed=signed) == int.from_bytes(list(row), order, signed=signed), (row, order, signed)
                    total = (total * 31 + read) % 1000000007
    show("words", total)


def repeats(values):
    for value in values:
        before = [value * count for count in (-1, 0, 1, 2, 3, 7, 40)]
        after = [count * value for count in (-1, 0, 1, 2, 3, 7, 40)]
        assert before == after, value
        show("repeat", type(value).__name__, before[:5], len(before[6]), (value * 1) is value, value * True, value * Index(2))
        if type(value) not in (Text, Data):
            show("wrong", attempt(lambda: value * 2 ** 63), attempt(lambda: 2 ** 70 * value), attempt(lambda: value * 1.5))
            if len(value) > 1:
                show("too large", attempt(lambda: len(value * (2 ** 62 - 1)) > 0).split(":")[0], attempt(lambda: value * (2 ** 63 - 1)).split(":")[0])


def main():
    for kind in (str, Text):
        texts(kind("ab,ab\tcab"), "ab", "b", "zz")
        texts(kind("  a b\nab  "), "a", " ", "é")
    for kind in (bytes, bytearray, Data):
        datas(kind(b"ab,ab\tcab"), b"ab", b"b", b"zz")
        datas(kind(b"  a b\nab  "), b"a", b" ", b"q")
    changes(bytearray(b"abcdef"))
    numbers(12345, 2.5, 1 + 2j)
    numbers(Number(77), -0.0, 3j)
    numbers(True, 1e300, complex(1.5))
    views(memoryview(bytearray(b"abcabc")))
    words()
    repeats(["", "x", "ab", "é", "日本", b"", b"x", b"ab\x00", bytearray(b""), bytearray(b"xy"), [], [1], [1, "a"], (), (1,), (1, "b"), Text("ab"), Data(b"ab")])
    # The members keep no reference to what they are given.
    for _ in range(50):
        changes_quietly(bytearray(b"abc"), b"x" * 40)
    print(gc.collect() >= 0)


def changes_quietly(r, item):
    r.extend(item)
    r.append(1)
    return r.find(item), r.startswith(item), r.pop()


main()
'''


@pytest.mark.integration
def test_members_called_with_slots_match_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "member_words.py"
    source.write_text(PROGRAM)
    binary = tmp_path / "member_words"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    got = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert (got.returncode, got.stdout.splitlines(), got.stderr) == (0, expected.stdout.splitlines(), "")
