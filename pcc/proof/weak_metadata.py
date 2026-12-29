"""Weak metadata updates preserve the strong graph, counts and GC nodes.

The actual weakref slot family classifies only callback @24 as strong.
The projected target and previous/next writes therefore cannot change
any strong ref, including one in a different object. The same updates
cannot change a count at @0 or any disjoint collector node block.
This discharges the managed-object portion of the weak-pass frame;
raw directory/global/diagnostic effects and live-cell identities are
still separately witnessed.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import Layout, look, poked_other
from pcc.proof.late_weakref import node_apart
from pcc.proof.memory import At, Link, Memory
from pcc.proof.prelude import Cons, Eq, Inl, Inr, List, Nil, Refl, cong, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, rewrite
from pcc.proof.weak_metadata_source import (
    Edit, Next, Prev, Target, apply_edit, apply_metadata, offset, weak_strong_slot,
)


class WeakEdits[weak: Fn[Nat,Bool],edits: List[Edit]](Data):
    pass


@dataclass(frozen=True)
class WeakDone[weak: Fn[Nat,Bool]](WeakEdits[weak,Nil()]):
    pass


@dataclass(frozen=True)
class WeakNext[weak: Fn[Nat,Bool],e: Edit,rest: List[Edit]](WeakEdits[weak,Cons(e,rest)]):
    live: Eq[weak(e.block),True]
    more: WeakEdits[weak,rest]


def write_counts(m: Memory,e: Edit,b: Nat) -> Eq[apply_edit(m,e).heap(b)(0),m.heap(b)(0)]:
    match e.kind:
        case Target():
            return Refl()
        case Prev():
            return Refl()
        case Next():
            return Refl()


def write_callback(m: Memory,e: Edit,b: Nat) -> Eq[apply_edit(m,e).heap(b)(24),m.heap(b)(24)]:
    match e.kind:
        case Target():
            return Refl()
        case Prev():
            return Refl()
        case Next():
            return Refl()


def strong_unchanged(m: Memory,e: Edit,b: Nat,o: Nat,weak: Fn[Nat,Bool],strong: Fn[Nat,Nat,Bool],
        actual: Eq[weak(e.block),True],
        roles: Pi[Nat,lambda q:Pi[Nat,lambda p:Fn[Eq[weak(q),True],Eq[strong(q)(p),True],Eq[weak_strong_slot(p),True]]]],
        owning: Eq[strong(b)(o),True]) -> Eq[apply_edit(m,e).heap(b)(o),m.heap(b)(o)]:
    match look(b==e.block):
        case Inr(other):
            return poked_other(m,e.block,offset(e.kind),Link(e.value),b,o,other)
        case Inl(same):
            live: Eq[weak(b),True]=trans(cong(weak,nat_eq_true(b,e.block,same)),actual)
            at_callback=nat_eq_true(o,24,roles(b)(o)(live)(owning))
            return rewrite(at_callback,write_callback(m,e,b))


def counts_preserved(m: Memory,edits: List[Edit],b: Nat) -> Eq[
        apply_metadata(m,edits).heap(b)(0),m.heap(b)(0)]:
    match edits:
        case Nil():
            return Refl()
        case Cons(e,rest):
            return trans(counts_preserved(apply_edit(m,e),rest,b),write_counts(m,e,b))


def strong_preserved(m: Memory,edits: List[Edit],weak: Fn[Nat,Bool],strong: Fn[Nat,Nat,Bool],
        actual: WeakEdits[weak,edits],roles: Pi[Nat,lambda q:Pi[Nat,lambda o:Fn[
            Eq[weak(q),True],Eq[strong(q)(o),True],Eq[weak_strong_slot(o),True]]]],
        b: Nat,o: Nat,owning: Eq[strong(b)(o),True]) -> Eq[
        apply_metadata(m,edits).heap(b)(o),m.heap(b)(o)]:
    match edits,actual:
        case Nil(),WeakDone():
            return Refl()
        case Cons(e,rest),WeakNext(live,more):
            return trans(strong_preserved(apply_edit(m,e),rest,weak,strong,more,roles,b,o,owning),
                strong_unchanged(m,e,b,o,weak,strong,live,roles,owning))


def nodes_preserved(k: Layout,m: Memory,edits: List[Edit],weak: Fn[Nat,Bool],
        actual: WeakEdits[weak,edits],
        distinct: Pi[Nat,lambda q:Fn[Eq[weak(q),True],Eq[k.is_node(q),False]]],
        b: Nat,o: Nat,node: Eq[k.is_node(b),True]) -> Eq[apply_metadata(m,edits).heap(b)(o),m.heap(b)(o)]:
    match edits,actual:
        case Nil(),WeakDone():
            return Refl()
        case Cons(e,rest),WeakNext(live,more):
            return trans(nodes_preserved(k,apply_edit(m,e),rest,weak,more,distinct,b,o,node),
                poked_other(m,e.block,offset(e.kind),Link(e.value),b,o,node_apart(k,b,e.block,node,distinct(e.block)(live))))
