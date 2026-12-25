"""asyncio over socket and subprocess: name service, datagrams, sendfile, the
socket of a transport and the options of child processes."""

import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("asyncio_network_program.py")


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # the loop has no child processes on Windows yet
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))

    def run(*command):
        result = subprocess.run([*command, sys.executable], cwd=tmp_path, capture_output=True, text=True, timeout=60)
        return result.returncode, result.stdout, result.stderr

    expected = run(sys.executable, "-B", str(main))
    assert expected[0] == 0, expected[2]
    assert run(str(binary)) == expected
