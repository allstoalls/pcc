"""A for-loop inside a generator or coroutine releases its iterator.

The iterator lives in a hidden rooted local that is saved with the frame.
It was stored with a plain write and never cleared, so the loop's iterator
(and its source) stayed alive until the generator finished, and entering the
loop statement again overwrote the previous iterator without releasing it.
A coroutine that ran ``for index in range(20)`` once per message leaked
about 900 bytes per message. CPython drops the iterator when the loop exits.
"""

import re
import subprocess
import sys

from pcc.frontends.python.pipeline import compile_python

SOURCE = '''import asyncio
import gc
import weakref


class Item:
    pass


class Counter:
    def __init__(self, limit) -> None:
        self.limit = limit
        self.index = 0

    def __iter__(self):
        return self

    def __next__(self):
        if self.index >= self.limit:
            raise StopIteration
        self.index += 1
        return self.index


class AsyncCounter:
    def __init__(self, limit) -> None:
        self.limit = limit
        self.index = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.index >= self.limit:
            raise StopAsyncIteration
        self.index += 1
        return self.index


def make_items():
    return [Item(), Item()]


def after_break():
    for item in make_items():
        first = weakref.ref(item)
        break
    item = None
    gc.collect()
    yield first() is None


def after_exhaustion():
    for item in make_items():
        last = weakref.ref(item)
    item = None
    gc.collect()
    yield last() is None


def native_iterator_after_loop():
    counter = Counter(3)
    ref = weakref.ref(counter)
    total = 0
    for value in counter:
        total += value
    counter = None
    gc.collect()
    yield total == 6 and ref() is None


def reentered(refs):
    for _ in range(3):
        counter = Counter(2)
        refs.append(weakref.ref(counter))
        for value in counter:
            pass
        counter = None
        yield value


async def async_iterator_after_loop():
    counter = AsyncCounter(3)
    ref = weakref.ref(counter)
    total = 0
    async for value in counter:
        total += value
    counter = None
    gc.collect()
    return total == 6 and ref() is None


async def coroutine_reentered(refs):
    for _ in range(3):
        counter = Counter(2)
        refs.append(weakref.ref(counter))
        for value in counter:
            await asyncio.sleep(0)
        counter = None
    return value


print("break released", next(after_break()))
print("exhaustion released", next(after_exhaustion()))
print("native iterator released", next(native_iterator_after_loop()))
refs = []
print("reentered values", list(reentered(refs)))
gc.collect()
print("reentered released", all(ref() is None for ref in refs))
print("async for released", asyncio.run(async_iterator_after_loop()))
refs = []
print("coroutine result", asyncio.run(coroutine_reentered(refs)))
gc.collect()
print("coroutine reentered released", all(ref() is None for ref in refs))
'''

EXPECTED = (
    "break released True\n"
    "exhaustion released True\n"
    "native iterator released True\n"
    "reentered values [2, 2, 2]\n"
    "reentered released True\n"
    "async for released True\n"
    "coroutine result 2\n"
    "coroutine reentered released True\n"
)


def test_generator_loop_iterator_is_released_in_ir(tmp_path):
    path = tmp_path / "generator_for_iter.py"
    output = tmp_path / "generator_for_iter.ll"
    path.write_text('''async def loop(n):
    total = 0
    for index in range(n):
        total += index
    return total
''')
    compile_python(str(path), str(output), emit_llvm_only=True)
    text = output.read_text()
    body = re.search(r"define [^\n]*@user_[^\n]*_loop__gen_resume\(.*?\n\}", text, re.S)[0]
    # The new iterator is moved into the hidden slot, releasing any old one...
    assert re.search(r"@pcc_gc_store_root_take\(ptr %__pcc_for_iter_\w+", body)
    assert not re.search(r"store ptr %for\.obj\.iter[\w.]*, ptr %__pcc_for_iter", body)
    # ...and the slot is cleared when the loop exits.
    assert re.search(r"@pcc_gc_store_root\(ptr %__pcc_for_iter_\w+[\w.]*, ptr null\)", body)


def test_generator_loop_iterator_is_released_natively(tmp_path, pcc_runtime_archive):
    source = tmp_path / "generator_for_release.py"
    binary = tmp_path / "generator_for_release"
    source.write_text(SOURCE, encoding="utf-8")
    cpython = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=60
    )
    assert cpython.returncode == 0, cpython.stderr
    assert cpython.stdout == EXPECTED
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout == EXPECTED
