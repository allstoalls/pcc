"""Preserve relative indentation when Cython embeds a function signature."""

import inspect
import subprocess
import sys

import pytest

from pcc.stdlib import inspect as owned
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


DOCS = (
    "", "\n", "    title  ", "\n\n\n\n", "  \n   \n  ",
    "  title  \n    heading  \n      value  \n    ",
    "  headline\n        a\n  b\n    c", "title\na\n    nested",
    "\n    Parameters\n    ----------\n    value\n        first\n        second\n",
    "\n    Examples\n\n    >>> values\n    [[1, 2],\n     [3, 4]]\n",
    "    first\n      second\n \n         fourth\n\n",
    "one\r\n   two\r\n   three\r\n", "\tfirst\n\tsecond\n\t\tthird\n",
    "  title\n  \u3000visible\n    next\n", "   first\n  a\v  b\f  c\n",
)


@pytest.mark.parametrize("doc", DOCS)
def test_doc_margin_matches_inspect(doc):
    assert owned.cleandoc(doc) == inspect.cleandoc(doc)


def test_cleandoc_uses_the_input_protocol():
    class Text:
        def expandtabs(self):
            return "doc\n  a\n    b"

        def __str__(self):
            raise AssertionError("unexpected string conversion")

    assert owned.cleandoc(Text()) == inspect.cleandoc(Text())
    for invalid in (None, 42):
        with pytest.raises(AttributeError):
            owned.cleandoc(invalid)
    assert owned.getdoc(object()) == inspect.getdoc(object())
    assert owned.getdoc(lambda: None) is None


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_native_doc_margin(tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime):
    program = (
        "import inspect\n"
        "class Encoded(str):\n    pass\n"
        f"for text in {DOCS!r}:\n"
        "    print(repr(inspect.cleandoc(text)))\n"
        "    print(repr(inspect.cleandoc(Encoded(text))))\n"
    )
    oracle = subprocess.run([sys.executable, "-I", "-c", program], capture_output=True,
                            text=True, check=True, timeout=10)
    assert oracle.stderr == ""
    lane = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(program, oracle.stdout, tmp_path, python_program_compiler, lane,
                         explicit_owned_runtime, capfd, provenance_probe="2")
