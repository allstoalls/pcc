"""Compare the os.read and select.select single-reader profile with CPython."""
import os
import subprocess
import sys

import pytest


SOURCE = """\
import os
from os import read
from select import select

def main():
    fd = os.open('data', os.O_RDONLY)
    try:
        print(select([fd], [], [], 0.1)[0] == [fd])
        print(read(fd, 0) == b'')
        print(os.read(fd, 2) == b'a\\x00')
        print(read(fd, 65536) == b'b')
        print(select([fd], [], [], 0)[0] == [fd])
        print(read(fd, 4) == b'')
    finally:
        os.close(fd)
    try:
        read(-1, 1)
    except OSError as exc:
        print(exc.errno == 9)
    try:
        read(0, -1)
    except OSError as exc:
        print(exc.errno == 22)

main()
"""


@pytest.mark.integration
# POSIX descriptor readiness.
@pytest.mark.pcc_gate(probe=lambda: os.name == "posix")
def test_read_ready_native(tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler):
    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    (tmp_path / "data").write_bytes(b"a\x00b")
    source = tmp_path / "read_ready.py"
    source.write_text(SOURCE)
    binary = tmp_path / "read_ready"
    python_program_compiler(str(source), str(binary), backend="self",
                            ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for cmd in ([sys.executable, "-I", str(source)], [str(binary)]):
        result = subprocess.run(cmd, cwd=tmp_path, capture_output=True, timeout=15)
        assert (result.returncode, result.stdout, result.stderr) == (0, b"True\n" * 8, b"")
