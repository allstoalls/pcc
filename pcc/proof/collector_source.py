"""The collector's verdict, translated from the runtime's source.

Written by ``python -m pcc.proof.extract``. Do not edit: change
``freestanding_gc_backend0_slots.py`` or
``freestanding_gc_backend0_collector.py`` or
``freestanding_gc_mapped_roots.py`` and write it again.

``Global(0)`` is ``pcc_gc_backend0_subset_active``.
``Global(1)`` is ``pcc_gc_full_marking``.
``Global(2)`` is ``pcc_gc_backend0_subset_pairs``.
``Global(3)`` is ``pcc_gc_scheduler_root_head``.
``Global(4)`` is ``pcc_gc_backend3_oldify_suspended``.
``Global(5)`` is ``pcc_gc_backend0_subset_count``.
``Global(6)`` is ``py_gc_head``.
``Global(7)`` is ``pcc_gc_root_slots``.
``Global(8)`` is ``pcc_gc_root_count``.
``Global(9)`` is ``pcc_gc_frame_head``.
``Global(10)`` is ``pcc_gc_continuation_root_head``.
"""
from __future__ import annotations

from pcc.proof.integer import int_add, int_eq, int_lt, int_mul, int_sub
from pcc.proof.memory import (
    Bits, Count, Done, Fault, Flags, Global, Link, Memory, Null, Out, Ptr, State, Unfinished,
    World, bind, carve, copy_words, flags_and, flags_not, flags_or, flags_zero, free, is_null, is_tagged, item,
    load_i32, load_i64, load_number, load_ptr, malloc, same_ptr, store, visit_frames, visit_slots,
)
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


def in_collection(w: World, m: Memory, node: Ptr) -> Out[Int]:
    return (Done(m, nonneg(0)) if is_null(node) else bind(load_i32(m, node, 16), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda bits: (Done(m, nonneg(0)) if (not flags_zero(flags_and(bits, Bits(False, False, False, False, False, False, True)))) else bind(load_i32(m, Global(0), 0), lambda m: lambda t2: (Done(m, nonneg(1)) if flags_zero(t2) else Done(m, (nonneg(1) if (not flags_zero(flags_and(bits, Bits(False, False, True, False, False, False, False)))) else nonneg(0)))))))))


def pcc_gc_backend0_subtract_slot(w: World, m: Memory, slot: Ptr, role: Int, context: Ptr) -> Out[Unit]:
    return (Done(m, Tt()) if (role == nonneg(3)) else bind(load_ptr(m, slot, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda child: (Done(m, Tt()) if (is_null(child) or is_tagged(child)) else bind(Done(m, w.node_of(child)), lambda m: lambda node: bind(in_collection(w, m, node), lambda m: lambda t2: bind((bind(load_i64(m, node, 8), lambda m: lambda t3: bind(store(m, node, 8, Count((t3 - nonneg(1)))), lambda m: lambda _: Done(m, Tt()))) if (not (t2 == nonneg(0))) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt()))))))))


def pcc_gc_backend0_visit_subtract(w: World, m: Memory, o: Ptr) -> Out[Unit]:
    return (Done(m, Tt()) if (is_null(o) or is_tagged(o)) else bind(visit_slots(lambda m: lambda slot: lambda role: pcc_gc_backend0_subtract_slot(w, m, slot, role, Null()), m, w.slots_of(o)), lambda m: lambda _: Done(m, Tt())))


