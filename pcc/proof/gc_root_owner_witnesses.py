"""Derive physical root-slot liveness from its actual protection kind.

An owning slot has an external counted credit. An uncounted temporary
or return slot is protected by some real live counted reference through
the source's borrow interval. Immortal/static roots use the established
storage-liveness witness instead. No root removal changes the liveness
of a second registered alias merely because it names the same object.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,List,Nil,Cons,Both
from pcc.proof.heap_safety import Heap,Sound,Good
from pcc.proof.gc_snapshot_owner_agreement import counted_live
from pcc.proof.gc_actual_root_roster_live import SlotLive,SlotsLive,GroupsLive,FramesLive


class Protection[h:Heap,v:Nat](Data):pass


@dataclass(frozen=True)
class CountedCredit[h:Heap,v:Nat](Protection[h,v]):
    owner:Eq[1<=h.owners(v),True]


@dataclass(frozen=True)
class BorrowCredit[h:Heap,v:Nat](Protection[h,v]):
    counted:Eq[1<=h.counts(v),True]


@dataclass(frozen=True)
class StaticStorage[h:Heap,v:Nat](Protection[h,v]):
    live:Eq[h.live(v),True]


def protected_live(h:Heap,v:Nat,good:Sound[h],protection:Protection[h,v])->Eq[h.live(v),True]:
    match protection:
        case CountedCredit(owner):
            match good:
                case Good(_,_,_,owned,_,_):return owned(v)(owner)
        case BorrowCredit(counted):return counted_live(h,v,good,counted)
        case StaticStorage(live):return live


class RootSlots[h:Heap,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class RootEnd[h:Heap](RootSlots[h,Nil()]):pass


@dataclass(frozen=True)
class RootBlank[h:Heap,rest:List[Maybe[Nat]]](RootSlots[h,Cons(Nothing(),rest)]):
    more:RootSlots[h,rest]


@dataclass(frozen=True)
class RootNamed[h:Heap,v:Nat,rest:List[Maybe[Nat]]](RootSlots[h,Cons(Just(v),rest)]):
    protection:Protection[h,v]
    more:RootSlots[h,rest]


def protected_slots(h:Heap,items:List[Maybe[Nat]],good:Sound[h],roots:RootSlots[h,items])->SlotsLive(h.live,items):
    match items,roots:
        case Nil(),RootEnd():return Refl()
        case Cons(Nothing(),rest),RootBlank(more):return Both(Refl(),protected_slots(h,rest,good,more))
        case Cons(Just(v),rest),RootNamed(protection,more):
            return Both(protected_live(h,v,good,protection),protected_slots(h,rest,good,more))


class RootGroups[h:Heap,groups:List[List[Maybe[Nat]]]](Data):pass


@dataclass(frozen=True)
class RootGroupEnd[h:Heap](RootGroups[h,Nil()]):pass


@dataclass(frozen=True)
class RootGroupNext[h:Heap,items:List[Maybe[Nat]],rest:List[List[Maybe[Nat]]]](RootGroups[h,Cons(items,rest)]):
    roots:RootSlots[h,items]
    more:RootGroups[h,rest]


def protected_groups(h:Heap,groups:List[List[Maybe[Nat]]],good:Sound[h],roots:RootGroups[h,groups])->GroupsLive(h.live,groups):
    match groups,roots:
        case Nil(),RootGroupEnd():return Refl()
        case Cons(items,rest),RootGroupNext(first,more):
            return Both(protected_slots(h,items,good,first),protected_groups(h,rest,good,more))


class RootFrames[h:Heap,frames:List[List[List[Maybe[Nat]]]]](Data):pass


@dataclass(frozen=True)
class RootFrameEnd[h:Heap](RootFrames[h,Nil()]):pass


@dataclass(frozen=True)
class RootFrameNext[h:Heap,groups:List[List[Maybe[Nat]]],rest:List[List[List[Maybe[Nat]]]]](RootFrames[h,Cons(groups,rest)]):
    roots:RootGroups[h,groups]
    more:RootFrames[h,rest]


def protected_frames(h:Heap,frames:List[List[List[Maybe[Nat]]]],good:Sound[h],roots:RootFrames[h,frames])->FramesLive(h.live,frames):
    match frames,roots:
        case Nil(),RootFrameEnd():return Refl()
        case Cons(groups,rest),RootFrameNext(first,more):
            return Both(protected_groups(h,groups,good,first),protected_frames(h,rest,good,more))


from pcc.proof.runtime import Fn
from pcc.proof.memory import Flags
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.gc_snapshot_root_refresh import refresh
from pcc.proof.gc_actual_root_roster_live import refresh_actual_roster


def protected_root_refresh(h:Heap,r:Roots,own:Fn[Nat,Flags],good:Sound[h],
        pins:RootSlots[h,r.pins],stack:RootFrames[h,r.stack],frames:RootGroups[h,r.frames],
        waiting:RootGroups[h,r.waiting],handles:RootSlots[h,r.handles])->Sound[refresh(h,lambda v:is_root(r,own,v))]:
    return refresh_actual_roster(h,r,own,good,protected_slots(h,r.pins,good,pins),
        protected_frames(h,r.stack,good,stack),protected_groups(h,r.frames,good,frames),
        protected_groups(h,r.waiting,good,waiting),protected_slots(h,r.handles,good,handles))
