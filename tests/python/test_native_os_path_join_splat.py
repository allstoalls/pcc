"""``os.path.join(a, *parts[, "trail"])`` lowers natively.

The native dispatch builds a fresh PyList by emitting one
``py_list_append`` for each positional arg and one ``py_list_extend``
for each splat arg, then hands the list to ``py_os_path_join``.

The splat may be any iterable, annotated or not.
"""
from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline import compile_python


_REPO_ROOT = Path(__file__).absolute().parents[2]
_BUILD = _REPO_ROOT / "build"
_BUILD.mkdir(parents=True, exist_ok=True)


def _compile_to_ll(source: str, name: str, *, mode: str) -> str:
    src = _BUILD / f"{name}.py"
    out = _BUILD / f"{name}.ll"
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src), str(out),
        emit_llvm_only=True,
        ir_scaffold_mode=mode,
    )
    return out.read_text(encoding="utf-8")


def _function_body(ir_text: str, fn_name_suffix: str) -> str | None:
    pattern = re.compile(
        r"define\s+[^\n]*?@[A-Za-z0-9_]*"
        + re.escape(fn_name_suffix)
        + r"\s*\([^)]*\)[^{]*\{(.+?)\n\}",
        re.DOTALL,
    )
    m = pattern.search(ir_text)
    return m.group(1) if m else None


@pytest.mark.parametrize("mode", ["off", "on"])
def test_join_splat_list(mode):
    program = textwrap.dedent(
        """
        import os.path

        def f(root: str, parts: list[str]) -> str:
            return os.path.join(root, *parts)
        """
    )
    ir = _compile_to_ll(program, f"join_splat_list_{mode}", mode=mode)
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_os_path_join" in body, body
    assert "@py_list_extend" in body, body
    assert "cpy.get.join" not in body, body


@pytest.mark.parametrize("mode", ["off", "on"])
def test_join_splat_tuple_with_trail(mode):
    program = textwrap.dedent(
        """
        import os.path

        def f(a: str, parts: tuple[str, ...]) -> str:
            return os.path.join(a, *parts, "trail.txt")
        """
    )
    ir = _compile_to_ll(program, f"join_splat_tuple_{mode}", mode=mode)
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_os_path_join" in body, body
    assert "@py_list_extend" in body, body
    # The trailing literal should still get py_list_append.
    assert "@py_list_append" in body, body
    assert "cpy.get.join" not in body, body


def test_join_splat_of_an_unannotated_argument_is_native():
    """A splat of any iterable goes into the parts list as a typed one does."""
    program = textwrap.dedent(
        """
        import os.path

        def f(a, parts):
            return os.path.join(a, *parts)
        """
    )
    ir = _compile_to_ll(program, "join_splat_dyn", mode="off")
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_os_path_join" in body, body
    assert "@py_list_extend" in body, body
    assert "py_cpy_" not in body, body


def test_join_takes_a_path_object():
    """A path object reaches the native join as itself: the join asks it for
    its text, so no other lowering is needed for an os.PathLike argument."""
    program = textwrap.dedent(
        """
        import os
        import pathlib

        def f() -> str:
            tmp = pathlib.PurePath("tmp")
            return os.path.join(tmp, "x.txt")
        """
    )
    ir = _compile_to_ll(program, "join_path_value", mode="off")
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_os_path_join" in body, body
    assert "py_cpy_" not in body, body


JOIN_PROGRAM = """
import os
import pathlib


class Named:
    def __fspath__(self):
        return "named"


class Wrong:
    def __fspath__(self):
        return 3


def splat(a, parts):
    return os.path.join(a, *parts)


def main():
    path = pathlib.PurePath("tmp")
    print(os.path.join(path, "x.txt"), os.path.join("a", Named(), "b"))
    print(splat("a", ["b", Named()]), splat("a", ()), splat(path, (p for p in "xy")))
    print(splat("a", ["/b", "c"]))
    for bad in (["b", 3], [Wrong()], [b"b"], 5):
        try:
            print(splat("a", bad))
        except TypeError as error:
            print(type(error).__name__)


main()
"""


def test_join_matches_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "join_program.py"
    source.write_text(JOIN_PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "join_program"
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
