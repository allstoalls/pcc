"""``==`` of two instances of one class calls its ``__eq__`` as CPython does.

Language Reference 3.3.1 (rich comparison methods) and 6.10.1 (value
comparisons): ``a == b`` calls ``a.__eq__(b)``; on NotImplemented the
reflected ``b.__eq__(a)`` (a proper subclass operand that overrides
``__eq__`` goes first); when both return NotImplemented, identity decides.
The result's truth is taken with ``__bool__``, and an exception propagates.

py_user_eq_dispatch answers two native instances of one class whose
``__eq__`` is a plain function from a per-class selection record, calling
the function through its vector entry instead of the named binary protocol.
The program records every call so the order, the reflected call and the
identity fallback are compared with CPython, together with mixed classes,
a subclass with priority, ``__bool__`` on the result, an exception from
``__eq__`` (also inside ``in``), and list equality.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = '''calls = []


class P:
    def __init__(self, tag, answer):
        self.tag = tag
        self.answer = answer

    def __eq__(self, other):
        calls.append(self.tag + "==" + other.tag)
        return self.answer


class Q(P):
    def __eq__(self, other):
        calls.append("Q:" + self.tag + "==" + other.tag)
        return NotImplemented


class Truthy:
    def __init__(self, v):
        self.v = v

    def __bool__(self):
        calls.append("bool")
        return self.v == 1


class Boom(Exception):
    pass


class Raises:
    def __eq__(self, other):
        raise Boom("eq")


def check(label, a, b):
    del calls[:]
    try:
        r = bool(a == b)
        print(label, r, calls)
    except Boom as exc:
        print(label, "Boom", exc, calls)


def main() -> None:
    a = P("a", NotImplemented)
    b = P("b", NotImplemented)
    check("both NI distinct", a, b)
    check("both NI same", a, a)
    c = P("c", True)
    d = P("d", False)
    check("true", c, d)
    check("false", d, c)
    check("NI then reflected", a, c)
    check("truthy obj", P("e", Truthy(1)), P("f", 0))
    check("falsy obj", P("g", Truthy(0)), P("h", 0))
    check("non-bool result", P("i", "yes"), P("j", 0))
    check("subclass reflected first", c, Q("q", 0))
    check("raises", Raises(), Raises())
    r = Raises()
    try:
        print("in list", r in [1, r])
    except Boom:
        print("in list Boom")
    print("list eq", [c] == [P("k", True)], calls)
    print("ne", c != d)


main()
'''

EXPECTED = '''both NI distinct False ['a==b', 'b==a']
both NI same True ['a==a', 'a==a']
true True ['c==d']
false False ['d==c']
NI then reflected True ['a==c', 'c==a']
truthy obj True ['e==f', 'bool']
falsy obj False ['g==h', 'bool']
non-bool result True ['i==j']
subclass reflected first True ['Q:q==c', 'c==q']
raises Boom eq []
in list Boom
list eq True ['c==k']
ne False
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "instance_eq_function_dispatch.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_instance_eq_function_dispatch_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "instance_eq_function_dispatch.py"
    binary = tmp_path / "instance_eq_function_dispatch"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
