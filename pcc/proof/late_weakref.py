"""Frame theorem connecting the actual late-target scan to GC mark safety.

The list consists of live weakref object blocks, never collector node
blocks. Clearing a target may not change any collector node word. The
restoration/diagnostic/allocator interfaces still need an actual footprint
witness: the theorem does not infer it from their names. Their effects must
preserve the subsequent scanned targets and links as well as node words.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import Layout, look, poked_other, true_is_false
from pcc.proof.late_weakref_source import clear_target, late_scan
from pcc.proof.memory import Done, Link, Memory, Null, Out, bind
from pcc.proof.prelude import Eq, Inl, Inr, Refl, Tt, Unit, absurd, cong, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi


class WeakCells[k: Layout,rows: list[Nat]](Data):
    pass


@dataclass(frozen=True)
class WeakEnd[k: Layout](WeakCells[k,[]]):
    pass


@dataclass(frozen=True)
class WeakCell[k: Layout,wr: Nat,rest: list[Nat]](WeakCells[k,[wr,*rest]]):
    outside: Eq[k.is_node(wr),False]
    more: WeakCells[k,rest]


def node_apart(k: Layout,b: Nat,wr: Nat,live: Eq[k.is_node(b),True],
        outside: Eq[k.is_node(wr),False]) -> Eq[b==wr,False]:
    match look(b==wr):
        case Inr(other):
            return other
        case Inl(same):
            return absurd(true_is_false(k.is_node(b),live,trans(cong(k.is_node,nat_eq_true(b,wr,same)),outside)))


def one_preserves(m: Memory,wr: Nat,hit: Bool,b: Nat,o: Nat,apart: Eq[b==wr,False]) -> Eq[
        clear_target(m,wr,hit).heap(b)(o),m.heap(b)(o)]:
    match hit:
        case True:
            return poked_other(m,wr,16,Link(Null()),b,o,apart)
        case False:
            return Refl()


def late_scan_preserves(k: Layout,m: Memory,rows: list[Nat],hit: Fn[Nat,Bool],
        weak: WeakCells[k,rows],b: Nat,o: Nat,live: Eq[k.is_node(b),True]) -> Eq[
        late_scan(m,rows,hit).heap(b)(o),m.heap(b)(o)]:
    match rows,weak:
        case [],WeakEnd():
            return Refl()
        case [wr,*rest],WeakCell(outside,more):
            return trans(late_scan_preserves(k,clear_target(m,wr,hit(wr)),rest,hit,more,b,o,live),
                one_preserves(m,wr,hit(wr),b,o,node_apart(k,b,wr,live,outside)))


def late_program(m: Memory,rows: list[Nat],hit: Fn[Nat,Bool],aux: Fn[Memory,Out[Unit]]) -> Out[Unit]:
    return bind(Done(late_scan(m,rows,hit),Tt()),lambda next:lambda _:aux(next))


class Late[k: Layout,m: Memory,out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class LateDone[k: Layout,m: Memory,out: Out[Unit]](Late[k,m,out]):
    after: Memory
    ended: Eq[out,Done(after,Tt())]
    nodes: Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[k.is_node(b),True],
        Eq[after.heap(b)(o),m.heap(b)(o)]]]]


def late_frame(k: Layout,m: Memory,rows: list[Nat],hit: Fn[Nat,Bool],
        weak: WeakCells[k,rows],aux: Fn[Memory,Out[Unit]],after: Memory,
        ends: Eq[aux(late_scan(m,rows,hit)),Done(after,Tt())],
        auxiliary: Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[k.is_node(b),True],
            Eq[after.heap(b)(o),late_scan(m,rows,hit).heap(b)(o)]]]]) -> Late[k,m,late_program(m,rows,hit,aux)]:
    return LateDone(after,ends,lambda b:lambda o:lambda live:trans(auxiliary(b)(o)(live),
        late_scan_preserves(k,m,rows,hit,weak,b,o,live)))
