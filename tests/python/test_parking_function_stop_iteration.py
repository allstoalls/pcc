"""A function that can wait on a lock raises StopIteration as any other does:
it reaches the caller and is not taken for the function's return."""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAM = '''
import collections
import threading


class Results:
    """An iterator that waits for its next item, as multiprocessing's are."""

    def __init__(self):
        self.condition = threading.Condition(threading.Lock())
        self.items = collections.deque()
        self.ended = False

    def __iter__(self):
        return self

    def next(self, timeout=None):
        with self.condition:
            while not self.items:
                if self.ended:
                    raise StopIteration from None
                if not self.condition.wait(timeout):
                    raise TimeoutError("nothing came")
            return self.items.popleft()

    __next__ = next

    def feed(self, count):
        for number in range(count):
            with self.condition:
                self.items.append(number)
                self.condition.notify()
        with self.condition:
            self.ended = True
            self.condition.notify()


def ends(event, *args):
    if args:
        raise StopIteration(*args)
    event.wait()
    return "waited"


def started(count):
    results = Results()
    threading.Thread(target=results.feed, args=(count,)).start()
    return results


print(list(started(3)), [number for number in started(3)], sum(started(4)))
results = started(1)
print(next(results), next(results, "none"))
event = threading.Event()
event.set()
print(ends(event))
for call in (results.next, lambda: next(results), lambda: ends(event, 5), lambda: ends(event, 5, 6), lambda: Results().next(0.01)):
    try:
        print("value", call())
    except StopIteration as error:
        print("stop", error.value, error.args)
    except TimeoutError as error:
        print(error)


def generator():
    yield results.next()


try:
    next(generator())
except RuntimeError as error:
    print(error, type(error.__cause__).__name__)
'''


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "program.py", tmp_path / "program"
    source.write_text(_PROGRAM, encoding="utf-8")
    want = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert want.returncode == 0, want.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    got = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (got.returncode, got.stdout, got.stderr) == (0, want.stdout, want.stderr)
