"""str.format_map(mapping) under strict no-libpython (run-based).

``"...".format_map(mapping)`` on a literal format string is lowered by the
same owned template as ``"...".format(...)`` (``format_lowering.
_maybe_emit_literal_str_format``): the receiver and the mapping are held in
argument roots, each ``{name}`` field is looked up as ``mapping[name]``
(``py_obj_subscript``, CPython's PyObject_GetItem: a missing key raises
KeyError, a dict subclass's ``__missing__`` and any ``__getitem__`` are
honored), formatted with ``py_obj_format`` and concatenated into owned roots,
and the result is published before operand cleanup. The earlier separate
lowering returned an unowned result and never released a temporary mapping,
so ``repr("{a}".format_map({"a": s}))`` failed to compile ("slot-call Call
lacks an immediate owned-result handoff").

That lowering covers a resolvable literal whose fields are all plain
``{name}``. Every other call -- compound names (``{a[0]}``, ``{a.b}``),
positional or automatic fields (CPython's "Format string contains positional
fields"), a template held in a variable, a wrong argument count or keywords
-- reaches the str type's ``format_map`` member (``py_format_runtime.
py_str_format_map_call``), which implements CPython's format string grammar
(https://docs.python.org/3/library/string.html#format-string-syntax).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


def _run_pcc_program(tmp_path: Path, source: str) -> str:
    src = tmp_path / "prog.py"
    src.write_text(source, encoding="utf-8")
    exe = tmp_path / "prog_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    build = subprocess.run(
        [
            "uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", str(src), "-o", str(exe),
        ],
        text=True, capture_output=True, timeout=420, env=env,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    return run.stdout


def test_format_map_native_no_libpython(tmp_path):
    out = _run_pcc_program(
        tmp_path,
        "def main():\n"
        "    print('{name}={val}'.format_map({'name': 'x', 'val': 7}))\n"   # x=7
        "    print('{a}{b}{a}'.format_map({'a': '1', 'b': '2'}))\n"          # 121
        "    print('{n:>5}|'.format_map({'n': 'hi'}))\n"                     # '   hi|'
        "    print('{x:.2f}'.format_map({'x': 3.14159}))\n"                  # 3.14
        "    print('{{}}{name}'.format_map({'name': 'z'}))\n"               # {}z
        "    print('plain'.format_map({}))\n"                                # plain
        "    d = {'k': 'rt', 'v': 42}\n"
        "    print('{k}->{v}'.format_map(d))\n"                             # rt->42
        "main()\n",
    )
    assert out.split("\n")[:7] == [
        "x=7",
        "121",
        "   hi|",
        "3.14",
        "{}z",
        "plain",
        "rt->42",
    ], out


def test_format_map_missing_key_raises_catchable_keyerror(tmp_path):
    # CPython format_map raises KeyError for a missing key; a real dict mapping
    # routes through py_dict_getitem so the KeyError is catchable (not a silent
    # null). The exact str(KeyError) text is an orthogonal exception-repr gap;
    # this asserts only that the typed KeyError propagates and is caught.
    out = _run_pcc_program(
        tmp_path,
        "def main():\n"
        "    try:\n"
        "        print('{miss}'.format_map({'present': 1}))\n"
        "        print('NO-RAISE')\n"
        "    except KeyError:\n"
        "        print('caught KeyError')\n"
        "main()\n",
    )
    assert out.split("\n")[0] == "caught KeyError", out


PROGRAM = '''\
class Default(dict):
    def __missing__(self, key):
        return "<" + key + ">"


class Lookup:
    def __getitem__(self, key):
        if key == "bad":
            raise ValueError("bad key")
        return key.upper()


class Point:
    def __init__(self, x):
        self.x = x


def run(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


def make(value):
    return value


def cases(s: str, d, t: str):
    run("literal dict", lambda: "{a}".format_map({"a": s}))
    run("two fields", lambda: "{name}={val}".format_map({"name": "x", "val": 7}))
    run("repeat", lambda: "{a}{b}{a}".format_map({"a": "1", "b": "2"}))
    run("spec", lambda: "{n:>5}|".format_map({"n": "hi"}))
    run("float spec", lambda: "{x:.2f}".format_map({"x": 3.14159}))
    run("conversion", lambda: "{a!r:>5}".format_map({"a": "x"}))
    run("escape", lambda: "{{}}{name}".format_map({"name": "z"}))
    run("plain", lambda: "plain".format_map({}))
    run("variable", lambda: "{k}->{v}".format_map(d))
    run("temporary", lambda: "{k}".format_map(make({"k": s})))
    run("missing", lambda: "{miss}".format_map({"present": 1}))
    run("missing var", lambda: "{zzz}".format_map(d))
    run("__missing__", lambda: "{a}/{b}".format_map(Default(a="A")))
    run("__getitem__", lambda: "{a}-{b}".format_map(Lookup()))
    run("raising", lambda: "{a}{bad}".format_map(Lookup()))
    run("not mapping", lambda: "{a}".format_map(5))
    run("index", lambda: "{a[0]}{a[1]}".format_map({"a": [s, 2]}))
    run("key", lambda: "{a[k]}|{a[v]:>4}".format_map({"a": d}))
    run("attribute", lambda: "{p.x!r}".format_map({"p": Point(s)}))
    run("positional", lambda: "{0}".format_map({"0": 1}))
    run("automatic", lambda: "{}".format_map({}))
    run("template", lambda: t.format_map(d))
    run("template missing", lambda: t.format_map({"k": 1}))
    run("no argument", lambda: "{a}".format_map())
    run("two arguments", lambda: "{a}".format_map(d, d))
    run("keywords", lambda: "{a}".format_map({}, a=1))
    run("unbound", lambda: str.format_map("{k}", d))
    run("bound", lambda: getattr(t, "format_map")(d))


cases("sv", {"k": "rt", "v": 42}, "{k}={v!r:<4}|")
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_format_map_mappings_match_cpython(tmp_path):
    """Literal, variable, temporary, __missing__ and __getitem__ mappings;
    compound and positional fields, variable templates and argument errors
    through the str member."""
    source = tmp_path / "format_map_mappings.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "temporary 'sv'" in expected
    assert _run_pcc(source, tmp_path) == expected
