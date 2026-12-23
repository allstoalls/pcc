"""The running program's module is sys.modules["__main__"], as in CPython.

Native programs registered every module except the one that runs, so
``sys.modules[__name__]``, ``import __main__`` and ``inspect.getmodule()`` of
the program's own classes found nothing.
"""
import os
from pathlib import Path
import subprocess
import sys

import pytest

PROGRAM = Path(__file__).with_name("main_module_program.py")


@pytest.mark.integration
def test_main_module_matches_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
