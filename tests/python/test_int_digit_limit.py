"""The digit limit between int and text, and int() used only as a check."""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

pytestmark = pytest.mark.integration

LIMIT = r'''
print(10 ** 4299 > 0, len(str(10 ** 4299)), len(str(-10 ** 4299)))
for f in (lambda: str(10 ** 4300), lambda: repr(-10 ** 9000), lambda: f"{10 ** 4300}", lambda: "%d" % 10 ** 4300, lambda: int("1" * 4301), lambda: int(b" -" + b"1" * 5000), lambda: int("1_" * 4400 + "1"), lambda: int("0" * 5000), lambda: int("1" * 5000, 0), lambda: int("z" * 5000, 36), lambda: format(10 ** 4300, ",")):
    try: print(len(str(f())))
    except ValueError as e: print(e)
print(int("f" * 5000, 16) > 0, len(hex(16 ** 5000)), int("1" * 20000, 2) > 0)
try: print("a", 10 ** 5000)
except ValueError as e: print(e)
'''

CHANGED = r'''
import sys
print(sys.get_int_max_str_digits()); sys.set_int_max_str_digits(0); print(len(str(10 ** 6000)), int("7" * 6000) % 10)
sys.set_int_max_str_digits(640); print(sys.get_int_max_str_digits())
for f in (lambda: str(10 ** 700), lambda: int("1" * 641), lambda: sys.set_int_max_str_digits(5), lambda: sys.set_int_max_str_digits("x")):
    try: f()
    except (ValueError, TypeError) as e: print(type(e).__name__, e)
print(len(str(10 ** 639)))
'''

CHECK = r'''
for text in ("12", "x", "9" * 60, ""):
    try: int(text)
    except ValueError as e: print("bad", e)
    else: print("good")
def check(t):
    try:
        int(t)
        return True
    except ValueError:
        return False
print(check("8" * 80), check("q"))
'''

REPRS = r'''
import typing
class K:
    def m(self): pass
print(typing.List[int], typing.Callable[[int], str], typing.Optional[K], typing.Annotated[int, len])
def f(): pass
class A:
    @staticmethod
    def s(): pass
    @classmethod
    def c(cls): pass
print(repr(A.__dict__["s"])[:33], repr(A.__dict__["c"])[:32], staticmethod(len), classmethod(3))
'''


def run(tmp_path, program, returncode=0):
    source = tmp_path / "program.py"
    source.write_text(program)
    executable = tmp_path / "program"
    compile_python(str(source), str(executable))
    environment = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
    expected = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=60)
    result = subprocess.run([str(executable)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert expected.returncode == returncode, expected.stderr
    assert result.returncode == returncode, result.stderr
    assert result.stdout == expected.stdout


@pytest.mark.parametrize("program", [LIMIT, CHANGED, CHECK], ids=["default", "changed", "check"])
def test_int_text(tmp_path, program):
    run(tmp_path, program)


def test_reprs_of_functions_and_descriptors(tmp_path):
    run(tmp_path, REPRS)
