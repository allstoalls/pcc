"""A class takes its operators from its metaclass."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_SOURCE = Path(__file__).resolve().parents[1] / "fixtures" / "native" / "metaclass_operators.py"


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    binary = tmp_path / "metaclass_operators"
    python_program_compiler(str(_SOURCE), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    want, got = [subprocess.run(command, capture_output=True, text=True, timeout=60)
                 for command in ([sys.executable, str(_SOURCE)], [str(binary)])]
    assert (got.returncode, got.stdout, got.stderr) == (want.returncode, want.stdout, want.stderr)
    assert want.returncode == 0
