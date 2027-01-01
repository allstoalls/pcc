"""Read how the only thread of a process makes a list of up to four items, on the short way and on the long one.

``python -m pcc.proof.extract_list_birth`` reads ``_native_body_py_list_new``
and ``_list_allocate_unpublished`` in ``py_list.py`` and prints
``pcc/proof/list_birth_source.py``. A test repeats this. ``ways.py`` goes
through the functions; the tables below belong to what is trusted.

Known here: the process has one thread, and the list is for four items or
fewer. The long way keeps the list in a slot of its frame that a collection
reads, and gives it back from there. No collection comes in between, so that
the slot is this call's own and no event.
"""
from __future__ import annotations

import sys

from pcc.proof.ways import RUNTIME, Ways, events, functions_of, written

FILE, MAKE = "py_list.py", "_native_body_py_list_new"
MODE = "load_i32(global_addr('pcc_gc_list_container_mode'), 0)"
TRACK, BEGIN = "Tell()", "slots = stack_alloc(16)"


def ways(functions):
    short = Ways(functions, {
        "initial_capacity > 134217728": False, "initial_capacity <= 4": True, "pcc_gc_counts_alone()": True, MODE: "inline", "ptr_is_null(made)": "(not cell)",
    }, {
        "made = pcc_gc_alloc(PYLISTOBJECT_SIZE + 4 * C_POINTER_SIZE, PY_TYPE_LIST, 0)": "Cell()",
        "store_i64(made, PYLISTOBJECT_CAPACITY_OFFSET, 4)": "Four()", "store_ptr(made, PYLISTOBJECT_ITEMS_OFFSET, inline_items)": "Inline()",
        "py_gc_track(made)": TRACK,
    }, quiet=("inline_items = ptr_add(made, PYLISTOBJECT_SIZE)",), stops={BEGIN: ("declined", None)})
    whole = Ways(functions, {
        "initial_capacity > 134217728": False, "initial_capacity <= 4": False, MODE: "inline", "cap == 4": True,
        "ptr_is_null(load_ptr(slots, 0))": "(not cell)", "inline": "inline", "-1": True,
    }, {
        "store_ptr(slots, 0, pcc_gc_alloc(object_size, PY_TYPE_LIST, 0))": "Cell()", "store_i64(l, PYLISTOBJECT_LENGTH_OFFSET, 0)": "Empty()",
        "store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, null())": "NoItems()", "store_i64(l, PYLISTOBJECT_CAPACITY_OFFSET, cap)": "Four()",
        "store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, ptr_add(l, PYLISTOBJECT_SIZE))": "Inline()", "py_gc_track(l)": TRACK,
    }, quiet=(
        BEGIN, "memset(slots, 0, 16)", "pcc_gc_native_frame_bind_map(global_addr('pcc_list_factory_owned_map'), slots)", "l = load_ptr(slots, 0)",
        # The capacity is 4 here, and the size is that of the short way where the items are in the list.
        "cap: i64 = i64(initial_capacity)", "if cap < 4:\n    cap = 4", "inline: int = 0", "object_size: int = PYLISTOBJECT_SIZE", "inline = 1",
        "object_size = object_size + 4 * C_POINTER_SIZE",
    ), into=("_list_allocate_unpublished",), substitutions=("i64(initial_capacity)",), stops={
        "stride: i64 = i64(C_POINTER_SIZE)": (0, "Apart()"), "return _list_factory_finish(slots, 0)": ("error", None),
        "return _list_factory_finish(slots, 1)": ("made", None),
    })
    return short, whole


def translate(root=RUNTIME):
    short, whole = ways(functions_of(root, FILE))
    text = HEADER
    for name, about, read, answers in (
        ("make_alone", "The start of the function, up to where the long way begins.", short, {"'declined'": "False", "made": "True"}),
        ("make", "The long way.", whole, {"'made'": "True", "'error'": "False"}),
    ):
        text += written(name, about, read.write(MAKE, answers), ("inline", "cell"))
        read.nothing_left()
    return text


HEADER = '''"""How the only thread makes a list of up to four items, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_list_birth``. Do not edit: change the
runtime and write it again. A function answers whether there is a list, with
the list of what it did. ``inline``: a list keeps its first four items in its
own cell; ``cell``: there is memory for it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
''' + events((
    ("Cell", "``pcc_gc_alloc``: a cell that is zero after its header, or none."), ("Empty", "The length is 0."), ("NoItems", "The list has no items' table."),
    ("Four", "There is room for four items."), ("Inline", "The table is the end of the cell."), ("Apart", "The table is a block of its own."),
    ("Tell", "``py_gc_track``."),
))


if __name__ == "__main__":
    sys.stdout.write(translate())