def pcc_gc_backend0_mark_slot(fuel: Nat, w: World, m: Memory, slot: Ptr, role: Int, context: Ptr) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (Done(m, Tt()) if (role == nonneg(3)) else bind(load_ptr(m, slot, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda child: (Fault() if is_null(context) else (Done(m, Tt()) if (is_null(child) or is_tagged(child)) else bind(Done(m, w.node_of(child)), lambda m: lambda node: bind(in_collection(w, m, node), lambda m: lambda t2: bind((Done(m, True) if (t2 == nonneg(0)) else bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, (not flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))))), lambda m: lambda t4: (Done(m, Tt()) if t4 else bind(load_i32(m, node, 16), lambda m: lambda t5: bind(store(m, node, 16, State(flags_or(t5, Bits(True, False, False, False, False, False, False)))), lambda m: lambda _: bind(load_i64(m, context, 8), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda count: bind(load_i64(m, context, 16), lambda m: lambda t7: bind(Done(m, t7), lambda m: lambda capacity: (bind(malloc(w, m, (capacity * nonneg(16))), lambda m: lambda t8: bind(Done(m, t8), lambda m: lambda grown: (bind(visit_slots(lambda m: lambda slot: lambda role: pcc_gc_backend0_mark_slot(fuel - 1, w, m, slot, role, context), m, w.slots_of(child)), lambda m: lambda _: Done(m, Tt())) if is_null(grown) else bind(load_ptr(m, context, 0), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda items: bind(copy_words(m, grown, items, capacity), lambda m: lambda _: bind(load_ptr(m, context, 24), lambda m: lambda t10: bind((bind(free(m, items), lambda m: lambda _: Done(m, Tt())) if (not same_ptr(items, t10)) else Done(m, Tt())), lambda m: lambda _: bind(store(m, context, 0, Link(grown)), lambda m: lambda _: bind(store(m, context, 16, Count((capacity * nonneg(2)))), lambda m: lambda _: bind(load_ptr(m, context, 0), lambda m: lambda t11: bind(store(m, item(t11, (count * nonneg(8))), 0, Link(child)), lambda m: lambda _: bind(store(m, context, 8, Count((count + nonneg(1)))), lambda m: lambda _: Done(m, Tt())))))))))))))) if (count == capacity) else bind(load_ptr(m, context, 0), lambda m: lambda t12: bind(store(m, item(t12, (count * nonneg(8))), 0, Link(child)), lambda m: lambda _: bind(store(m, context, 8, Count((count + nonneg(1)))), lambda m: lambda _: Done(m, Tt()))))))))))))))))))))


def pcc_gc_backend0_mark_reachable_loop1(fuel: Nat, w: World, m: Memory, worklist: Ptr, count: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(Done(m, (count - nonneg(1))), lambda m: lambda count: bind(store(m, worklist, 8, Count(count)), lambda m: lambda _: bind(load_ptr(m, worklist, 0), lambda m: lambda t10: bind(load_ptr(m, item(t10, (count * nonneg(8))), 0), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda item_: bind(visit_slots(lambda m: lambda slot: lambda role: pcc_gc_backend0_mark_slot(fuel, w, m, slot, role, worklist), m, w.slots_of(item_)), lambda m: lambda _: bind(load_i64(m, worklist, 8), lambda m: lambda t11: bind(Done(m, t11), lambda m: lambda count: pcc_gc_backend0_mark_reachable_loop1(fuel - 1, w, m, worklist, count))))))))) if (nonneg(0) < count) else Done(m, Tt()))


def pcc_gc_backend0_mark_reachable(fuel: Nat, w: World, m: Memory, o: Ptr) -> Out[Unit]:
    return (Done(m, Tt()) if (is_null(o) or is_tagged(o)) else bind(load_i32(m, Global(1), 0), lambda m: lambda t1: (Fault() if (not flags_zero(t1)) else bind(Done(m, w.node_of(o)), lambda m: lambda node: bind(in_collection(w, m, node), lambda m: lambda t2: bind((Done(m, True) if (t2 == nonneg(0)) else bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, (not flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))))), lambda m: lambda t4: (Done(m, Tt()) if t4 else bind(load_i32(m, node, 16), lambda m: lambda t5: bind(store(m, node, 16, State(flags_or(t5, Bits(True, False, False, False, False, False, False)))), lambda m: lambda _: bind(carve(m, nonneg(32)), lambda m: lambda worklist: bind(bind(carve(m, nonneg(512)), lambda m: lambda inline: bind(bind(store(m, worklist, 0, Link(inline)), lambda m: lambda _: bind(store(m, worklist, 8, Count(nonneg(0))), lambda m: lambda _: bind(store(m, worklist, 16, Count(nonneg(64))), lambda m: lambda _: bind(store(m, worklist, 24, Link(inline)), lambda m: lambda _: bind(visit_slots(lambda m: lambda slot: lambda role: pcc_gc_backend0_mark_slot(fuel, w, m, slot, role, worklist), m, w.slots_of(o)), lambda m: lambda _: bind(load_i64(m, worklist, 8), lambda m: lambda t8: bind(Done(m, t8), lambda m: lambda count: bind(pcc_gc_backend0_mark_reachable_loop1(fuel, w, m, worklist, count), lambda m: lambda _: bind(load_ptr(m, worklist, 0), lambda m: lambda t12: bind(Done(m, t12), lambda m: lambda items: bind((bind(free(m, items), lambda m: lambda _: Done(m, Tt())) if (not same_ptr(items, inline)) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt())))))))))))), lambda m: lambda t7: bind(free(m, inline), lambda m: lambda _: Done(m, t7)))), lambda m: lambda t6: bind(free(m, worklist), lambda m: lambda _: Done(m, t6)))))))))))))


