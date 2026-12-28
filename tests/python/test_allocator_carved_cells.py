"""A slab's cells are chained at once as putting back one after the other does.

The production functions run on a model of the memory. The words of the slab,
of its span and of the lists of spans have to be the same as after the loop
that called ``pcc_allocator_put_small_object`` for each cell but the first.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.python.runtime_body_model import load_functions

ALLOCATOR = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_allocator.py"
SLAB, SPAN, OTHER, GLOBALS = 0x100000, 0x200000, 0x210000, 0x300000
NAMES = {"_carve_compact_cells", "_publish_carved_cells", "_initialize_compact_object", "pcc_allocator_put_small_object", "_object_magazine_class",
         "_span_place", "_span_unlink", "_span_link", "_span_list_slot"}
CLASSES = [16, 32, 48, 64, 80, 128, 256, 512, 1024, 2048, 4096, 8192, 16384]


class Machine:
    def __init__(self):
        self.memory, self.names = {}, {}

        def store(where, offset, value, order=None):
            self.memory[where + offset] = value

        def load(where, offset, order=None):
            return self.memory.get(where + offset, 0)

        self.functions = {
            "i64": int, "c_ptr": int, "null": lambda: 0, "ptr_is_null": lambda pointer: int(pointer == 0),
            "ptr_eq": lambda left, right: int(left == right), "ptr_add": lambda pointer, offset: pointer + offset,
            "logical_shift_right_i64": lambda value, by: value >> by, "global_addr": self.global_addr,
            "store_i64": store, "store_ptr": store, "atomic_store_i64": store, "load_i64": load, "load_ptr": load, "atomic_load_i64": load,
            "pcc_gc_granule_span": lambda pointer: SPAN,
        }
        load_functions(ALLOCATOR, NAMES, self.functions)

    def global_addr(self, name):
        return self.names.setdefault(name, GLOBALS + 4096 * len(self.names))

    def slab(self, usable, *, queued=0, neighbour=False):
        """A span without free cells, alone or with another one in each list."""
        f = self.functions
        store = f["store_i64"]
        stride = usable + f["OBJECT_PREFIX_COMPACT"]
        for offset, value in ((0, 1), (8, stride), (16, SLAB), (24, 65536 // stride), (f["SPAN_PREFIX_OFFSET"], f["OBJECT_PREFIX_COMPACT"]),
                              (f["SPAN_TRIM_QUEUED"], queued)):
            store(SPAN, offset, value)
        index = f["_object_magazine_class"](usable)
        if neighbour:
            for number, name in enumerate(("SPAN_LIST_SPARSE", "SPAN_LIST_DENSE", "SPAN_LIST_EMPTY")):
                other = OTHER + 0x1000 * number
                store(other, 0, 1)
                f["_span_link"](other, index, f[name])
        return SLAB + f["OBJECT_PREFIX_COMPACT"], stride, 65536 // stride


def one_by_one(machine, first, usable, stride, count):
    f = machine.functions
    for number in range(count):
        f["_initialize_compact_object"](first + number * stride, usable)
    for number in range(1, count):
        f["pcc_allocator_put_small_object"](first + number * stride, usable)


def at_once(machine, first, usable, stride, count):
    f = machine.functions
    head = f["_carve_compact_cells"](first, usable, stride, count)
    f["_publish_carved_cells"](SPAN, head, count - 1, usable)


@pytest.mark.parametrize("neighbour", [False, True])
@pytest.mark.parametrize("queued", [0, 1])
@pytest.mark.parametrize("usable", CLASSES)
def test_the_memory_is_that_of_putting_back_each_cell(usable, queued, neighbour):
    results = []
    for fill in (one_by_one, at_once):
        machine = Machine()
        first, stride, count = machine.slab(usable, queued=queued, neighbour=neighbour)
        fill(machine, first, usable, stride, count)
        names = {address: name for name, address in machine.names.items()}
        results.append({((names[address & ~4095], address & 4095) if address >= GLOBALS else address): value for address, value in machine.memory.items() if value})
    assert results[0] == results[1]
    assert sum(1 for address in results[1] if isinstance(address, int) and address < SPAN) > count
