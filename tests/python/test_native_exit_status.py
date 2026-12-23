"""The exit status of a program that SystemExit ends."""

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    "number": "import sys\nsys.exit(3)\n",
    "subclass": "class Stop(SystemExit):\n    pass\n\n\nraise Stop(7)\n",
    "words": 'raise SystemExit("words")\n',
    "nothing": "import sys\nsys.exit()\n",
    "after_finally": 'import sys\ntry:\n    sys.exit(4)\nfinally:\n    print("finally", flush=True)\n',
    "in_function": "import sys\n\n\ndef leave():\n    sys.exit(5)\n\n\nleave()\n",
}


@pytest.mark.integration
@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_exit_status_matches_cpython(name, tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(_PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (expected.returncode, expected.stdout, expected.stderr)
