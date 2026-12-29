"""``__class__`` as an object answers it, and errors that nothing can catch."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "native"


@pytest.mark.integration
@pytest.mark.parametrize("name", ("claimed_classes", "unraisable_exceptions"))
def test_program_matches_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler):
    source = _FIXTURES / f"{name}.py"
    binary = tmp_path / name
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    seen = []
    for command in ([sys.executable, str(source)], [str(binary)]):
        ran = subprocess.run(command, capture_output=True, text=True, timeout=60)
        seen.append([ran.returncode] + [re.sub("0x[0-9a-fA-F]+", "0x", text) for text in (ran.stdout, ran.stderr)])
    assert seen[1] == seen[0]
    assert seen[0][0] == 0
