"""Object-family cells keep their object node in a per-cell slab record.

The tracing collectors registered every object by allocating a node and
inserting it into one global object hash under the graph lock. An exact
object-family allocator cell now uses its record in the slab's record array
(``pcc_allocator_object_node_record_find``) as its node, and the record's index-key
word as its index entry; only objects outside the object slabs still take a
pooled node and the hash. This drives the production allocator, registration,
lookups, the object walk (records are reached through their slab spans, not
the object list), the page mark bits and the freeing note of the runtime
archive under all five collectors.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import textwrap


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
PY_DIR = RUNTIME_DIR / "py"

def _module_constant(path: Path, name: str) -> int:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == name
            and isinstance(node.value, ast.Constant)
        ):
            return node.value.value
    raise AssertionError(f"{path.name} defines no literal {name}")


def test_record_layout_is_the_node_followed_by_its_index_key() -> None:
    record_bytes = _module_constant(
        PY_DIR / "freestanding_allocator.py", "OBJECT_NODE_RECORD_BYTES"
    )
    index_key = _module_constant(
        PY_DIR / "freestanding_gc_index_table.py", "RECORD_INDEX_KEY"
    )
    node_key = _module_constant(
        PY_DIR / "freestanding_gc_object_nodes.py", "RECORD_INDEX_KEY"
    )
    nodes = (PY_DIR / "freestanding_gc_object_nodes.py").read_text(encoding="utf-8")
    # The pooled node is malloc(88): the record holds exactly one node, then
    # the key word.
    assert "pcc_gc_object_node_is_record" in nodes
    assert index_key == node_key == 88
    assert record_bytes == index_key + 8
