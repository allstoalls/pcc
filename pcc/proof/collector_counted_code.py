"""How compiled code counts its objects, translated from the code itself.

Written by ``python -m pcc.proof.extract_compiled``. Do not edit: change
``pcc/ir/objects.py`` and write it again.

``empty`` is the block of the descriptor without slots, and ``pools`` that of the
table of kept objects. The code has a function for each number ``k`` of fixed
words from 0 to 16. They differ in the places of their pools, and ``fixed`` is
all of them.
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import Address, Host, Number, Word, word_plain
from pcc.proof.collector_counted_source import pcc_rt_object_alloc, pcc_rt_object_free
from pcc.proof.collector_counted_words import (
    below, frees_word, is_number, load_at, low_and_none, makes_word, minus, plus, quarter, store_at, times_number,
)
from pcc.proof.memory import At, Done, Memory, Out, Unfinished, World, bind
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Nat, nonneg


def retain(w: World, h: Host, m: Memory, empty: Nat, pools: Nat, a0: Word) -> Out[Unit]:
    return (bind(load_at(m, a0, 0), lambda m: lambda x6: bind(plus(m, x6, Number(nonneg(1))), lambda m: lambda x7: bind(store_at(m, a0, 0, x7), lambda m: lambda _: Done(m, Tt())))) if word_plain(a0) else Done(m, Tt()))


def discard(w: World, h: Host, m: Memory, empty: Nat, pools: Nat, a0: Word) -> Out[Unit]:
    return bind(load_at(m, a0, 16), lambda m: lambda x4: bind(load_at(m, x4, 8), lambda m: lambda x7: bind(load_at(m, x4, 16), lambda m: lambda x10: bind(store_at(m, a0, 16, Address(At(empty, 0))), lambda m: lambda _: bind(low_and_none(m, x7, x10, 160), lambda m: lambda x16: (bind(minus(m, x7, Number(nonneg(32))), lambda m: lambda x17: bind(quarter(m, x17), lambda m: lambda x18: bind(times_number(m, x18, 8), lambda m: lambda i19: bind(plus(m, Address(At(pools, 0)), i19), lambda m: lambda x19: bind(plus(m, x18, Number(nonneg(1))), lambda m: lambda x20: bind(times_number(m, x20, 8), lambda m: lambda i21: bind(plus(m, Address(At(pools, 0)), i21), lambda m: lambda x21: bind(load_at(m, x21, 0), lambda m: lambda x22: bind(is_number(m, x22, 0), lambda m: lambda x23: (bind(frees_word(a0, lambda p: pcc_rt_object_free(w, h, m, p)), lambda m: lambda _: Done(m, Tt())) if x23 else bind(minus(m, x22, Number(nonneg(1))), lambda m: lambda x24: bind(store_at(m, x21, 0, x24), lambda m: lambda _: bind(load_at(m, x19, 0), lambda m: lambda x25: bind(store_at(m, a0, 24, x25), lambda m: lambda _: bind(store_at(m, x19, 0, a0), lambda m: lambda _: Done(m, Tt())))))))))))))))) if x16 else bind(frees_word(a0, lambda p: pcc_rt_object_free(w, h, m, p)), lambda m: lambda _: Done(m, Tt()))))))))


def end_slot(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, x24: Word, x25: Word, x26: Word) -> Out[Word]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return bind(below(m, x25, x24), lambda m: lambda x27: (bind(load_at(m, x25, 0), lambda m: lambda x30: bind((bind(load_at(m, x30, 0), lambda m: lambda x35: bind(is_number(m, x35, 1), lambda m: lambda x36: (bind(store_at(m, x30, 0, x26), lambda m: lambda _: Done(m, x30)) if x36 else bind(minus(m, x35, Number(nonneg(1))), lambda m: lambda x39: bind(store_at(m, x30, 0, x39), lambda m: lambda _: Done(m, x26)))))) if word_plain(x30) else Done(m, x26)), lambda m: lambda x42: bind(plus(m, x25, Number(nonneg(8))), lambda m: lambda x43: end_slot(fuel - 1, w, h, m, empty, pools, x24, x43, x42)))) if x27 else Done(m, x26)))


def end_object(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, x2: Word, x3: Word) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return bind(load_at(m, x2, 16), lambda m: lambda x6: bind(load_at(m, x6, 32), lambda m: lambda x9: bind(load_at(m, x6, 24), lambda m: lambda x12: bind(plus(m, x2, x12), lambda m: lambda x13: bind(load_at(m, x6, 40), lambda m: lambda x16: bind(is_number(m, x16, 0), lambda m: lambda x17: bind((Done(m, x9) if x17 else bind(load_at(m, x2, 24), lambda m: lambda x20: bind(plus(m, x9, x20), lambda m: lambda x21: Done(m, x21)))), lambda m: lambda x22: bind(times_number(m, x22, 8), lambda m: lambda x23: bind(plus(m, x13, x23), lambda m: lambda x24: bind(end_slot(fuel - 1, w, h, m, empty, pools, x24, x13, x3), lambda m: lambda x26: bind(discard(w, h, m, empty, pools, x2), lambda m: lambda _: bind(is_number(m, x26, 0), lambda m: lambda x44: (Done(m, Tt()) if x44 else bind(load_at(m, x26, 0), lambda m: lambda x47: bind(store_at(m, x26, 0, Number(nonneg(1))), lambda m: lambda _: end_object(fuel - 1, w, h, m, empty, pools, x26, x47))))))))))))))))


def end(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, a0: Word) -> Out[Unit]:
    return end_object(fuel, w, h, m, empty, pools, a0, Number(nonneg(0)))


def release(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, a0: Word) -> Out[Unit]:
    return (bind(load_at(m, a0, 0), lambda m: lambda x6: bind(is_number(m, x6, 1), lambda m: lambda x7: (bind(minus(m, x6, Number(nonneg(1))), lambda m: lambda x8: bind(store_at(m, a0, 0, x8), lambda m: lambda _: Done(m, Tt()))) if (not x7) else bind(end(fuel, w, h, m, empty, pools, a0), lambda m: lambda _: Done(m, Tt()))))) if word_plain(a0) else Done(m, Tt()))


def obtain(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, a0: Word, a1: Word) -> Out[Word]:
    return bind(makes_word(a0, a1, lambda p: lambda n: pcc_rt_object_alloc(fuel, w, h, m, p, n)), lambda m: lambda x4: bind(is_number(m, x4, 0), lambda m: lambda x5: (Unfinished() if x5 else Done(m, x4))))


def fixed(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, k: Nat, a0: Word) -> Out[Word]:
    return bind(load_at(m, Address(At(pools, k * 16)), 0), lambda m: lambda x4: bind(is_number(m, x4, 0), lambda m: lambda x5: (bind(load_at(m, x4, 24), lambda m: lambda x9: bind(store_at(m, Address(At(pools, k * 16)), 0, x9), lambda m: lambda _: bind(load_at(m, Address(At(pools, k * 16 + 8)), 0), lambda m: lambda x10: bind(plus(m, x10, Number(nonneg(1))), lambda m: lambda x11: bind(store_at(m, Address(At(pools, k * 16 + 8)), 0, x11), lambda m: lambda _: bind(store_at(m, x4, 16, a0), lambda m: lambda _: Done(m, x4))))))) if (not x5) else bind(obtain(fuel, w, h, m, empty, pools, a0, Number(nonneg(0))), lambda m: lambda x6: Done(m, x6)))))
