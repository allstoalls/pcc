"""Direct tracked-index insert/find on one resolved allocator cell.

Under the table lock the exact cell's already-resolved side slot is stable
for insert and find. The operation writes that slot from empty to the new
node, and an existing mapping is never replaced by duplicate insertion.
The resolver, allocation of a node, hash fallback, census and list
publication are still separate obligations.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import reads_ptr, step
from pcc.proof.memory import At, Done, Link, Memory, Null, Ptr, bind, cell, put, same_ptr
from pcc.proof.prelude import Eq, Refl, trans
from pcc.proof.primary_side_index_source import actual_side_find, actual_side_insert
from pcc.proof.root_transfer import put_away, put_here, stores_link
from pcc.proof.runtime import Nat, nonneg


def published(m: Memory,b: Nat,o: Nat,node: Nat) -> Memory:
    return put(m,At(b,o),0,Link(At(node,0)))


def insert_empty_side(m: Memory,obj: Nat,node: Nat,b: Nat,o: Nat,
        empty: Eq[cell(m,At(b,o),0),Link(Null())]) -> Eq[
        actual_side_insert(m,At(obj,0),At(node,0),At(b,o)),
        Done(published(m,b,o,node),nonneg(1))]:
    return step(reads_ptr(m,At(b,o),0,Null(),empty),
        step(stores_link(m,At(b,o),Null(),At(node,0),empty),Refl()))


def find_inserted_side(m: Memory,b: Nat,o: Nat,node: Nat) -> Eq[
        actual_side_find(published(m,b,o,node),At(b,o)),
        Done(published(m,b,o,node),At(node,0))]:
    return reads_ptr(published(m,b,o,node),At(b,o),0,At(node,0),
        put_here(m,b,o,Link(At(node,0))))


def insert_then_find(m: Memory,obj: Nat,node: Nat,b: Nat,o: Nat,
        empty: Eq[cell(m,At(b,o),0),Link(Null())]) -> Eq[
        bind(actual_side_insert(m,At(obj,0),At(node,0),At(b,o)),
            lambda p:lambda _:actual_side_find(p,At(b,o))),
        Done(published(m,b,o,node),At(node,0))]:
    return step(insert_empty_side(m,obj,node,b,o,empty),find_inserted_side(m,b,o,node))


def duplicate_preserves_node(m: Memory,obj: Nat,node: Nat,b: Nat,o: Nat,existing: Nat,
        occupied: Eq[cell(m,At(b,o),0),Link(At(existing,0))]) -> Eq[
        actual_side_insert(m,At(obj,0),At(node,0),At(b,o)),Done(m,nonneg(0))]:
    return step(reads_ptr(m,At(b,o),0,At(existing,0),occupied),Refl())


def duplicate_then_find(m: Memory,obj: Nat,node: Nat,b: Nat,o: Nat,existing: Nat,
        occupied: Eq[cell(m,At(b,o),0),Link(At(existing,0))]) -> Eq[
        bind(actual_side_insert(m,At(obj,0),At(node,0),At(b,o)),
            lambda p:lambda _:actual_side_find(p,At(b,o))),Done(m,At(existing,0))]:
    return step(duplicate_preserves_node(m,obj,node,b,o,existing,occupied),
        reads_ptr(m,At(b,o),0,At(existing,0),occupied))


def other_side_unchanged(m: Memory,b: Nat,o: Nat,node: Nat,c: Nat,p: Nat,
        separate: Eq[same_ptr(At(c,p),At(b,o)),False]) -> Eq[
        cell(published(m,b,o,node),At(c,p),0),cell(m,At(c,p),0)]:
    return put_away(m,b,o,Link(At(node,0)),c,p,separate)
