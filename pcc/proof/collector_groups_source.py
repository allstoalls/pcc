"""How unreached objects become groups, translated from the runtime's source.

Written by ``python -m pcc.proof.extract groups``. Do not edit: change
``freestanding_gc_backend0_incremental.py`` and write it again.
"""
from __future__ import annotations

from pcc.proof.memory import Done, Link, Memory, Out, Ptr, Unfinished, World, bind, load_ptr, same_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Nat


def group_root_loop1(fuel: Nat, w: World, m: Memory, node: Ptr, parent: Ptr) -> Out[Ptr]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, parent, 8), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda above: bind(store(m, node, 8, Link(above)), lambda m: lambda _: bind(Done(m, above), lambda m: lambda node: bind(load_ptr(m, node, 8), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda parent: group_root_loop1(fuel - 1, w, m, node, parent))))))) if (not same_ptr(parent, node)) else Done(m, node))


def group_root(fuel: Nat, w: World, m: Memory, node: Ptr) -> Out[Ptr]:
    return bind(load_ptr(m, node, 8), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda parent: bind(group_root_loop1(fuel, w, m, node, parent), lambda m: lambda node: Done(m, node))))


def group_join(fuel: Nat, w: World, m: Memory, first: Ptr, second: Ptr) -> Out[Unit]:
    return bind(group_root(fuel, w, m, first), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda first_root: bind(group_root(fuel, w, m, second), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda second_root: (Done(m, Tt()) if same_ptr(first_root, second_root) else bind(store(m, second_root, 8, Link(first_root)), lambda m: lambda _: bind(load_ptr(m, first_root, 24), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda following: bind(load_ptr(m, second_root, 24), lambda m: lambda t4: bind(store(m, first_root, 24, Link(t4)), lambda m: lambda _: bind(store(m, second_root, 24, Link(following)), lambda m: lambda _: Done(m, Tt()))))))))))))
