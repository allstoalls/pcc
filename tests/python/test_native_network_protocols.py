"""CPython's modules for network protocols, unchanged, over pcc's sockets.

Each program talks to servers of its own on the loopback interface; its output
must equal CPython's.
"""

import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.mark.integration
@pytest.mark.parametrize("name", [
    "socketserver_program.py", "http_modules_program.py", "urllib_request_program.py", "mail_protocols_program.py",
])
def test_program_matches_cpython(name, tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text((HERE / name).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))

    def run(*command):
        result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=90)
        return result.returncode, result.stdout, result.stderr

    expected = run(sys.executable, "-B", str(main))
    assert expected[0] == 0, expected[2]
    assert run(str(binary)) == expected
