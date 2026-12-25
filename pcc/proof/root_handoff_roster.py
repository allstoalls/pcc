"""The published root's actual registered roster entry and collector visit.

The finite zipper has exactly one empty ACTIVE slot to fill. It gives the
old chain, explicit distinctness of all other node/slot words from the
destination, and the new item list. This reconstructs the existing Handles
invariant after the real ordinary handoff, without assuming the new list is
already readable. The existing collector source theorem walks that list.

The collector's actual stopped view, complete indexed layout/edges, valid
slot addresses and sufficient fuel remain explicit premises. This is not
a proof of compiler registration, stop synchronization or concurrent
marking. No old owner is released during the scoped operation.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_marking import Known
from pcc.proof.collector_passes import Passed, Stands, aims
from pcc.proof.collector_progress import room
from pcc.proof.collector_refinement import Layout, or_right
from pcc.proof.collector_roots import (
    AnObject, Handle, Handles, Names, NoHandle, NoObject, Vacant, is_item, many, named,
)
from pcc.proof.collector_runtime import from_handles, marks_from_handles
from pcc.proof.collector_worklist import Setting
from pcc.proof.memory import At, Count, Done, Flags, Global, Link, Memory, Null, Ptr, World, cell, same_ptr
from pcc.proof.prelude import And, Both, Cons, Eq, Just, List, Maybe, Nil, Nothing, Refl, Tt, Unit, trans
from pcc.proof.root_handoff import handed, handoff_result, other_word, root_value
from pcc.proof.root_handoff_source import pcc_gc_store_root_take
from pcc.proof.runtime import Bool, Data, Fn, Nat, nonneg, rewrite


class RootValuePath[k: Layout, m: Memory, p: Ptr, db: Nat, do: Nat, owner: Nat,
                    before: List[Maybe[Nat]], after: List[Maybe[Nat]], changed: Bool](Data):
    pass


@dataclass(frozen=True)
class EndPath[k: Layout, m: Memory, db: Nat, do: Nat, owner: Nat](
        RootValuePath[k,m,Null(),db,do,owner,Nil(),Nil(),False]):
    pass


@dataclass(frozen=True)
class KeepVacant[k: Layout, m: Memory, node: Nat, db: Nat, do: Nat, owner: Nat,
                 rest: List[Maybe[Nat]], newer: List[Maybe[Nat]], changed: Bool](
        RootValuePath[k,m,At(node,0),db,do,owner,Cons(Nothing(),rest),Cons(Nothing(),newer),changed]):
    next: Ptr
    apart: Eq[k.is_node(node),False]
    has_slot: Eq[m.heap(node)(0),Link(Null())]
    has_next: Eq[m.heap(node)(8),Link(next)]
    away_slot: Eq[same_ptr(At(node,0),At(db,do)),False]
    away_next: Eq[same_ptr(At(node,8),At(db,do)),False]
    more: RootValuePath[k,m,next,db,do,owner,rest,newer,changed]


@dataclass(frozen=True)
class KeepActive[k: Layout, m: Memory, node: Nat, db: Nat, do: Nat, owner: Nat,
                 first: Maybe[Nat], rest: List[Maybe[Nat]], newer: List[Maybe[Nat]], changed: Bool](
        RootValuePath[k,m,At(node,0),db,do,owner,Cons(first,rest),Cons(first,newer),changed]):
    c: Nat
    o: Nat
    q: Ptr
    next: Ptr
    apart: Eq[k.is_node(node),False]
    has_slot: Eq[m.heap(node)(0),Link(At(c,o))]
    has_next: Eq[m.heap(node)(8),Link(next)]
    outside: Eq[k.is_node(c),False]
    word: Eq[m.heap(c)(o),Link(q)]
    names: Names[q,first]
    away_slot: Eq[same_ptr(At(node,0),At(db,do)),False]
    away_next: Eq[same_ptr(At(node,8),At(db,do)),False]
    away_value: Eq[same_ptr(At(c,o),At(db,do)),False]
    more: RootValuePath[k,m,next,db,do,owner,rest,newer,changed]


@dataclass(frozen=True)
class FillActive[k: Layout, m: Memory, node: Nat, db: Nat, do: Nat, owner: Nat,
                 rest: List[Maybe[Nat]]](
        RootValuePath[k,m,At(node,0),db,do,owner,Cons(Nothing(),rest),Cons(Just(owner),rest),True]):
    next: Ptr
    apart: Eq[k.is_node(node),False]
    has_slot: Eq[m.heap(node)(0),Link(At(db,do))]
    has_next: Eq[m.heap(node)(8),Link(next)]
    outside: Eq[k.is_node(db),False]
    empty: Eq[m.heap(db)(do),Link(Null())]
    away_slot: Eq[same_ptr(At(node,0),At(db,do)),False]
    away_next: Eq[same_ptr(At(node,8),At(db,do)),False]
    more: RootValuePath[k,m,next,db,do,owner,rest,rest,False]


def before_handles(k: Layout, m: Memory, p: Ptr, db: Nat, do: Nat, owner: Nat,
                   before: List[Maybe[Nat]], after: List[Maybe[Nat]], changed: Bool,
                   path: RootValuePath[k,m,p,db,do,owner,before,after,changed]) -> Handles[k,m,p,before]:
    match p,before,after,path:
        case (Null(),Nil(),Nil(),EndPath()):
            return NoHandle()
        case (At(node,0),Cons(Nothing(),rest),Cons(Nothing(),newer),
              KeepVacant(next,apart,hs,hn,_,_,more)):
            return Vacant(next,apart,hs,hn,before_handles(k,m,next,db,do,owner,rest,newer,changed,more))
        case (At(node,0),Cons(first,rest),Cons(_,newer),
              KeepActive(c,o,q,next,apart,hs,hn,outside,word,names,_,_,_,more)):
            return Handle(c,o,q,next,apart,hs,hn,outside,word,names,
                          before_handles(k,m,next,db,do,owner,rest,newer,changed,more))
        case (At(node,0),Cons(Nothing(),rest),Cons(Just(_),_),
              FillActive(next,apart,hs,hn,outside,empty,_,_,more)):
            return Handle(db,do,Null(),next,apart,hs,hn,outside,empty,NoObject(Refl()),
                          before_handles(k,m,next,db,do,owner,rest,rest,False,more))


def after_handles(k: Layout, m: Memory, p: Ptr, db: Nat, do: Nat, owner: Nat,
                  before: List[Maybe[Nat]], after: List[Maybe[Nat]], changed: Bool,
                  path: RootValuePath[k,m,p,db,do,owner,before,after,changed]) -> Handles[k,handed(m,db,do,owner),p,after]:
    match p,before,after,path:
        case (Null(),Nil(),Nil(),EndPath()):
            return NoHandle()
        case (At(node,0),Cons(Nothing(),rest),Cons(Nothing(),newer),
              KeepVacant(next,apart,hs,hn,away0,away8,more)):
            return Vacant(next,apart,
                          trans(other_word(m,db,do,owner,node,0,away0),hs),
                          trans(other_word(m,db,do,owner,node,8,away8),hn),
                          after_handles(k,m,next,db,do,owner,rest,newer,changed,more))
        case (At(node,0),Cons(first,rest),Cons(_,newer),
              KeepActive(c,o,q,next,apart,hs,hn,outside,word,names,away0,away8,away_value,more)):
            return Handle(c,o,q,next,apart,
                          trans(other_word(m,db,do,owner,node,0,away0),hs),
                          trans(other_word(m,db,do,owner,node,8,away8),hn),
                          outside,trans(other_word(m,db,do,owner,c,o,away_value),word),names,
                          after_handles(k,m,next,db,do,owner,rest,newer,changed,more))
        case (At(node,0),Cons(Nothing(),rest),Cons(Just(_),_),
              FillActive(next,apart,hs,hn,outside,_,away0,away8,more)):
            return Handle(db,do,At(owner,0),next,apart,
                          trans(other_word(m,db,do,owner,node,0,away0),hs),
                          trans(other_word(m,db,do,owner,node,8,away8),hn),
                          outside,root_value(m,db,do,owner),AnObject(),
                          after_handles(k,m,next,db,do,owner,rest,rest,False,more))


def empty_destination(k: Layout, m: Memory, p: Ptr, db: Nat, do: Nat, owner: Nat,
                      before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                      path: RootValuePath[k,m,p,db,do,owner,before,after,True]) -> Eq[
    cell(m,At(db,do),0),Link(Null())]:
    match p,before,after,path:
        case (At(node,0),Cons(Nothing(),rest),Cons(Nothing(),newer),
              KeepVacant(next,_,_,_,_,_,more)):
            return empty_destination(k,m,next,db,do,owner,rest,newer,more)
        case (At(node,0),Cons(first,rest),Cons(_,newer),
              KeepActive(_,_,_,next,_,_,_,_,_,_,_,_,_,more)):
            return empty_destination(k,m,next,db,do,owner,rest,newer,more)
        case (At(node,0),Cons(Nothing(),rest),Cons(Just(_),_),
              FillActive(_,_,_,_,_,empty,_,_,_)):
            return empty


def named_owner(k: Layout, m: Memory, p: Ptr, db: Nat, do: Nat, owner: Nat,
                before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                path: RootValuePath[k,m,p,db,do,owner,before,after,True]) -> Eq[named(owner,after),True]:
    match p,before,after,path:
        case (At(node,0),Cons(Nothing(),rest),Cons(Nothing(),newer),
              KeepVacant(next,_,_,_,_,_,more)):
            return or_right(False,named(owner,newer),named_owner(k,m,next,db,do,owner,rest,newer,more))
        case (At(node,0),Cons(first,rest),Cons(_,newer),
              KeepActive(_,_,_,next,_,_,_,_,_,_,_,_,_,more)):
            return or_right(is_item(owner,first),named(owner,newer),
                            named_owner(k,m,next,db,do,owner,rest,newer,more))
        case (At(node,0),Cons(Nothing(),rest),Cons(Just(_),_),
              FillActive(_,_,_,_,_,_,_,_,_)):
            return rewrite(nat_eq_refl(owner),Refl())


def root_head_kept(m: Memory, db: Nat, do: Nat, owner: Nat, p: Ptr,
                   head: Eq[cell(m,Global(3),0),Link(p)]) -> Eq[
    cell(handed(m,db,do,owner),Global(3),0),Link(p)]:
    return head


def filled_roster_result(w: World,k: Layout,m: Memory,p: Ptr,db: Nat,do: Nat,owner: Nat,
                         before: List[Maybe[Nat]],after: List[Maybe[Nat]],
                         path: RootValuePath[k,m,p,db,do,owner,before,after,True],
                         initialized: Eq[cell(m,Global(20),0),Count(nonneg(1))],
                         selected: Eq[cell(m,Global(21),0),Count(nonneg(0))],
                         no_log: Eq[cell(m,Global(16),0),Count(nonneg(0))],
                         head: Eq[cell(m,Global(3),0),Link(p)]) -> And[
    Eq[pcc_gc_store_root_take(w,m,At(db,do),At(owner,0)),Done(handed(m,db,do,owner),Tt())],
    And[Eq[cell(handed(m,db,do,owner),Global(3),0),Link(p)],
        And[Handles[k,m,p,before],Handles[k,handed(m,db,do,owner),p,after]]]
]:
    return Both(handoff_result(w,m,db,do,owner,initialized,selected,no_log,
                               empty_destination(k,m,p,db,do,owner,before,after,path)),
           Both(root_head_kept(m,db,do,owner,p,head),
           Both(before_handles(k,m,p,db,do,owner,before,after,True,path),
                after_handles(k,m,p,db,do,owner,before,after,True,path))))


def marks_published_owner(fuel: Nat,s: Setting,old: Memory,m: Memory,f: Fn[Nat,Flags],p: Ptr,
                          db: Nat,do: Nat,owner: Nat,
                          before: List[Maybe[Nat]],after: List[Maybe[Nat]],
                          path: RootValuePath[s.k,old,p,db,do,owner,before,after,True],
                          snapshot: Eq[s.before,handed(old,db,do,owner)],
                          has: Eq[s.k.words(3),Link(p)],
                          known: Known[s],stands: Stands[s,handed(old,db,do,owner),f,m],
                          enough: Eq[room(s.k,s.active,f,s.every)+many(after)<fuel,True]) -> Passed[
    s,handed(old,db,do,owner),f,lambda v: v==owner,Unit,from_handles(fuel,s.w,m)]:
    # The existing concrete scheduler-root entry starts at Global(3), not
    # an arbitrary list passed to an independent model. “Passed” marks the
    # target whenever the existing verdict covers it.
    return aims(s,handed(old,db,do,owner),f,lambda v: v==owner,lambda v: named(v,after),
        from_handles(fuel,s.w,m),
        lambda v: lambda e: rewrite(nat_eq_true(v,owner,e),
            named_owner(s.k,old,p,db,do,owner,before,after,path)),
        marks_from_handles(fuel,s,handed(old,db,do,owner),m,f,p,after,has,
            after_handles(s.k,old,p,db,do,owner,before,after,True,path),known,stands,enough))


def ordinary_handoff_and_mark(fuel: Nat,s: Setting,old: Memory,m: Memory,f: Fn[Nat,Flags],p: Ptr,
                              db: Nat,do: Nat,owner: Nat,
                              before: List[Maybe[Nat]],after: List[Maybe[Nat]],
                              path: RootValuePath[s.k,old,p,db,do,owner,before,after,True],
                              initialized: Eq[cell(old,Global(20),0),Count(nonneg(1))],
                              selected: Eq[cell(old,Global(21),0),Count(nonneg(0))],
                              no_log: Eq[cell(old,Global(16),0),Count(nonneg(0))],
                              head: Eq[cell(old,Global(3),0),Link(p)],
                              snapshot: Eq[s.before,handed(old,db,do,owner)],
                              has: Eq[s.k.words(3),Link(p)],
                              known: Known[s],stands: Stands[s,handed(old,db,do,owner),f,m],
                              enough: Eq[room(s.k,s.active,f,s.every)+many(after)<fuel,True]) -> And[
    Eq[pcc_gc_store_root_take(s.w,old,At(db,do),At(owner,0)),Done(handed(old,db,do,owner),Tt())],
    And[Eq[cell(handed(old,db,do,owner),Global(3),0),Link(p)],
        And[Handles[s.k,handed(old,db,do,owner),p,after],
            Passed[s,handed(old,db,do,owner),f,lambda v: v==owner,Unit,from_handles(fuel,s.w,m)]]]
]:
    # Both conclusions concern the same concrete post-store memory and
    # existing registered chain; the later stopped view remains a premise.
    return Both(handoff_result(s.w,old,db,do,owner,initialized,selected,no_log,
                               empty_destination(s.k,old,p,db,do,owner,before,after,path)),
           Both(root_head_kept(old,db,do,owner,p,head),
           Both(after_handles(s.k,old,p,db,do,owner,before,after,True,path),
                marks_published_owner(fuel,s,old,m,f,p,db,do,owner,before,after,path,
                                     snapshot,has,known,stands,enough))))
