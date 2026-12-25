"""CPython's socket over pcc's _socket: conversions, errors, name service."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
STDLIB = HERE.parent.parent / "pcc" / "stdlib"


def _compile(name, folder, archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = folder / "program.py"
    main.write_text((HERE / name).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = folder / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(archive))
    return main, binary


def _run(command, folder):
    result = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=60)
    return result.returncode, result.stdout, result.stderr


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # Windows numbers its errors differently
def test_module_functions_match_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    main, binary = _compile("socket_module_program.py", tmp_path, pcc_runtime_archive, monkeypatch)
    expected = _run([sys.executable, "-B", str(main)], tmp_path)
    assert expected[0] == 0, expected[2]
    assert _run([str(binary)], tmp_path) == expected


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # Windows asks its own resolver
def test_resolver_gives_the_same_compiled(tmp_path, pcc_runtime_archive, monkeypatch):
    """The resolver of Linux programs, against files and a name server of the
    program's own. It is plain Python, so CPython runs it too."""
    main, binary = _compile("socket_names_program.py", tmp_path, pcc_runtime_archive, monkeypatch)
    for name in ("_socket_inet.py", "_socket_names.py"):
        shutil.copy(STDLIB / name, tmp_path / name)
    files = tmp_path / "etc"
    files.mkdir()
    expected = _run([sys.executable, "-B", str(main), str(files)], tmp_path)
    assert expected[0] == 0, expected[2]
    assert _run([str(binary), str(files)], tmp_path) == expected
