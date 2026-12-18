"""An annotation naming another module's variable gives no static type.

Python never evaluates a function's local annotations. Cython annotates its
own sources with ``cython.Py_ssize_t`` and ``cython.long``: typedef objects
that Cython.Shadow stores through ``globals()``, one also bound under
``if TYPE_CHECKING`` for type checkers, and re-exported by ``from ... import
*``. pcc read such an annotation as a class named Py_ssize_t and refused
``n: cython.Py_ssize_t = len(items)`` with "cannot assign value of type 'int'
to variable annotated as 'Py_ssize_t'". The program prints the same in
CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

_FILES = {
    "shadow.py": '''
        from typing import TYPE_CHECKING, TypeAlias


        class typedef:
            def __init__(self, type, name=None):
                self._basetype = type
                self.name = name

            def __call__(self, *arg):
                return self._basetype(*arg)

            def __repr__(self):
                return self.name or str(self._basetype)


        py_int = typedef(int, "int")
        gs = globals()
        for name in ["Py_ssize_t", "long"]:
            gs[name] = typedef(py_int, name)
            gs["u" + name] = typedef(py_int, "unsigned " + name)
        del name

        if TYPE_CHECKING:
            Py_ssize_t: TypeAlias = py_int
    ''',
    "cy.py": '''
        from shadow import *
    ''',
    "main.py": '''
        import cy


        class Counter:
            def __init__(self, items):
                self.items = items

            def count(self) -> int:
                n: cy.Py_ssize_t = len(self.items)
                total: cy.long = 0
                for item in self.items:
                    total += item
                return n + total


        def first(items) -> int:
            index: cy.Py_ssize_t
            for index in range(len(items)):
                if items[index] > 1:
                    return index
            return -1


        print(Counter([1, 2, 3]).count(), first([1, 1, 5]), cy.Py_ssize_t, cy.ulong, cy.Py_ssize_t(7))
    ''',
}


def test_annotation_naming_a_module_variable_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    for name, text in _FILES.items():
        (tmp_path / name).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    main = tmp_path / "main.py"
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
