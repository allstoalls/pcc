"""``from module import name`` fails and succeeds as on CPython, no-libpython.

A name the module lacks raises ImportError "cannot import name 'x' from
'module' (file)", the file being the module's ``__file__`` or "unknown
location" when it has none, with ``name``, ``name_from`` and ``path`` set
and the frames recorded at the import statement. ``from sys import`` binds
any attribute the native sys module has (argv, maxsize, platform,
functions), not only the few it once aliased.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    import traceback
    from sys import argv, maxsize, platform, getrecursionlimit, byteorder
    print(len(argv) >= 1, maxsize > 0, platform, getrecursionlimit() > 0, byteorder)


    def f_sys():
        from sys import nonexistent_sys_xyz
        return nonexistent_sys_xyz


    def f_os():
        from os import path, nonexistent_name_xyz
        return nonexistent_name_xyz


    for f in (f_sys, f_os):
        try:
            f()
        except ImportError as e:
            text = traceback.format_exc().replace(__file__, "F")
            if e.path:
                text = text.replace(e.path, "P")
            print(text)
            print(type(e).__name__, e.name, e.name_from, e.path is None)
            frames = []
            tb = e.__traceback__
            while tb is not None:
                frames.append((tb.tb_frame.f_code.co_name, tb.tb_lineno))
                tb = tb.tb_next
            print(frames)
    """
)


@pytest.mark.integration
def test_from_import_errors_match_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "from_import.py"
    binary = tmp_path / "from_import.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "from 'sys' (unknown location)" in expected.stdout
    assert "ImportError os nonexistent_name_xyz False" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60, env=environment,
    )
    assert native.returncode == 0, native.stdout + native.stderr
    assert native.stdout == expected.stdout
