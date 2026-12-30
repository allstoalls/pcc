"""Native stream close rights survive layer publication and detach."""
from __future__ import annotations
from pcc.proof.file_stream_custody_source import Custody,C,Ticket,Upper,Lower,Pending,Retired,Standard,provisional,opened,publish,close_upper,close_lower,settle_delegate,detach,finish,total,rights,transfer_layer,claim_upper,claim_lower,Move,Publish,CloseUpper,CloseLower,Settle,Detach,Finish,advance,run,completed
from pcc.proof.prelude import Eq,Refl,And,Both,trans
from pcc.proof.runtime import Bool,Nat,rewrite,linear


def provisional_cannot_close()->And[Eq[total(provisional()),0],Eq[finish(close_upper(provisional())),provisional()]]:
    return Both(Refl(),Refl())

def promoted_chain_keeps_one_ticket()->Eq[total(publish(opened())),1]:
    return Refl()

def losing_publication_adds_no_ticket()->Eq[publish(publish(opened())),publish(opened())]:
    return Refl()

def close_winner_publishes_only_closed_layer()->Eq[publish(close_upper(opened())),C(True,False,True,True,False,False,Pending(),0)]:
    return Refl()

def close_then_publish_is_closed_once()->Eq[finish(publish(close_upper(opened()))),C(True,False,True,True,False,False,Retired(),1)]:
    return Refl()

def publication_then_delegated_close_is_closed_once()->Eq[
        finish(settle_delegate(close_upper(publish(opened())))),
        C(True,False,True,True,False,False,Retired(),1)]:
    return Refl()

def lower_closer_before_delegation_cannot_duplicate_ticket()->Eq[
        finish(settle_delegate(close_upper(close_lower(publish(opened()))))),
        C(True,False,True,True,False,False,Retired(),1)]:
    return Refl()

def lower_closer_after_upper_claim_cannot_duplicate_ticket()->Eq[
        finish(settle_delegate(close_lower(close_upper(publish(opened()))))),
        C(True,False,True,True,False,False,Retired(),1)]:
    return Refl()

def detach_winner_leaves_stream_to_returned_layer()->Eq[
        close_upper(detach(publish(opened()))),C(False,True,False,False,False,True,Lower(),0)]:
    return Refl()

def detached_layer_closes_once()->Eq[
        finish(close_lower(close_upper(detach(publish(opened()))))),
        C(False,True,False,True,False,True,Retired(),1)]:
    return Refl()

def upper_close_winner_cannot_detach()->Eq[detach(close_upper(publish(opened()))),close_upper(publish(opened()))]:
    return Refl()

def lower_close_winner_cannot_detach()->Eq[detach(close_lower(publish(opened()))),close_lower(publish(opened()))]:
    return Refl()

def retired_ticket_cannot_be_closed_again(c:Bool,d:Bool,l:Bool,b:Bool,h:Bool,e:Bool,n:Nat)->Eq[
        finish(C(c,d,l,b,h,e,Retired(),n)),C(c,d,l,b,h,e,Retired(),n)]:
    return Refl()

def close_effect_conserves_ticket(c:Bool,d:Bool,l:Bool,b:Bool,h:Bool,e:Bool,n:Nat)->Eq[
        total(finish(C(c,d,l,b,h,e,Pending(),n))),total(C(c,d,l,b,h,e,Pending(),n))]:
    return Refl()

def standard_lower_has_no_fclose_ticket(c:Bool,d:Bool,l:Bool,b:Bool,h:Bool,e:Bool)->Eq[
        total(finish(close_lower(C(c,d,l,b,h,e,Standard(),0)))),0]:
    match b,l,h,e:
        case (True,_,_,_): return Refl()
        case (False,True,_,_): return Refl()
        case (False,False,True,_): return Refl()
        case (False,False,False,True): return Refl()
        case (False,False,False,False): return Refl()

def standard_stream_has_no_fclose_ticket(c:Bool,d:Bool,l:Bool,b:Bool,h:Bool,e:Bool)->Eq[
        total(finish(close_lower(close_upper(C(c,d,l,b,h,e,Standard(),0))))),0]:
    match c,d,l:
        case (True,_,_): return standard_lower_has_no_fclose_ticket(True,d,l,b,h,e)
        case (False,True,_): return standard_lower_has_no_fclose_ticket(False,True,l,b,h,e)
        case (False,False,True): return standard_lower_has_no_fclose_ticket(True,False,True,b,True,e)
        case (False,False,False): return standard_lower_has_no_fclose_ticket(True,False,False,b,h,e)