def subset_node(w: World, m: Memory, index: Int) -> Out[Ptr]:
    return bind(load_ptr(m, Global(2), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda pairs: bind(Done(m, item(pairs, (index * nonneg(16)))), lambda m: lambda record: bind(load_ptr(m, record, 8), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda obj: bind(Done(m, w.node_of(obj)), lambda m: lambda node: bind((Done(m, True) if is_null(node) else bind(load_ptr(m, record, 0), lambda m: lambda t3: Done(m, (not same_ptr(node, t3))))), lambda m: lambda t4: (Done(m, Null()) if t4 else bind(load_ptr(m, node, 0), lambda m: lambda t5: (Done(m, Null()) if (not same_ptr(t5, obj)) else Done(m, node)))))))))))


def mapped_root_count(w: World, m: Memory, frame_map: Ptr) -> Out[Int]:
    return (Done(m, nonneg(0)) if is_null(frame_map) else bind(load_number(m, frame_map, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda root_count: (Done(m, nonneg(0)) if (root_count == (nonneg(0) - nonneg(2147483648))) else bind((bind(Done(m, (nonneg(0) - root_count)), lambda m: lambda root_count: Done(m, root_count)) if (root_count < nonneg(0)) else Done(m, root_count)), lambda m: lambda root_count: (Done(m, nonneg(0)) if (nonneg(100000) < root_count) else Done(m, root_count)))))))


def mark_root_slot(fuel: Nat, w: World, m: Memory, slot_base: Ptr, slot_offset: Int) -> Out[Unit]:
    return (Done(m, Tt()) if is_null(slot_base) else bind(load_ptr(m, item(slot_base, slot_offset), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda child: bind(pcc_gc_backend0_mark_reachable(fuel, w, m, child), lambda m: lambda _: Done(m, Tt())))))


def mark_root_slots_loop1(fuel: Nat, w: World, m: Memory, root_slots: Ptr, root_count: Int, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(mark_root_slot(fuel, w, m, root_slots, (i * nonneg(8))), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: mark_root_slots_loop1(fuel - 1, w, m, root_slots, root_count, i))) if (i < root_count) else Done(m, Tt()))


def mark_root_slots(fuel: Nat, w: World, m: Memory, root_slots: Ptr, root_count: Int) -> Out[Int]:
    return (Done(m, nonneg(0)) if is_null(root_slots) else (Done(m, nonneg(0)) if ((root_count <= nonneg(0)) or (nonneg(100000) < root_count)) else bind(Done(m, nonneg(0)), lambda m: lambda i: bind(mark_root_slots_loop1(fuel, w, m, root_slots, root_count, i), lambda m: lambda _: Done(m, root_count)))))


def visit_mapped_root_slots(fuel: Nat, w: World, m: Memory, frame_map: Ptr, root_slots: Ptr) -> Out[Int]:
    return bind(mapped_root_count(w, m, frame_map), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda root_count: bind(mark_root_slots(fuel, w, m, root_slots, root_count), lambda m: lambda t2: Done(m, t2))))


def visit_scheduler_root_slots_loop1(fuel: Nat, w: World, m: Memory, visited: Int, node: Ptr) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, node, 0), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda slot_: bind((bind(mark_root_slot(fuel, w, m, slot_, nonneg(0)), lambda m: lambda _: bind(Done(m, (visited + nonneg(1))), lambda m: lambda visited: Done(m, visited))) if (not is_null(slot_)) else Done(m, visited)), lambda m: lambda visited: bind(load_ptr(m, node, 8), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda node: visit_scheduler_root_slots_loop1(fuel - 1, w, m, visited, node)))))) if (not is_null(node)) else Done(m, visited))


def visit_scheduler_root_slots(fuel: Nat, w: World, m: Memory) -> Out[Int]:
    return bind(Done(m, nonneg(0)), lambda m: lambda visited: bind(load_ptr(m, Global(3), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind(visit_scheduler_root_slots_loop1(fuel, w, m, visited, node), lambda m: lambda visited: Done(m, visited)))))


