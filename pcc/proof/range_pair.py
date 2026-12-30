"""Bounded arithmetic, exclusion and ownership of immediate paired update."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Int, Nat, linear, rewrite
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.range_pair_source import (
    lock_mode,stripe_enter,stripe_leave,graph_enter,graph_leave,small,eligible,
    resulting_at,resulting_left,stores,edge_changes,
)
from pcc.proof.instance_payload_publication import (
    ordinary_instance_same_stripe,dynamic_instance_same_stripe,
    no_sole_shortcut_with_other_thread,
)
from pcc.proof.instance_payload_publication_source import writer_route,uses_stripe
from pcc.proof.gc_scan_boundary_source import route,takes_stripe
from pcc.proof.gc_private_scan_source import requires_stop
from pcc.proof.counts_word import Words,stands

def balance(alone:Bool,containers:Bool)->And[
    Eq[stripe_enter(lock_mode(alone,containers)),stripe_leave(lock_mode(alone,containers))],
    Eq[graph_enter(lock_mode(alone,containers)),graph_leave(lock_mode(alone,containers))]]:
    match alone:
        case True:
            return Both(Refl(),Refl())
        case False:
            match containers:
                case True:
                    return Both(Refl(),Refl())
                case False:
                    return Both(Refl(),Refl())

def no_thread_shortcut(counted:Bool,quiet:Bool,unchecked:Bool,word:Bool,
        established:Eq[stands(Words(False,counted,quiet,unchecked,word)),True])->Eq[word,False]:
    return no_sole_shortcut_with_other_thread(counted,quiet,unchecked,word,established)

def graph_branch()->And[Eq[graph_enter(lock_mode(False,False)),1],Eq[stripe_enter(lock_mode(False,False)),0]]:
    return Both(Refl(),Refl())

def sole_branch()->And[Eq[graph_enter(lock_mode(True,False)),0],Eq[stripe_enter(lock_mode(True,True)),0]]:
    return Both(Refl(),Refl())

def ordinary_scan_exclusion(fast:Bool)->And[Eq[stripe_enter(lock_mode(False,True)),1],And[
        Eq[uses_stripe(writer_route(False,False,True,fast)),True],
        Eq[takes_stripe(route(11,False,False,True,True,1)),True]]]:
    return Both(Refl(),ordinary_instance_same_stripe(False,fast))

def dynamic_scan_exclusion(tag:Nat,fast:Bool,within:Eq[104<=tag,True],
        admissible:Eq[requires_stop(tag,False,False),False])->And[
        Eq[stripe_enter(lock_mode(False,True)),1],And[
            Eq[uses_stripe(writer_route(False,False,True,fast)),True],
            Eq[takes_stripe(route(tag,False,False,True,True,1)),True]]]:
    return Both(Refl(),dynamic_instance_same_stripe(tag,False,fast,within,admissible))

def decoded_sum_fits_i64(a:Int,b:Int,
    amin:Eq[-4611686018427387904<=a,True],amax:Eq[a<=4611686018427387903,True],
    bmin:Eq[-4611686018427387904<=b,True],bmax:Eq[b<=4611686018427387903,True])->And[
        Eq[-9223372036854775808<=a+b,True],Eq[a+b<=9223372036854775807,True]]:
    return Both(linear(amin,bmin),linear(amax,bmax))

def positive_left_decrement_fits(left:Int,positive:Eq[0<left,True],
    maximum:Eq[left<=4611686018427387903,True])->And[
        Eq[0<=left-1,True],Eq[left-1<=4611686018427387903,True]]:
    return Both(linear(positive),linear(maximum))

def decline_preserves(at:Int,step:Int,left:Int)->And[
    Eq[resulting_at(False,at,step),at],And[Eq[resulting_left(False,left),left],Eq[stores(False),0]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def success_pair(at:Int,step:Int,left:Int)->And[
    Eq[resulting_at(True,at,step),at+step],And[
        Eq[resulting_left(True,left),left-1],Eq[stores(True),2]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def no_gc_edges(take:Bool)->Eq[edge_changes(take),0]:
    return Refl()


def rejects_heap_at(step_tag:Bool,left_tag:Bool,at:Int,step:Int,left:Int)->Eq[
    eligible(False,step_tag,left_tag,at,step,left),False]:
    return Refl()

def rejects_heap_step(left_tag:Bool,at:Int,step:Int,left:Int)->Eq[
    eligible(True,False,left_tag,at,step,left),False]:
    return Refl()

def rejects_heap_left(at:Int,step:Int,left:Int)->Eq[
    eligible(True,True,False,at,step,left),False]:
    return Refl()

def rejects_exhausted(at:Int,step:Int,left:Int,exhausted:Eq[0<left,False])->Eq[
    eligible(True,True,True,at,step,left),False]:
    return rewrite(exhausted,Refl())

def admits_bounded_successor(at:Int,step:Int,left:Int,positive:Eq[0<left,True],
    lower:Eq[-4611686018427387904<=at+step,True],upper:Eq[at+step<=4611686018427387903,True])->Eq[
    eligible(True,True,True,at,step,left),True]:
    return rewrite(positive,rewrite(upper,rewrite(lower,Refl())))

def rejects_upper_overflow(at:Int,step:Int,left:Int,positive:Eq[0<left,True],
    above:Eq[at+step<=4611686018427387903,False])->Eq[eligible(True,True,True,at,step,left),False]:
    return rewrite(positive,rewrite(above,Refl()))

def rejects_lower_overflow(at:Int,step:Int,left:Int,positive:Eq[0<left,True],
    upper:Eq[at+step<=4611686018427387903,True],below:Eq[-4611686018427387904<=at+step,False])->Eq[
    eligible(True,True,True,at,step,left),False]:
    return rewrite(positive,rewrite(upper,rewrite(below,Refl())))

def two_threaded_writes_share_one_lease(containers:Bool)->Eq[
    stripe_enter(lock_mode(False,containers))+graph_enter(lock_mode(False,containers)),1]:
    match containers:
        case True:
            return Refl()
        case False:
            return Refl()
