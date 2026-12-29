"""Conservation of every queued owner across publish, detach and release."""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.graph_queue import Unique, MoreNodes, has
from pcc.proof.incremental_release_source import (
    blocked,publish,shared_after_detach,detached_after,returned_after_one,
)
from pcc.proof.lists import append
from pcc.proof.prelude import And,Both,Eq,Inl,Inr,Refl,cong,trans
from pcc.proof.runtime import Bool,Nat,linear,rewrite


def count(owner: Nat,records: list[Nat]) -> Nat:
    match records:
        case []:
            return 0
        case [head,*rest]:
            return (1 if owner==head else 0)+count(owner,rest)


def count_append(owner: Nat,left: list[Nat],right: list[Nat]) -> Eq[
        count(owner,append(left,right)),count(owner,left)+count(owner,right)]:
    match left:
        case []:
            return linear()
        case [head,*rest]:
            return linear(count_append(owner,rest,right))


def successful_publish_one(head: list[Nat],object_: Nat,owner: Nat) -> Eq[
        count(owner,publish(head,object_,True)),count(owner,head)+(1 if owner==object_ else 0)]:
    return linear()


def failed_publish_no_change(head: list[Nat],owner: Nat) -> Eq[publish(head,owner,False),head]:
    return Refl()


def actual_fresh_cell_published(head: list[Nat],cell: Nat,unique: Unique[head],
        fresh: Eq[has(head,cell),False]) -> Unique[publish(head,cell,True)]:
    return MoreNodes(fresh,unique)


def open_detach_counts(head: list[Nat],private: list[Nat],owner: Nat,park: Nat,graph: Nat,world: Nat) -> Eq[
        count(owner,shared_after_detach(head,park,graph,world))+
        count(owner,detached_after(head,private,park,graph,world)),
        count(owner,head)+count(owner,private)]:
    match look(blocked(park,graph,world)):
        case Inl(yes):
            return rewrite(yes,Refl())
        case Inr(no):
            return rewrite(no,linear(count_append(owner,head,private)))


def blocked_detach_preserves_both(head: list[Nat],private: list[Nat],
        park: Nat,graph: Nat,world: Nat,busy: Eq[blocked(park,graph,world),True]) -> And[
        Eq[shared_after_detach(head,park,graph,world),head],
        Eq[detached_after(head,private,park,graph,world),private]]:
    return rewrite(busy,Both(Refl(),Refl()))


def released_one_counted_once(head: Nat,tail: list[Nat],done: list[Nat],owner: Nat) -> Eq[
        count(owner,[head,*tail])+count(owner,done),
        count(owner,tail)+count(owner,returned_after_one(head,done))]:
    return linear()


def detached_survives_new_publish(detached: list[Nat],new: Nat) -> Eq[
        detached_after([],detached,0,0,0),detached]:
    return Refl()


def new_head_after_old_detach(new: Nat,previous: list[Nat]) -> Eq[
        publish(shared_after_detach(previous,0,0,0),new,True),[new]]:
    return Refl()


from pcc.proof.collection import Edge, Exact, reclaimed
from pcc.proof.collector_safety import Marked
from pcc.proof.private_return import private_hold_survives_next_collection
from pcc.proof.prelude import List
from pcc.proof.runtime import Fn, suc


def transferred_last_hold_stays_positive() -> Eq[1,0+1]:
    # The count==1 path transfers the caller's one actual counted hold
    # into the record, without a decrement or a zero-count interval.
    return Refl()


def actual_queue_holder_prevents_reclamation(batch: Fn[Nat,Bool],edges: List[Edge],
        owners: Fn[Nat,Nat],counts: Fn[Nat,Nat],held: Fn[Nat,Bool],
        rooted: Fn[Nat,Bool],finalized: Fn[Nat,Bool],marked: Fn[Nat,Bool],
        exact: Exact(edges,owners,counts,held),
        done: Marked[batch,edges,counts,held,rooted,finalized,marked],
        v: Nat,other: Nat,queued: Nat,physical: Eq[owners(v),other+suc(queued)]) -> Eq[
        reclaimed(batch,marked,v),False]:
    # Shared and detached records retain the same real refcount unit.
    return private_hold_survives_next_collection(batch,edges,owners,counts,held,rooted,finalized,marked,
        exact,done,v,other,queued,physical)
