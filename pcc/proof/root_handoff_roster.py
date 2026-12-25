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


# Keep the established import path for the shared root-value proof. The
# marking owner imports the same declaration objects; it does not define a
# second roster model or assume its conclusions.
from pcc.proof.root_handoff_path import (
    RootValuePath, EndPath, KeepVacant, KeepActive, FillActive,
    before_handles, after_handles, empty_destination, named_owner,
    root_head_kept, filled_roster_result,
)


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
