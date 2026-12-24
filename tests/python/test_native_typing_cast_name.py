"""Only typing's cast is replaced by its second argument."""
from __future__ import annotations

import subprocess
import sys

import pytest

_SOURCE = '''
import typing
import typing as t
from typing import cast as as_type


def local_import(x):
    from typing import cast
    return cast(int, x)


def attribute(x):
    return typing.cast(str, x), t.cast(str, x), as_type(str, x)


def parameter(cast, x):
    return cast(int, x)


def local_name(x):
    cast = max
    return cast(x, 3)


def nested(x):
    def cast(kind, value):
        return kind(value) + 1
    return cast(int, x)


class Caster:
    def cast(self, a, b):
        return a, b


print(local_import("a"), attribute(5), parameter(lambda a, b: (a, b), 4), local_name(1), nested("6"))
print(Caster().cast(1, 2), [cast(1, 2) for cast in (min, max)])
'''
_OWN = '''
def cast(kind, value):
    return kind(value)


print(cast(int, "5") + 1, cast(str, 7) + "a")
'''


@pytest.mark.integration
@pytest.mark.parametrize("source", (_SOURCE, _OWN), ids=("scopes", "own function"))
def test_program_matches_cpython(source, tmp_path, pcc_runtime_archive, python_program_compiler):
    program, binary = tmp_path / "program.py", tmp_path / "program"
    program.write_text(source, encoding="utf-8")
    python_program_compiler(str(program), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    want, got = [subprocess.run(command, capture_output=True, text=True, timeout=60)
                 for command in ([sys.executable, str(program)], [str(binary)])]
    assert (got.returncode, got.stdout, got.stderr) == (want.returncode, want.stdout, want.stderr)
    assert want.returncode == 0
