"""The collector's verdict, translated from the runtime's source.

Written by ``python -m pcc.proof.extract``. Do not edit: change
``freestanding_gc_backend0_slots.py`` or
``freestanding_gc_backend0_collector.py`` and write it again.

``Global(0)`` is ``pcc_gc_backend0_subset_active``.
"""
from __future__ import annotations

from pcc.proof.integer import int_add, int_eq, int_lt, int_mul, int_sub
from pcc.proof.memory import (
    Bits, Count, Done, Fault, Flags, Global, Link, Memory, Null, Out, Ptr, State, Unfinished,
    World, bind, flags_and, flags_not, flags_or, flags_zero, is_null, is_tagged, item, load_i32, load_i64,
    load_ptr, same_ptr, store, visit_slots,
)
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


def in_collection(w: World, m: Memory, node: Ptr) -> Out[Int]:
    return (Done(m, nonneg(0)) if is_null(node) else bind(load_i32(m, node, 16), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda bits: (Done(m, nonneg(0)) if (not flags_zero(flags_and(bits, Bits(False, False, False, False, False, False, True)))) else bind(load_i32(m, Global(0), 0), lambda m: lambda t2: (Done(m, nonneg(1)) if flags_zero(t2) else Done(m, (nonneg(1) if (not flags_zero(flags_and(bits, Bits(False, False, True, False, False, False, False)))) else nonneg(0)))))))))


def pcc_gc_backend0_subtract_slot(w: World, m: Memory, slot: Ptr, role: Int, context: Ptr) -> Out[Unit]:
    return (Done(m, Tt()) if (role == nonneg(3)) else bind(load_ptr(m, slot, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda child: (Done(m, Tt()) if (is_null(child) or is_tagged(child)) else bind(Done(m, w.node_of(child)), lambda m: lambda node: bind(in_collection(w, m, node), lambda m: lambda t2: bind((bind(load_i64(m, node, 8), lambda m: lambda t3: bind(store(m, node, 8, Count((t3 - nonneg(1)))), lambda m: lambda _: Done(m, Tt()))) if (not (t2 == nonneg(0))) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt()))))))))


def pcc_gc_backend0_visit_subtract(w: World, m: Memory, o: Ptr) -> Out[Unit]:
    return (Done(m, Tt()) if (is_null(o) or is_tagged(o)) else bind(visit_slots(lambda m: lambda slot: lambda role: pcc_gc_backend0_subtract_slot(w, m, slot, role, Null()), m, w.slots_of(o)), lambda m: lambda _: Done(m, Tt())))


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
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t12: bind(Done(m, t12), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t13: Done(m, (not is_null(t13)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t14: bind((bind(load_ptr(m, node, 0), lambda m: lambda t15: bind(Done(m, t15), lambda m: lambda obj: bind(load_i64(m, node, 8), lambda m: lambda t16: bind((Done(m, True) if (nonneg(0) < t16) else bind(load_i64(m, obj, 0), lambda m: lambda t17: bind((bind(load_i32(m, node, 16), lambda m: lambda t18: Done(m, flags_zero(flags_and(t18, Bits(False, False, False, True, False, False, False))))) if (t17 == nonneg(0)) else Done(m, False)), lambda m: lambda t19: Done(m, t19)))), lambda m: lambda t20: bind((Fault() if t20 else Done(m, Tt())), lambda m: lambda _: Done(m, Tt())))))) if t14 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: recheck_batch_loop3(fuel - 1, w, m, unreachable, count, i)))))) if (i < count) else Done(m, Tt()))


def recheck_batch(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(recheck_batch_loop1(fuel, w, m, unreachable, count, i), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda i: bind(recheck_batch_loop2(fuel, w, m, unreachable, count, i), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda i: bind(recheck_batch_loop3(fuel, w, m, unreachable, count, i), lambda m: lambda _: Fault()))))))
