"""A local variable hides a module function of the same name.

Where a bare function name means the function's address, as in a ``c_ptr``
argument, a local of that name was passed as the function. On Windows
``os.utime`` gave SetFileTime the address of the runtime's ``handle`` function
in place of the file handle it had just opened.
"""

import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python

SOURCE = """import gc
import weakref

from pcc.extern import c_ptr, c_rawptr, c_size_t, extern
from pcc.unsafe import load_i64, stack_alloc, store_i64

memcpy = extern("memcpy", (c_ptr, c_ptr, c_size_t), c_rawptr)


def words(value: int) -> int:
    return value + 1


def notify(reference):
    print("module function")


def copied() -> int:
    source = stack_alloc(8)
    store_i64(source, 0, 41)
    words = stack_alloc(8)
    memcpy(words, source, 8)
    return load_i64(words, 0)


class Item:
    pass


def watched():
    events = []

    def told(reference):
        events.append("local function")

    notify = told
    item = Item()
    reference = weakref.ref(item, notify)
    del item
    gc.collect()
    print(events, reference() is None)


print(copied(), words(1))
watched()
"""


@pytest.mark.integration
def test_a_local_hides_the_function_of_its_name(tmp_path):
    source = tmp_path / "shadow.py"
    source.write_text(SOURCE)
    program = tmp_path / "shadow"
    compile_python(str(source), str(program), backend="self", ir_scaffold_mode="on")
    result = subprocess.run([str(program)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "41 2\n['local function'] True\n", "")
