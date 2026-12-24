"""Class bodies, bases and module scope behave as CPython's do."""
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAMS = ("class_namespace_program.py", "class_bases_program.py", "module_scope_program.py")


@pytest.mark.integration
@pytest.mark.parametrize("name", PROGRAMS)
def test_program_matches_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "program.py"
    source.write_text(Path(__file__).with_name(name).read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "program.bin"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)
