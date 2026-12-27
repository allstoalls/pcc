"""A suspended ``yield from`` is stepped by the runtime and not by its body.

The state word says that the body waits in a delegation outside of every
handler. A value sent to it then goes to the iterator, under a frame record
that shows the body where it is suspended, and the body runs again for the
iterator's end, its error, ``throw`` and ``close``. The programs print what a
program can see of that, and CPython prints the same.
"""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

SEEN = '''
import sys, traceback


def stack():
    return [(frame.name, frame.lineno) for frame in traceback.extract_stack()[:-1] if frame.name != "<module>"]


def names(error):
    return [(frame.name, frame.lineno) for frame in traceback.extract_tb(error.__traceback__)]


def leaf():
    print("leaf", stack())
    got = yield 1
    print("got", got, stack())
    got = yield 2
    print("got", got, sys.exc_info()[0])
    return "leaf value"


def middle():
    value = yield from leaf()
    print("middle", value)
    value = yield from iter([3, 4])
    print("list", value)
    return "middle value"


def outer():
    value = yield from middle()
    print("outer", value)
    yield 5


steps = outer()
print(next(steps), steps.gi_frame.f_lineno, steps.gi_yieldfrom.__name__)
print(steps.send("hello"), steps.gi_running, steps.gi_suspended)
try:
    raise KeyError("being handled")
except KeyError:
    print(next(steps), sys.exc_info()[0])
print(next(steps), type(steps.gi_yieldfrom.gi_yieldfrom).__name__)
try:
    steps.send("x")
except AttributeError as error:
    print("AttributeError", error)
print(list(steps))


def fails():
    yield 1
    raise ValueError("inside")


def through():
    try:
        yield from fails()
    except ValueError as error:
        print("caught", error, names(error), error.__context__)
        yield "after"
    yield from fails()


steps = through()
try:
    for value in steps:
        print(value)
except ValueError as error:
    print("ended", error, names(error))
print(list(steps))


def sees():
    yield repr(sys.exc_info()[1])
    yield repr(sys.exc_info()[1])
    try:
        raise RuntimeError("new")
    except RuntimeError as error:
        yield repr(error.__context__)


def handler():
    try:
        raise OSError("outer handled")
    except OSError:
        yield from sees()
    yield from sees()


print(list(handler()))
try:
    raise LookupError("consumer")
except LookupError:
    print(list(handler()))


def reenter():
    try:
        yield 1
        next(around)
        yield 2
    except ValueError as error:
        print(error)
        yield 3


def wrap():
    yield from reenter()


around = wrap()
print(list(around))


class Counting:
    def __init__(self):
        self.count = 0

    def __iter__(self):
        return self

    def __next__(self):
        self.count += 1
        if self.count == 3:
            raise StopIteration("iterator value")
        return self.count

    def throw(self, error):
        print("throw", type(error).__name__)
        raise error

    def close(self):
        print("close")

    def send(self, value):
        print("send", value)
        return "sent"


def counting():
    print("value", (yield from Counting()))


steps = counting()
print(next(steps), steps.send("v"), next(steps))
steps.close()
steps = counting()
print(next(steps))
try:
    steps.throw(TypeError("thrown"))
except TypeError as error:
    print("TypeError", error)
print(list(counting()))


def closes():
    try:
        yield 1
        yield 2
    finally:
        print("cleanup")


def over():
    try:
        yield from closes()
    finally:
        print("outer cleanup")


steps = over(); next(steps); next(steps); steps.close()
steps = over(); next(steps); next(steps); del steps
steps = over(); next(steps); next(steps)
try:
    steps.throw(KeyError("k"))
except KeyError as error:
    print("KeyError", error)


def deep(count):
    if count:
        yield count
        yield from deep(count - 1)


print(sum(deep(200)))
try:
    print(sum(deep(5000)))
except RecursionError as error:
    print("RecursionError", error)


def swallow():
    while True:
        try:
            return (yield from fails())
        except ValueError:
            yield "again"


steps = swallow()
print([next(steps) for _ in range(5)])


def stops():
    yield 1
    raise StopIteration("bad")


def over_stops():
    yield from stops()


try:
    print(list(over_stops()))
except RuntimeError as error:
    print("RuntimeError", error, repr(error.__cause__), names(error))


def returns():
    yield 1
    return {"a": [1, 2]}


def shows():
    print((yield from returns()))
    for step in range(3, 9, 2):
        yield step
    for step in range(2, -3, -2):
        yield step


print(list(shows()))
print(sum(value for value in (index * index for index in range(10))))
'''

