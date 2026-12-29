"""What the runtime does with counted objects, translated from its source.

Written by ``python -m pcc.proof.extract_counted``. Do not edit: change
``freestanding_gc_described_layout.py`` or
``freestanding_gc_object_slots.py`` or
``freestanding_gc_backend0_incremental.py`` or
``py_counted_objects.py`` and write it again.

The names of the first globals are in ``collector_source.py``.
``Global(11)`` is ``pcc_gc_full_worker_shutdown``.
``Global(12)`` is ``pcc_gc_full_concurrent``.
``Global(13)`` is ``pcc_gc_full_phase``.
``Global(14)`` is ``pcc_gc_full_worker``.
``Global(15)`` is ``pcc_gc_backend_frozen``.
``Global(16)`` is ``pcc_counted_objects_ready``.
``Global(17)`` is ``pcc_gc_backend4_auto_step_pending``.

The bits of an object's header: b0 is ``PY_FLAG_IMMORTAL``, b1 is ``PY_FLAG_GC_TRACKED``, b2 is ``PY_FLAG_GC_DEALLOCATING``.

These calls are taken to change nothing here: ``pcc_gc_note_alloc``, ``pcc_gc_fix_backend``, ``pcc_platform_sleep_ns``.
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import (
    Host, gate, load_times, load_word, set_flags, swap, track, untrack, word_plain, word_zero, zero,
)
from pcc.proof.integer import int_add, int_eq, int_le, int_lt, int_mul, int_sub
from pcc.proof.memory import (
    Bits, Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, Unfinished, World, bind, carve, flags_and, flags_zero, free, is_null,
    is_tagged, item, load_i32, load_i64, load_number, load_ptr, malloc, store,
)
from pcc.proof.prelude import And, Both, Tt, Unit
from pcc.proof.runtime import Fn, Int, Nat, nonneg


def visit_counted_slots_loop1(fuel: Nat, w: World, h: Host, m: Memory, cursor: Int, limit: Int, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, slots: Ptr, total: Int, examined: Int) -> Out[And[Int, Int]]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_word(m, item(slots, (cursor * nonneg(8))), 0), lambda m: lambda t5: bind(Done(m, t5), lambda m: lambda value: bind((bind(visitor(m)(item(slots, (cursor * nonneg(8))))(nonneg(1)), lambda m: lambda _: Done(m, Tt())) if ((not word_zero(value)) and word_plain(value)) else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (cursor + nonneg(1))), lambda m: lambda cursor: bind(Done(m, (examined + nonneg(1))), lambda m: lambda examined: visit_counted_slots_loop1(fuel - 1, w, h, m, cursor, limit, visitor, context, slots, total, examined)))))) if ((cursor < total) and (examined < limit)) else Done(m, Both(cursor, examined)))


def visit_counted_slots(fuel: Nat, w: World, h: Host, m: Memory, owner: Ptr, descriptor: Ptr, cursor: Int, limit: Int, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, state_out: Ptr) -> Out[Int]:
    return bind(load_i64(m, descriptor, 24), lambda m: lambda t1: bind(Done(m, item(owner, t1)), lambda m: lambda slots: bind(load_i64(m, descriptor, 32), lambda m: lambda t2: bind(load_i64(m, descriptor, 40), lambda m: lambda t4: bind(load_times(m, t4, owner, 24), lambda m: lambda t3: bind(Done(m, (t2 + t3)), lambda m: lambda total: bind(Done(m, nonneg(0)), lambda m: lambda examined: bind(visit_counted_slots_loop1(fuel, w, h, m, cursor, limit, visitor, context, slots, total, examined), lambda m: lambda t6: bind(Done(m, t6.left), lambda m: lambda cursor: bind(Done(m, t6.right), lambda m: lambda examined: bind((bind(store(m, state_out, 0, Count(cursor)), lambda m: lambda _: Done(m, Tt())) if (cursor < total) else Done(m, Tt())), lambda m: lambda _: bind(store(m, state_out, 8, Count(examined)), lambda m: lambda _: Done(m, nonneg(1))))))))))))))


def pcc_gc_described_visit_slots_slice(fuel: Nat, w: World, h: Host, m: Memory, owner: Ptr, cursor: Int, limit: Int, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, state_out: Ptr) -> Out[Int]:
    return (Done(m, nonneg(0)) if is_null(state_out) else bind(store(m, state_out, 0, Count((nonneg(0) - nonneg(1)))), lambda m: lambda _: bind(store(m, state_out, 8, Count(nonneg(0))), lambda m: lambda _: (Done(m, nonneg(0)) if (is_null(owner) or (False or ((cursor < nonneg(0)) or (limit <= nonneg(0))))) else bind(load_ptr(m, owner, 16), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda descriptor: (Done(m, nonneg(0)) if is_null(descriptor) else bind(load_i64(m, descriptor, 0), lambda m: lambda t2: (bind(visit_counted_slots(fuel, w, h, m, owner, descriptor, cursor, limit, visitor, context, state_out), lambda m: lambda t3: Done(m, t3)) if (t2 == nonneg(2)) else Fault())))))))))


def pcc_gc_visit_object_slots_slice(fuel: Nat, w: World, h: Host, m: Memory, o: Ptr, cursor: Int, limit: Int, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, state_out: Ptr) -> Out[Int]:
    return (Done(m, nonneg(0)) if is_null(state_out) else bind(store(m, state_out, 0, Count((nonneg(0) - nonneg(1)))), lambda m: lambda _: bind(store(m, state_out, 8, Count(nonneg(0))), lambda m: lambda _: (Done(m, nonneg(0)) if (is_null(o) or (is_tagged(o) or (False or ((cursor < nonneg(0)) or (limit <= nonneg(0)))))) else bind(load_number(m, o, 8), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda tag: (Done(m, nonneg(0)) if (tag < nonneg(0)) else (bind(pcc_gc_described_visit_slots_slice(fuel, w, h, m, o, cursor, limit, visitor, context, state_out), lambda m: lambda t2: Done(m, t2)) if (tag == nonneg(35)) else Fault()))))))))


def pcc_gc_visit_object_slots(fuel: Nat, w: World, h: Host, m: Memory, o: Ptr, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr) -> Out[Int]:
    return (Done(m, nonneg(0)) if (is_null(o) or is_tagged(o)) else bind(carve(m, nonneg(16)), lambda m: lambda state: bind(bind(pcc_gc_visit_object_slots_slice(fuel, w, h, m, o, nonneg(0), nonneg(9223372036854775807), visitor, context, state), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda handled: (Done(m, handled) if (not (handled == nonneg(0))) else Fault()))), lambda m: lambda t1: bind(free(m, state), lambda m: lambda _: Done(m, t1)))))


def pcc_gc_backend0_full_worker_main_loop1(fuel: Nat, w: World, h: Host, m: Memory, waited: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return bind(load_number(m, Global(11), 0), lambda m: lambda t1: bind((bind(load_number(m, Global(12), 0), lambda m: lambda t2: bind((bind(load_number(m, Global(13), 0), lambda m: lambda t3: Done(m, ((not (t3 == nonneg(0))) and (waited < nonneg(20000))))) if (nonneg(0) < t2) else Done(m, False)), lambda m: lambda t4: Done(m, t4))) if (t1 == nonneg(0)) else Done(m, False)), lambda m: lambda t5: (bind(h.batch(m), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda outcome: bind((bind(h.stop(m), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda waited: Done(m, waited))) if (outcome == nonneg(3)) else bind((bind(Done(m, (waited + nonneg(1))), lambda m: lambda waited: Done(m, waited)) if (outcome == nonneg(0)) else bind(Done(m, nonneg(0)), lambda m: lambda waited: Done(m, waited))), lambda m: lambda waited: Done(m, waited))), lambda m: lambda waited: bind(gate(h, m), lambda m: lambda _: pcc_gc_backend0_full_worker_main_loop1(fuel - 1, w, h, m, waited))))) if t5 else Done(m, Tt()))))


def pcc_gc_backend0_full_worker_main(fuel: Nat, w: World, h: Host, m: Memory, arg: Ptr) -> Out[Ptr]:
    return bind(Done(m, nonneg(0)), lambda m: lambda waited: bind(pcc_gc_backend0_full_worker_main_loop1(fuel, w, h, m, waited), lambda m: lambda _: bind(store(m, Global(14), 0, Count(nonneg(0))), lambda m: lambda _: Done(m, Null()))))


def pcc_gc_backend0_full_set_concurrent_loop1(fuel: Nat, w: World, h: Host, m: Memory, slot_: Ptr, value: Int, previous: Int, settled: Int) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(swap(m, slot_, 0, previous, value), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda seen: bind((bind(Done(m, nonneg(1)), lambda m: lambda settled: Done(m, settled)) if (seen == previous) else Done(m, settled)), lambda m: lambda settled: bind(Done(m, seen), lambda m: lambda previous: pcc_gc_backend0_full_set_concurrent_loop1(fuel - 1, w, h, m, slot_, value, previous, settled))))) if ((nonneg(0) <= previous) and (settled == nonneg(0))) else Done(m, previous))


def pcc_gc_backend0_full_set_concurrent(fuel: Nat, w: World, h: Host, m: Memory, enabled: Int) -> Out[Int]:
    return bind(Done(m, Global(12)), lambda m: lambda slot_: bind(Done(m, nonneg(0)), lambda m: lambda value: bind((bind(Done(m, nonneg(1)), lambda m: lambda value: Done(m, value)) if (nonneg(0) < enabled) else Done(m, value)), lambda m: lambda value: bind((bind(Done(m, (nonneg(0) - nonneg(1))), lambda m: lambda value: Done(m, value)) if (enabled < nonneg(0)) else Done(m, value)), lambda m: lambda value: bind(load_number(m, slot_, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda previous: bind(Done(m, nonneg(0)), lambda m: lambda settled: bind(pcc_gc_backend0_full_set_concurrent_loop1(fuel, w, h, m, slot_, value, previous, settled), lambda m: lambda previous: Done(m, (nonneg(1) if (nonneg(0) < previous) else nonneg(0)))))))))))


def pcc_gc_backend0_full_end_concurrent_loop1(fuel: Nat, w: World, h: Host, m: Memory) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return bind(load_number(m, Global(14), 0), lambda m: lambda t2: (bind(gate(h, m), lambda m: lambda _: pcc_gc_backend0_full_end_concurrent_loop1(fuel - 1, w, h, m)) if (not (t2 == nonneg(0))) else Done(m, Tt())))


def pcc_gc_backend0_full_end_concurrent(fuel: Nat, w: World, h: Host, m: Memory) -> Out[Unit]:
    return bind(pcc_gc_backend0_full_set_concurrent(fuel, w, h, m, (nonneg(0) - nonneg(1))), lambda m: lambda t1: bind(gate(h, m), lambda m: lambda _: bind(pcc_gc_backend0_full_end_concurrent_loop1(fuel, w, h, m), lambda m: lambda _: Done(m, Tt()))))


def prepare(fuel: Nat, w: World, h: Host, m: Memory) -> Out[Unit]:
    return bind(load_number(m, Global(15), 0), lambda m: lambda t1: bind((Done(m, Tt()) if (t1 == nonneg(0)) else Done(m, Tt())), lambda m: lambda _: bind(pcc_gc_backend0_full_end_concurrent(fuel, w, h, m), lambda m: lambda _: bind(store(m, Global(16), 0, Count(nonneg(1))), lambda m: lambda _: Done(m, Tt())))))


def pcc_rt_object_alloc(fuel: Nat, w: World, h: Host, m: Memory, descriptor: Ptr, elements: Int) -> Out[Ptr]:
    return bind((Done(m, True) if is_null(descriptor) else bind((Done(m, True) if (elements < nonneg(0)) else bind(load_i64(m, descriptor, 0), lambda m: lambda t1: Done(m, (not (t1 == nonneg(2)))))), lambda m: lambda t2: Done(m, t2))), lambda m: lambda t3: (Done(m, Null()) if t3 else bind(load_i64(m, descriptor, 8), lambda m: lambda t4: bind(Done(m, t4), lambda m: lambda prefix: bind(load_i64(m, descriptor, 16), lambda m: lambda t5: bind(Done(m, t5), lambda m: lambda stride: (Done(m, Null()) if ((prefix < nonneg(32)) or ((stride < nonneg(0)) or ((nonneg(16384) < stride) or (nonneg(281474976710656) < elements)))) else bind(load_number(m, Global(16), 0), lambda m: lambda t6: bind((bind(prepare(fuel, w, h, m), lambda m: lambda _: Done(m, Tt())) if (t6 == nonneg(0)) else Done(m, Tt())), lambda m: lambda _: bind(load_number(m, Global(17), 0), lambda m: lambda t7: bind((bind(gate(h, m), lambda m: lambda _: Done(m, Tt())) if (not (t7 == nonneg(0))) else bind(gate(h, m), lambda m: lambda _: Done(m, Tt()))), lambda m: lambda _: bind(Done(m, (prefix + (stride * elements))), lambda m: lambda size: bind(malloc(w, m, size), lambda m: lambda t8: bind(Done(m, t8), lambda m: lambda made: (Done(m, Null()) if is_null(made) else bind(zero(m, made, size), lambda m: lambda _: bind(store(m, made, 16, Link(descriptor)), lambda m: lambda _: bind(store(m, made, 24, Count(elements)), lambda m: lambda _: bind(store(m, made, 0, Count(nonneg(1))), lambda m: lambda _: bind(store(m, made, 8, Count(nonneg(35))), lambda m: lambda _: bind(Done(m, h.publish(made)), lambda m: lambda published: bind((bind(Done(m, h.register(made)), lambda m: lambda published: Done(m, published)) if (published == nonneg(0)) else Done(m, published)), lambda m: lambda published: (bind(free(m, made), lambda m: lambda _: Done(m, Null())) if (published < nonneg(0)) else bind((Done(m, True) if ((stride == nonneg(0)) and (prefix <= nonneg(160))) else bind(load_i64(m, descriptor, 32), lambda m: lambda t9: bind(load_i64(m, descriptor, 40), lambda m: lambda t10: Done(m, (not ((t9 + (t10 * elements)) == nonneg(0))))))), lambda m: lambda t11: bind((bind(track(m, made), lambda m: lambda _: Done(m, Tt())) if t11 else Done(m, Tt())), lambda m: lambda _: Done(m, made))))))))))))))))))))))))))


def pcc_rt_object_free(w: World, h: Host, m: Memory, dead: Ptr) -> Out[Unit]:
    return bind(load_i32(m, dead, 12), lambda m: lambda t1: bind((bind(untrack(m, dead), lambda m: lambda _: Done(m, Tt())) if (not flags_zero(flags_and(t1, Bits(False, True, False, False, False, False, False)))) else Done(m, Tt())), lambda m: lambda _: bind(store(m, dead, 0, Count(nonneg(0))), lambda m: lambda _: bind(set_flags(m, dead, 12, Bits(False, False, True, False, False, False, False)), lambda m: lambda _: bind(free(m, dead), lambda m: lambda _: Done(m, Tt()))))))
