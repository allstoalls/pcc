"""Boolean conversions share the two immutable results, including f-strings."""

import subprocess
import sys


PROGRAM = """
class Truth:
    def __bool__(self):
        raise AssertionError("formatting must not test truth")

    def __repr__(self):
        return "π"


def exercise(value):
    text = repr(value)
    print(text, text is repr(value), text is str(value), text is ascii(value),
          text is f"{value!r}", text is f"{value!s}", text is f"{value!a}")


def run():
    for value in (True, False, None):
        exercise(value)
    a = Truth()
    print(f"{a!r}", f"{a!a}", str(a))


run()
"""


def test_boolean_text_identity(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "text.py"
    image = tmp_path / "text"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", "-S", str(source)], check=True,
                              capture_output=True, timeout=15)
    python_program_compiler(str(source), str(image), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(image)], capture_output=True, timeout=15)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, expected.stderr)
