"""``collections.deque`` of a native program does what CPython's does.

It had the two ends and a length only: no index, no ``insert``, ``remove``,
``reverse``, ``extendleft`` or ``clear``, no comparison and no repr, and
``deque("abc", 2)`` kept three items. The program below runs natively and in
CPython.
"""

from __future__ import annotations

from tests.python.test_match_class_patterns import _cpython, _native

PROGRAM = '''\
from collections import deque
import copy


def attempt(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, type(error).__name__, error)


d = deque([1, 2, 3, 2])
print(d, d[0], d[-1], d[1], len(d), bool(deque()), deque(), deque("abc", 2), deque([1], maxlen=0))
d.appendleft(0)
d[1] = 9
del d[0]
print(d, d.count(2), d.index(2), d.index(2, 2), 9 in d, 7 in d, list(reversed(d)))
d.insert(1, "x")
d.insert(-1, "y")
d.insert(100, "z")
print(d)
d.remove("x")
d.reverse()
print(d)
d.rotate(2)
print(d)
d.rotate(-3)
print(d)
d += [5]
d.extendleft("ab")
print(d, d + deque([1]), deque([1, 2]) * 2, 2 * deque([3], 1))
limited = deque(range(5), 3)
limited.append(7)
print(limited, limited.maxlen, limited.copy(), copy.copy(limited))
limited.appendleft(8)
print(limited)
limited *= 2
print(limited)
print(deque([1, 2]) == deque([1, 2]), deque([1]) == [1], deque([1]) != deque([2]), deque([1, 2]) < deque([1, 3]), deque([3]) >= deque([2]))
attempt("pop", lambda: deque().pop())
attempt("popleft", lambda: deque().popleft())
attempt("index", lambda: d[99])
attempt("slice", lambda: d[1:2])
attempt("missing", lambda: d.index("q"))
attempt("remove", lambda: d.remove("q"))
attempt("full", lambda: limited.insert(0, 1))
attempt("negative", lambda: deque([], -1))
attempt("add", lambda: d + [1])


def grow():
    for x in d:
        d.append(x)


attempt("grow", grow)
queue = deque()
total = 0
for k in range(3000):
    queue.append(k)
    queue.append(-k)
    if k % 3:
        total += queue.popleft() * 2 + queue.pop()
print(total, len(queue), sum(queue))
queue.clear()
print(queue)
own = deque([1])
own.append(own)
print(own)
own.pop()
own.extend(own)
print(own)
'''


def test_deque_agrees_with_cpython(tmp_path):
    expected = _cpython(tmp_path, PROGRAM)
    assert "grow RuntimeError deque mutated during iteration" in expected
    assert _native(tmp_path, PROGRAM) == expected