#: Each object is counted when it goes, so a reference too many or too few of a step shows.
OWNED = '''
import gc, weakref

born = 0
gone = 0


class Item:
    def __init__(self, number):
        global born
        born += 1
        self.number = number

    def __del__(self):
        global gone
        gone += 1


def items(count):
    for number in range(count):
        got = yield Item(number)
        if got is not None:
            yield got


def level(depth, count):
    kept = Item(-1)
    if depth:
        result = yield from level(depth - 1, count)
    else:
        result = yield from items(count)
    return kept, result


def run(depth, count, collect):
    total = 0
    steps = level(depth, count)
    for item in steps:
        if collect and item.number % collect == 0:
            gc.collect()
        total += item.number
    return total


print(run(4, 300, 0), born, gone)
print(run(4, 300, 7), born, gone)

steps = level(3, 10)
first = next(steps)
sent = Item(100)
back = steps.send(sent)
print(back is sent, born - gone)
del sent, back, first
steps.close()
del steps
print(born - gone)

# A generator that is suspended in a delegation and holds itself is a cycle.
class Holder:
    pass


def holding(holder):
    mine = holder
    yield from items(5)


def cycle():
    holder = Holder()
    holder.steps = holding(holder)
    holder.item = next(holder.steps)
    return weakref.ref(holder)


seen = [cycle() for _ in range(50)]
gc.collect()
print([ref() for ref in seen] == [None] * 50, born - gone)


def broken(count):
    yield from items(count)
    raise ValueError(Item(7))


def attempts():
    for _ in range(40):
        try:
            for item in broken(3):
                pass
        except ValueError as error:
            assert error.args[0].number == 7


attempts()
gc.collect()
print(born - gone)
'''

THREADS = '''
import gc, threading


def items(count):
    for number in range(count):
        yield [number, str(number)]


def level(depth, count):
    if depth:
        return (yield from level(depth - 1, count))
    yield from items(count)
    return count


totals = []
done = threading.Event()


def work(seed):
    total = 0
    for turn in range(6):
        for number, text in level(3 + seed % 3, 400):
            total += number + len(text)
    totals.append(total)


def collect():
    while not done.is_set():
        gc.collect()


# One generator that all of them step: each item goes to one of them.
shared = level(3, 3000)
lock = threading.Lock()
taken = []


def take():
    mine = []
    while True:
        with lock:
            item = next(shared, None)
        if item is None:
            break
        mine.append(item[0])
    taken.append(mine)


workers = [threading.Thread(target=work, args=(seed,)) for seed in range(4)]
workers += [threading.Thread(target=take) for _ in range(3)]
collector = threading.Thread(target=collect)
collector.start()
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
done.set()
collector.join()
print(totals, sorted(sum(taken, [])) == list(range(3000)))

# While a thread runs it, another one is refused, whichever level it asks.
entered, leave = threading.Event(), threading.Event()


def waits():
    yield 1
    entered.set()
    leave.wait()
    yield 2


def around():
    yield from waits()


steps = around()
next(steps)
stepping = threading.Thread(target=lambda: print("stepped", next(steps)))
stepping.start()
entered.wait()
try:
    next(steps)
except ValueError as error:
    print("ValueError", error)
leave.set()
stepping.join()
'''


@pytest.mark.parametrize("name, source", [("seen", SEEN), ("owned", OWNED), ("threads", THREADS)], ids=["seen", "owned", "threads"])
def test_a_program_sees_what_cpython_shows(tmp_path, threaded_pcc_runtime_archive, name, source):
    from pcc.frontends.python.pipeline import compile_python

    program, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    program.write_text(source, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(program)], capture_output=True, text=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, "")
    compile_python(str(program), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(threaded_pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, ""), values
