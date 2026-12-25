"""The program's module as ``__main__``, and as ``__mp_main__`` in a process
that multiprocessing starts."""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAM = '''
import atexit
import runpy
import sys
import multiprocessing.child


def name():
    return __name__


class Kind:
    pass


def divide(number):
    return 1 // number


print(__name__, name(), __file__.rpartition("/")[2], sys.modules[__name__].__name__, sys._getframe().f_code.co_name)
if __name__ == "__main__":
    atexit.register(print, "end")
    if sys.argv[1:] == ["exit"]:
        sys.exit(4)
    if sys.argv[1:] == ["divide"]:
        divide(0)
    total = 0
    for number in range(3):
        total += number
    print(total, globals()["total"], sys.argv[1:])
    print(__package__, __spec__, sys.modules["__main__"].__package__, sys.modules["__main__"].__spec__)
'''
_CHILD = '''
import runpy
import sys


def main(path, code=0):
    before = sys.modules["__main__"]
    print(before.__name__, sys.argv)
    names = runpy.run_path(path, run_name="__mp_main__")
    print(names["__name__"], names["name"](), names["Kind"]().__class__.__name__, "total" in names)
    print("__mp_main__" in sys.modules, sys.modules["__main__"] is before)
    sys.exit(code)
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # _multiprocessing is a port for macOS and Linux
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    (tmp_path / "multiprocessing").mkdir()
    (tmp_path / "multiprocessing" / "__init__.py").write_text("import _multiprocessing\n", encoding="utf-8")
    (tmp_path / "multiprocessing" / "child.py").write_text(_CHILD, encoding="utf-8")
    program, binary = tmp_path / "program.py", tmp_path / "program"
    program.write_text(_PROGRAM, encoding="utf-8")
    python_program_compiler(str(program), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))

    def result(command):
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, cwd=tmp_path)
        return done.returncode, done.stdout, done.stderr

    for arguments, code in (([], 0), (["exit"], 4), (["divide"], 1), (["-c", "other", "words"], 0)):
        want = result([sys.executable, str(program)] + arguments)
        assert want[0] == code
        assert result([str(binary)] + arguments) == want
    for code in (0, 3):
        command = ["-c", f"from multiprocessing.child import main; main({str(program)!r}, {code})", "--multiprocessing-fork"]
        want = result([sys.executable] + command)
        assert want[0] == code, want[2]
        assert result([str(binary)] + command) == want


@pytest.mark.integration
def test_program_with_linked_but_unimported_semaphore_provider_starts_normally(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    """A linked optional provider must not initialize before ordinary argv.

    Keep test_program_matches_cpython's explicit import and semaphore
    capability contract separate; this test's child needs no semaphore.
    """
    (tmp_path / "multiprocessing").mkdir()
    (tmp_path / "multiprocessing" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "multiprocessing" / "child.py").write_text(_CHILD, encoding="utf-8")
    program, binary = tmp_path / "program.py", tmp_path / "program"
    program.write_text(_PROGRAM + '''
def use_semaphore():
    import _multiprocessing
    return _multiprocessing

print("semaphore imported", "_multiprocessing" in sys.modules)
''', encoding="utf-8")
    python_program_compiler(str(program), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))

    def result(command):
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, cwd=tmp_path)
        return done.returncode, done.stdout, done.stderr

    for arguments in ([], ["a", "-o", "b", "--backend", "self"], ["-c", "other", "words"]):
        expected = result([sys.executable, str(program)] + arguments)
        assert expected[0] == 0 and "semaphore imported False" in expected[1]
        assert result([str(binary)] + arguments) == expected
    if sys.platform == "win32":
        command = ["-c", f"from multiprocessing.child import main; main({str(program)!r}, 0)"]
        code, stdout, stderr = result([str(binary)] + command)
        assert code == 1 and not stdout
        assert "ImportError: _multiprocessing is not implemented for Windows" in stderr
        return
    for options, prefix, suffix, code in (
        ([], "", ["--multiprocessing-fork"], 0),
        (["-X", "dev"], "", [], 3),
        ([], "import sys; ", ["one", "two"], 0),
    ):
        command = options + ["-c", prefix + f"from multiprocessing.child import main; main({str(program)!r}, {code})"] + suffix
        expected = result([sys.executable] + command)
        assert expected[0] == code and "semaphore imported False" in expected[1]
        assert result([str(binary)] + command) == expected
