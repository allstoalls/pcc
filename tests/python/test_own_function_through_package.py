"""A module calls its own function through the package that re-exports it.

The call names the function's generic entry before the module emits it. The
entry stayed a declaration, and the program did not link.
"""
import os
import subprocess
import sys

import pytest


SOURCES = {
    "pk/__init__.py": "from . import core\nfrom .core import *\n",
    "pk/core.py": '''import pk as p

__all__ = ["work", "use", "table"]


def use(a):
    return p.core.work(a), p.work(a, 2), p.late(a)


def work(a, b=1):
    return a, b


def late(a):
    return a * 3


p.late = late
table = {"work": work, "late": late}
''',
    "main.py": '''import pk
from pk import work
print(pk.use(3), work(4), pk.table["work"](5), pk.core.work is work, list(map(pk.work, [1, 2])))
''',
}


@pytest.mark.integration
def test_own_function_through_package(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "pk").mkdir()
    for name, text in SOURCES.items():
        (tmp_path / name).write_text(text)
    main = tmp_path / "main.py"
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
