"""A fused exact verdict releases cycles and keeps live and resurrected owners."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


PROGRAM = """
import gc
import weakref
from pcc.extern import extern,c_int64
count = extern("pcc_gc_deferred_free_counter", (c_int64,), c_int64)
retained = []
seen = []
class Node:
    def __init__(self, name):
        self.name = name
        self.peer = self
    def __del__(self):
        seen.append(self.name)
        if self.name == 1: retained.append(self)
def make(name):
    obj = Node(name)
    return weakref.ref(obj)
gc.disable()
live = Node(3)
dead = make(0)
saved = make(1)
gc.collect()
assert dead() is None and saved() is retained[0] and live.peer is live
assert sorted(seen) == [0, 1]
retained.clear()
gc.collect()
assert saved() is None and sorted(seen) == [0, 1]
assert count(0) == 0 and count(1) == 0 and count(2) == 0
print("terminal owners ok")
"""


@pytest.mark.integration
def test_exact_collection_keeps_live_and_resurrected_owners(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "exact.py"
    source.write_text(PROGRAM)
    binary = tmp_path / "exact"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    result = subprocess.run([binary], capture_output=True,text=True,timeout=30,
                            env=dict(os.environ, PATH="/nonexistent"))
    assert (result.returncode,result.stdout,result.stderr) == (0,"terminal owners ok\n","")
