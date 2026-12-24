"""The array module: every type code, errors, buffers and random operations."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("array_module_program.py")


@pytest.mark.integration
def test_array_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], cwd=tmp_path,
                              capture_output=True, text=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, "")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    python_program_compiler(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected.stdout.splitlines()
