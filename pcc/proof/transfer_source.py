"""The runtime's moves of a reference between a container and its user, translated from the source.

Written by ``python -m pcc.proof.extract transfers``. Do not edit: change
``py_set.py`` or
``py_obj_ops_compare.py`` and write it again.

``Global(0)`` is ``py_set_dummy``.
"""
from __future__ import annotations

from pcc.proof.integer import int_add, int_eq, int_le, int_mul, int_sub
from pcc.proof.memory import Count, Done, Global, Link, Memory, Null, Out, Ptr, World, bind, is_null, item, load_i64, load_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, nonneg


def set_call_bump_version(w: World, m: Memory, entries: Ptr, capacity: Int) -> Out[Unit]:
    return bind(load_i64(m, item(entries, (capacity * nonneg(16))), 0), lambda m: lambda t1: bind(store(m, item(entries, (capacity * nonneg(16))), 0, Count((t1 + nonneg(1)))), lambda m: lambda _: Done(m, Tt())))


def set_take_entry_locked(w: World, m: Memory, s: Ptr, entries: Ptr, capacity: Int, position: Int) -> Out[Ptr]:
    return bind(load_ptr(m, item(entries, ((position * nonneg(16)) + nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda key: bind(load_ptr(m, Global(0), 0), lambda m: lambda t2: bind(store(m, item(entries, ((position * nonneg(16)) + nonneg(8))), 0, Link(t2)), lambda m: lambda _: bind(load_i64(m, s, 16), lambda m: lambda t3: bind(store(m, s, 16, Count((t3 - nonneg(1)))), lambda m: lambda _: bind(set_call_bump_version(w, m, entries, capacity), lambda m: lambda _: Done(m, key))))))))


def sorted_key_moved(w: World, m: Memory, keys: Ptr, result: Ptr, index: Int) -> Out[Int]:
    return bind(load_ptr(m, result, 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda value: (Done(m, nonneg(0)) if is_null(value) else bind(load_i64(m, keys, 16), lambda m: lambda t2: bind((Done(m, True) if (not (t2 == index)) else bind(load_i64(m, keys, 24), lambda m: lambda t3: Done(m, (t3 <= index)))), lambda m: lambda t4: (Done(m, nonneg(0)) if t4 else bind(load_ptr(m, keys, 32), lambda m: lambda t5: bind(store(m, item(t5, (index * nonneg(8))), 0, Link(value)), lambda m: lambda _: bind(store(m, keys, 16, Count((index + nonneg(1)))), lambda m: lambda _: bind(store(m, result, 0, Link(Null())), lambda m: lambda _: Done(m, nonneg(1))))))))))))
