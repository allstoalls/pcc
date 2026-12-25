"""The runtime's walk over the slots of a dict, translated from its source.

Written by ``python -m pcc.proof.extract_dict_slots``. Do not edit: change
``freestanding_gc_object_slots.py`` and write it again.
"""
from __future__ import annotations

from pcc.proof.dict_positions import half, odd
from pcc.proof.integer import int_add, int_eq, int_lt, int_mul
from pcc.proof.memory import Done, Memory, Out, Ptr, Unfinished, World, bind, is_null, item, load_i64, load_ptr
from pcc.proof.prelude import And, Both, Tt, Unit
from pcc.proof.runtime import Fn, Int, Nat, nonneg


def visit_dict_slots_loop1(fuel: Nat, w: World, m: Memory, o: Ptr, cursor: Int, limit: Int, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, total: Int, examined: Int) -> Out[And[Int, Int]]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, o, 40), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda entries: bind(Done(m, (half(cursor) * nonneg(24))), lambda m: lambda entry_offset: bind((bind(load_ptr(m, item(entries, (entry_offset + nonneg(8))), 0), lambda m: lambda t3: Done(m, (not is_null(t3)))) if (not is_null(entries)) else Done(m, False)), lambda m: lambda t4: bind((bind((bind(Done(m, (entry_offset + nonneg(16))), lambda m: lambda entry_offset: Done(m, entry_offset)) if (odd(cursor) == nonneg(0)) else bind(Done(m, (entry_offset + nonneg(8))), lambda m: lambda entry_offset: Done(m, entry_offset))), lambda m: lambda entry_offset: bind(visitor(m)(item(entries, entry_offset))(nonneg(1)), lambda m: lambda _: Done(m, Tt()))) if t4 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (cursor + nonneg(1))), lambda m: lambda cursor: bind(Done(m, (examined + nonneg(1))), lambda m: lambda examined: visit_dict_slots_loop1(fuel - 1, w, m, o, cursor, limit, visitor, context, total, examined)))))))) if ((cursor < total) and (examined < limit)) else Done(m, Both(cursor, examined)))


def visit_dict_slots(fuel: Nat, w: World, m: Memory, o: Ptr, cursor: Int, limit: Int, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr) -> Out[And[Int, Int]]:
    return bind(load_i64(m, o, 48), lambda m: lambda t1: bind(Done(m, (t1 * nonneg(2))), lambda m: lambda total: bind(Done(m, nonneg(0)), lambda m: lambda examined: bind(visit_dict_slots_loop1(fuel, w, m, o, cursor, limit, visitor, context, total, examined), lambda m: lambda t5: Done(m, t5)))))
