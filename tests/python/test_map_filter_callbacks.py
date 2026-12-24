"""map, filter and the str members they call take one item without a tuple.

One item goes to a function from a root of the iterator's frame, and int,
str, float and bool convert it directly. Every kind of callable, its errors
and the iterator's state after an error must stay CPython's.
"""
import os
import subprocess
import sys

import pytest

PROGRAM = '''import functools
import operator


def show(label, make):
    try:
        print(label, make())
    except Exception as error:
        print(label, type(error).__name__, str(error))


class Text(str):
    def strip(self):
        return "own strip"

    def __str__(self):
        return "own str"


class Number:
    def __init__(self, value):
        self.value = value

    def __int__(self):
        return self.value * 2

    def __float__(self):
        return self.value / 2

    def __bool__(self):
        if self.value < 0:
            raise ValueError("no truth")
        return self.value > 1

    def __str__(self):
        return "Number<" + str(self.value) + ">"

    def __repr__(self):
        return "Number(" + repr(self.value) + ")"


class Half(int):
    pass


class Adder:
    def __init__(self, base):
        self.base = base

    def add(self, value):
        return self.base + value

    def add_default(self, value, extra=100):
        return self.base + value + extra

    @staticmethod
    def negative(value):
        return -value

    @classmethod
    def named(cls, value):
        return cls.__name__ + str(value)

    def __call__(self, value):
        return ("called", self.base, value)


def plain(value):
    return value + 1


def with_default(value, extra=10):
    return value + extra


def gather(*values, **keywords):
    return values, keywords


def two(left, right):
    return left, right


def none():
    return "nothing"


def raising(value):
    if value == 3:
        raise KeyError(value)
    return value


def apply(fn, values):
    return list(map(fn, values))


def keep(fn, values):
    return list(filter(fn, values))


def members(words):
    for name, fn in [
        ("upper", str.upper), ("lower", str.lower), ("capitalize", str.capitalize),
        ("swapcase", str.swapcase), ("title", str.title), ("casefold", str.casefold),
        ("strip", str.strip), ("lstrip", str.lstrip), ("rstrip", str.rstrip),
        ("split", str.split), ("rsplit", str.rsplit), ("splitlines", str.splitlines),
        ("isdigit", str.isdigit), ("isalpha", str.isalpha), ("isspace", str.isspace),
        ("isalnum", str.isalnum), ("isupper", str.isupper), ("islower", str.islower),
        ("isascii", str.isascii), ("isidentifier", str.isidentifier),
        ("isprintable", str.isprintable), ("isnumeric", str.isnumeric),
        ("isdecimal", str.isdecimal), ("istitle", str.istitle),
        ("encode", str.encode), ("len", str.__len__), ("expandtabs", str.expandtabs),
    ]:
        show(name, lambda: apply(fn, words))
        show(name + " filter", lambda: keep(fn, words))
        show(name + " wrong", lambda: apply(fn, ["ok", 5]))
        show(name + " bytes", lambda: apply(fn, [b"x"]))
        show(name + " direct", lambda: fn("  a B\\n"))


def main():
    words = ["  Abc def ", "XYZ", "", "12", "a_b", "line\\nnext\\n", "\\t x\\ty "]
    members(words)
    show("required", lambda: apply(str.partition, words))
    show("subclass", lambda: apply(str.strip, [Text("  t  "), "u "]))
    show("subclass type", lambda: [type(x).__name__ for x in map(str.strip, [Text("t"), "u"])])
    word = "same"
    print("identity", next(map(str.strip, [word])) is word)
    show("strip chars", lambda: str.strip("xxaxx", "x"))
    show("split sep", lambda: (str.split("a,b,c", ","), str.split("a b c", None, 1)))
    show("split keyword", lambda: str.split("a b c", maxsplit=1))
    show("splitlines keep", lambda: str.splitlines("a\\nb\\n", True))
    show("too many", lambda: str.upper("a", "b"))
    show("no receiver", lambda: str.upper())
    show("keyword receiver", lambda: str.upper(self="a"))
    print(str.upper.__name__, str.split.__name__)

    values = [1, 2, 3, 4]
    adder = Adder(7)
    show("plain", lambda: apply(plain, values))
    show("default", lambda: apply(with_default, values))
    show("gather", lambda: apply(gather, values))
    show("two", lambda: apply(two, values))
    show("none", lambda: apply(none, values))
    show("raising", lambda: apply(raising, values))
    show("bound", lambda: apply(adder.add, values))
    show("bound default", lambda: apply(adder.add_default, values))
    show("static", lambda: apply(Adder.negative, values))
    show("static of object", lambda: apply(adder.negative, values))
    show("class method", lambda: apply(Adder.named, values))
    show("instance", lambda: apply(adder, values))
    show("partial", lambda: apply(functools.partial(two, "p"), values))
    show("itemgetter", lambda: apply(operator.itemgetter(0), [(1, 2), "xy", [3]]))
    show("not callable", lambda: apply(5, values))
    show("not callable none", lambda: apply(None, values))
    show("not callable empty", lambda: apply(5, []))
    table = {1: "one", 2: "two"}
    show("get", lambda: apply(table.get, values))
    show("getitem", lambda: apply(table.__getitem__, values))
    show("join", lambda: apply("-".join, ["abc", ["x", "y"], ()]))
    show("len", lambda: apply(len, words))
    show("len error", lambda: apply(len, [1]))
    show("abs", lambda: apply(abs, [-1, 2.5, True]))
    show("ord", lambda: apply(ord, "abc"))
    show("chr", lambda: apply(chr, [97, 98]))
    show("repr", lambda: apply(repr, ["a", 1, None, Number(3)]))
    sink = []
    show("append", lambda: (apply(sink.append, values), sink))

    mixed = [1, 2.75, True, "12", "0", "", None, Number(3), Half(9), 10 ** 30, b"7", " 4 "]
    for fn in (int, str, float, bool, list, tuple, bytes, set, complex, type, object, Number, Text):
        for value in mixed:
            if fn is set and type(value) is str or fn is bytes and value == 10 ** 30:
                continue  # the order of a set; the wording of the overflow
            show(getattr(fn, "__name__", "?"), lambda: [type(x).__name__ if fn is object else x for x in apply(fn, [value])])
    show("int types", lambda: [type(x).__name__ for x in map(int, [True, Half(3), 2.5, "4"])])
    show("str own", lambda: apply(str, [Text("t"), Number(2)]))
    show("str types", lambda: [type(x).__name__ for x in map(str, [Text("t"), "u"])])
    show("int text", lambda: apply(int, "10 20 x 30".split()))
    show("bool error", lambda: apply(bool, [Number(5), Number(-1)]))
    show("filter bool", lambda: keep(bool, [0, 1, "", "a", None, [], [0]]))
    show("filter int", lambda: keep(int, ["0", "1", "2"]))
    show("filter int error", lambda: keep(int, ["0", "x"]))
    show("filter plain", lambda: keep(raising, [0, 1, 2]))
    show("filter raising", lambda: keep(raising, values))
    show("filter truth error", lambda: keep(Number, [5, -1]))
    show("filter bound", lambda: keep(table.get, values))

    # An error leaves the iterator at the next item, and an end stays an end.
    it = map(raising, [2, 3, 4])
    print(next(it))
    show("step", lambda: next(it))
    print(next(it), next(it, "end"), next(it, "end"))
    it = filter(raising, [0, 3, 4])
    show("filter step", lambda: next(it))
    print(next(it), next(it, "end"))

    def stops(value):
        if value == 2:
            raise StopIteration(value)
        return value

    show("stop in callback", lambda: list(map(stops, values)))
    show("pairs", lambda: list(map(two, values, "abcd")))
    show("pairs short", lambda: list(map(two, values, "ab")))
    show("strict one", lambda: list(map(plain, values, strict=True)))
    show("strict short", lambda: list(map(two, values, "ab", strict=True)))
    show("strict long", lambda: list(map(two, "ab", values, strict=True)))

    def broken():
        yield 1
        raise OSError("source")

    show("source error", lambda: list(map(plain, broken())))
    show("source error filter", lambda: list(filter(plain, broken())))
    nested = map(plain, map(plain, filter(plain, iter(values))))
    print(list(nested))

    seen = []

    class Kept:
        def __init__(self, name):
            self.name = name

        def __del__(self):
            seen.append(self.name)

    def drop(value):
        return value.name

    print(apply(drop, [Kept("a"), Kept("b")]), sorted(seen))
    print(keep(drop, [Kept("c")])[0].name, sorted(seen))

    # The callback replaces the only other reference to the function.
    holder = {}

    def once(value):
        holder.clear()
        return value * 2

    holder["fn"] = once
    del once
    print(list(map(holder["fn"], [1, 2])))


main()
'''


@pytest.mark.integration
def test_callbacks_match_python(tmp_path):
    source = tmp_path / "callbacks.py"
    source.write_text(PROGRAM, encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key != "LC_ALL"}
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, env=env, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "callbacks"
    built = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(source), "-o", str(binary)],
        capture_output=True, text=True, env=env, timeout=400,
    )
    assert built.returncode == 0, built.stderr
    actual = subprocess.run([str(binary)], capture_output=True, text=True, env=env, timeout=60)
    assert actual.returncode == 0, actual.stderr
    assert actual.stdout.splitlines() == expected.stdout.splitlines()
