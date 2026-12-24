"""``subprocess`` calls in native programs."""

from __future__ import annotations

import re
import subprocess
import textwrap
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).absolute().parents[2]
_BUILD = _REPO_ROOT / "build"
_BUILD.mkdir(parents=True, exist_ok=True)


def _compile_to_ll(
    source: str,
    name: str,
    *,
    mode: str,
    recursive_stdlib: bool = False,
) -> str:
    from pcc.frontends.python.pipeline import compile_python

    src = _BUILD / f"{name}.py"
    out = _BUILD / f"{name}.ll"
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode=mode,
        recursive_stdlib=recursive_stdlib,
    )
    return out.read_text(encoding="utf-8")


@pytest.mark.parametrize("call", (
    'subprocess.check_output(["printf", "hi"], text=True).strip()',
    'subprocess.check_output(["printf", "hi"], text=True, stderr=subprocess.STDOUT).strip()',
    'subprocess.check_output(["printf", "hi"])',
    'subprocess.run(["printf", "hi"], check=True, capture_output=True)',
    'subprocess.run(["printf", "hi"], check=True, timeout=5)',
    'subprocess.run(["printf", "hi"], check=True, capture_output=not verbose)',
))
def test_calls_reach_the_library_module(call):
    """subprocess is CPython's module in the program: no call of it needs a
    foreign interpreter, whatever keywords it has."""
    ir_text = _compile_to_ll(
        "import subprocess\n\ndef f(verbose: bool):\n    return " + call + "\n",
        "native_subprocess_calls_ir", mode="on", recursive_stdlib=True)
    assert not re.search(r"\bcall [^\n]*@py_cpy_", ir_text)
    assert "strict.nolib.stub" not in ir_text
    assert "@py_subprocess_" not in ir_text


def test_native_check_output_runtime(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        textwrap.dedent(
            """
            import subprocess

            def main() -> None:
                out = subprocess.check_output(
                    ["printf", "hello"], text=True,
                ).strip()
                print(out)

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
    assert run.stdout == "hello\n"


def test_native_run_runtime(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        textwrap.dedent(
            """
            import subprocess

            def main() -> None:
                subprocess.run(
                    ["printf", "hidden"], check=True, capture_output=True,
                )
                print("ok")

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
    assert run.stdout == "ok\n"
