"""A write to a pipe that nobody reads raises; SIGPIPE does not end the program."""

import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("broken_pipe_program.py")


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # Windows has no SIGPIPE
def test_a_closed_pipe_raises(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(PROGRAM), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    results = []
    for command in ([sys.executable, "-B", str(PROGRAM)], [str(binary)]):
        process = subprocess.Popen(command, cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        process.stdout.readline()
        process.stdout.close()
        errors = process.stderr.read()
        process.stderr.close()
        results.append((process.wait(60), errors))
    assert results[0] == (3, b"True\n[Errno 32] Broken pipe\nBrokenPipeError True\n")
    assert results[1] == results[0]
