"""Each deque method is one step for other threads, as in CPython."""
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("deque_threads_program.py")


@pytest.mark.integration
def test_deque_threads_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "program.py"
    source.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "program.bin"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)
