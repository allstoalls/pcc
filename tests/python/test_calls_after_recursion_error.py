"""A program that catches a RecursionError goes on as in CPython.

The function that is refused at its entry must not leave: its exit took one
activation from the count of the thread and a record that it never linked.
"""
from __future__ import annotations

from tests.python.cpython_comparison import run_both

PROGRAM = '''
def endless(n): return endless(n + 1)
def generated(): yield from generated()
def plain(): return 5
class C:
    def m(self): return self.m()
    def __repr__(self): return repr(self)
def shown(f, *values):
    try: return f(*values)
    except RecursionError as error: return str(error)
def depth(n=0):
    try: return depth(n + 1)
    except RecursionError: return n
first = depth()
for f in (lambda: endless(0), lambda: next(generated()), C().m, lambda: repr(C())) * 3:
    print(shown(f), plain(), next(iter([1])))
print(depth() == first, sum(x for x in range(4)))
'''


def test_calls_go_on_after_a_recursion_error(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, PROGRAM)
