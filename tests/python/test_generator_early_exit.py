"""``any``, ``all`` and ``next`` stop at the item that decides them.

Their generator expression runs as loops in place. It used to run to its end
first, which repeated side effects and never returned for an endless source.
"""

from tests.python.test_match_class_patterns import _cpython, _native

PROGRAM = r'''
from itertools import count

log = []


class Truth:
    def __init__(self, value):
        self.value = value

    def __bool__(self):
        log.append(("bool", self.value))
        if self.value == "bad":
            raise ValueError("no truth")
        return self.value > 1


class Closing:
    def __init__(self, n):
        self.n = n

    def __iter__(self):
        return self

    def __next__(self):
        self.n += 1
        if self.n > 9:
            raise StopIteration
        return self.n

    def __del__(self):
        log.append("released")


def step(i):
    log.append(i)
    return i


def show(*values):
    print(*values, log)
    log.clear()


def sources():
    show(any(step(i) == 2 for i in [1, 2, 3]))
    show(all(step(i) != 2 for i in (1, 2, 3)))
    show(any(step(i) == 2 for i in range(5)))
    show(any(step(c) == "é" for c in "aéb"))
    show(any(step(k) == 2 for k in {1: 0, 2: 0, 3: 0}))
    show(any(step(i) == 1 for i, c in enumerate("abc")))
    show(any(step(b) == 2 for b in b"\1\2\3"))
    show(any(step(i) == 2 for i in Closing(0)))
    show(all(step(i) == 2 for i in count(2)))
    show(any(step(i) for i in []), all(step(i) for i in []))


def truths():
    show(any(Truth(i) for i in range(5)))
    show(all(Truth(i) for i in (3, 2, 1, 0)))
    show(any(step(a) and step(b) for a, b in [(0, 1), (1, 0), (2, 3), (4, 5)]))
    try:
        any(Truth(i) for i in (0, "bad", 3))
    except (ValueError, TypeError) as error:
        show(type(error).__name__, error)


def nested(rows):
    show(any(step(x) == 3 for row in rows for x in row if x != 1))
    show([i for i in range(4) if any(step(x) == i for x in range(3))])
    show(all(any(step(x) == y for x in rows[0]) for y in (2, 1, 7, 8)))
    return lambda n: any(step(x) == n for row in rows for x in row)


def walrus(items):
    if any((found := step(x)) > 1 for x in items):
        show("found", found)
    print(all((last := x) < 3 for x in items), last)


def first():
    show(next(step(i) for i in count(4)))
    show(next((step(i) for i in range(9) if i > 6), None))
    show(next((step(i) for i in range(3) if i > 6), "none"))
    show((lambda: next(i for i in count() if step(i) > 2))())
    try:
        next(step(i) for i in ())
    except StopIteration:
        show("stopped")


class Search:
    names = ["a", "b"]
    known = any(name == "b" for name in names)

    def __init__(self, items):
        self.items = items

    def act(self, item, flag):
        log.append((flag, item))
        return item == 2

    def guess(self):
        return any(self.act(item, flag) for flag in (False, True) for item in sorted(self.items, key=lambda x: -x))


def shadowed():
    def any(values):
        return type(values).__name__, next(values)
    show(any(step(i) for i in [5, 6]))


sources()
truths()
show(nested([[1, 2, 3], [4, 5]])(2))
walrus([1, 2, 3])
first()
show(Search([1, 2, 3]).guess(), Search.known)
shadowed()
show(any(step(i) == 1 for i in range(3)))


def many():
    return sum(any(y == x % 7 for y in range(9)) for x in range(20000))


print(many())
'''


def test_program_agrees_with_cpython(tmp_path):
    expected = _cpython(tmp_path, PROGRAM)
    assert _native(tmp_path, PROGRAM) == expected
