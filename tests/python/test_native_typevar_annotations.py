"""A TypeVar in an annotation gives no static type.

``T = TypeVar("T")`` stands for any type. pcc kept such a name as a class with
no fields, so Cython's Shadow.py, which writes
``_empty_func_decorator: _FuncDecorator = _empty_decorator`` with
``_FuncDecorator = Callable[[_C], _C]`` and a function over another TypeVar,
stopped with "cannot assign value of type 'callable' to variable annotated as
'callable'". A module's TypeVar also hides a class of the same name in another
module, which the parallel frontend binds by bare name. The program prints the
same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

_FILES = {
    "other.py": '''
        class T:
            def __init__(self):
                self.label = "other.T"
    ''',
    "main.py": '''
        from typing import Callable, Generic, TypeVar
        from typing import TypeVar as Variable

        import other

        T = TypeVar("T")
        _C = TypeVar("_C", bound="Callable")
        _TypeT = TypeVar("_TypeT", bound="type")
        _C_Or_TypeT = TypeVar("_C_Or_TypeT", _C, _TypeT)
        K = Variable("K")
        _FuncDecorator = Callable[[_C], _C]


        def _empty_decorator(x: _C_Or_TypeT) -> _C_Or_TypeT:
            return x


        _empty_func_decorator: _FuncDecorator = _empty_decorator


        @_empty_func_decorator
        def bump(a):
            return a + 1


        def first(items: list[T]) -> T:
            return items[0]


        def pick(mapping: dict[K, T], key: K) -> T:
            return mapping[key]


        class Box(Generic[T]):
            def __init__(self, value: T):
                self.value: T = value

            def get(self) -> T:
                return self.value


        box = Box(41)
        print(bump(2), first([5, 6]) + 1, pick({"a": 2.5}, "a") * 2, box.get() + 1)
        print(first(["x", "y"]) + "!", _empty_func_decorator is _empty_decorator, other.T().label)
    ''',
}


def test_typevar_annotations_match_cpython(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    for name, text in _FILES.items():
        (tmp_path / name).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    main = tmp_path / "main.py"
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    # Only the parallel frontend preloads the program's classes by bare name.
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "4")
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
