"""hashlib constructors take CPython's usedforsecurity keyword.

``hashlib.md5(b"x", usedforsecurity=False)`` and ``hashlib.new(name, data,
usedforsecurity=False)`` hash as without the keyword; NumPy's code
generators call them so. The program prints the same in CPython and
compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = '''\
import hashlib
for name in ("md5", "sha1", "sha224", "sha256"):
    h = hashlib.new(name, b"abc", usedforsecurity=False)
    same = getattr(hashlib, name)(b"abc", usedforsecurity=False).hexdigest() == h.hexdigest()
    print(name, h.hexdigest(), same, hashlib.new(name).hexdigest() == getattr(hashlib, name)().hexdigest())
print(hashlib.md5(usedforsecurity=False).hexdigest(), hashlib.sha256(b"").hexdigest())
print(hashlib.md5(data=b"x").hexdigest(), hashlib.sha1(b"x", usedforsecurity=True).hexdigest())
h = hashlib.md5(b"a", usedforsecurity=False); h.update(b"bc"); print(h.hexdigest() == hashlib.md5(b"abc").hexdigest())
'''


def test_hashlib_keywords_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "hashlib_keywords.py"
    binary = tmp_path / "hashlib_keywords.out"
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
