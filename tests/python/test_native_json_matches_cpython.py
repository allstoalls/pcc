"""json.dumps and json.loads give CPython's results, errors included.

Compiled ``json.dumps(x)`` and ``json.loads(s)`` called a runtime helper
that wrote ``null`` for a value it did not know (a set, an instance, bytes),
left non-ASCII text unescaped, and read ``[1,]`` and ``{} x``; its errors were
a bare ValueError. The names JSONEncoder and JSONDecoder did not exist. The
json package is now CPython 3.15's, and the runtime helpers either produce
the exact result or decline. The package is compared with CPython on the host
over random values, documents and options, and the compiled program, which
also reaches the helpers, over a fixed set.
"""
from __future__ import annotations

import collections
import enum
import json as reference
import random
import subprocess
import sys

import pytest

from tests.python.owned_json import owned_json


class _List(list):
    pass


class _Dict(dict):
    pass


class _Int(int):
    def __repr__(self):
        return "I!"


class _Float(float):
    def __repr__(self):
        return "F!"


class _Str(str):
    def __iter__(self):
        return iter("overridden")


class _Plain:
    pass


class _Number(enum.IntEnum):
    THREE = 3


_ATOMS = (None, True, False, 0, -1, 7, 2**70, 1.5, -0.0, 1e300, float("inf"), float("-inf"), float("nan"),
          "", "a", "\xe9", "\U0001f600", "\ud800", "\"\\/\b\f\n\r\t\x01\x7f",
          _Int(5), _Float(2.5), _Str("s\xe9"), _Number.THREE)
_REFUSED = (_Plain(), {1}, b"x", 1j, object)
_KEYS = ("a", "b", "\xe9", "\n", 1, 2, 1.5, True, False, None, float("nan"), _Int(9), _Float(8.5), _Str("k"), (1,), b"k")
_TOKENS = tuple("[]{},:\"\\ \n\tntfu0123456789abcdef.eE+-NI/") + (
    "null", "true", "false", "NaN", "Infinity", "-Infinity", "\\u00e9", "\\ud83d\\ude00", "\\ud800",
    "\xe9", '"a"', '"a":', "\x01")
_HOOKS = {
    "object_hook": lambda value: ("H", sorted(value)), "object_pairs_hook": tuple, "array_hook": tuple,
    "parse_float": lambda text: "f" + text, "parse_int": lambda text: "i" + text,
    "parse_constant": lambda text: "c" + text, "strict": False,
}
_OPTIONS = {
    "skipkeys": (True, False), "ensure_ascii": (True, False), "allow_nan": (True, False),
    "indent": (None, 0, 1, 2, "\t", "--"), "separators": ((",", ":"), (", ", ": "), ("|", "=")),
    "sort_keys": (True, False), "default": (lambda value: [1, "d"], lambda value: value, repr),
}


def _value(pick, depth=0):
    kind = pick.random()
    if depth > 3 or kind < 0.5:
        return pick.choice(_REFUSED if pick.random() < 0.05 else _ATOMS)
    if kind < 0.72:
        return pick.choice((list, tuple, _List))(_value(pick, depth + 1) for _ in range(pick.randrange(4)))
    keys = _KEYS[:3] if pick.random() < 0.7 else _KEYS
    items = {pick.choice(keys): _value(pick, depth + 1) for _ in range(pick.randrange(4))}
    return pick.choice((dict, _Dict, frozendict, collections.OrderedDict))(items)


def _outcome(function, *args, **options):
    try:
        return repr(function(*args, **options))
    except Exception as error:
        return (type(error).__name__, str(error), getattr(error, "__notes__", None), getattr(error, "pos", None))


def test_encoder_matches_cpython_over_random_values():
    port = owned_json()
    pick = random.Random(20261223)
    for _ in range(4000):
        value = _value(pick)
        options = {name: pick.choice(values) for name, values in _OPTIONS.items() if pick.random() < 0.25}
        assert _outcome(port.dumps, value, **options) == _outcome(reference.dumps, value, **options), (value, options)
        chunks = [_outcome(lambda: list(module.JSONEncoder(**options).iterencode(value))) for module in (port, reference)]
        assert chunks[0] == chunks[1], (value, options)


def test_decoder_matches_cpython_over_random_documents():
    port = owned_json()
    pick = random.Random(20261224)
    for _ in range(8000):
        text = "".join(pick.choice(_TOKENS) for _ in range(pick.randrange(10)))
        if pick.random() < 0.5:
            try:
                characters = list(reference.dumps(_value(pick), default=repr, skipkeys=True))
            except ValueError:
                continue
            for _ in range(pick.randrange(3)):
                characters[pick.randrange(len(characters))] = pick.choice(_TOKENS)
            text = "".join(characters)
        hooks = {name: hook for name, hook in _HOOKS.items() if pick.random() < 0.1}
        assert _outcome(port.loads, text, **hooks) == _outcome(reference.loads, text, **hooks), (text, hooks)
        encoding = pick.choice(("utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-be"))
        data = text.encode(encoding, "surrogatepass")
        assert _outcome(port.loads, data) == _outcome(reference.loads, data), data
        index = pick.randrange(-1, 5)
        assert (_outcome(port.JSONDecoder().raw_decode, text, index)
                == _outcome(reference.JSONDecoder().raw_decode, text, index)), (text, index)