def pcc_gc_visit_mapped_root_slot(fuel: Nat, w: World, m: Memory, slot_base: Ptr, slot_offset: Int, stable_base: Ptr, borrowed: Int, mode: Int, resolve: Int) -> Out[Int]:
    return (bind(load_ptr(m, item(slot_base, slot_offset), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda root: bind((Fault() if (not (resolve == nonneg(0))) else Done(m, root)), lambda m: lambda root: Fault()))) if (mode == nonneg(1)) else (Fault() if (mode == nonneg(2)) else (Fault() if (mode == nonneg(7)) else (bind(mark_root_slot(fuel, w, m, slot_base, slot_offset), lambda m: lambda _: Done(m, nonneg(0))) if (mode == nonneg(6)) else (bind(load_ptr(m, item(slot_base, slot_offset), 0), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda before: bind(Done(m, before), lambda m: lambda after: Fault()))) if (mode == nonneg(3)) else (bind(load_ptr(m, item(slot_base, slot_offset), 0), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda value: bind((Done(m, True) if is_null(value) else Fault()), lambda m: lambda t4: (Done(m, nonneg(0)) if t4 else Fault())))) if (mode == nonneg(5)) else Done(m, nonneg(0))))))))


def pcc_gc_visit_mapped_root_slots_loop1(fuel: Nat, w: World, m: Memory, root_count: Int, root_slots: Ptr, stable_values: Ptr, borrowed: Int, mode: Int, resolve: Int, result: Int, index: Int) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(pcc_gc_visit_mapped_root_slot(fuel, w, m, root_slots, (index * nonneg(8)), stable_values, borrowed, mode, resolve), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda slot_result: bind((bind(Done(m, (result + slot_result)), lambda m: lambda result: Done(m, result)) if (mode == nonneg(3)) else Done(m, result)), lambda m: lambda result: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: pcc_gc_visit_mapped_root_slots_loop1(fuel - 1, w, m, root_count, root_slots, stable_values, borrowed, mode, resolve, result, index))))) if (index < root_count) else Done(m, result))


def pcc_gc_visit_mapped_root_slots(fuel: Nat, w: World, m: Memory, root_count: Int, root_slots: Ptr, stable_values: Ptr, borrowed: Int, mode: Int, resolve: Int) -> Out[Int]:
    return (Done(m, nonneg(0)) if ((root_count <= nonneg(0)) or is_null(root_slots)) else bind(Done(m, nonneg(0)), lambda m: lambda result: bind(Done(m, nonneg(0)), lambda m: lambda index: bind(pcc_gc_visit_mapped_root_slots_loop1(fuel, w, m, root_count, root_slots, stable_values, borrowed, mode, resolve, result, index), lambda m: lambda result: (Done(m, result) if (mode == nonneg(3)) else Done(m, root_count))))))


def pcc_gc_visit_one_native_root_frame_loop1(fuel: Nat, w: World, m: Memory, frame: Ptr, mode: Int, resolve: Int, ranges: Ptr, index: Int, result: Int) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return bind(load_i64(m, frame, 16), lambda m: lambda t4: (bind(Done(m, item(ranges, (index * nonneg(16)))), lambda m: lambda entry: bind(load_ptr(m, entry, 0), lambda m: lambda t5: bind(Done(m, t5), lambda m: lambda slots: bind(load_i64(m, entry, 8), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda count: bind(Done(m, nonneg(0)), lambda m: lambda borrowed: (bind(Done(m, nonneg(1)), lambda m: lambda borrowed: bind(Done(m, (nonneg(0) - count)), lambda m: lambda count: bind((bind(pcc_gc_visit_mapped_root_slots(fuel, w, m, count, slots, Null(), borrowed, mode, resolve), lambda m: lambda t7: bind(Done(m, (result + t7)), lambda m: lambda result: Done(m, result))) if ((not is_null(slots)) and (nonneg(0) < count)) else Done(m, result)), lambda m: lambda result: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: pcc_gc_visit_one_native_root_frame_loop1(fuel - 1, w, m, frame, mode, resolve, ranges, index, result))))) if (count < nonneg(0)) else bind((bind(pcc_gc_visit_mapped_root_slots(fuel, w, m, count, slots, Null(), borrowed, mode, resolve), lambda m: lambda t8: bind(Done(m, (result + t8)), lambda m: lambda result: Done(m, result))) if ((not is_null(slots)) and (nonneg(0) < count)) else Done(m, result)), lambda m: lambda result: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: pcc_gc_visit_one_native_root_frame_loop1(fuel - 1, w, m, frame, mode, resolve, ranges, index, result)))))))))) if (index < t4) else Done(m, result)))


