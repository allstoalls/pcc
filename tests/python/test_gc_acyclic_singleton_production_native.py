"""Compare acyclic callback order and interior ownership with CPython."""
from pathlib import Path
import os
import subprocess
import sys

import pytest


PROGRAM = """
import gc
import sys
import weakref

events = []
class Node:
    def __init__(self, index):
        self.index = index
        self.child = None
    def __del__(self):
        events.append(self.index)

def build(count):
    head = Node(0)
    cursor = head
    kept = head
    refs = [weakref.ref(head)]
    for index in range(1, count):
        item = Node(index)
        cursor.child = item
        cursor = item
        refs.append(weakref.ref(item))
        if index == count // 2:
            kept = item
    return head, kept, refs

def main(count):
    gc.disable()
    head, interior, refs = build(count)
    head = None
    gc.collect()
    assert events == list(range(count // 2))
    assert interior is refs[count // 2]() and interior.index == count // 2
    interior = None
    gc.collect()
    assert events == list(range(count))
    for ref in refs:
        assert ref() is None
    print("released", len(events))
main(int(sys.argv[1]))
"""


@pytest.mark.integration
def test_acyclic_chain_keeps_interior_owner_and_finalizes_in_order(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "chain.py"
    source.write_text(PROGRAM)
    binary = tmp_path / "chain"
    compile_python(str(source),str(binary),backend="self",ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for length in ("1","17","65"):
        ref = subprocess.run([sys.executable, str(source), length], capture_output=True,
                             text=True, timeout=20)
        assert (ref.returncode, ref.stdout, ref.stderr) == (0, f"released {length}\n", "")
        actual = subprocess.run([binary,length], capture_output=True,text=True,
                                timeout=20, env=dict(os.environ,PATH="/nonexistent"))
        assert (actual.returncode, actual.stdout, actual.stderr) == (0, ref.stdout, ref.stderr)
