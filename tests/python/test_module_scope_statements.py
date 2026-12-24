"""Statements that do nothing at module scope compile there."""

from tests.python.cpython_comparison import run_both


def test_module_level_pass_and_global_do_nothing(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, """
import helper

pass
global count
count = 1
if count:
    pass


def add():
    global count
    count += 1


add()
print(count, helper.value)
""", helper='''"""A module that ends with a placeholder."""
global value
value = "set"
pass
''')
