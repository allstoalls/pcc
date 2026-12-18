"""memoryview() checks its argument; MappingProxyType has dict's read methods.

``memoryview(1)`` raises CPython's TypeError instead of making a view of
nothing. A mappingproxy compares, reverses, merges with ``|``, copies and
prints as CPython's does, and is unhashable when its mapping is. The program
prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = '''\
import types
def t(f):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
for v in (1, "x", None, [1], b"ab", bytearray(b"cd")):
    t(lambda: bytes(memoryview(v)))
m = types.MappingProxyType({"a": 1, "b": 2})
t(lambda: list(reversed(m))); t(lambda: m == {"a": 1, "b": 2}); t(lambda: m == types.MappingProxyType({"a": 1, "b": 2})); t(lambda: m != {})
t(lambda: hash(m)); t(lambda: m | {"c": 3}); t(lambda: {"z": 0} | m); t(lambda: m | types.MappingProxyType({"q": 1}))
t(lambda: str(m)); t(lambda: repr(m)); t(lambda: m.copy()); t(lambda: type(m.copy()).__name__)
t(lambda: (m["a"], len(m), "a" in m, list(m), list(m.items()), m.get("zz", 5)))
'''


def test_memoryview_and_mappingproxy_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "views.py"
    binary = tmp_path / "views.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout
