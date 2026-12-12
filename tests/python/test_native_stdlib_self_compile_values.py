"""Standard-library values the self-compile needed natively, against CPython.

``re.sub`` with ``count=``/``flags=`` keywords, ``re.error`` as a class
value (native regex compile errors still raise NotImplementedError, not
re.error), ``tempfile.mkstemp``/``gettempdir`` and a builtin-dispatch module
with a compiled provider used as a value each reached host CPython before,
so strict no-libpython compilation replaced the closure functions using
them with NotImplementedError stubs. The program runs under CPython and
natively with the same TMPDIR, and the outputs must match.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = textwrap.dedent(
    """
    import os
    import re
    import shutil
    import sys
    import tempfile

    root = sys.argv[1]

    print("sub count", re.sub("a", "b", "aaaa", count=2))
    print("sub flags", re.sub("A", "x", "aAa", flags=re.IGNORECASE))
    print("sub both", re.sub("a", "-", "AaAa", count=3, flags=re.I))
    print("error class", re.error.__name__, issubclass(re.error, Exception))
    print("error value", isinstance(ValueError("x"), re.error))
    try:
        int("not a number")
    except (re.error, ValueError) as exc:
        print("error tuple", type(exc).__name__)

    fd, path = tempfile.mkstemp(prefix="pcc-", suffix=".txt", dir=root)
    os.write(fd, b"kept")
    os.close(fd)
    name = os.path.basename(path)
    print("mkstemp", os.path.dirname(path) == root, name.startswith("pcc-"),
          name.endswith(".txt"), os.path.getsize(path))
    with open(path) as handle:
        print("mkstemp content", handle.read())
    print("gettempdir", tempfile.gettempdir() == root)


    def describe(module):
        return type(module).__name__, module.__name__, callable(module.copy2)


    # The call admits shutil's compiled provider into this single-file
    # compile, as the self-compile closure always has it.
    shutil.copyfile(path, path + ".copy")
    print("module value", describe(shutil))
    """
)


def test_stdlib_values_match_cpython(tmp_path, monkeypatch, pcc_runtime_archive):
    monkeypatch.setenv("PCC_RUNTIME_CC", "pcc")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    src = tmp_path / "stdlib_values.py"
    exe = tmp_path / "stdlib_values"
    src.write_text(_PROGRAM, encoding="utf-8")
    expected_root = tmp_path / "cpython"
    native_root = tmp_path / "native"
    expected_root.mkdir()
    native_root.mkdir()

    def env(root):
        return {**os.environ, "TMPDIR": str(root)}

    expected = subprocess.run(
        [sys.executable, str(src), str(expected_root)],
        capture_output=True, text=True, timeout=60, env=env(expected_root),
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    run = subprocess.run(
        [str(exe), str(native_root)],
        capture_output=True, text=True, timeout=60, env=env(native_root),
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == expected.stdout