def pcc_gc_visit_one_native_root_frame(fuel: Nat, w: World, m: Memory, frame: Ptr, context: Ptr) -> Out[Unit]:
    return bind(load_i64(m, context, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda mode: bind(load_i64(m, context, 8), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda resolve: bind(load_ptr(m, frame, 8), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda ranges: bind(Done(m, nonneg(0)), lambda m: lambda index: bind(Done(m, nonneg(0)), lambda m: lambda result: bind(pcc_gc_visit_one_native_root_frame_loop1(fuel, w, m, frame, mode, resolve, ranges, index, result), lambda m: lambda result: bind(load_i64(m, context, 16), lambda m: lambda t9: bind(store(m, context, 16, Count((t9 + result))), lambda m: lambda _: Done(m, Tt()))))))))))))


def pcc_gc_visit_native_root_frames(fuel: Nat, w: World, m: Memory, mode: Int, resolve: Int) -> Out[Int]:
    return bind(Done(m, nonneg(0)), lambda m: lambda stopped_here: (Fault() if ((nonneg(1) if w.stopped else nonneg(0)) == nonneg(0)) else bind(load_number(m, Global(4), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda oldify_suspended: bind((Fault() if (mode == nonneg(2)) else Done(m, False)), lambda m: lambda t2: bind((bind(store(m, Global(4), 0, State(Bits(True, False, False, False, False, False, False))), lambda m: lambda _: Done(m, Tt())) if t2 else Done(m, Tt())), lambda m: lambda _: bind(carve(m, nonneg(24)), lambda m: lambda context: bind(bind(store(m, context, 0, Count(mode)), lambda m: lambda _: bind(store(m, context, 8, Count(resolve)), lambda m: lambda _: bind(store(m, context, 16, Count(nonneg(0))), lambda m: lambda _: bind(visit_frames(lambda m: lambda frame: pcc_gc_visit_one_native_root_frame(fuel, w, m, frame, context), m, w.frames), lambda m: lambda _: bind(load_i64(m, context, 16), lambda m: lambda t4: bind(Done(m, t4), lambda m: lambda result: bind((bind(store(m, Global(4), 0, Count(oldify_suspended)), lambda m: lambda _: Done(m, Tt())) if (mode == nonneg(2)) else Done(m, Tt())), lambda m: lambda _: bind((Fault() if (not (stopped_here == nonneg(0))) else Done(m, Tt())), lambda m: lambda _: Done(m, result))))))))), lambda m: lambda t3: bind(free(m, context), lambda m: lambda _: Done(m, t3))))))))))


def mark_runtime_roots_loop1(fuel: Nat, w: World, m: Memory, count: Int, index: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(subset_node(w, m, index), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t4: bind(Done(m, t4), lambda m: lambda obj: bind(load_i32(m, obj, 12), lambda m: lambda t5: bind((bind(pcc_gc_backend0_mark_reachable(fuel, w, m, obj), lambda m: lambda _: Done(m, Tt())) if (not flags_zero(flags_and(t5, Bits(False, False, False, False, False, False, True)))) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt()))))) if (not is_null(node)) else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: mark_runtime_roots_loop1(fuel - 1, w, m, count, index))))) if (index < count) else Done(m, Tt()))


def mark_runtime_roots_loop2(fuel: Nat, w: World, m: Memory, node: Ptr) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, node, 0), lambda m: lambda t7: bind(Done(m, t7), lambda m: lambda obj: bind((bind(load_i32(m, obj, 12), lambda m: lambda t8: bind((bind(pcc_gc_backend0_mark_reachable(fuel, w, m, obj), lambda m: lambda _: Done(m, Tt())) if (not flags_zero(flags_and(t8, Bits(False, False, False, False, False, False, True)))) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt()))) if ((not is_null(obj)) and (not is_tagged(obj))) else Done(m, Tt())), lambda m: lambda _: bind(load_ptr(m, node, 32), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda node: mark_runtime_roots_loop2(fuel - 1, w, m, node)))))) if (not is_null(node)) else Done(m, Tt()))


