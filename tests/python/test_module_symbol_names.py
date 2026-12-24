"""Modules whose names differ only in punctuation keep their own symbols."""
import subprocess
import sys

import pytest

from pcc.frontends.python.symbol_names import module_symbol_suffix, set_program_modules

PACKAGE = '''"""The module of the package."""
LIMIT = 1


class Box:
    kind = "package"

    def show(self):
        return "package box"


def setup():
    return "package setup", Box().show(), LIMIT


print("package part runs")
'''
SINGLE = '''"""The module beside the package."""
import part.name

LIMIT = 2


class Box:
    kind = "single"

    def show(self):
        return "single box"


def setup():
    return "single setup", Box().show(), LIMIT


print("single part runs")
'''
MAIN = '''import part.name
import part_name
from part_name import Box as Single
from part.name import Box as Package

print(part.name.setup(), part_name.setup())
print(Single().show(), Package().show(), Single.kind, Package.kind, Single is Package)
print(part.name.__name__, part_name.__name__, Single, Package, part_name.__doc__)
'''


@pytest.fixture(autouse=True)
def _no_program_modules():
    yield
    set_program_modules(())


def test_only_a_name_that_another_module_takes_is_changed():
    set_program_modules(["part_name", "part.name", "part-name", "other", "a.b_c"])
    assert module_symbol_suffix("part-name") == "part_name"
    assert module_symbol_suffix("part.name") == "$part_name"
    assert module_symbol_suffix("part_name") == "$$part_name"
    assert (module_symbol_suffix("other"), module_symbol_suffix("a.b_c")) == ("other", "a_b_c")
    set_program_modules(["part_name", "other"])
    assert module_symbol_suffix("part_name") == "part_name"


@pytest.mark.integration
def test_modules_with_one_symbol_fragment_link(tmp_path, pcc_runtime_archive, python_program_compiler):
    (tmp_path / "part").mkdir()
    (tmp_path / "part" / "__init__.py").write_text("")
    (tmp_path / "part" / "name.py").write_text(PACKAGE)
    (tmp_path / "part_name.py").write_text(SINGLE)
    source = tmp_path / "main.py"
    source.write_text(MAIN)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "main"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")
