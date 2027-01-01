"""Compose source-bound ordinary ownership transitions into a heap history.

The physical snapshot must still agree with the resulting model. The
history builds the abstract Run from admitted ordinary source events;
it does not assert that every production event is already covered.
Borrowed-root removal is excluded: a boolean root set cannot distinguish
several registered slots naming the same object.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,Type
from pcc.proof.prelude import Eq,And,Both,Unit
from pcc.proof.collection import Ref,Member
from pcc.proof.heap_safety import Heap,Sound,Run,Allocate,Acquire,Release,Root,Unroot,Hold,Unhold,Dispose,Give,Take,perform,run_good,Stop
from pcc.proof.collector_counted_heap import longer,one
from pcc.proof.gc_counted_root_moves import root_replaced,root_retaining_replace,root_transferred,root_transfer_replace
from pcc.proof.gc_field_store_plan_moves import committed_state,commit_run
from pcc.proof.gc_mutator_field_moves import field_insert,field_remove


class Event(Data):pass


@dataclass(frozen=True)
class Birth(Event):
    v:Nat


@dataclass(frozen=True)
class Retain(Event):
    v:Nat


@dataclass(frozen=True)
class Drop(Event):
    v:Nat


@dataclass(frozen=True)
class StoreRoot(Event):
    old:Nat
    new:Nat


@dataclass(frozen=True)
class TransferRoot(Event):
    old:Nat
    new:Nat


@dataclass(frozen=True)
class StoreField(Event):
    source:Nat
    old:Nat
    new:Nat
    deferred:Bool


@dataclass(frozen=True)
class FieldInsert(Event):
    source:Nat
    new:Nat


@dataclass(frozen=True)
class FieldRemove(Event):
    source:Nat
    old:Nat


@dataclass(frozen=True)
class TakeHold(Event):
    v:Nat


@dataclass(frozen=True)
class DropHold(Event):
    v:Nat


@dataclass(frozen=True)
class Terminal(Event):
    v:Nat


def effect(h:Heap,event:Event)->Heap:
    match event:
        case Birth(v):return perform(h,Allocate(v))
        case Retain(v):return perform(h,Acquire(v))
        case Drop(v):return perform(h,Release(v))
        case StoreRoot(old,new):return root_replaced(h,old,new)
        case TransferRoot(old,_):return root_transferred(h,old)
        case StoreField(s,old,new,deferred):return committed_state(h,s,old,new,deferred)
        case FieldInsert(s,new):return perform(perform(h,Acquire(new)),Give(s,new))
        case FieldRemove(s,old):return perform(perform(h,Take(s,old)),Release(old))
        case TakeHold(v):return perform(h,Hold(v))
        case DropHold(v):return perform(h,Unhold(v))
        case Terminal(v):return perform(h,Dispose(v))


def Admitted(h:Heap,event:Event)->Type:
    match event:
        case Birth(v):return Eq[h.live(v),False]
        case Retain(v):return Eq[h.live(v),True]
        case Drop(v):return Eq[1<=h.owners(v),True]
        case StoreRoot(old,new):return And[Eq[h.live(new),True],Eq[1<=h.owners(old),True]]
        case TransferRoot(old,new):return And[Eq[1<=h.owners(old),True],And[Eq[1<=h.owners(new),True],Eq[not (old==new) or 2<=h.owners(new),True]]]
        case StoreField(s,old,new,_):return And[Eq[h.live(s),True],And[Eq[h.live(new),True],Member[Ref(s,old),h.edges]]]
        case FieldInsert(s,new):return And[Eq[h.live(s),True],Eq[h.live(new),True]]
        case FieldRemove(s,old):return Member[Ref(s,old),h.edges]
        case TakeHold(v):return And[Eq[h.live(v),True],Eq[h.held(v),False]]
        case DropHold(v):return Eq[h.held(v),True]
        case Terminal(v):return And[Eq[h.counts(v),0],Eq[h.rooted(v),False]]


def source_step_run(h:Heap,event:Event,admitted:Admitted(h,event))->Run[h,effect(h,event)]:
    match event:
        case Birth(v):return one(h,Allocate(v),admitted)
        case Retain(v):return one(h,Acquire(v),admitted)
        case Drop(v):return one(h,Release(v),admitted)
        case StoreRoot(old,new):return root_retaining_replace(h,old,new,admitted.left,admitted.right)
        case TransferRoot(old,new):return root_transfer_replace(h,old,new,admitted.left,admitted.right.left)
        case StoreField(s,old,new,deferred):return commit_run(h,s,old,new,deferred,admitted.left,admitted.right.left,admitted.right.right)
        case FieldInsert(s,new):return field_insert(h,s,new,admitted.left,admitted.right)
        case FieldRemove(s,old):return field_remove(h,s,old,admitted)
        case TakeHold(v):return one(h,Hold(v),admitted)
        case DropHold(v):return one(h,Unhold(v),admitted)
        case Terminal(v):return one(h,Dispose(v),admitted)


class SourceHistory[before:Heap,after:Heap](Data):pass


@dataclass(frozen=True)
class NoSteps[before:Heap](SourceHistory[before,before]):pass


@dataclass(frozen=True)
class NextStep[before:Heap,after:Heap](SourceHistory[before,after]):
    event:Event
    admitted:Admitted(before,event)
    rest:SourceHistory[effect(before,event),after]


def source_run(before:Heap,after:Heap,history:SourceHistory[before,after])->Run[before,after]:
    match history:
        case NoSteps():return Stop()
        case NextStep(event,admitted,rest):
            return longer(before,effect(before,event),after,source_step_run(before,event,admitted),source_run(effect(before,event),after,rest))


def source_sound(before:Heap,after:Heap,history:SourceHistory[before,after],good:Sound[before])->Sound[after]:
    return run_good(before,after,source_run(before,after,history),good)
