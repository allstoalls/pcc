"""Word 40 of a function object is the static descriptor of its definition.

It is not an object, so freeing a function must not count it and the collector
must not visit it. Both once did, because the word used to be a reference. On
macOS the high half of a static address reads as the flag of an immortal
object, which hid the write; the audit of refcount operations reports it on
every target.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROGRAM = '''\
import gc
import weakref


def make(value):
    def inner(step=1):
        """The definition's text."""
        return value + step
    return inner


class Holder:
    def __init__(self, value):
        self.call = lambda: value


names = []
for number in range(3):
    function = make(number)
    names.append((function(), function.__code__.co_name, function.__doc__))
    del function
print(names)
gone = weakref.ref(make(5))
print(gone() is None, Holder(4).call())
cycle = []
cycle.append(make(cycle))
del cycle
gc.collect()
print(make(1).__code__ is make(2).__code__, make(3).__code__.co_firstlineno)
'''


@pytest.mark.integration
def test_freeing_a_function_leaves_its_definition_alone(tmp_path, pcc_runtime_archive, python_program_compiler):
    path = tmp_path / "definition_word.py"
    path.write_text(PROGRAM)
    output = tmp_path / "definition_word"
    python_program_compiler(str(path), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    reference = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
    assert (reference.returncode, reference.stderr) == (0, "")
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30,
                            env=dict(os.environ, PCC_GC_REFCOUNT_PROVENANCE_PROBE="2"))
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")