# Induction over arbitrary local custody transactions. The right's weight is
# unchanged by publication, delegation or claim; only actual retirement
# turns its one outstanding unit into one completed close.
def transfer_weight(t:Ticket)->Eq[rights(transfer_layer(t)),rights(t)]:
    match t:
        case Upper(): return Refl()
        case _: return Refl()

def upper_claim_weight(t:Ticket)->Eq[rights(claim_upper(t)),rights(t)]:
    match t:
        case Upper(): return Refl()
        case _: return Refl()

def lower_claim_weight(t:Ticket)->Eq[rights(claim_lower(t)),rights(t)]:
    match t:
        case Lower(): return Refl()
        case _: return Refl()

def publish_preserves_total(s:Custody)->Eq[total(publish(s)),total(s)]:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match d,l,c:
                case (True,_,_): return Refl()
                case (False,True,_): return Refl()
                case (False,False,True): return Refl()
                case (False,False,False): return rewrite(transfer_weight(t),Refl())

def upper_preserves_total(s:Custody)->Eq[total(close_upper(s)),total(s)]:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match c,d,l:
                case (True,_,_): return Refl()
                case (False,True,_): return Refl()
                case (False,False,True): return Refl()
                case (False,False,False): return rewrite(upper_claim_weight(t),Refl())

def lower_preserves_total(s:Custody)->Eq[total(close_lower(s)),total(s)]:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match b,l,h,e:
                case (True,_,_,_): return Refl()
                case (False,True,_,_): return rewrite(lower_claim_weight(t),Refl())
                case (False,False,True,_): return rewrite(lower_claim_weight(t),Refl())
                case (False,False,False,True): return rewrite(lower_claim_weight(t),Refl())
                case (False,False,False,False): return Refl()

def delegate_preserves_total(s:Custody)->Eq[total(settle_delegate(s)),total(s)]:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match h,b,l:
                case (False,_,_): return Refl()
                case (True,True,_): return Refl()
                case (True,False,True): return rewrite(lower_claim_weight(t),Refl())
                case (True,False,False): return rewrite(lower_claim_weight(t),Refl())

def detach_preserves_total(s:Custody)->Eq[total(detach(s)),total(s)]:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match c,d,l,b:
                case (False,False,True,False): return Refl()
                case (True,_,_,_): return Refl()
                case (False,True,_,_): return Refl()
                case (False,False,False,_): return Refl()
                case (False,False,True,True): return Refl()

def finish_preserves_total(s:Custody)->Eq[total(finish(s)),total(s)]:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match t:
                case Pending(): return Refl()
                case _: return Refl()

def move_preserves_total(s:Custody,m:Move)->Eq[total(advance(s,m)),total(s)]:
    match m:
        case Publish(): return publish_preserves_total(s)
        case CloseUpper(): return upper_preserves_total(s)
        case CloseLower(): return lower_preserves_total(s)
        case Settle(): return delegate_preserves_total(s)
        case Detach(): return detach_preserves_total(s)
        case Finish(): return finish_preserves_total(s)

def any_transactions_preserve_total(s:Custody,moves:list[Move])->Eq[total(run(s,moves)),total(s)]:
    match moves:
        case []: return Refl()
        case [m,*rest]: return trans(any_transactions_preserve_total(advance(s,m),rest),move_preserves_total(s,m))

def one_close_right_for_all_native_transactions(moves:list[Move])->Eq[total(run(opened(),moves)),1]:
    return any_transactions_preserve_total(opened(),moves)


def count_bound(s:Custody,h:Eq[total(s),1])->Eq[completed(s)<=1,True]:
    match s:
        case C(c,d,l,b,k,e,t,n): return linear(h)

def never_double_close(moves:list[Move])->Eq[completed(run(opened(),moves))<=1,True]:
    return count_bound(run(opened(),moves),one_close_right_for_all_native_transactions(moves))
