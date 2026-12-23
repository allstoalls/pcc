"""A property's ``__doc__`` and the copies that keep it."""

import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("property_doc_program.py")


@pytest.mark.integration
def test_property_doc_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    expected = subprocess.run([sys.executable, "-B", str(PROGRAM)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "property_doc"
    python_program_compiler(str(PROGRAM), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)
