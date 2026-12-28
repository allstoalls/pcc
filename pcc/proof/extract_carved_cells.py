"""Read where a slab goes whose cells are all put back at once.

``python -m pcc.proof.extract_carved_cells`` reads ``_span_place``,
``pcc_allocator_put_small_object``, ``_carve_compact_cells`` and
``_publish_carved_cells`` of ``pcc/runtime/py/freestanding_allocator.py`` and
prints ``pcc/proof/carved_cells_source.py``. A test repeats this.

This translator is trusted, and so is that a slab which is linked in front of
a list and unlinked again leaves the list as it was. Both ways write the same
two words into each cell and the same head; only how often the slab is placed
differs, and that is what the translation keeps.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_allocator_side_cell import SOURCE
from pcc.proof.ways import Unsupported

EXPECTED = {
    "_span_place": '''
free_cells: i64 = load_i64(span, SPAN_FREE_CELLS_OFFSET)
cells: i64 = load_i64(span, 24)
wanted: i64 = 0
if free_cells >= cells:
    wanted = SPAN_LIST_EMPTY
elif free_cells * 2 >= cells:
    wanted = SPAN_LIST_SPARSE
elif free_cells > 0:
    wanted = SPAN_LIST_DENSE
previous: i64 = load_i64(span, SPAN_LIST_OFFSET)
if wanted == SPAN_LIST_SPARSE and (previous != wanted or free_cells == cells - 1
                                   or free_cells == cells * 3 // 4):
    if load_i64(span, SPAN_TRIM_QUEUED) == 0:
        queue = ptr_add(global_addr("pcc_allocator_sparse_trim_heads"), index * 8)
        store_ptr(span, SPAN_TRIM_NEXT, load_ptr(queue, 0))
        store_ptr(queue, 0, span)
        store_i64(span, SPAN_TRIM_QUEUED, 1)
if previous != wanted:
    _span_unlink(span, index)
    if wanted != 0:
        _span_link(span, index, wanted)
''',
    "_carve_compact_cells": '''
_initialize_compact_object(first, usable)
head = null()
cursor = first
index: i64 = 1
while index < count:
    cursor = ptr_add(cursor, stride)
    _initialize_compact_object(cursor, usable)
    store_i64(cursor, 8, FREE_LIST_POISON)
    store_ptr(cursor, 0, head)
    head = cursor
    index = index + 1
return head
''',
    "_publish_carved_cells": '''
store_ptr(span, SPAN_FREE_HEAD_OFFSET, head)
store_i64(span, SPAN_FREE_CELLS_OFFSET, cells)
_span_place(span, _object_magazine_class(usable))
''',
    "pcc_allocator_put_small_object": '''
span = pcc_gc_granule_span(ptr)
if ptr_is_null(span) != 0 or load_i64(span, 0) != 1:
    return
prefix: i64 = load_i64(span, SPAN_PREFIX_OFFSET)
if prefix == OBJECT_PREFIX_COMPACT:
    store_i64(ptr, GRANULE_MAPPING_SIZE_OFFSET, COMPACT_OBJECT_MARKER)
    atomic_store_i64(ptr, COMPACT_STATE_OFFSET, GC_STATE_FREE, "release")
elif prefix == OBJECT_PREFIX_LEGACY:
    store_i64(ptr, GRANULE_MAPPING_SIZE_OFFSET, -1)
    atomic_store_i64(ptr, GRANULE_STATE_OFFSET, GC_STATE_FREE, "release")
else:
    return
store_i64(ptr, 8, FREE_LIST_POISON)
store_ptr(ptr, 0, load_ptr(span, SPAN_FREE_HEAD_OFFSET))
store_ptr(span, SPAN_FREE_HEAD_OFFSET, ptr)
store_i64(span, SPAN_FREE_CELLS_OFFSET, load_i64(span, SPAN_FREE_CELLS_OFFSET) + 1)
_span_place(span, _object_magazine_class(usable))
''',
}
LISTS = {"SPAN_LIST_SPARSE", "SPAN_LIST_DENSE", "SPAN_LIST_EMPTY"}


def translate(allocator=SOURCE):
    tree = ast.parse(Path(allocator).read_text(encoding="utf-8"))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for name, text in EXPECTED.items():
        body = functions[name].body
        if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            body = body[1:]
        if [ast.unparse(node) for node in body] != [ast.unparse(node) for node in ast.parse(text).body]:
            raise Unsupported(name)
    lists = {ast.unparse(node.targets[0]): ast.literal_eval(node.value) for node in tree.body
             if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in LISTS}
    if set(lists) != LISTS or len({0, *lists.values()}) != 4:
        raise Unsupported("the lists of slabs")
    text = TEXT
    for name, number in lists.items():
        text = text.replace(name, str(number))
    return text


TEXT = '''"""The list and the trim queue of a slab after cells were put back.

Written by ``python -m pcc.proof.extract_carved_cells``. Do not edit: change
the allocator and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def wanted(free: Nat, cells: Nat) -> Nat:
    return SPAN_LIST_EMPTY if cells <= free else (SPAN_LIST_SPARSE if cells <= free * 2 else (SPAN_LIST_DENSE if 0 < free else 0))


def asked(sparse: Bool, same: Bool, mark: Bool) -> Bool:
    return (True if (False if same else True) else mark) if sparse else False


def queues(free: Nat, cells: Nat, previous: Nat) -> Bool:
    """Whether placing the slab puts it in the trim queue."""
    return asked(wanted(free, cells) == SPAN_LIST_SPARSE, previous == wanted(free, cells),
                 True if free == monus(cells, 1) else free == cells * 3 // 4)


def list_after(cells: Nat, puts: Nat) -> Nat:
    """The slab's list after ``puts`` cells went back one by one, from none."""
    match puts:
        case 0:
            return 0
        case _:
            return wanted(puts, cells)


def queued_after(cells: Nat, queued: Bool, puts: Nat) -> Bool:
    match puts:
        case 0:
            return queued
        case _:
            return True if queues(puts, cells, list_after(cells, puts - 1)) else queued_after(cells, queued, puts - 1)


def list_at_once(cells: Nat, free: Nat) -> Nat:
    return wanted(free, cells)


def queued_at_once(cells: Nat, queued: Bool, free: Nat) -> Bool:
    return True if queues(free, cells, 0) else queued
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
