"""A single counted-credit ledger for every root category in a stopped roster.

Physical root words are classified at their actual read cut: blank,
counted ownership, borrowed counted protection, or static storage.
The counted sublists are concatenated without removing duplicates.
Every counted slot's credit follows from one shared owner equation,
rather than assigning an independent existential credit to each root.
Borrowed and static slots still need their actual lifetime witnesses.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data
from pcc.proof.prelude import Eq,And,Both,List,Maybe,Nil,Cons,Nothing,Just
from pcc.proof.collection import Member,First,Later
from pcc.proof.memory import Flags
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.gc_root_publication_ledger import Ledger
from pcc.proof.gc_root_ledger_liveness import counted_slot_credit
from pcc.proof.gc_root_owner_witnesses import Protection,BorrowCredit,StaticStorage,RootSlots,RootEnd,RootBlank,RootNamed,RootGroups,RootGroupEnd,RootGroupNext,RootFrames,RootFrameEnd,RootFrameNext,protected_slots,protected_groups,protected_frames
from pcc.proof.gc_actual_root_roster_live import roster_live


def append(a:List[Nat],b:List[Nat])->List[Nat]:
    match a:
        case Nil():return b
        case Cons(v,rest):return Cons(v,append(rest,b))


def in_left(a:List[Nat],b:List[Nat],v:Nat,here:Member[v,a])->Member[v,append(a,b)]:
    match a,here:
        case Cons(_,rest),First():return First()
        case Cons(_,rest),Later(tail):return Later(in_left(rest,b,v,tail))


def in_right(a:List[Nat],b:List[Nat],v:Nat,here:Member[v,b])->Member[v,append(a,b)]:
    match a:
        case Nil():return here
        case Cons(_,rest):return Later(in_right(rest,b,v,here))



class SlotCredits[h:Heap,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class CreditEnd[h:Heap](SlotCredits[h,Nil()]):pass


@dataclass(frozen=True)
class CreditBlank[h:Heap,items:List[Maybe[Nat]]](SlotCredits[h,Cons(Nothing(),items)]):
    rest:SlotCredits[h,items]


@dataclass(frozen=True)
class CreditOwned[h:Heap,v:Nat,items:List[Maybe[Nat]]](SlotCredits[h,Cons(Just(v),items)]):
    rest:SlotCredits[h,items]


@dataclass(frozen=True)
class CreditBorrowed[h:Heap,v:Nat,items:List[Maybe[Nat]]](SlotCredits[h,Cons(Just(v),items)]):
    protects:Eq[1<=h.counts(v),True]
    rest:SlotCredits[h,items]


@dataclass(frozen=True)
class CreditStatic[h:Heap,v:Nat,items:List[Maybe[Nat]]](SlotCredits[h,Cons(Just(v),items)]):
    protects:Eq[h.live(v),True]
    rest:SlotCredits[h,items]


def slot_refs(h:Heap,items:List[Maybe[Nat]],physical:SlotCredits[h,items])->List[Nat]:
    match items,physical:
        case Nil(),CreditEnd():return Nil()
        case Cons(Nothing(),tail),CreditBlank(rest):return slot_refs(h,tail,rest)
        case Cons(Just(v),tail),CreditOwned(rest):return Cons(v,slot_refs(h,tail,rest))
        case Cons(Just(v),tail),CreditBorrowed(_,rest):return slot_refs(h,tail,rest)
        case Cons(Just(v),tail),CreditStatic(_,rest):return slot_refs(h,tail,rest)


def own_slots(h:Heap,items:List[Maybe[Nat]],physical:SlotCredits[h,items],
        credits:Pi[Nat,lambda v:Fn[Member[v,slot_refs(h,items,physical)],Protection[h,v]]])->RootSlots[h,items]:
    match items,physical:
        case Nil(),CreditEnd():return RootEnd()
        case Cons(Nothing(),tail),CreditBlank(rest):return RootBlank(own_slots(h,tail,rest,credits))
        case Cons(Just(v),tail),CreditOwned(rest):
            return RootNamed(credits(v)(First()),own_slots(h,tail,rest,lambda q:lambda member:credits(q)(Later(member))))
        case Cons(Just(v),tail),CreditBorrowed(protects,rest):
            return RootNamed(BorrowCredit(protects),own_slots(h,tail,rest,credits))
        case Cons(Just(v),tail),CreditStatic(protects,rest):
            return RootNamed(StaticStorage(protects),own_slots(h,tail,rest,credits))


class GroupCredits[h:Heap,groups:List[List[Maybe[Nat]]]](Data):pass


@dataclass(frozen=True)
class GroupEnd[h:Heap](GroupCredits[h,Nil()]):pass


@dataclass(frozen=True)
class GroupNext[h:Heap,items:List[Maybe[Nat]],rest:List[List[Maybe[Nat]]]](GroupCredits[h,Cons(items,rest)]):
    first:SlotCredits[h,items]
    more:GroupCredits[h,rest]


def group_refs(h:Heap,groups:List[List[Maybe[Nat]]],physical:GroupCredits[h,groups])->List[Nat]:
    match groups,physical:
        case Nil(),GroupEnd():return Nil()
        case Cons(items,tail),GroupNext(first,more):return append(slot_refs(h,items,first),group_refs(h,tail,more))


def own_groups(h:Heap,groups:List[List[Maybe[Nat]]],physical:GroupCredits[h,groups],
        credits:Pi[Nat,lambda v:Fn[Member[v,group_refs(h,groups,physical)],Protection[h,v]]])->RootGroups[h,groups]:
    match groups,physical:
        case Nil(),GroupEnd():return RootGroupEnd()
        case Cons(items,tail),GroupNext(first,more):
            a=slot_refs(h,items,first)
            b=group_refs(h,tail,more)
            return RootGroupNext(own_slots(h,items,first,lambda v:lambda member:credits(v)(in_left(a,b,v,member))),
                own_groups(h,tail,more,lambda v:lambda member:credits(v)(in_right(a,b,v,member))))


class FrameCredits[h:Heap,frames:List[List[List[Maybe[Nat]]]]](Data):pass


@dataclass(frozen=True)
class FrameEnd[h:Heap](FrameCredits[h,Nil()]):pass


@dataclass(frozen=True)
class FrameNext[h:Heap,groups:List[List[Maybe[Nat]]],rest:List[List[List[Maybe[Nat]]]]](FrameCredits[h,Cons(groups,rest)]):
    first:GroupCredits[h,groups]
    more:FrameCredits[h,rest]


def frame_refs(h:Heap,frames:List[List[List[Maybe[Nat]]]],physical:FrameCredits[h,frames])->List[Nat]:
    match frames,physical:
        case Nil(),FrameEnd():return Nil()
        case Cons(groups,tail),FrameNext(first,more):return append(group_refs(h,groups,first),frame_refs(h,tail,more))


def own_frames(h:Heap,frames:List[List[List[Maybe[Nat]]]],physical:FrameCredits[h,frames],
        credits:Pi[Nat,lambda v:Fn[Member[v,frame_refs(h,frames,physical)],Protection[h,v]]])->RootFrames[h,frames]:
    match frames,physical:
        case Nil(),FrameEnd():return RootFrameEnd()
        case Cons(groups,tail),FrameNext(first,more):
            a=group_refs(h,groups,first)
            b=frame_refs(h,tail,more)
            return RootFrameNext(own_groups(h,groups,first,lambda v:lambda member:credits(v)(in_left(a,b,v,member))),
                own_frames(h,tail,more,lambda v:lambda member:credits(v)(in_right(a,b,v,member))))


def all_counted(p:List[Nat],s:List[Nat],f:List[Nat],w:List[Nat],a:List[Nat])->List[Nat]:
    return append(p,append(s,append(f,append(w,a))))


def inventory_refs(h:Heap,r:Roots,pins:SlotCredits[h,r.pins],stack:FrameCredits[h,r.stack],
        frames:GroupCredits[h,r.frames],waiting:GroupCredits[h,r.waiting],handles:SlotCredits[h,r.handles])->List[Nat]:
    return all_counted(slot_refs(h,r.pins,pins),frame_refs(h,r.stack,stack),group_refs(h,r.frames,frames),
        group_refs(h,r.waiting,waiting),slot_refs(h,r.handles,handles))


def roots_from_inventory(h:Heap,r:Roots,own:Fn[Nat,Flags],good:Sound[h],temporary:Nat,other:Fn[Nat,Nat],
        pins:SlotCredits[h,r.pins],stack:FrameCredits[h,r.stack],frames:GroupCredits[h,r.frames],
        waiting:GroupCredits[h,r.waiting],handles:SlotCredits[h,r.handles],
        ledger:Ledger(h,inventory_refs(h,r,pins,stack,frames,waiting,handles),temporary,other),
        v:Nat,root:Eq[is_root(r,own,v),True])->Eq[h.live(v),True]:
    p=slot_refs(h,r.pins,pins)
    s=frame_refs(h,r.stack,stack)
    f=group_refs(h,r.frames,frames)
    w=group_refs(h,r.waiting,waiting)
    a=slot_refs(h,r.handles,handles)
    wa=append(w,a)
    fwa=append(f,wa)
    sfwa=append(s,fwa)
    credits:Pi[Nat,lambda q:Fn[Member[q,all_counted(p,s,f,w,a)],Protection[h,q]]]=lambda q:lambda here:counted_slot_credit(h,all_counted(p,s,f,w,a),temporary,other,ledger,q,here)
    pin=own_slots(h,r.pins,pins,lambda q:lambda here:credits(q)(in_left(p,sfwa,q,here)))
    stk=own_frames(h,r.stack,stack,lambda q:lambda here:credits(q)(in_right(p,sfwa,q,in_left(s,fwa,q,here))))
    frm=own_groups(h,r.frames,frames,lambda q:lambda here:credits(q)(in_right(p,sfwa,q,in_right(s,fwa,q,in_left(f,wa,q,here)))))
    wait=own_groups(h,r.waiting,waiting,lambda q:lambda here:credits(q)(in_right(p,sfwa,q,in_right(s,fwa,q,in_right(f,wa,q,in_left(w,a,q,here))))))
    hnd=own_slots(h,r.handles,handles,lambda q:lambda here:credits(q)(in_right(p,sfwa,q,in_right(s,fwa,q,in_right(f,wa,q,in_right(w,a,q,here))))))
    return roster_live(h,r,own,protected_slots(h,r.pins,good,pin),protected_frames(h,r.stack,good,stk),
        protected_groups(h,r.frames,good,frm),protected_groups(h,r.waiting,good,wait),protected_slots(h,r.handles,good,hnd),v,root)
