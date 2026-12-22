"""A finalizer may store its object in something that becomes garbage at once.

The collector then finds the object unreachable a second time, but the object
that holds it was not part of the batch: it is freed by a later collection and
its own finalizer reads what it holds. CPython rechecks the batch alone
(gc.c, handle_resurrected_objects), so references from outside keep an object.
"""
from __future__ import annotations

import subprocess
import sys

import pytest


PROGRAM = '''import gc
import weakref


class Keeper:
    def __init__(self, name):
        self.name = name
        self.me = self
        self.kept = None

    def __del__(self):
        kept = self.kept
        print("keeper", self.name, "keeps", kept.name, kept.data)


class Item:
    def __init__(self, name):
        self.name = name
        self.data = [name, name + "!"]
        self.me = self

    def __del__(self):
        global keeper
        keeper.kept = self
        keeper = None
        print("item", self.name, "stored")


class Plain:
    def __init__(self, name):
        self.name = name
        self.data = [name, name + "!"]
        self.me = self


keeper = None
watch = None


def after_callback(ref):
    # The callback runs for an object of the batch, which it cannot reach. It
    # makes another object garbage.
    global keeper
    print("callback", keeper.kept.name)
    keeper = None


def by_finalizer(generation):
    global keeper
    keeper = Keeper("k%d" % generation)
    Item("i%d" % generation)
    print("first")
    gc.collect(generation)
    filler = [[str(i), str(i) + "x"] for i in range(2000)]
    print("second", len(filler))
    gc.collect()
    print("third")
    gc.collect()


def by_callback():
    global keeper, watch
    keeper = Keeper("c")
    keeper.kept = Plain("p")
    seen = Plain("seen")
    watch = weakref.ref(seen, after_callback)
    del seen
    gc.collect()
    filler = [[str(i), str(i) + "y"] for i in range(2000)]
    print("dropped", len(filler), watch() is None)
    gc.collect()
    print("end")


gc.collect()
by_finalizer(2)
by_finalizer(0)
by_callback()
'''


@pytest.mark.integration
def test_the_keeper_reads_a_live_object(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "keeper.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0 and "keeper k0 keeps i0" in expected.stdout
    binary = tmp_path / "keeper"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")
