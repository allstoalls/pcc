"""A match in all of a str answers as CPython's, with positions and without.

A call that names no position gives the engine the str itself, and the match
then keeps no record of what was searched. The same questions go to a str
subclass, to bytes and to calls with positions, which keep one.
"""

from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = r'''
import re

def outcome(call, *args):
    try:
        found = call(*args)
    except Exception as error:
        return type(error).__name__, str(error)
    if found is None:
        return None
    return found.span(), found.group(), found.groups(), found.pos, found.endpos, found.string == args[0], found.lastindex, found.lastgroup, found.regs, repr(found), found.expand(r"<\g<0>>" if isinstance(args[0], str) else rb"<\g<0>>")

class Text(str):
    pass

texts = ["", "a", "ab12cd", "é12ü", "x" * 40 + "日本 77", "\x00a1", Text("ab12"), Text("é12"), "a" * 300]
patterns = [r"", r"(\w+?)(\d+)", r"(?P<n>\d)(\d)?", r"[^a]", "日", r".{0,3}$", "|".join(f"(k{i})" for i in range(12)) + "|(a)"]
for pattern in patterns:
    one = re.compile(pattern)
    for text in texts:
        for call in (one.match, one.search, one.fullmatch, one.prefixmatch):
            print(outcome(call, text))
            print(outcome(call, text, 1), outcome(call, text, 0, 3), outcome(call, text, -2, 10 ** 30), outcome(call, text, 5, 2))
    print(outcome(one.match, b"a"), outcome(one.search, 5), outcome(one.search, None))
print(outcome(re.compile(rb"(\d)").search, b"a1"), outcome(re.compile(rb"(\d)").search, "a1"), outcome(re.compile(rb"(\d)").search, bytearray(b"a1")))
'''


def test_matches_in_a_whole_string_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "whole.py"
    binary = tmp_path / "whole.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120, encoding="utf-8",
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    assert "bytes pattern" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, encoding="utf-8",
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout.splitlines() == expected.stdout.splitlines()
