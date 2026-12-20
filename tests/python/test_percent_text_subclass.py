"""A native formatting callback may return a real str subclass."""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROGRAM = '''import gc

class Encoded(str):
    def __str__(self):
        raise AssertionError("double conversion")
    def __repr__(self):
        raise AssertionError("double representation")

class Named:
    def __init__(self, text):
        self.text = text
    def __str__(self):
        return self.text
    def __repr__(self):
        return self.text

def convert(fmt, arg):
    return fmt % arg

def exercise(text):
    x = Named(text)
    print("Cannot convert '%s' to Python object" % x)
    print(convert("%s", x) is text, convert("%r", x) is text)
    print(convert("%(name)s", {"name": x}) is text)
    print(convert("%s%s", ("", x)) is text, convert("%s%s", (x, "")) is text)
    print(convert("%+s", x) is text, convert("%-1.9s", x) is text)
    print(convert("X %6.2s %r", (x, x)))
    print(convert("%a", x) is text, convert("[%a]", x))
    print(b"%r" % x, b"%a" % x)
    saved = convert("%s", x)
    del x
    gc.collect()
    print(saved is text)

exercise(Encoded("size_t"))
exercise(Encoded("é😀Z"))
try:
    convert("%s", (Named(Encoded("one")), 2))
except TypeError:
    print("excess")
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_native_percent_text_subclass(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    ref = subprocess.run([sys.executable, "-I", "-c", PROGRAM], check=True, timeout=15,
                         text=True, capture_output=True)
    assert ref.stderr == ""
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, ref.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
