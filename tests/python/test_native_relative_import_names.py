"""``from . import name`` finds what the package has when the import runs."""
from __future__ import annotations

import subprocess
import sys

import pytest

_FILES = {
    "pack/context.py": '''
class Error(Exception):
    pass


class Context:
    Error = Error

    def two(self):
        return 2


default = Context()
''',
    "pack/__init__.py": '''
from . import context

__all__ = [name for name in dir(context.default) if not name.startswith("_")]
globals().update((name, getattr(context.default, name)) for name in __all__)
''',
    "pack/user.py": '''
from . import Error, two
from pack import two as again

print(Error, two(), again())
try:
    from . import missing
except ImportError as error:
    print(error.name, error.name_from, str(error).split(" (")[0])
''',
    "program.py": '''
import pack.user

print(pack.__all__, pack.two())
''',
}


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    (tmp_path / "pack").mkdir()
    for name, source in _FILES.items():
        (tmp_path / name).write_text(source, encoding="utf-8")
    program, binary = tmp_path / "program.py", tmp_path / "program"
    python_program_compiler(str(program), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    want, got = [subprocess.run(command, capture_output=True, text=True, timeout=60)
                 for command in ([sys.executable, str(program)], [str(binary)])]
    assert (got.returncode, got.stdout, got.stderr) == (want.returncode, want.stdout, want.stderr)
    assert want.returncode == 0
