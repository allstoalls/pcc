"""Two functions import the same name from different modules."""
from __future__ import annotations

import subprocess
import sys

import pytest

_MODULE = '''
class Popen:
    def __repr__(self):
        return "class of MODULE"


class Base:
    text = "base of MODULE"


def start():
    return "function of MODULE"
'''
_PROGRAM = '''
def first():
    from one import Popen, start
    return Popen(), start()


def second():
    from two import Popen, start
    return Popen(), start()


class Context:
    @staticmethod
    def first():
        from one import Popen
        return Popen()

    @staticmethod
    def second():
        from two import Popen
        return Popen()

    def derived(self):
        from two import Base

        class Derived(Base):
            pass

        return Derived.text, [Base.text for _ in range(1)]


def base():
    from one import Base
    return (lambda: Base.text)()


print(first(), second(), Context.first(), Context.second(), Context().derived(), base())
'''


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    for name in ("one", "two"):
        (tmp_path / (name + ".py")).write_text(_MODULE.replace("MODULE", name), encoding="utf-8")
    program, binary = tmp_path / "program.py", tmp_path / "program"
    program.write_text(_PROGRAM, encoding="utf-8")
    python_program_compiler(str(program), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    want, got = [subprocess.run(command, capture_output=True, text=True, timeout=60)
                 for command in ([sys.executable, str(program)], [str(binary)])]
    assert (got.returncode, got.stdout, got.stderr) == (want.returncode, want.stdout, want.stderr)
    assert want.returncode == 0
