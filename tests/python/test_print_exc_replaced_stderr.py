"""traceback.print_exc() writes to the object that sys.stderr names."""

import subprocess
import sys

import pytest

PROGRAM = '''
import io
import sys
import traceback


class Broken:
    def write(self, text):
        raise OSError("no room")


def fail():
    try:
        raise ValueError("wrong")
    except ValueError:
        traceback.print_exc()


original = sys.stderr
sys.stderr = io.StringIO()
fail()
traceback.print_exc()
text = sys.stderr.getvalue()
print(repr(text))
sys.stderr = Broken()
try:
    fail()
except OSError as error:
    print(error, repr(error.__context__))
sys.stderr = None
fail()
del sys.stderr
try:
    fail()
except AttributeError as error:
    print(error)
sys.stderr = original
fail()
'''


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(PROGRAM, encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))

    def run(*command):
        result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=60)
        return result.returncode, result.stdout, result.stderr

    assert run(str(binary)) == run(sys.executable, "-B", str(main))
