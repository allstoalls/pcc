"""select over pcc's system calls, and CPython's selectors over it."""

import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.mark.integration
@pytest.mark.parametrize("name", ["select", "selectors"])
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # Windows selects sockets only and has no pipes here
def test_module_matches_cpython(name, tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text((HERE / f"{name}_module_program.py").read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, expected.stderr)
