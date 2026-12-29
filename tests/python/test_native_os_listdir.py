"""``os.listdir`` native lowering."""
from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest


_REPO_ROOT = Path(__file__).absolute().parents[2]
_BUILD = _REPO_ROOT / "build"
_BUILD.mkdir(parents=True, exist_ok=True)


def _compile_to_ll(source: str, name: str, *, mode: str) -> str:
    from pcc.frontends.python.pipeline import compile_python

    src = _BUILD / f"{name}.py"
    out = _BUILD / f"{name}.ll"
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src),
        str(out),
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


def test_os_listdir_dispatches_to_native_helper():
    program = textwrap.dedent(
        """
        import os

        def f(path: str) -> int:
            total = 0
            for name in os.listdir(path):
                if name.endswith(".py"):
                    total = total + 1
            return total
        """
    )

    ir_text = _compile_to_ll(program, "native_os_listdir_ir", mode="on")
    body = _function_body(ir_text, "f")

    assert body is not None
    assert "@py_os_listdir" in body, body
    # The suffix is compared in place with the bytes of the literal.
    assert "%text.test.agrees." in body, body
    assert "cpy.fn.listdir" not in body, body
    assert "cpy.fn.endswith" not in body, body


def test_native_os_listdir_runtime_lists_directory(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "one.py").write_text("", encoding="utf-8")
    (data_dir / "two.txt").write_text("", encoding="utf-8")
    (data_dir / "three.py").write_text("", encoding="utf-8")

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        textwrap.dedent(
            f"""
            import os

            def main() -> None:
                total = 0
                for name in os.listdir({str(data_dir)!r}):
                    if name.endswith(".py"):
                        total = total + 1
                print(total)

            if __name__ == "__main__":
                main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == "2\n"


ERRORS = r'''
import os
import sys

os.chdir(sys.argv[1])
open("file", "w").close()
for name in ("missing", "file", "file/below", "n" * 300):
    try:
        print(os.listdir(name))
    except OSError as error:
        message = str(error)
        print(type(error).__name__, error.errno, error.filename == name,
              "[WinError]" if sys.platform == "win32" else message)
print(os.listdir("."), os.listdir())
'''


@pytest.mark.integration
def test_listdir_errors_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "program.py"
    source.write_text(ERRORS, encoding="utf-8")
    binary = tmp_path / "program"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    results = []
    for index, command in enumerate(([sys.executable, str(source)], [str(binary)])):
        directory = tmp_path / str(index)
        directory.mkdir()
        results.append(subprocess.run([*command, str(directory)], capture_output=True, timeout=60))
    assert results[0].returncode == 0, results[0].stderr
    assert (results[1].returncode, results[1].stdout) == (0, results[0].stdout), results[1].stderr
