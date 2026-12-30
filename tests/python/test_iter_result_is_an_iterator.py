"""An __iter__ that returns no iterator is an error for whoever iterates, as in CPython."""
from tests.python.cpython_comparison import run_both

SOURCE = '''
class Wrong:
    def __init__(self, given): self.given = given
    def __iter__(self): return self.given
class Steps:
    def __next__(self): raise StopIteration
def loop(x):
    for item in x: print(item)
def comprehension(x): return [item for item in x]
def star(x): return (lambda *items: items)(*x)
def unpack(x): first, second = x
def display(x): return [*x]
def extend(x):
    items = []
    items.extend(x)
    return items
def delegate(x):
    def inner(): yield from x
    return list(inner())
class Waits:
    def __init__(self, given): self.given = given
    def __await__(self): return self.given
def waits(given):
    async def main(): return await Waits(given)
    try: main().send(None)
    except StopIteration as done: return done.value
users = (iter, list, tuple, set, frozenset, loop, comprehension, star, unpack, display, extend, delegate, sorted, sum, any,
         "".join, enumerate, lambda x: list(zip(x)), lambda x: list(map(str, x)), lambda x: 3 in x)
for given in (5, 10 ** 30, None, "text", [1], (2, 3), {4}, {5: 6}, range(2), object, Wrong(6), loop):
    for user in users:
        try: print(user(Wrong(given)))
        except TypeError as error: print("TypeError", error)
    try: print(waits(given))
    except TypeError as error: print("TypeError", error)
for good in (lambda: iter([1, 2]), lambda: (item for item in (3, 4)), lambda: map(abs, [-5, 6]), lambda: zip([7], [8]),
             lambda: reversed([9]), lambda: enumerate("a"), Steps, lambda: iter({1: 2}), lambda: iter({3}), lambda: iter(range(2)),
             lambda: iter({4: 5}.items()), lambda: iter("b"), lambda: iter(int, 0), lambda: filter(None, [0, 1])):
    print(comprehension(Wrong(good())), waits(good()) if good is Steps else "")
'''


def test_a_wrong_result_is_refused(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, SOURCE)