def test_changing_a_list_while_encoding_it():
    port = owned_json()
    for module in (port, reference):
        items = [object()] * 10

        def crossing(value, items=items):
            del items[-1]
            return None

        assert module.dumps(items, default=crossing) == "[null, null, null, null, null]"


_PROGRAM = r'''
import collections, enum, io, json, warnings
from json import JSONDecoder, JSONEncoder, dumps, loads
import json.decoder


class Custom:
    def __init__(self, n):
        self.n = n


class Encoder(JSONEncoder):
    def default(self, o):
        if isinstance(o, Custom):
            return {"custom": o.n}
        return super().default(o)


class Name(str):
    def __iter__(self):
        return iter("overridden")


class Level(enum.IntEnum):
    HIGH = 3


def show(call, *args, **options):
    try:
        print("ok", ascii(call(*args, **options)))
    except (TypeError, ValueError, RecursionError) as error:
        print(type(error).__name__, ascii(str(error)), getattr(error, "__notes__", None))


def one(value):
    return json.dumps(value)


def ordered(value):
    return json.dumps(value, sort_keys=True)


def raw(value):
    return json.dumps(value, ensure_ascii=False)


def parse(text):
    return json.loads(text)


cycle = []
cycle.append(cycle)
deep = []
for _ in range(100):
    deep = [deep]
values = [None, True, 0, -5, 2**60, 2**62, 2**70, 1.5, -0.0, 1e16, float("nan"), [float("inf"), float("-inf")],
          "", "a\"b\\c/\b\f\n\r\t\x00\x1f\x7f", "é", "日本", "\U0001f600", "\ud800", [], {}, (), [[]], [{}], {"k": []},
          {"b": 1, "a": {"d": [1, 2, None], "c": "x"}}, {1: "i", 2.5: "f", True: "t", None: "n"}, {"z": 1, "é": 2, "Z": 3, "zz": 4},
          {str(n * 7 % 50): n for n in range(50)},
          {"banana": {"y": 1, "a": 2}, "Apple": [3, 1, 2], "apple": 2, "A": {}}, {"乙": 2, "甲": 1, "内容": "中文\U0001f600"},
          (1, "t"), Name("nameé"), Level.HIGH, collections.OrderedDict([("y", 1), ("x", 2)]), deep,
          {1}, [1, b"x"], {"a": [Custom(1)]}, Custom(2), {(1, 2): 3}, 1j, cycle, {"a": 1, 2: 3}]
for value in values:
    show(one, value)
    show(ordered, value)
    show(raw, value)
    show(json.dumps, value, ensure_ascii=False, sort_keys=True)
    show(json.dumps, value, indent=2)
    show(json.dumps, value, separators=(",", ":"))
    show(json.dumps, value, allow_nan=False, default=lambda o: "default")
    show(json.dumps, value, cls=Encoder, skipkeys=True)
documents = ["null", " true ", "[]", "[ ]", "{}", "[1, 2.5, -3e2, 1E+2, 0, -0, 0.5]", '{"a": {"b": [null]}, "a": 2}',
             '"\\u00e9\\ud83d\\ude00\\/\\"\\b\\f\\n\\r\\t"', '"\\ud800"', '"é日\U0001f600"', "NaN", "[Infinity, -Infinity]",
             "123456789012345678901234567890", "1e400", "[" * 100 + "]" * 100,
             "", " ", "nul", "[1,]", "[1 2]", "[1", "[", '{"a":1,}', '{"a" 1}', '{"a":}', "{1: 2}", '{"a": 1', "{} x", "01", "-", "1.",
             "+1", '"abc', '"\\x"', '"\\u12"', '"\t"', "[1]]", "\ufeff[]", "'a'", "-NaN", "{\n \"a\": 1,\n \"b\" 2}"]
for text in documents:
    show(parse, text)
    show(json.loads, text, object_pairs_hook=list, parse_int=str, parse_float=repr)
for data in (b'{"a": "\xc3\xa9"}', bytearray(b"[1]"), b"\xef\xbb\xbf[2]", "[3]".encode("utf-16"), "[4]".encode("utf-32-be"), 5, None):
    show(parse, data)
try:
    json.loads("[1,\n 2,\n x]")
except json.JSONDecodeError as error:
    print(type(error).__module__, error.msg, error.pos, error.lineno, error.colno, isinstance(error, ValueError))
print(JSONDecoder().raw_decode('{"a": 1} tail'), JSONDecoder(object_hook=len).decode('[{"a": 1}, {}]'))
print(list(Encoder(indent=1).iterencode({"a": [Custom(1), 2]})))
print(dumps([1, {"a": None}]), loads("[1]"), json.decoder.JSONDecodeError is json.JSONDecodeError)
out = io.StringIO()
json.dump({"b": [1, Custom(3)], "a": "é"}, out, cls=Encoder, sort_keys=True)
json.dump([1, "é"], out)
print(out.getvalue(), json.load(io.StringIO(' {"x": [1.5]} ')))
items = [Custom(0)] * 10
def shrink(o):
    del items[-1]
    return None
print(json.dumps(items, default=shrink))
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    print(json.__version__)
print([(entry.category.__name__, str(entry.message)) for entry in caught])
'''


@pytest.mark.integration
def test_compiled_json_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "json_program.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "json_program"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout.splitlines() == expected.stdout.splitlines()