def mark_runtime_roots_loop3(fuel: Nat, w: World, m: Memory, frame: Ptr) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, frame, 0), lambda m: lambda t15: bind(Done(m, t15), lambda m: lambda frame_map: bind(load_ptr(m, frame, 8), lambda m: lambda t16: bind(Done(m, t16), lambda m: lambda slots: bind((bind(visit_mapped_root_slots(fuel, w, m, frame_map, slots), lambda m: lambda t17: Done(m, Tt())) if (not is_null(frame_map)) else Done(m, Tt())), lambda m: lambda _: bind(load_ptr(m, frame, 16), lambda m: lambda t18: bind(Done(m, t18), lambda m: lambda frame: mark_runtime_roots_loop3(fuel - 1, w, m, frame)))))))) if (not is_null(frame)) else Done(m, Tt()))


def mark_runtime_roots_loop4(fuel: Nat, w: World, m: Memory, continuation: Ptr) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, continuation, 0), lambda m: lambda t20: bind(Done(m, t20), lambda m: lambda frame_map: bind(load_ptr(m, continuation, 8), lambda m: lambda t21: bind(Done(m, t21), lambda m: lambda slots: bind((bind(visit_mapped_root_slots(fuel, w, m, frame_map, slots), lambda m: lambda t22: Done(m, Tt())) if (not is_null(frame_map)) else Done(m, Tt())), lambda m: lambda _: bind(load_ptr(m, continuation, 16), lambda m: lambda t23: bind(Done(m, t23), lambda m: lambda continuation: mark_runtime_roots_loop4(fuel - 1, w, m, continuation)))))))) if (not is_null(continuation)) else Done(m, Tt()))


def mark_runtime_roots(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(load_i32(m, Global(0), 0), lambda m: lambda t1: bind((bind(load_i64(m, Global(5), 0), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda count: bind(Done(m, nonneg(0)), lambda m: lambda index: bind(mark_runtime_roots_loop1(fuel, w, m, count, index), lambda m: lambda _: Done(m, Tt()))))) if (not flags_zero(t1)) else bind(load_ptr(m, Global(6), 0), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda node: bind(mark_runtime_roots_loop2(fuel, w, m, node), lambda m: lambda _: Done(m, Tt()))))), lambda m: lambda _: bind(load_ptr(m, Global(7), 0), lambda m: lambda t10: bind(Done(m, t10), lambda m: lambda root_slots: bind((bind(load_number(m, Global(8), 0), lambda m: lambda t11: bind(mark_root_slots(fuel, w, m, root_slots, t11), lambda m: lambda t12: Done(m, Tt()))) if (not is_null(root_slots)) else Done(m, Tt())), lambda m: lambda _: bind(pcc_gc_visit_native_root_frames(fuel, w, m, nonneg(6), nonneg(0)), lambda m: lambda t13: bind(load_ptr(m, Global(9), 0), lambda m: lambda t14: bind(Done(m, t14), lambda m: lambda frame: bind(mark_runtime_roots_loop3(fuel, w, m, frame), lambda m: lambda _: bind(load_ptr(m, Global(10), 0), lambda m: lambda t19: bind(Done(m, t19), lambda m: lambda continuation: bind(mark_runtime_roots_loop4(fuel, w, m, continuation), lambda m: lambda _: bind(visit_scheduler_root_slots(fuel, w, m), lambda m: lambda t24: Done(m, Tt()))))))))))))))


def recheck_batch_loop1(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: Done(m, (not is_null(t2)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t3: bind((bind(Done(m, nonneg(0)), lambda m: lambda held: bind(load_i32(m, node, 16), lambda m: lambda t4: bind((bind(Done(m, nonneg(1)), lambda m: lambda held: Done(m, held)) if (not flags_zero(flags_and(t4, Bits(False, False, False, False, False, True, False)))) else Done(m, held)), lambda m: lambda held: bind(load_ptr(m, node, 0), lambda m: lambda t6: bind(load_i64(m, t6, 0), lambda m: lambda t5: bind(store(m, node, 8, Count((t5 - held))), lambda m: lambda _: bind(load_i32(m, node, 16), lambda m: lambda t7: bind(store(m, node, 16, State(flags_and(t7, Bits(False, False, True, True, False, True, False)))), lambda m: lambda _: Done(m, Tt()))))))))) if t3 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: recheck_batch_loop1(fuel - 1, w, m, unreachable, count, i)))))) if (i < count) else Done(m, Tt()))


