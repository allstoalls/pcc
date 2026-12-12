"""Equality of instances whose classes define no ``__eq__``.

Language Reference 3.3.1 (``object.__eq__``): by default ``__eq__`` uses
``is`` and returns NotImplemented for a false comparison, so ``a == b`` of
two such instances is identity (6.10.1), and ``x in list`` is
``any(x is e or x == e for e in list)`` (6.10.2). The runtime answers that
case from a per-class ``__eq__`` absence cache instead of running the named
binary protocol per element. The cache is retired by the class attribute
epoch: installing ``__eq__`` on a class or a base later, or deleting it, is
seen by the next comparison. A ``str`` subclass keeps ``str.__eq__``, and a
class with its own ``__eq__`` still runs it on either side.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = '''class Plain:
    def __init__(self, n):
        self.n = n


class Child(Plain):
    pass


class WithEq:
    def __init__(self, n):
        self.n = n

    def __eq__(self, other):
        return isinstance(other, WithEq) and self.n == other.n


class Text(str):
    pass


def plain_eq(self, other):
    return isinstance(other, Plain) and self.n == other.n


def main() -> None:
    items = [Plain(i) for i in range(50)]
    probe = Plain(7)
    print("plain-in", probe in items, items[7] in items)
    print("plain-eq", probe == items[7], probe == probe, probe != items[7])
    print("child", Child(1) == Plain(1), Child(1) in items)
    found = 0
    for i in range(20000):
        if probe in items:
            found += 1
    print("scan", found)
    print("witheq", WithEq(3) == WithEq(3), WithEq(3) in [WithEq(1), WithEq(3)])
    print("mixed", Plain(3) == WithEq(3), WithEq(3) == Plain(3))
    print("text", Text("a") == Text("a"), Text("a") in [Text("b"), Text("a")])
    Plain.__eq__ = plain_eq
    print("patched", probe == items[7], probe in items, Child(7) == probe)
    del Plain.__eq__
    print("unpatched", probe == items[7], probe in items, Child(7) == probe)


main()
'''

EXPECTED = '''plain-in False True
plain-eq False True True
child False False
scan 0
witheq True True
mixed False False
text True True
patched True True True
unpatched False False False
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "instance_eq.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_instance_eq_absence_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "instance_eq.py"
    binary = tmp_path / "instance_eq"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ, PATH="/nonexistent")
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
