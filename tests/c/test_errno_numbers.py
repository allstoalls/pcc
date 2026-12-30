"""The C mode's <errno.h> has the numbers of the target's system.

pcc's own `errno` module has them from the macOS SDK and the Linux kernel.
"""
import ast
import errno
import sys
from pathlib import Path

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

MODULE = Path(__file__).resolve().parents[2] / "pcc/stdlib/errno.py"
TARGETS = ("arm64-apple-darwin", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu")


def _numbers(platform):
    """The names that the module of this platform assigns."""
    branch = next(node for node in ast.parse(MODULE.read_text()).body if isinstance(node, ast.If))
    chosen, other = branch.body, branch.orelse
    if platform == "linux":  # if darwin, elif win32, else.
        chosen = other[0].orelse
    return {node.targets[0].id: node.value.value for node in chosen
            if isinstance(node, ast.Assign) and node.targets[0].id.startswith("E")
            and isinstance(node.value, ast.Constant)}


def _source(numbers):
    checks = "".join('_Static_assert(%s == %d, "%s");\n' % (name, value, name) for name, value in sorted(numbers.items()))
    return "#include <errno.h>\n" + checks + "int used = EINVAL;\n"


@pytest.mark.parametrize("target", TARGETS)
def test_numbers_of_the_target(target):
    numbers = _numbers("darwin" if "darwin" in target else "linux")
    assert len(numbers) > 90
    units = [TranslationUnit("numbers.c", "numbers.c", _source(numbers))]
    CEvaluator(target_triple=target, backend="self").compile_translation_units(units)


def test_the_check_sees_a_wrong_number():
    units = [TranslationUnit("numbers.c", "numbers.c", _source({"EAFNOSUPPORT": 97}))]
    with pytest.raises(Exception, match="EAFNOSUPPORT"):
        CEvaluator(target_triple="arm64-apple-darwin", backend="self").compile_translation_units(units)


@pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="the host has another set of numbers")
def test_the_table_is_that_of_the_host():
    host = {name: value for name, value in vars(errno).items() if name.startswith("E")}
    table = _numbers(sys.platform)
    assert {name: value for name, value in table.items() if name in host} == {
        name: value for name, value in host.items() if name in table}