def recheck_batch_loop2(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t8: bind(Done(m, t8), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t9: Done(m, (not is_null(t9)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t10: bind((bind(load_ptr(m, node, 0), lambda m: lambda t11: bind(pcc_gc_backend0_visit_subtract(w, m, t11), lambda m: lambda _: Done(m, Tt()))) if t10 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: recheck_batch_loop2(fuel - 1, w, m, unreachable, count, i)))))) if (i < count) else Done(m, Tt()))


def recheck_batch_loop3(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t12: bind(Done(m, t12), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t13: Done(m, (not is_null(t13)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t14: bind((bind(load_ptr(m, node, 0), lambda m: lambda t15: bind(Done(m, t15), lambda m: lambda obj: bind(load_i64(m, node, 8), lambda m: lambda t16: bind((Done(m, True) if (nonneg(0) < t16) else bind(load_i64(m, obj, 0), lambda m: lambda t17: bind((bind(load_i32(m, node, 16), lambda m: lambda t18: Done(m, flags_zero(flags_and(t18, Bits(False, False, False, True, False, False, False))))) if (t17 == nonneg(0)) else Done(m, False)), lambda m: lambda t19: Done(m, t19)))), lambda m: lambda t20: bind((bind(pcc_gc_backend0_mark_reachable(fuel, w, m, obj), lambda m: lambda _: Done(m, Tt())) if t20 else Done(m, Tt())), lambda m: lambda _: Done(m, Tt())))))) if t14 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: recheck_batch_loop3(fuel - 1, w, m, unreachable, count, i)))))) if (i < count) else Done(m, Tt()))


def recheck_batch(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(recheck_batch_loop1(fuel, w, m, unreachable, count, i), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda i: bind(recheck_batch_loop2(fuel, w, m, unreachable, count, i), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda i: bind(recheck_batch_loop3(fuel, w, m, unreachable, count, i), lambda m: lambda _: bind(mark_runtime_roots(fuel, w, m), lambda m: lambda _: Done(m, Tt()))))))))


def recompute_subset_loop1(fuel: Nat, w: World, m: Memory, count: Int, index: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(subset_node(w, m, index), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda obj: bind(load_i32(m, node, 16), lambda m: lambda t4: bind(Done(m, flags_and(t4, Bits(False, False, False, True, False, True, False))), lambda m: lambda kept: bind(Done(m, nonneg(0)), lambda m: lambda held: bind((bind(Done(m, nonneg(1)), lambda m: lambda held: Done(m, held)) if (not flags_zero(flags_and(kept, Bits(False, False, False, False, False, True, False)))) else Done(m, held)), lambda m: lambda held: bind(load_i64(m, obj, 0), lambda m: lambda t5: bind(store(m, node, 8, Count((t5 - held))), lambda m: lambda _: bind(store(m, node, 16, State(flags_or(Bits(False, False, True, False, False, False, False), kept))), lambda m: lambda _: Done(m, Tt())))))))))) if (not is_null(node)) else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: recompute_subset_loop1(fuel - 1, w, m, count, index))))) if (index < count) else Done(m, Tt()))


def recompute_subset_loop2(fuel: Nat, w: World, m: Memory, count: Int, index: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(subset_node(w, m, index), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t7: bind(pcc_gc_backend0_visit_subtract(w, m, t7), lambda m: lambda _: Done(m, Tt()))) if (not is_null(node)) else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: recompute_subset_loop2(fuel - 1, w, m, count, index))))) if (index < count) else Done(m, Tt()))


def recompute_subset_loop3(fuel: Nat, w: World, m: Memory, count: Int, index: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(subset_node(w, m, index), lambda m: lambda t8: bind(Done(m, t8), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda obj: bind(load_i64(m, node, 8), lambda m: lambda t10: bind((Done(m, True) if (nonneg(0) < t10) else bind(load_i64(m, obj, 0), lambda m: lambda t11: bind((bind(load_i32(m, node, 16), lambda m: lambda t12: Done(m, flags_zero(flags_and(t12, Bits(False, False, False, True, False, False, False))))) if (t11 == nonneg(0)) else Done(m, False)), lambda m: lambda t13: Done(m, t13)))), lambda m: lambda t14: bind((bind(pcc_gc_backend0_mark_reachable(fuel, w, m, obj), lambda m: lambda _: Done(m, Tt())) if t14 else Done(m, Tt())), lambda m: lambda _: Done(m, Tt())))))) if (not is_null(node)) else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (index + nonneg(1))), lambda m: lambda index: recompute_subset_loop3(fuel - 1, w, m, count, index))))) if (index < count) else Done(m, Tt()))


