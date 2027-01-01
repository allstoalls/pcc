"""An admitted ordinary callback history preserves the collector hold map.

Ordinary field/root ownership operations never change the collector's
retained batch credits. Even physical retirement with a zero count
cannot erase an extant hold: the sound count equation includes it.
Separate collector hold, unhold and record-reclassification events
are not admitted by this ordinary-history predicate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Type,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Unit,Inl,Inr,trans,sym,cong
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.heap_safety import Heap,Sound,Root,Dispose,perform,move_good
from pcc.proof.gc_source_mutator_history import (
    Event,Birth,Retain,Drop,StoreRoot,TransferRoot,PublishRoot,StoreField,PublishField,FieldInsert,FieldRemove,
    TakeHold,DropHold,Terminal,ReclassifyRecord,BoundMethodBirth,AddressMethodBirth,ImmediateReceiverMethodBirth,
    ImmediateTargetsMethodBirth,MethodAllocationFailure,Admitted,effect,source_step_run,
    SourceHistory,NoSteps,NextStep,CachedBorrowRegistration,CachedBorrowWithdrawal,
)
from pcc.proof.heap_safety import run_good
from pcc.proof.gc_scheduler_alias_history import after_withdrawal,cache_withdrawal_run
from pcc.proof.gc_scheduler_alias_registration_history import cache_registration_run
from pcc.proof.gc_scheduler_alias_withdrawal import withdrawn_heap,handles_changed
from pcc.proof.collector_runtime import is_root
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import into


def ordinary(event:Event)->Bool:
    match event:
        case TakeHold(_):return False
        case DropHold(_):return False
        case ReclassifyRecord(_,_,_,_,_,_):return False
        case _:return True


def zero_unheld_count(c:Nat,o:Nat,i:Nat,held:Bool,exact:Eq[c,counted(o,i,held)],zero:Eq[c,0])->Eq[held,False]:
    match zero:
        case Refl():
            match held:
                case False:return Refl()
                case True:return impossible(exact)


def zero_unheld(h:Heap,v:Nat,good:Sound[h],zero:Eq[h.counts(v),0])->Eq[h.held(v),False]:
    return zero_unheld_count(h.counts(v),h.owners(v),into(h.edges,v),h.held(v),good.exact(v),zero)


def terminal_held(h:Heap,v:Nat,q:Nat,good:Sound[h],zero:Eq[h.counts(v),0])->Eq[
        perform(h,Dispose(v)).held(q),h.held(q)]:
    match look(v==q):
        case Inr(other):return rewrite(other,Refl())
        case Inl(same):
            absent=trans(cong(h.held,sym(nat_eq_true(v,q,same))),zero_unheld(h,v,good,zero))
            return rewrite(same,sym(absent))


def ordinary_step_held(h:Heap,event:Event,good:Sound[h],admitted:Admitted(h,event),
        noncollector:Eq[ordinary(event),True],q:Nat)->Eq[effect(h,event).held(q),h.held(q)]:
    match event:
        case Birth(_):return Refl()
        case Retain(_):return Refl()
        case Drop(_):return Refl()
        case StoreRoot(_,_):return Refl()
        case TransferRoot(_,_):return Refl()
        case PublishRoot(_,_):return Refl()
        case StoreField(_,_,_,deferred):
            match deferred:
                case True:return Refl()
                case False:return Refl()
        case PublishField(_,_,_):return Refl()
        case FieldInsert(_,_):return Refl()
        case FieldRemove(_,_):return Refl()
        case TakeHold(_):return impossible(noncollector)
        case DropHold(_):return impossible(noncollector)
        case Terminal(v):return terminal_held(h,v,q,good,admitted.left)
        case ReclassifyRecord(_,_,_,_,_,_):return impossible(noncollector)
        case BoundMethodBirth(_,_,_):return Refl()
        case AddressMethodBirth(_,_):return Refl()
        case ImmediateReceiverMethodBirth(_,_):return Refl()
        case ImmediateTargetsMethodBirth(_):return Refl()
        case MethodAllocationFailure(_):return Refl()


def OrdinaryHistory(h:Heap,end:Heap,history:SourceHistory[h,end])->Type:
    match history:
        case NoSteps():return Unit
        case NextStep(event,_,rest):return And[Eq[ordinary(event),True],OrdinaryHistory(effect(h,event),end,rest)]
        case CachedBorrowRegistration(v,_,_,_,_,rest):return OrdinaryHistory(perform(h,Root(v)),end,rest)
        case CachedBorrowWithdrawal(v,roots,own,roster,_,rest):
            return OrdinaryHistory(after_withdrawal(h,v,roots,own,roster),end,rest)


def withdrawal_held(h:Heap,v:Nat,still:Bool,q:Nat)->Eq[withdrawn_heap(h,v,still).held(q),h.held(q)]:
    match still:
        case True:return Refl()
        case False:return Refl()


def ordinary_history_held(h:Heap,end:Heap,history:SourceHistory[h,end],
        allowed:OrdinaryHistory(h,end,history),good:Sound[h],q:Nat)->Eq[end.held(q),h.held(q)]:
    match history:
        case NoSteps():return Refl()
        case NextStep(event,admitted,rest):
            middle=effect(h,event)
            nxt=run_good(h,middle,source_step_run(h,event,admitted),good)
            return trans(ordinary_history_held(middle,end,rest,allowed.right,nxt,q),
                ordinary_step_held(h,event,good,admitted,allowed.left,q))
        case CachedBorrowRegistration(v,roots,own,roster,actual,rest):
            middle=perform(h,Root(v))
            nxt=run_good(h,middle,cache_registration_run(h,v,roots,own,roster,actual),good)
            return ordinary_history_held(middle,end,rest,allowed,nxt,q)
        case CachedBorrowWithdrawal(v,roots,own,roster,actual,rest):
            middle=after_withdrawal(h,v,roots,own,roster)
            nxt=run_good(h,middle,cache_withdrawal_run(h,v,roots,own,roster,actual),good)
            return trans(ordinary_history_held(middle,end,rest,allowed,nxt,q),
                withdrawal_held(h,v,is_root(handles_changed(roots,roster),own,v),q))
