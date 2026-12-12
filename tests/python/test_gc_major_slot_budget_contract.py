"""A resumable list scan reads the current storage at the saved slot ordinal."""
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS
from tests.python.runtime_body_model import load_functions


def scanner():
    slots = []
    ns = dict(abi_constant=ABI_CONSTANTS.__getitem__, ptr_is_null=lambda p: p is None,
              is_tagged_int=lambda o: 0, load_ptr=lambda o, i: o[i],
              load_i64=lambda o, i: o[i], load_i32=lambda o, i: o[i],
              store_i64=lambda o, i, v: o.__setitem__(i,v),
              pcc_capi_is_cext_type_tag=lambda tag: 0,
              ptr_add=lambda obj, offset: (obj, offset),
              call_void_ptr_i64_ptr=lambda visitor, ptr, role, ctx: visitor(ptr, role, ctx))
    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_gc_object_slots.py"
    load_functions(path, {"pcc_gc_visit_object_slots_slice"}, ns)
    def scan(items, cursor, budget):
        owner = {8: ABI_CONSTANTS["object.type.list"], 16: len(items), 32: items}
        result = {}
        def visit(ptr, role, ctx):
            backing, offset = ptr
            assert ctx is slots and role == 1 and backing is items
            ctx.append(backing[offset // 8])
        assert ns["pcc_gc_visit_object_slots_slice"](owner,cursor,budget,visit,slots,result) == 1
        return result[0], result[8]
    return scan, slots


@pytest.mark.parametrize("width", [1, 4, 128])
def test_slot_budget_stops_before_unvisited_items(width):
    scan, slots = scanner()
    items = list(range(width + 2))
    assert scan(items, 0, width) == (width, width)
    assert slots == items[:width]
    assert scan(items, width, width + 2) == (-1, 2)
    assert slots == items


def test_resume_observes_replaced_and_shifted_backing_by_ordinal():
    scan, slots = scanner()
    assert scan([1,2,3,4], 0, 2) == (2,2)
    assert scan([20,30,40], 2, 10) == (-1,1)
    assert slots == [1,2,40]
    slots.clear()
    assert scan([20,30,40], 0, 10) == (-1,3)
    assert slots == [20,30,40]
