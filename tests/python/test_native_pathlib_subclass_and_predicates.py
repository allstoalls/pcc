"""pathlib must distinguish files from directories and keep its subclass.

Two defects, both of which made the compiled compiler mis-identify itself:

``is_file`` and ``is_dir`` both answered ``exists()``.  A directory was a
file and a file was a directory.  ``pcc/driver/bootstrap_cache_identity.py`` branches
on ``entry.is_file()`` to choose between "hash this one file" and "walk this
tree", so compiled it hashed 2 paths where the host hashed 606.

``__truediv__``, ``parent``, ``with_suffix`` and ``with_name`` constructed
``PurePath`` rather than the receiver's class, so ``Path(root) / "pcc"`` came
back without any filesystem method at all.

Downstream both showed up as one message.  ``codegen_checksum`` wraps the
identity computation in ``except Exception: value = "unknown"``; an unknown
identity is fail-closed stale; so pcc1 rejected every runtime archive with
"pcc-Python runtime archive has stale codegen provenance" and could not
compile anything.

CPython is the oracle: the program also runs there.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]

PROGRAM = r'''
import sys
from pathlib import Path, PurePath
root = Path(sys.argv[1])
stdlib = root / "pcc" / "stdlib"
for path in (stdlib, stdlib / "queue.py", stdlib / "urllib", stdlib / "does-not-exist", Path("/")):
    print(path.name, path.exists(), path.is_file(), path.is_dir())
child = stdlib / "queue.py"
for value in (child, child.parent, child.with_suffix(".bak"), child.with_name("other.py"), root.parents[0]):
    print(type(value) is type(root), isinstance(value, Path), value.name)
print(isinstance(PurePath("/a") / "b", Path))
for path in (stdlib / "json.py", stdlib, stdlib / "urllib" / "parse.py"):
    print(path.relative_to(stdlib))
try:
    Path("/tmp/elsewhere").relative_to(stdlib)
except ValueError as error:
    print(type(error).__name__)
for pattern in ("*.py", "*", "js*.py", "[qr]*.py", "q?eue.py"):
    found = sorted(str(p.relative_to(root)) for p in stdlib.glob(pattern))
    print(pattern, len(found), found[:3], found[-1:])
for pattern in ("*.py", "__init__.*"):
    found = sorted(str(p.relative_to(root)) for p in stdlib.rglob(pattern))
    print(pattern, len(found), found[:3], found[-1:])
print(all(isinstance(p, Path) for p in stdlib.glob("*.py")))
'''


@pytest.mark.integration
def test_paths_answer_as_cpython_does(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "paths.py"
    source.write_text(PROGRAM)
    program = tmp_path / "paths"
    python_program_compiler(str(source), str(program), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(program), str(REPO_ROOT)], capture_output=True, text=True, timeout=120)
    expected = subprocess.run([sys.executable, str(source), str(REPO_ROOT)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")


def test_bootstrap_identity_sees_the_whole_source_set():
    """The end the defects were found through, asserted directly."""
    from pcc.driver.bootstrap_cache_identity import bootstrap_source_files, repo_root

    base = repo_root()
    files = bootstrap_source_files(base)
    assert len(files) > 500, f"only {len(files)} source files"
    assert all(Path(str(f)).is_file() for f in files)
