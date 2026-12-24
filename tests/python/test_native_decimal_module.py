"""decimal: a program with fixed cases, threads and random operations."""

import os
import subprocess
from pathlib import Path

import pytest

from scripts.ci_decimal_oracle import oracle_python

PROGRAM = Path(__file__).with_name("decimal_module_program.py")


@pytest.mark.integration
def test_decimal_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([oracle_python(), "-I", "-B", str(main)], cwd=tmp_path,
                              capture_output=True, text=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, "")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    python_program_compiler(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected.stdout.splitlines()
