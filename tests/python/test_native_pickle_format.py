"""pcc's pickle writes and reads CPython's bytes, on the host and natively."""
from __future__ import annotations

import collections
import datetime
import decimal
import enum
import fractions
import functools
import operator
import os
from pathlib import Path
import pickle
import subprocess
import sys

import pytest

from pcc.stdlib import pickle as owned
from pcc.stdlib._pcc_reduce import object_reduce

PROGRAM = Path(__file__).with_name("pickle_format_program.py")
PROTOCOLS = range(pickle.HIGHEST_PROTOCOL + 1)


class Point:
    def __init__(self, x=1):
        self.x = x


class Slots:
    __slots__ = ("a", "b")

    def __init__(self, a):
        self.a = a


class SlotsAndDict(Slots):
    pass


class Number(int):
    pass


class Text(str):
    pass


class Pair(tuple):
    pass


class Items(list):
    pass


class Table(dict):
    pass


class Unique(set):
    pass


class Data(bytes):
    pass


class Buffer(bytearray):
    pass


class Keywords:
    def __new__(cls, *args, **kwargs):
        return object.__new__(cls)

    def __getnewargs_ex__(self):
        return (1,), {"k": 2}


class Failure(Exception):
    pass


class Color(enum.Enum):
    RED = 1


def function():
    pass


def with_attribute(value):
    value.extra = 5
    return value


def values():
    """New objects each time: reading an exception's __dict__ changes its reduction."""
    recursive = ([],)
    recursive[0].append(recursive)
    return {
        "point": Point([1]), "slots": Slots(4), "slots and dict": with_attribute(SlotsAndDict(4)),
        "int": with_attribute(Number(4)), "str": Text("q"), "tuple": Pair((1, 2)), "list": Items([1, 2]),
        "dict": Table(a=1), "set": Unique([1]), "bytes": Data(b"z"), "bytearray": Buffer(b"k"),
        "keywords": Keywords(), "object": object(), "exception": with_attribute(Failure("a", 1)),
        "os error": OSError(2, "no", "name"), "two names": OSError(2, "no", "name", None, "other"),
        "import error": ImportError("a", name="n"), "attribute error": AttributeError("z", name="q"),
        "range": range(1, 9, 2), "slice": slice(1, None, 2), "builtin": len, "builtin method": [1].append,
        "surrogate": "\ud800\xe9\n\\", "long": -(2**2100), "large": b"y" * 70000, "large text": "s" * 70000,
        "batches": [1] * 2500, "recursive": recursive, "nan": [float("inf"), 1.5j], "enum": Color.RED, "class": Color,
        "function": function, "ordered": collections.OrderedDict(a=1), "deque": collections.deque([1, 2], 3),
        "default": collections.defaultdict(list, {1: [2]}), "date": datetime.datetime(2020, 1, 2),
        "decimal": decimal.Decimal("1.5"), "fraction": fractions.Fraction(1, 3), "getter": operator.itemgetter(1),
        "partial": functools.partial(function, 1, k=2), "alias": list[int], "generator": (x for x in ()),
    }


def outcome(action):
    try:
        return action()
    except Exception as error:
        return type(error).__name__, str(error), getattr(error, "__notes__", None)


@pytest.mark.parametrize("name", list(values()))
def test_bytes_match_cpython(name):
    value = values()[name]
    for protocol in PROTOCOLS:
        expected = outcome(lambda: pickle._dumps(value, protocol))
        assert outcome(lambda: owned.dumps(value, protocol)) == expected
        if isinstance(expected, bytes):
            again = pickle.dumps(pickle.loads(expected), protocol)
            assert pickle.dumps(owned.loads(expected), protocol) == again


@pytest.mark.parametrize("name", [
    "point", "slots", "slots and dict", "int", "str", "tuple", "list", "dict", "set", "bytes", "bytearray",
    "keywords", "object", "exception", "os error", "two names", "import error", "attribute error", "range",
    "slice", "builtin", "builtin method", "generator",
])
def test_object_reduction_matches_cpython(name):
    def items(reduced):
        if not isinstance(reduced, tuple):
            return reduced
        return tuple(list(part) if hasattr(part, "__next__") else part for part in reduced)

    for protocol in PROTOCOLS:
        expected = outcome(lambda: items(values()[name].__reduce_ex__(protocol)))
        assert outcome(lambda: items(object_reduce(values()[name], protocol))) == expected


def test_old_string_opcodes():
    for data in (b"S'a\\x41\\101\\n\\'\\q'\np0\n.", b"S\"b\"\n.", b"U\x03abc.", b"T\x02\0\0\0hi.", b"S'open\n."):
        assert outcome(lambda: owned.loads(data, encoding="latin1")) == outcome(
            lambda: pickle._loads(data, encoding="latin1"))
        assert outcome(lambda: owned.loads(data, encoding="bytes")) == outcome(
            lambda: pickle._loads(data, encoding="bytes"))


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
