"""from os.path import join and the other os.path functions as values.

``from os.path import join, basename as bn`` binds the functions that
``os.path.join`` calls, at module level, in functions and as arguments;
``from os import path`` and ``import os.path as x`` bind the os.path module.
Each program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'import_from': '''\
from os.path import join
print(join("a", "b"))
''',
    'import_from_aliases': '''\
from os.path import join, basename as bn, dirname
import os
print(join("a", "b"), bn("x/y"), dirname("x/y"), os.path.join("q", "r"))
def f(*a): return join(*a)
print(f("a", "b"), list(map(bn, ["a/b"])))
''',
    'path_attribute_values': '''\
import os, os.path
f = os.path.basename
print(f("a/b"), list(map(os.path.dirname, ["a/b", "c"])))
j = os.path.join
print(j("a", "b", "c"), sorted(["b/a", "a/b"], key=os.path.basename))
g = os.getcwd
print(g() == os.getcwd())
print(os.path.join(*["x", "y"]), os.path.join(*(p for p in ("x", "y"))))
''',
    'import_module_alias': '''\
import os.path as osp
print(osp.join("a", "b"))
def f():
    import os.path as local
    value = local
    return value.join("a", "b"), local.basename("c/d")
class A:
    import os.path as member
print(f(), A.member.dirname("e/f"))
''',
    'os_import_from': '''\
from os import getcwd, listdir, path, sep, environ
print(getcwd() == getcwd(), sep, path.join("a", "b"), len(listdir("/")) > 0, "PATH" in environ)
f = path.join
print(f("q", "r"))
''',
}


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_os_path_import_from_matches_cpython(tmp_path, name):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / f"{name}.py"
    binary = tmp_path / f"{name}.out"
    source.write_text(_PROGRAMS[name], encoding="utf-8")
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
