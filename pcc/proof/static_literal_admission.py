"""No normal initialization completion with any rejected literal admission."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,impossible
from pcc.proof.prelude import Eq,Refl,trans,sym,cong,Inl,Inr
from pcc.proof.collector_refinement import look
from pcc.proof.collection import or_left,or_right
from pcc.proof.static_literal_admission_source import fail_fold,any_failed,failure_at,publish_ready

def assoc(a:Bool,b:Bool,c:Bool)->Eq[(a or b) or c,a or (b or c)]:
    match a:
        case True:return Refl()
        case False:return Refl()

def aggregate(failed:Bool,flags:list[Bool])->Eq[fail_fold(failed,flags),failed or any_failed(flags)]:
    match flags:
        case []:
            match failed:
                case True:return Refl()
                case False:return Refl()
        case [head,*rest]:
            return trans(aggregate(failed or head,rest),assoc(failed,head,any_failed(rest)))

def failure_at_is_any(flags:list[Bool],index:Nat,failure:Eq[failure_at(flags,index),True])->Eq[any_failed(flags),True]:
    match flags,index:
        case [],_:return impossible(failure)
        case [head,*rest],0:return or_left(head,any_failed(rest),failure)
        case [head,*rest],_:return or_right(head,any_failed(rest),failure_at_is_any(rest,index-1,failure))

def reject_prevents_ready(flags:list[Bool],failure:Eq[any_failed(flags),True])->Eq[publish_ready(flags),False]:
    return cong(lambda b:not b,trans(aggregate(False,flags),failure))

def accepted_ready(flags:list[Bool],no_failure:Eq[any_failed(flags),False])->Eq[publish_ready(flags),True]:
    return cong(lambda b:not b,trans(aggregate(False,flags),no_failure))

def ready_has_no_rejected_literal(flags:list[Bool],i:Nat,ready:Eq[publish_ready(flags),True])->Eq[failure_at(flags,i),False]:
    match look(failure_at(flags,i)):
        case Inl(rejected):
            contradiction:Eq[False,True]=trans(sym(reject_prevents_ready(flags,failure_at_is_any(flags,i,rejected))),ready)
            return impossible(contradiction)
        case Inr(ok):return ok
