"""A replaced class attribute outlives every cached borrow of it.

The attribute caches keep the address of what a class namespace holds. The
namespace write used to release the old value before the cache epoch moved,
so a read from that value's own ``__del__`` found the dying object, and a read
on another carrier could find freed memory.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python


REENTRANT = """
class Box:
    def __init__(self, n):
        self.n = n

    def __del__(self):
        try:
            seen.append((self.n, Holder().attr.n))
        except AttributeError:
            seen.append((self.n, None))


class Holder:
    attr = None


class Child(Holder):
    pass


seen = []


def main():
    holder = Holder()
    child = Child()
    for n in range(1, 5):
        Holder.attr = Box(n)
        print(holder.attr.n, holder.attr.n, child.attr.n, child.attr.n, seen)
    del Holder.attr
    print(seen, hasattr(holder, "attr"))


main()
"""

RACE = """
import pcc.virtual_thread as vt
from pcc.extern import extern, c_int64

pause = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)


class Box:
    def __init__(self, n):
        self.n = n


class Holder:
    attr = Box(0)

    def method(self):
        return 1


def writer(base):
    index = 0
    while index < 400:
        Holder.attr = Box(base + index)
        index += 1
    return 0


def reader(rounds):
    bad = 0
    holder = Holder()
    while rounds:
        index = 0
        while index < 100:
            if holder.attr.n < 0 or Holder().attr.n < 0 or holder.method() != 1:
                bad += 1
            index += 1
        rounds -= 1
    return bad


def main():
    tasks = []
    for group in range(8):
        tasks.append(vt.spawn(writer, group * 1000))
        tasks.append(vt.spawn(reader, 10))
    assert vt.carrier_pool_start(4) == 4
    bad = 0
    for task in tasks:
        while vt.outcome(task) == vt.OUTCOME_PENDING:
            pause(200000)
        bad += vt.result(task)
    assert vt.carrier_pool_stop() == 4
    print(bad)


main()
"""


def _build(tmp_path, name, text, archive):
    source = tmp_path / (name + ".py")
    source.write_text(text, encoding="utf-8")
    binary = tmp_path / name
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(archive))
    return source, binary


def test_a_finalizer_reads_the_new_class_attribute(tmp_path, pcc_runtime_archive):
    source, binary = _build(tmp_path, "reentrant", REENTRANT, pcc_runtime_archive)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (native.returncode, native.stdout) == (0, expected.stdout), native.stderr


@pytest.mark.integration
def test_carriers_read_a_class_attribute_that_others_replace(tmp_path, threaded_pcc_runtime_archive):
    _, binary = _build(tmp_path, "race", RACE, threaded_pcc_runtime_archive)
    for _ in range(6):
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
        assert (native.returncode, native.stdout) == (0, "0\n"), native.stderr
