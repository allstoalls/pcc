"""Callable annotations take any callable, and a None __enter__ binds None.

Python checks no annotation. Cython's Shadow.py declares
def use_switch(val: bool) -> _Decorator with
_Decorator = Callable[[_C], _C] and returns an instance whose class
defines __call__; pcc stopped with "return type mismatch: expected
'callable', got '_EmptyDecoratorAndManager'", and return int against
Callable[[int], int] failed the same way. A callable value is an object
called through the runtime, so any function, class or instance satisfies a
Callable annotation. with on a class whose __enter__ is annotated
-> None stopped with "native __enter__ producer requires an output-slot
handoff"; the statement now binds None. The program prints the same in
CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

PROGRAM = r'''
from typing import Callable, TypeVar, overload

_C = TypeVar('_C', bound='Callable')
_Decorator = Callable[[_C], _C]


class _EmptyDecoratorAndManager:
    @overload
    def __call__(self, __val: bool) -> _Decorator: ...

    @overload
    def __call__(self, __func: _C) -> _C: ...

    def __call__(self, x):
        return x

    def __enter__(self) -> None:
        pass

    def __exit__(self, exc_type, exc, tb) -> None:
        pass


class _Optimization:
    def use_switch(val: bool) -> _Decorator:
        return _EmptyDecoratorAndManager()

    def make_class(self, val: bool) -> Callable[[int], int]:
        return int


optimize = _Optimization()
optimize.use_switch = lambda arg: _EmptyDecoratorAndManager()
cfunc = _EmptyDecoratorAndManager()


@optimize.use_switch(True)
def f(a):
    return a * 2


@cfunc
def g(a):
    return a + 1


with cfunc:
    total = f(3) + g(4)
print(total, optimize.make_class(True)("12") + 1, type(optimize.use_switch(False)).__name__)
with cfunc as entered:
    print(entered, f(1))
'''


def test_callable_annotations_and_none_enter_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "callables.py"
    binary = tmp_path / "callables.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
