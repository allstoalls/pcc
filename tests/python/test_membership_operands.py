"""The operands of ``in``, which a private local of the function keeps, as CPython has them."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

MEMBERSHIP = r'''
import sys
class Key:
    def __init__(self, name): self.name = name
    def __hash__(self): return 7
    def __eq__(self, other):
        seen.append(self.name)
        return self is other
    def __del__(self): seen.append("gone " + self.name)
seen = []

def find(x, where): return x in where
def miss(x, where):
    if x not in where: return "missing"
    return "there"
def literal(x): return x in (1, "a", None), x in [1, 2], x in {3, "b"}, x in "abc"
def twice(x, where): return x in where and x in where

class Holder:
    def __init__(self): self.pinned = {1: 2}; self.names = ["x"]
    def has(self, x): return x in self.pinned
    def lacks(self, x): return x not in self.names
    def clears(self, x):
        found = x in self.names
        self.names = []
        return found, x in self.names

class Letting:
    """Drops what the caller passed while the search is under way."""
    def __init__(self): self.kept = [Key("kept")]
    def __contains__(self, other):
        self.kept.clear()
        del holder.found
        return other.name == "kept"

holder = Holder()
print(find(1, [1]), find(2, (1, 3)), miss("x", {"x": 1}), miss(5, {1, 2}), twice("a", "banana"))
print(holder.has(1), holder.has([1][0]), holder.lacks("x"), holder.lacks("y"), holder.clears("x"))
for value in (1, "a", None, "b", 3, 2.0, True):
    try: print(literal(value))
    except TypeError as error: print(error)
for bad in (lambda: find(1, 5), lambda: find([], {}), lambda: find(1, "a"), lambda: holder.has({}), lambda: literal([])):
    try: print(bad())
    except TypeError as error: print(error)

def drops():
    letting = Letting()
    holder.found = letting.kept[0]
    found = holder.found
    answer = found in letting
    seen.append("after")
    return answer
print(drops(), seen)
seen.clear()

def rebinds(x, where):
    def put():
        nonlocal x
        x = None
        return where
    return x in put(), x
a = Key("a")
print(rebinds(a, [a]), seen)
seen.clear()

def loses(where):
    global a
    return a in where
class Forget:
    def __contains__(self, other):
        global a
        a = None
        seen.append("inside")
        return other.name == "a"
print(loses(Forget()), seen)
text, numbers = "word" * 3, [10 ** 20]
before = sys.getrefcount(text), sys.getrefcount(numbers)
for _ in range(500):
    find(text, numbers); miss(text, numbers)
    try: find(numbers, {text})
    except TypeError: pass
after = sys.getrefcount(text), sys.getrefcount(numbers)
print(after[0] - before[0], after[1] - before[1])
'''


def test_membership_reads_private_locals_in_place(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, MEMBERSHIP)
