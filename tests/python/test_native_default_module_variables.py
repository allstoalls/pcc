"""A function object whose default names another module's variable.

``functools.reduce`` defaults ``initial`` to ``_REDUCE_NO_INITIAL``, a
variable of functools. Made a function object in another module, as Cython's
``Scanning.initial_compile_time_env`` does with ``benv.declare('reduce',
reduce)``, its signature carried that default as an unowned load of the
variable, and pcc stopped with "slot-call operand has no authoritative source
or owned result". The default is now a new reference to that module's
attribute. The program prints the same in CPython and compiled with pcc's
self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

_PROGRAM = '''
    class CompileTimeScope:
        def __init__(self):
            self.entries = {}

        def declare(self, name, value):
            self.entries[name] = value

        def lookup(self, name):
            return self.entries[name]


    def initial_compile_time_env():
        scope = CompileTimeScope()
        from functools import reduce
        scope.declare("reduce", reduce)
        return scope


    def run():
        fold = initial_compile_time_env().lookup("reduce")
        print(fold(lambda a, b: a + b, [1, 2, 3]), fold(lambda a, b: a * b, [2, 3], 10))
        try:
            fold(lambda a, b: a, [])
        except TypeError as exc:
            print("TypeError", exc)


    run()
'''


def test_function_object_default_from_another_module_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(textwrap.dedent(_PROGRAM).lstrip(), encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
