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


def test_a_wide_integer_bound_in_a_block_can_be_copied(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, """
import sys

if sys.maxsize < 0:
    LIMIT = 1
else:
    LIMIT = 18446744073709551615
SAVED = LIMIT
NEXT = LIMIT + 1


def total():
    return SAVED + NEXT


print(SAVED, NEXT, total(), SAVED == LIMIT)
""")
