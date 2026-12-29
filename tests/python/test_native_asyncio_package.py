"""Programs for each part of asyncio print what they print with CPython."""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

HERE = Path(__file__).parent


def _compare(name, tmp_path, runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text((HERE / name).read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, expected.stderr)


@pytest.mark.integration
@pytest.mark.parametrize("name", [
    "asyncio_sync_program.py", "asyncio_tasks_program.py", "asyncio_streams_program.py",
    "asyncio_call_graph_program.py",
    # CPython itself fails in these with the event loop of Windows.
    pytest.param("asyncio_loop_program.py", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
    pytest.param("asyncio_datagram_program.py", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
    # No child processes in the Windows event loop yet.
    pytest.param("asyncio_subprocess_program.py", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
])
def test_program_matches_cpython(name, tmp_path, pcc_runtime_archive, monkeypatch):
    _compare(name, tmp_path, pcc_runtime_archive, monkeypatch)


@pytest.mark.integration
@pytest.mark.pcc_gate(
    unavailable="CPython closes these connections since 3.15.3" if sys.version_info < (3, 15, 3) else None)
def test_server_callbacks_match_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    _compare("asyncio_server_callbacks_program.py", tmp_path, pcc_runtime_archive, monkeypatch)


@pytest.mark.integration
def test_modules_that_read_another_process_fail_to_import(tmp_path, pcc_runtime_archive, monkeypatch):
    """asyncio.tools needs CPython's _remote_debugging, which finds CPython's
    own structures in the memory of another process."""
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(textwrap.dedent("""
        import asyncio
        import asyncio.proactor_events as proactor

        print(asyncio.proactor_events is proactor, proactor.__all__)
        try:
            import asyncio.tools
        except ImportError as error:
            print(type(error).__name__, error.name, error)
        try:
            import asyncio.__main__
        except ImportError as error:
            print(type(error).__name__, error.name, error)
    """), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    missing = "ModuleNotFoundError _remote_debugging No module named '_remote_debugging'\n"
    assert (run.returncode, run.stdout, run.stderr) == (0, "True ('BaseProactorEventLoop',)\n" + missing * 2, "")
