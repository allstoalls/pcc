"""``from package import name`` where the package has no such name.

CPython's IMPORT_FROM raises ImportError ("cannot import name ...") for a
name the module lacks, so an ``except ImportError`` around an optional
import keeps its fallback.  pcc raised the member lookup's AttributeError,
which that handler does not catch: protobuf's api_implementation stopped
the program on ``from google.protobuf.internal import _api_implementation``.
The message ends with the module's file in parentheses, as CPython's does.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

MAIN = """\
try:
    from pkg.sub import _absent
    print("bound", _absent)
except ImportError as exc:
    print(type(exc).__name__, exc)
try:
    from pkg.sub import VALUE, _also_absent
except ImportError as exc:
    print(type(exc).__name__, exc)
from pkg.sub import mod, VALUE
print(mod.VALUE, VALUE)


def later():
    try:
        from pkg.sub import _inside
    except ImportError as exc:
        return str(exc)
    return "bound"


print(later())
"""


def _write_tree(root: Path) -> Path:
    (root / "pkg" / "sub").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "sub" / "__init__.py").write_text("VALUE = 7\n", encoding="utf-8")
    (root / "pkg" / "sub" / "mod.py").write_text("VALUE = 3\n", encoding="utf-8")
    main = root / "main.py"
    main.write_text(MAIN, encoding="utf-8")
    return main


def test_missing_name_raises_import_error_like_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    main = _write_tree(tmp_path)
    expected = (
        "ImportError cannot import name '_absent' from 'pkg.sub'\n"
        "ImportError cannot import name '_also_absent' from 'pkg.sub'\n"
        "3 7\n"
        "cannot import name '_inside' from 'pkg.sub'\n"
    )
    reference = subprocess.run(
        [sys.executable, str(main)], cwd=tmp_path, capture_output=True, text=True, timeout=60,
    )
    assert reference.returncode == 0, reference.stderr
    # CPython adds the package's path in parentheses, as pcc does.
    assert [
        line.split(" (", 1)[0] for line in reference.stdout.splitlines()
    ] == expected.splitlines()
    binary = tmp_path / "main_bin"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    run = subprocess.run(
        [str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60, env=environment,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert run.stdout == reference.stdout
