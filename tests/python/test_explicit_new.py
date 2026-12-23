"""``__new__`` is a static method: calls through a class, super() and values."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_PROGRAM = Path(__file__).resolve().parents[1] / "fixtures" / "native" / "explicit_new.py"


@pytest.mark.integration
def test_explicit_new_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    expected = subprocess.run([sys.executable, str(_PROGRAM)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "explicit_new"
    python_program_compiler(str(_PROGRAM), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout) == (0, expected.stdout), ran.stderr
