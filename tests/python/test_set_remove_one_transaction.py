"""set.pop, remove and discard take a key out in one table transaction.

Each went through the rooted operation: registered root frames, counted
leases on the receiver and the key, and a store plan. Emptying a set with
``pop`` cost 484 ns an element where CPython takes 21. The model of the
transactions is in test_set_container_lock.py; this program compares their
results with CPython's.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]

PROGRAM = r'''
import threading


class Key:
    alive = 0

    def __init__(self, value):
        self.value = value
        Key.alive += 1

    def __del__(self):
        Key.alive -= 1

    def __hash__(self):
        return hash(self.value)

    def __eq__(self, other):
        return self.value == (other.value if isinstance(other, Key) else other)


def drained(items):
    left = set(items)
    size = len(left)
    out = []
    while left:
        out.append(left.pop())
        size -= 1
        assert len(left) == size
    return sorted(map(str, out))


def errors():
    out = []
    for action in (lambda: set().pop(), lambda: {1}.remove(2), lambda: {"a"}.remove("b")):
        try:
            action()
        except KeyError as error:
            out.append(repr(error))
    left = {1, "x"}
    left.discard(5)
    left.discard("x")
    left.discard("x")
    out.append(left)
    return out


def mixed():
    left = {1, 2.0, "three", (4, 5), None, frozenset({6}), Key(7)}
    left.remove(True)       # equal to 1, another type
    left.discard(2)         # equal to 2.0
    left.discard(7)         # Key.__eq__ decides
    left.remove("th" + "ree")
    out = [len(left), None in left, (4, 5) in left, Key.alive]
    while left:
        left.pop()
    return out


def owners():
    left = {Key(i) for i in range(300)}
    kept = [left.pop() for _ in range(100)]
    out = [Key.alive, len(kept), len({k.value for k in kept})]
    while left:
        left.pop()
    out.append(Key.alive)
    kept.clear()
    out.append(Key.alive)
    return out


def worklist(n):
    todo, seen, steps = {0}, set(), 0
    while todo:
        node = todo.pop()
        if node in seen:
            continue
        seen.add(node)
        steps += 1
        for following in (node * 2 + 1, node * 2 + 2, node // 2):
            if following < n and following not in seen:
                todo.add(following)
    return steps, len(seen), sum(seen)


def churn(rounds):
    current = set()
    for i in range(rounds):
        current.add(i)
        current.add(str(i))
        if i % 3 == 0:
            current.discard(i - 5)
            current.discard(str(i - 7))
        if i % 1000 == 999:
            while len(current) > 10:
                current.pop()
    return len(current)


def threads():
    shared = set(range(8000))
    lists = [[] for _ in range(4)]

    def take(out, offset):
        for i in range(1500):
            out.append(shared.pop())
            shared.add(100000 + offset * 10000 + i)
            shared.discard(100000 + offset * 10000 + i - 3)

    running = [threading.Thread(target=take, args=(out, k)) for k, out in enumerate(lists)]
    for thread in running:
        thread.start()
    for thread in running:
        thread.join()
    first = [x for out in lists for x in out if x < 100000]
    return len(first) == len(set(first)), all(len(out) == 1500 for out in lists)


def main():
    print(drained(range(1000)) == sorted(map(str, range(1000))), drained("hello world"))
    print(drained([1.5, None, "a", (1, 2), 2**70]))
    print(errors())
    print(mixed(), Key.alive)
    print(owners())
    print(worklist(5000))
    print(churn(5000) <= 2010)
    print(threads())


main()
'''


@pytest.mark.integration
def test_a_compiled_program_agrees_with_cpython(tmp_path):
    source = tmp_path / "sets.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "sets"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(source), "-o", str(binary)],
        capture_output=True, text=True, timeout=900, cwd=ROOT,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")