def recompute_subset(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(load_i64(m, Global(5), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda count: bind(Done(m, nonneg(0)), lambda m: lambda index: bind(recompute_subset_loop1(fuel, w, m, count, index), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda index: bind(recompute_subset_loop2(fuel, w, m, count, index), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda index: bind(recompute_subset_loop3(fuel, w, m, count, index), lambda m: lambda _: bind(mark_runtime_roots(fuel, w, m), lambda m: lambda _: Done(m, Tt()))))))))))


def recompute_reachability_loop1(fuel: Nat, w: World, m: Memory, node: Ptr) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, node, 0), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda obj: bind(load_i32(m, node, 16), lambda m: lambda t4: bind(Done(m, flags_and(t4, Bits(False, False, False, True, False, True, False))), lambda m: lambda kept: bind(Done(m, nonneg(0)), lambda m: lambda held: bind((bind(Done(m, nonneg(1)), lambda m: lambda held: Done(m, held)) if (not flags_zero(flags_and(kept, Bits(False, False, False, False, False, True, False)))) else Done(m, held)), lambda m: lambda held: bind(load_i64(m, obj, 0), lambda m: lambda t5: bind(store(m, node, 8, Count((t5 - held))), lambda m: lambda _: bind(store(m, node, 16, State(kept)), lambda m: lambda _: bind(load_ptr(m, node, 32), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda node: recompute_reachability_loop1(fuel - 1, w, m, node)))))))))))) if (not is_null(node)) else Done(m, Tt()))


def recompute_reachability_loop2(fuel: Nat, w: World, m: Memory, node: Ptr) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, node, 0), lambda m: lambda t8: bind(pcc_gc_backend0_visit_subtract(w, m, t8), lambda m: lambda _: bind(load_ptr(m, node, 32), lambda m: lambda t9: bind(Done(m, t9), lambda m: lambda node: recompute_reachability_loop2(fuel - 1, w, m, node))))) if (not is_null(node)) else Done(m, Tt()))


def recompute_reachability_loop3(fuel: Nat, w: World, m: Memory, node: Ptr) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, node, 0), lambda m: lambda t11: bind(Done(m, t11), lambda m: lambda obj: bind(load_i64(m, node, 8), lambda m: lambda t12: bind((Done(m, True) if (nonneg(0) < t12) else bind(load_i64(m, obj, 0), lambda m: lambda t13: bind((bind(load_i32(m, node, 16), lambda m: lambda t14: Done(m, flags_zero(flags_and(t14, Bits(False, False, False, True, False, False, False))))) if (t13 == nonneg(0)) else Done(m, False)), lambda m: lambda t15: Done(m, t15)))), lambda m: lambda t16: bind((bind(pcc_gc_backend0_mark_reachable(fuel, w, m, obj), lambda m: lambda _: Done(m, Tt())) if t16 else Done(m, Tt())), lambda m: lambda _: bind(load_ptr(m, node, 32), lambda m: lambda t17: bind(Done(m, t17), lambda m: lambda node: recompute_reachability_loop3(fuel - 1, w, m, node)))))))) if (not is_null(node)) else Done(m, Tt()))


def recompute_reachability(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(load_i32(m, Global(0), 0), lambda m: lambda t1: (bind(recompute_subset(fuel, w, m), lambda m: lambda _: Done(m, Tt())) if (not flags_zero(t1)) else bind(load_ptr(m, Global(6), 0), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda node: bind(recompute_reachability_loop1(fuel, w, m, node), lambda m: lambda _: bind(load_ptr(m, Global(6), 0), lambda m: lambda t7: bind(Done(m, t7), lambda m: lambda node: bind(recompute_reachability_loop2(fuel, w, m, node), lambda m: lambda _: bind(load_ptr(m, Global(6), 0), lambda m: lambda t10: bind(Done(m, t10), lambda m: lambda node: bind(recompute_reachability_loop3(fuel, w, m, node), lambda m: lambda _: bind(mark_runtime_roots(fuel, w, m), lambda m: lambda _: Done(m, Tt())))))))))))))
