"""Transport a pre-allocation registered root chain through fresh allocation.

The previous root-value zipper is reused, rather than assuming a new
registry or a valid post-allocation roster. All handle nodes and their
slot storage are readable in the post-safepoint pre-allocation memory;
Fresh implies that their Link words lie before the next logical block.
The real selected allocation preserves those cells, and the published
handoff theorem constructs the actual after-Handles.

The poststate is not a covered tracked object merely because it is rooted.
No mark or collector disposition is implied before ordinary constructor
initialization and tracking have a separate concrete correspondence.
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_fresh_memory import Fresh
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_root_model import Handles
from pcc.proof.fixed_func_alloc import headed
from pcc.proof.fixed_func_alloc_source import ordinary_func_alloc
from pcc.proof.func_alloc_handoff import alloc_then_handoff, committed, old_link
from pcc.proof.memory import At, Count, Done, Global, Link, Memory, Null, Ptr, World, bind, cell
from pcc.proof.prelude import And, Both, Cons, Eq, Just, List, Maybe, Nil, Nothing, Tt
from pcc.proof.root_handoff_path import (
    EndPath, FillActive, KeepActive, KeepVacant, RootValuePath,
    after_handles, before_handles, empty_destination,
)
from pcc.proof.root_handoff_source import pcc_gc_store_root_take
from pcc.proof.runtime import Bool, Nat, nonneg


def lift_existing_roster(k: Layout,n: Memory,p: Ptr,db: Nat,do: Nat,
                         before: List[Maybe[Nat]],after: List[Maybe[Nat]],changed: Bool,
                         fresh: Fresh(n),
                         path: RootValuePath[k,n,p,db,do,n.next,before,after,changed]) -> RootValuePath[
    k,headed(n),p,db,do,n.next,before,after,changed]:
    match p,before,after,path:
        case (Null(),Nil(),Nil(),EndPath()):
            return EndPath()
        case (At(node,0),Cons(Nothing(),rest),Cons(Nothing(),newer),
              KeepVacant(next,apart,hs,hn,away0,away8,more)):
            return KeepVacant(next,apart,old_link(n,fresh,node,0,Null(),hs),
                old_link(n,fresh,node,8,next,hn),away0,away8,
                lift_existing_roster(k,n,next,db,do,rest,newer,changed,fresh,more))
        case (At(node,0),Cons(first,rest),Cons(_,newer),
              KeepActive(c,o,q,next,apart,hs,hn,outside,word,names,away0,away8,away_value,more)):
            return KeepActive(c,o,q,next,apart,old_link(n,fresh,node,0,At(c,o),hs),
                old_link(n,fresh,node,8,next,hn),outside,old_link(n,fresh,c,o,q,word),names,
                away0,away8,away_value,lift_existing_roster(k,n,next,db,do,rest,newer,changed,fresh,more))
        case (At(node,0),Cons(Nothing(),rest),Cons(Just(_),_),
              FillActive(next,apart,hs,hn,outside,empty,away0,away8,more)):
            return FillActive(next,apart,old_link(n,fresh,node,0,At(db,do),hs),
                old_link(n,fresh,node,8,next,hn),outside,old_link(n,fresh,db,do,Null(),empty),away0,away8,
                lift_existing_roster(k,n,next,db,do,rest,rest,False,fresh,more))


def registered_allocation_handoff(w: World,h: Host,m: Memory,n: Memory,k: Layout,p: Ptr,db: Nat,do: Nat,
                                  before: List[Maybe[Nat]],after: List[Maybe[Nat]],
                                  path: RootValuePath[k,n,p,db,do,n.next,before,after,True],
                                  fresh: Fresh(n),
                                  gate_result: Eq[h.gate(m),n],
                                  room: Eq[w.room(n.next),True],
                                  no_log: Eq[n.globals(16),Count(nonneg(0))],
                                  frozen: Eq[n.globals(17),Count(nonneg(1))],
                                  no_debug: Eq[n.globals(18),Count(nonneg(0))],
                                  no_retired: Eq[n.globals(19),Link(Null())],
                                  initialized: Eq[n.globals(20),Count(nonneg(1))],
                                  selected: Eq[n.globals(21),Count(nonneg(0))],
                                  published: Eq[h.publish(At(n.next,0)),nonneg(1)],
                                  head: Eq[n.globals(3),Link(p)]) -> And[
    Eq[bind(ordinary_func_alloc(w,h,m),lambda m: lambda obj: pcc_gc_store_root_take(w,m,At(db,do),obj)),Done(committed(n,db,do),Tt())],
    And[Eq[cell(committed(n,db,do),Global(3),0),Link(p)],
        And[Handles[k,n,p,before],Handles[k,committed(n,db,do),p,after]]]
]:
    # Root already existed in n (the memory *after* the allocator's gate).
    # The lift derives its post-allocation validity, and the previous actual
    # root handoff theorem constructs the resulting registered roster.
    return Both(alloc_then_handoff(w,h,m,n,db,do,gate_result,room,no_log,frozen,no_debug,no_retired,
                                   initialized,selected,published,fresh,
                                   empty_destination(k,n,p,db,do,n.next,before,after,path)),
           Both(head,Both(before_handles(k,n,p,db,do,n.next,before,after,True,path),
                after_handles(k,headed(n),p,db,do,n.next,before,after,True,
                    lift_existing_roster(k,n,p,db,do,before,after,True,fresh,path)))))
