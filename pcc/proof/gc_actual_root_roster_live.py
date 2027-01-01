"""Liveness witness for every member of the stopped actual root roster.

Root membership is a disjunction over all physical root slots, not a
single owner bit updated by clearing an arbitrary alias. Per-slot
storage liveness is supplied by the actual owner/borrow protocol.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type
from pcc.proof.prelude import Eq,Refl,And,Both,Maybe,Just,Nothing,List,Nil,Cons,Inl,Inr,absurd,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true,band_left
from pcc.proof.collector_refinement import bor_left,or_right,true_is_false
from pcc.proof.collection import or_cases
from pcc.proof.collector_root_model import named,is_item
from pcc.proof.collector_lists import some_pinned,is_pinned,pinned
from pcc.proof.collector_roots import in_groups
from pcc.proof.collector_frames import in_frames
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.memory import Flags
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.gc_snapshot_root_refresh import refresh,refresh_sound


def SlotLive(live:Fn[Nat,Bool],item:Maybe[Nat])->Type:
    match item:
        case Nothing():return Eq[True,True]
        case Just(v):return Eq[live(v),True]


def SlotsLive(live:Fn[Nat,Bool],items:List[Maybe[Nat]])->Type:
    match items:
        case Nil():return Eq[True,True]
        case Cons(item,rest):return And[SlotLive(live,item),SlotsLive(live,rest)]


def GroupsLive(live:Fn[Nat,Bool],groups:List[List[Maybe[Nat]]])->Type:
    match groups:
        case Nil():return Eq[True,True]
        case Cons(items,rest):return And[SlotsLive(live,items),GroupsLive(live,rest)]


def FramesLive(live:Fn[Nat,Bool],frames:List[List[List[Maybe[Nat]]]])->Type:
    match frames:
        case Nil():return Eq[True,True]
        case Cons(groups,rest):return And[GroupsLive(live,groups),FramesLive(live,rest)]


def item_live(live:Fn[Nat,Bool],item:Maybe[Nat],proof:SlotLive(live,item),v:Nat,hit:Eq[is_item(v,item),True])->Eq[live(v),True]:
    match item:
        case Nothing():return absurd(true_is_false(False,hit,Refl()))
        case Just(u):return trans(cong(live,nat_eq_true(v,u,hit)),proof)


def named_live(live:Fn[Nat,Bool],items:List[Maybe[Nat]],proof:SlotsLive(live,items),v:Nat,hit:Eq[named(v,items),True])->Eq[live(v),True]:
    match items:
        case Nil():return absurd(true_is_false(False,hit,Refl()))
        case Cons(item,rest):
            match or_cases(is_item(v,item),named(v,rest),hit):
                case Inl(here):return item_live(live,item,proof.left,v,here)
                case Inr(there):return named_live(live,rest,proof.right,v,there)


def group_live(live:Fn[Nat,Bool],groups:List[List[Maybe[Nat]]],proof:GroupsLive(live,groups),v:Nat,hit:Eq[in_groups(v,groups),True])->Eq[live(v),True]:
    match groups:
        case Nil():return absurd(true_is_false(False,hit,Refl()))
        case Cons(items,rest):
            match or_cases(named(v,items),in_groups(v,rest),hit):
                case Inl(here):return named_live(live,items,proof.left,v,here)
                case Inr(there):return group_live(live,rest,proof.right,v,there)


def frame_live(live:Fn[Nat,Bool],frames:List[List[List[Maybe[Nat]]]],proof:FramesLive(live,frames),v:Nat,hit:Eq[in_frames(v,frames),True])->Eq[live(v),True]:
    match frames:
        case Nil():return absurd(true_is_false(False,hit,Refl()))
        case Cons(groups,rest):
            match or_cases(in_groups(v,groups),in_frames(v,rest),hit):
                case Inl(here):return group_live(live,groups,proof.left,v,here)
                case Inr(there):return frame_live(live,rest,proof.right,v,there)


def pinned_named(own:Fn[Nat,Flags],v:Nat,items:List[Maybe[Nat]],hit:Eq[some_pinned(own,v,items),True])->Eq[named(v,items),True]:
    match items:
        case Nil():return absurd(true_is_false(False,hit,Refl()))
        case Cons(item,rest):
            match or_cases(is_pinned(own,v,item),some_pinned(own,v,rest),hit):
                case Inl(here):return bor_left(is_item(v,item),named(v,rest),band_left(is_item(v,item),pinned(own(v)),here))
                case Inr(there):return or_right(is_item(v,item),named(v,rest),pinned_named(own,v,rest,there))


def roster_live(h:Heap,r:Roots,own:Fn[Nat,Flags],pins:SlotsLive(h.live,r.pins),stack:FramesLive(h.live,r.stack),
        frames:GroupsLive(h.live,r.frames),waiting:GroupsLive(h.live,r.waiting),handles:SlotsLive(h.live,r.handles),
        v:Nat,root:Eq[is_root(r,own,v),True])->Eq[h.live(v),True]:
    match or_cases(some_pinned(own,v,r.pins),in_frames(v,r.stack) or (in_groups(v,r.frames) or (in_groups(v,r.waiting) or named(v,r.handles))),root):
        case Inl(hit):return named_live(h.live,r.pins,pins,v,pinned_named(own,v,r.pins,hit))
        case Inr(tail):
            match or_cases(in_frames(v,r.stack),in_groups(v,r.frames) or (in_groups(v,r.waiting) or named(v,r.handles)),tail):
                case Inl(hit):return frame_live(h.live,r.stack,stack,v,hit)
                case Inr(rest):
                    match or_cases(in_groups(v,r.frames),in_groups(v,r.waiting) or named(v,r.handles),rest):
                        case Inl(hit):return group_live(h.live,r.frames,frames,v,hit)
                        case Inr(last):
                            match or_cases(in_groups(v,r.waiting),named(v,r.handles),last):
                                case Inl(hit):return group_live(h.live,r.waiting,waiting,v,hit)
                                case Inr(hit):return named_live(h.live,r.handles,handles,v,hit)


def refresh_actual_roster(h:Heap,r:Roots,own:Fn[Nat,Flags],good:Sound[h],pins:SlotsLive(h.live,r.pins),
        stack:FramesLive(h.live,r.stack),frames:GroupsLive(h.live,r.frames),waiting:GroupsLive(h.live,r.waiting),
        handles:SlotsLive(h.live,r.handles))->Sound[refresh(h,lambda v:is_root(r,own,v))]:
    return refresh_sound(h,lambda v:is_root(r,own,v),good,lambda v:lambda hit:roster_live(h,r,own,pins,stack,frames,waiting,handles,v,hit))


def one_alias_remains(v:Nat,rest:List[Maybe[Nat]])->Eq[named(v,Cons(Nothing(),Cons(Just(v),rest))),True]:
    return bor_left(v==v,named(v,rest),nat_eq_refl(v))
