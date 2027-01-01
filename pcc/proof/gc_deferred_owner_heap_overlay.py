"""Overlay the actual deferred private owners on a logical heap cut.

The normal disposal projection consumes the edge/ordinary reference.
If the source defers its last decrement, the private queue still owns
that count. Logical headers alone are not the physical heap in this
case. The overlay adds one counted owner and one header count per
outstanding FIFO row, retaining graph, roots, held bits and storage.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Pi,Fn,Type,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Inl,Inr,trans,cong
from pcc.proof.collection import into
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collector_clear import refs_to
from pcc.proof.collector_refinement import look
from pcc.proof.heap_safety import Heap,State,Sound,Good


def queued(h:Heap,rows:List[Nat])->Heap:
    return State(h.live,lambda v:h.owners(v)+refs_to(v,rows),lambda v:h.counts(v)+refs_to(v,rows),h.held,h.rooted,h.edges)


def QueueLive(h:Heap,rows:List[Nat])->Type:
    return Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,rows),True],Eq[h.live(q),True]]]


def count_overlay(o:Nat,i:Nat,q:Nat,held:Bool)->Eq[counted(o,i,held)+q,counted(o+q,i,held)]:
    match held:
        case False:return linear()
        case True:return linear()


def queue_owner_live(h:Heap,rows:List[Nat],good:Sound[h],live:QueueLive(h,rows),v:Nat,
        owner:Eq[1<=queued(h,rows).owners(v),True])->Eq[h.live(v),True]:
    match look(1<=h.owners(v)):
        case Inl(yes):return good.owned(v)(yes)
        case Inr(no):return live(v)(linear(owner,no))


def queued_sound(h:Heap,rows:List[Nat],good:Sound[h],live:QueueLive(h,rows))->Sound[queued(h,rows)]:
    return Good(lambda v:trans(cong(lambda n:n+refs_to(v,rows),good.exact(v)),
        count_overlay(h.owners(v),into(h.edges,v),refs_to(v,rows),h.held(v))),good.sources,good.targets,
        lambda v:lambda owner:queue_owner_live(h,rows,good,live,v,owner),good.borrowed,good.holds)
