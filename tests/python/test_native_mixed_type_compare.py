"""A number compared with None, a str or a container, both types known.

``==`` is False and an order raises CPython's TypeError when the comparison
runs. ``number < "a"`` did not compile ("cannot coerce StrType to int"), and
``number > None`` compared machine words.
"""
from __future__ import annotations

import subprocess
import sys

_SOURCE = '''\
def show(name, call):
    try:
        print(name, call())
    except TypeError as error:
        print(name, error)


def scalar_order(number: int, real: float, flag: bool):
    show("int str", lambda: number < "a")
    try:
        print(number < "a")
    except TypeError as error:
        print(error)
    try:
        print("a" >= number)
    except TypeError as error:
        print(error)
    try:
        print(real > [1])
    except TypeError as error:
        print(error)
    try:
        print((1, 2) <= flag)
    except TypeError as error:
        print(error)
    try:
        print(number > None)
    except TypeError as error:
        print(error)
    try:
        print({} < real)
    except TypeError as error:
        print(error)
    try:
        print(b"x" < 3)
    except TypeError as error:
        print(error)
    try:
        print(1 < 2 < "z")
    except TypeError as error:
        print(error)
    print(number == "a", number != "a", real == [1], (1,) == flag, None == number, number != None, b"a" == 97, {} != real)


scalar_order(5, 2.5, True)
for left in (1, 2.0, False):
    for right in ("s", [1], (1,), {1: 2}, {1}, b"b", None):
        for test in (lambda: left < right, lambda: right >= left, lambda: left == right):
            try:
                print(test())
            except TypeError as error:
                print(error)
'''


def test_mixed_type_comparisons_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "mixed_compare.py"
    binary = tmp_path / "mixed_compare.out"
    source.write_text(_SOURCE, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, "")
