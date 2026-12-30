"""The command line of the current pcc1: help, a missing input, one program."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
PROGRAM = """
class ToyError(Exception):
    pass

def main() -> None:
    print(123)
    try:
        raise ToyError("ok")
    except Exception as exc:
        print(str(exc))

if __name__ == "__main__":
    main()
"""


def _run(*command, timeout=30):
    return subprocess.run([str(part) for part in command], cwd=ROOT, capture_output=True, text=True, timeout=timeout)


@pytest.mark.parametrize("options", [("--help",), ("--backend=self", "--help")], ids=["help", "backend-help"])
def test_help_is_printed_without_errors(native_pcc1_compiler, options):
    result = _run(native_pcc1_compiler, *options)
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    assert "Usage: pcc" in result.stdout


def test_a_missing_input_is_reported(native_pcc1_compiler, tmp_path):
    output = tmp_path / "missing.bin"
    result = _run(native_pcc1_compiler, tmp_path / "missing.py", "-o", output)
    assert result.returncode == 1, result.stderr
    assert "input file not found" in result.stderr
    assert "Traceback" not in result.stderr
    assert not output.exists()


def test_a_program_is_compiled_and_runs(native_pcc1_compiler, tmp_path):
    source, output = tmp_path / "toy.py", tmp_path / "toy.bin"
    source.write_text(PROGRAM, encoding="utf-8")
    built = _run(native_pcc1_compiler, source, "-o", output, timeout=300)
    assert built.returncode == 0, built.stderr
    assert "Exception ignored" not in built.stderr
    result = _run(output)
    assert (result.returncode, result.stdout) == (0, "123\nok\n"), result.stderr
