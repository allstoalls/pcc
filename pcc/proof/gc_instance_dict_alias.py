"""A published writable dictionary alias cannot overlap a concurrent scan.

The scanner visitor is inside the owner stripe. A pending publisher
cannot publish or escape while that visitor runs. Once publication is
complete, every subsequent visitor admission on the same stripe routes
to a stopped turn instead. The returned stripe and the counted hold
are balanced in that new route.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Inl,Inr,trans,cong
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import mul_mono_right
from pcc.proof.gc_instance_dict_alias_source import State,S,Event,Publish,Escape,Scan,Finish,step,instance_tag,after_lock,visits_alias,stripe_alias,release_alias,requests_alias
from pcc.proof.gc_cext_stop_resume_source import NeedStop,next_index,next_ordinal,gray_after
from pcc.proof.gc_scan_boundary import graph_then_stripe,return_stripe
from pcc.proof.gc_scan_boundary_source import stripe_enter,stripe_exit
from pcc.proof.graph_lease import packed,Locked
from pcc.proof.runtime import suc


def valid(s:State)->Bool:
    match s:
        case S(p,a,v):return not (p and v) and (p or not a)


def safe(s:State)->Bool:
    match s:
        case S(_,a,v):return not (a and v)


def step_valid(s:State,event:Event,ok:Eq[valid(s),True])->Eq[valid(step(s,event)),True]:
    match s:
        case S(False,False,False):
            match event:
                case Publish():return Refl()
                case Escape():return Refl()
                case Scan():return Refl()
                case Finish():return Refl()
        case S(False,False,True):
            match event:
                case Publish():return Refl()
                case Escape():return Refl()
                case Scan():return Refl()
                case Finish():return Refl()
        case S(True,False,False):
            match event:
                case Publish():return Refl()
                case Escape():return Refl()
                case Scan():return Refl()
                case Finish():return Refl()
        case S(True,True,False):
            match event:
                case Publish():return Refl()
                case Escape():return Refl()
                case Scan():return Refl()
                case Finish():return Refl()
        case S(False,True,False):return impossible(ok)
        case S(False,True,True):return impossible(ok)
        case S(True,False,True):return impossible(ok)
        case S(True,True,True):return impossible(ok)


def valid_is_safe(s:State,ok:Eq[valid(s),True])->Eq[safe(s),True]:
    match s:
        case S(False,False,False):return Refl()
        case S(False,False,True):return Refl()
        case S(True,False,False):return Refl()
        case S(True,True,False):return Refl()
        case S(False,True,False):return impossible(ok)
        case S(False,True,True):return impossible(ok)
        case S(True,False,True):return impossible(ok)
        case S(True,True,True):return impossible(ok)


def replay(s:State,events:List[Event])->State:
    match events:
        case Nil():return s
        case Cons(e,rest):return replay(step(s,e),rest)


def all_valid(s:State,events:List[Event],ok:Eq[valid(s),True])->Eq[valid(replay(s,events)),True]:
    match events:
        case Nil():return ok
        case Cons(e,rest):return all_valid(step(s,e),rest,step_valid(s,e,ok))


def no_overlap(events:List[Event])->Eq[safe(replay(S(False,False,False),events)),True]:
    return valid_is_safe(replay(S(False,False,False),events),all_valid(S(False,False,False),events,Refl()))


def published_stop(tag:Nat,known:Eq[instance_tag(tag),True])->Eq[after_lock(3,tag,True),5]:
    return rewrite(known,Refl())


def no_alias_normal(tag:Nat)->Eq[after_lock(3,tag,False),3]:
    # No exposure does not force a stopped turn.
    match look(instance_tag(tag)):
        case Inl(yes):return rewrite(yes,Refl())
        case Inr(no):return rewrite(no,Refl())


def route_balanced()->And[Eq[requests_alias(5),True],And[Eq[visits_alias(5),False],
        And[Eq[stripe_alias(5),True],And[Eq[release_alias(5,1),1],Eq[release_alias(5,2),0]]]]]:
    return Both(Refl(),Both(Refl(),Both(Refl(),Both(Refl(),Refl()))))


def stripe_balanced(other:Nat,depth:Nat,high:Nat)->Eq[
        stripe_exit(stripe_enter(packed(other,Locked(depth),high))),packed(other,Locked(depth),high)]:
    return trans(cong(stripe_exit,graph_then_stripe(other,depth,high)),return_stripe(other,depth,high))


def stopped_cursor(index:Nat,ordinal:Nat,gray:Nat)->And[
        Eq[next_index(index,NeedStop()),index],And[Eq[next_ordinal(ordinal,NeedStop()),ordinal],Eq[gray_after(gray,NeedStop()),gray]]]:
    return Both(Refl(),Both(Refl(),Refl()))


def three_phase_requests(extensions:Nat,exposed:Nat,phases:Nat,bounded:Eq[phases<=3,True])->Eq[
        (extensions+exposed)*phases<=3*(extensions+exposed),True]:
    return linear(mul_mono_right(extensions+exposed,phases,3,bounded))
