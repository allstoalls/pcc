"""str.format and str.format_map as members of the str type, run against CPython.

The compiler lowers ``"...".format(...)`` natively only for a literal template
whose fields it can resolve. Every other call -- a template held in a variable
or computed, ``*args``/``**kwargs``, compound field names, nested format
specs, ``str.format(t, ...)``, ``getattr(t, "format")``, a str subclass --
calls the str type's ``format`` / ``format_map`` member
(``py_str_accessors.py_str_member_call`` ->
``py_format_runtime.py_str_format_call``), which implements CPython's format
string grammar over the template's UTF-8 bytes:

- Format String Syntax:
  https://docs.python.org/3/library/string.html#format-string-syntax
  (replacement fields, ``{{``/``}}``, ``arg_name`` with ``.attribute`` and
  ``[element_index]``, ``!r``/``!s``/``!a``, nested ``{}`` in format specs,
  automatic and manual numbering and the error for mixing them).
- str.format and str.format_map:
  https://docs.python.org/3/library/stdtypes.html#str.format

The executed program prints every case's result or exception type and
message; the compiled program must print exactly what CPython prints.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


PROGRAM = '''\
class A:
    real = 7

    def __getitem__(self, key):
        return ("item", key)


class Money:
    def __format__(self, spec):
        return "$" + spec


class Dyn:
    def __getattr__(self, name):
        return name * 2


class Sub(str):
    pass


CASES = [
    ("{}", (1,), {}), ("{0}{1}", (1, 2), {}), ("{}{1}", (1, 2), {}), ("{0}{}", (1, 2), {}),
    ("{", (), {}), ("}", (), {}), ("a{", (), {}), ("{0", (1,), {}), ("{0!}", (1,), {}),
    ("{0!", (1,), {}), ("{0!x}", (1,), {}), ("{0!rr}", (1,), {}), ("{0!r", (1,), {}),
    ("{0!\\u00e9}", (1,), {}), ("{0!r:>5}", ("a",), {}), ("{a.real}", (), {"a": A()}),
    ("{a[x]}", (), {"a": A()}), ("{a[0]}", (), {"a": A()}), ("{a[-1]}", (), {"a": A()}),
    ("{a[]}", (), {"a": A()}), ("{a.}", (), {"a": A()}), ("{a[0}", (), {"a": A()}),
    ("{a[0]x}", (), {"a": A()}), ("{a[}]}", (), {"a": {"}": 1}}), ("{.real}", (A(),), {}),
    ("{[3]}", ([0, 1, 2, 3],), {}), ("{5}", (1,), {}), ("{x}", (), {}), ("{0:{1}}", (3, 5), {}),
    ("{0:{1}{2}}", (3, ">", 5), {}), ("{:{}}", (3, 5), {}), ("{0:{1:{2}}}", (3, 4, 5), {}),
    ("{{}}", (), {}), ("{a{b}", (), {}), ("{0:}", (3,), {}), ("{!r}", ("x",), {}),
    ("{0!a}", ("\\u00e9",), {}), ("{0:d}", ("s",), {}), ("{99999999999999999999}", (), {}),
    ("{0[99999999999999999999]}", ([1],), {}), ("{a!r}", (), {"a": "q"}), ("{0}", (), {}),
    ("\\u00e9{0}\\u00fc", ("\\u00df",), {}), ("{ 0}", (1,), {}), ("{0 }", (1,), {}),
    ("{0.__class__.__name__}", (1,), {}), ("{a[b][c]}", (), {"a": {"b": {"c": 9}}}),
    ("x}}y{{z", (), {}), ("{0:%Y}", (1,), {}), ("{!}", (1,), {}), ("{:}", (1,), {}),
    ("{a}", (), {"a": 1, "b": 2}), ("{0}", (1, 2, 3), {}), ("{0[1][0]}", ([[1], [2]],), {}),
    ("{0.missing}", (A(),), {}), ("{0[x]}", ({"x": 2},), {}), ("{0[5]}", ([1],), {}),
    ("{0!r:{1}}", ("a", 6), {}), ("{:{}}{}", (1, 2, 3), {}), ("{0:{}}", (1, 2), {}),
    ("{m:>4}|{m}", (), {"m": Money()}), ("{d.ab}", (), {"d": Dyn()}),
    ("{self}{0}", ("p",), {"self": "s"}), ("{:,}|{:08.3f}|{!s:^7}", (1234567, 3.14159, None), {}),
]


def run(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


def dynamic(template, args, kwargs):
    return template.format(*args, **kwargs)


def typed(template: str, value):
    return template.format(value, k=value)


def table():
    for template, args, kwargs in CASES:
        run(repr(template), lambda: dynamic(template, args, kwargs))


def receivers(t: str):
    run("typed", lambda: typed(t, 5))
    run("subclass", lambda: Sub(t).format(1, k=2))
    run("unbound", lambda: str.format(t, 1, k=2))
    run("unbound subclass", lambda: str.format(Sub(t), 3, k=4))
    run("getattr", lambda: getattr(t, "format")(5, k=6))
    run("bound", lambda: [t.format][0](7, k=8))
    run("not str", lambda: str.format(1))
    run("computed", lambda: ("{" + "0" + "}").format("c"))
    run("literal compound", lambda: "{0[0]}{0[1]!r}".format(["x", "y"]))
    run("literal attribute", lambda: "{a.real}".format(a=A()))
    run("literal positional", lambda: "{}{}".format(*["p", "q"]))
    run("literal kwargs", lambda: "{k}".format(**{"k": "w"}))
    run("map", lambda: t.format_map({"k": 9}))
    run("map unbound", lambda: str.format_map("{k}", {"k": 0}))


table()
receivers("<{0}:{k}>")
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_str_format_member_matches_cpython(tmp_path: Path):
    source = tmp_path / "str_format_member.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    # The table covers results and every format-string error message.
    assert "'{a[}]}' '1'" in expected
    assert "Max string recursion exceeded" in expected
    assert "typed '<5:5>'" in expected
    assert _run_pcc(source, tmp_path) == expected
