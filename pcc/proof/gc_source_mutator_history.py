"""Compose source-bound ownership transitions into a heap history.

The physical snapshot must still agree with the resulting model. The
history builds the abstract Run from admitted source events, including
private bound-method publication and saved-record hold reclassification;
it does not assert that every production event is already covered.
Method cases distinguish the actual managed and immediate targets.
The source traces have to justify that classification.
Cached borrowed scheduler registration and withdrawal are admitted only
through the physical roster edits; a boolean bit alone does not identify
which alias was removed. Other borrowed-root operations remain witnesses.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,Type,Fn
from pcc.proof.prelude import Eq,And,Both,Unit,List,Maybe
from pcc.proof.collection import Ref,Member
from pcc.proof.memory import Flags
from pcc.proof.collector_runtime import Roots
from pcc.proof.gc_scheduler_alias_history import CachedWithdrawal,after_withdrawal,cache_withdrawal_run
from pcc.proof.gc_scheduler_alias_registration_history import CachedRegistration,cache_registration_run
from pcc.proof.heap_safety import Heap,Sound,Run,Allocate,Acquire,Release,Root,Unroot,Hold,Unhold,Dispose,Give,Take,perform,run_good,Stop
from pcc.proof.collector_counted_heap import longer,one
from pcc.proof.gc_counted_root_moves import root_replaced,root_retaining_replace,root_transferred,root_transfer_replace
from pcc.proof.gc_field_store_plan_moves import committed_state,commit_run
from pcc.proof.gc_mutator_field_moves import field_insert,field_remove
from pcc.proof.gc_field_publish_word_agreement import publish_state,publish_run
from pcc.proof.callback_hold_ownership_source import Captured,valid
from pcc.proof.gc_callback_hold_reclassify import reclassified,dropped_record_transfer
from pcc.proof.gc_bound_method_publication import regular_method,address_method,regular_run,address_run,callable_field,receiver_immediate_run,no_heap_targets_run,retained_callable,failure_run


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
class PublishRoot(Event):
    """The physical slot store between separate ownership count steps."""
    old:Nat
    new:Nat


@dataclass(frozen=True)
class StoreField(Event):
    source:Nat
    old:Nat
    new:Nat
    deferred:Bool


@dataclass(frozen=True)
class PublishField(Event):
    """The locked middle step, between a separate Retain and Drop."""
    source:Nat
    old:Nat
    new:Nat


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


@dataclass(frozen=True)
class ReclassifyRecord(Event):
    obj:Nat
    saved:Nat
    current:Nat
    owner:Nat
    old_held:Bool
    retire:Bool


@dataclass(frozen=True)
class BoundMethodBirth(Event):
    method:Nat
    callable_obj:Nat
    receiver:Nat


@dataclass(frozen=True)
class AddressMethodBirth(Event):
    method:Nat
    receiver:Nat


@dataclass(frozen=True)
class ImmediateReceiverMethodBirth(Event):
    method:Nat
    callable_obj:Nat


@dataclass(frozen=True)
class ImmediateTargetsMethodBirth(Event):
    method:Nat


@dataclass(frozen=True)
class MethodAllocationFailure(Event):
    callable_obj:Nat


def effect(h:Heap,event:Event)->Heap:
    match event:
        case Birth(v):return perform(h,Allocate(v))
        case Retain(v):return perform(h,Acquire(v))
        case Drop(v):return perform(h,Release(v))
        case StoreRoot(old,new):return root_replaced(h,old,new)
        case TransferRoot(old,_):return root_transferred(h,old)
        case PublishRoot(_,_):return h
        case StoreField(s,old,new,deferred):return committed_state(h,s,old,new,deferred)
        case PublishField(s,old,new):return publish_state(h,s,old,new)
        case FieldInsert(s,new):return perform(perform(h,Acquire(new)),Give(s,new))
        case FieldRemove(s,old):return perform(perform(h,Take(s,old)),Release(old))
        case TakeHold(v):return perform(h,Hold(v))
        case DropHold(v):return perform(h,Unhold(v))
        case Terminal(v):return perform(h,Dispose(v))
        case ReclassifyRecord(obj,_,_,_,_,_):return reclassified(h,obj)
        case BoundMethodBirth(method,callable_obj,receiver):return regular_method(h,method,callable_obj,receiver)
        case AddressMethodBirth(method,receiver):return address_method(h,method,receiver)
        case ImmediateReceiverMethodBirth(method,callable_obj):return callable_field(h,method,callable_obj)
        case ImmediateTargetsMethodBirth(method):return perform(h,Allocate(method))
        case MethodAllocationFailure(callable_obj):return perform(retained_callable(h,callable_obj),Release(callable_obj))


def Admitted(h:Heap,event:Event)->Type:
    match event:
        case Birth(v):return Eq[h.live(v),False]
        case Retain(v):return Eq[h.live(v),True]
        case Drop(v):return Eq[1<=h.owners(v),True]
        case StoreRoot(old,new):return And[Eq[h.live(new),True],Eq[1<=h.owners(old),True]]
        case TransferRoot(old,new):return And[Eq[1<=h.owners(old),True],And[Eq[1<=h.owners(new),True],Eq[not (old==new) or 2<=h.owners(new),True]]]
        case PublishRoot(_,_):return Unit
        case StoreField(s,old,new,_):return And[Eq[h.live(s),True],And[Eq[h.live(new),True],Member[Ref(s,old),h.edges]]]
        case PublishField(s,old,new):return And[Eq[h.live(s),True],And[Member[Ref(s,old),h.edges],Eq[1<=h.owners(new),True]]]
        case FieldInsert(s,new):return And[Eq[h.live(s),True],Eq[h.live(new),True]]
        case FieldRemove(s,old):return Member[Ref(s,old),h.edges]
        case TakeHold(v):return And[Eq[h.live(v),True],Eq[h.held(v),False]]
        case DropHold(v):return Eq[h.held(v),True]
        case Terminal(v):return And[Eq[h.counts(v),0],Eq[h.rooted(v),False]]
        case ReclassifyRecord(obj,saved,current,owner,old_held,retire):
            return And[Eq[valid(Captured(obj,saved,current,owner,old_held,retire)),False],
                And[Eq[h.live(obj),True],Eq[h.held(obj),True]]]
        case BoundMethodBirth(method,callable_obj,receiver):
            return And[Eq[h.live(method),False],And[Eq[h.live(callable_obj),True],Eq[h.live(receiver),True]]]
        case AddressMethodBirth(method,receiver):return And[Eq[h.live(method),False],Eq[h.live(receiver),True]]
        case ImmediateReceiverMethodBirth(method,callable_obj):return And[Eq[h.live(method),False],Eq[h.live(callable_obj),True]]
        case ImmediateTargetsMethodBirth(method):return Eq[h.live(method),False]
        case MethodAllocationFailure(callable_obj):return Eq[h.live(callable_obj),True]


def source_step_run(h:Heap,event:Event,admitted:Admitted(h,event))->Run[h,effect(h,event)]:
    match event:
        case Birth(v):return one(h,Allocate(v),admitted)
        case Retain(v):return one(h,Acquire(v),admitted)
        case Drop(v):return one(h,Release(v),admitted)
        case StoreRoot(old,new):return root_retaining_replace(h,old,new,admitted.left,admitted.right)
        case TransferRoot(old,new):return root_transfer_replace(h,old,new,admitted.left,admitted.right.left)
        case PublishRoot(_,_):return Stop()
        case StoreField(s,old,new,deferred):return commit_run(h,s,old,new,deferred,admitted.left,admitted.right.left,admitted.right.right)
        case PublishField(s,old,new):return publish_run(h,s,old,new,admitted.left,admitted.right.left,admitted.right.right)
        case FieldInsert(s,new):return field_insert(h,s,new,admitted.left,admitted.right)
        case FieldRemove(s,old):return field_remove(h,s,old,admitted)
        case TakeHold(v):return one(h,Hold(v),admitted)
        case DropHold(v):return one(h,Unhold(v),admitted)
        case Terminal(v):return one(h,Dispose(v),admitted)
        case ReclassifyRecord(obj,saved,current,owner,old_held,retire):
            return dropped_record_transfer(h,obj,saved,current,owner,old_held,retire,
                admitted.left,admitted.right.left,admitted.right.right).right
        case BoundMethodBirth(method,callable_obj,receiver):
            return regular_run(h,method,callable_obj,receiver,admitted.left,admitted.right.left,admitted.right.right)
        case AddressMethodBirth(method,receiver):return address_run(h,method,receiver,admitted.left,admitted.right)
        case ImmediateReceiverMethodBirth(method,callable_obj):
            return receiver_immediate_run(h,method,callable_obj,admitted.left,admitted.right)
        case ImmediateTargetsMethodBirth(method):return no_heap_targets_run(h,method,admitted)
        case MethodAllocationFailure(callable_obj):return failure_run(h,callable_obj,admitted)


class SourceHistory[before:Heap,after:Heap](Data):pass


@dataclass(frozen=True)
class NoSteps[before:Heap](SourceHistory[before,before]):pass


@dataclass(frozen=True)
class NextStep[before:Heap,after:Heap](SourceHistory[before,after]):
    event:Event
    admitted:Admitted(before,event)
    rest:SourceHistory[effect(before,event),after]


@dataclass(frozen=True)
class CachedBorrowRegistration[before:Heap,after:Heap](SourceHistory[before,after]):
    v:Nat
    roots:Roots
    own:Fn[Nat,Flags]
    new_roster:List[Maybe[Nat]]
    actual:CachedRegistration[before,v,roots,own,new_roster]
    rest:SourceHistory[perform(before,Root(v)),after]


@dataclass(frozen=True)
class CachedBorrowWithdrawal[before:Heap,after:Heap](SourceHistory[before,after]):
    v:Nat
    roots:Roots
    own:Fn[Nat,Flags]
    new_roster:List[Maybe[Nat]]
    actual:CachedWithdrawal[before,v,roots,own,new_roster]
    rest:SourceHistory[after_withdrawal(before,v,roots,own,new_roster),after]


def source_run(before:Heap,after:Heap,history:SourceHistory[before,after])->Run[before,after]:
    match history:
        case NoSteps():return Stop()
        case NextStep(event,admitted,rest):
            return longer(before,effect(before,event),after,source_step_run(before,event,admitted),source_run(effect(before,event),after,rest))
        case CachedBorrowRegistration(v,roots,own,new_roster,actual,rest):
            middle=perform(before,Root(v))
            return longer(before,middle,after,cache_registration_run(before,v,roots,own,new_roster,actual),
                source_run(middle,after,rest))
        case CachedBorrowWithdrawal(v,roots,own,new_roster,actual,rest):
            middle=after_withdrawal(before,v,roots,own,new_roster)
            return longer(before,middle,after,cache_withdrawal_run(before,v,roots,own,new_roster,actual),
                source_run(middle,after,rest))



def source_sound(before:Heap,after:Heap,history:SourceHistory[before,after],good:Sound[before])->Sound[after]:
    return run_good(before,after,source_run(before,after,history),good)
