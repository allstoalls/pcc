"""A reentrant codec lookup cannot reacquire detached or retired custody."""
from __future__ import annotations
from pcc.proof.file_recode_custody_source import (
    Route, Native, Library, Detached, Closed, Right, Live, Pending, Spent, Standard,
    State, S, Snapshot, Saved, matches, publish, discard, detach, claim_right, close, retire,
    outstanding, total, Move, Publish, Discard, Detach, Close, Retire, step, run,
)
from pcc.proof.prelude import Eq, Refl, trans
from pcc.proof.runtime import Bool, Nat, rewrite, linear

def rejected_publication(s:State,e:Snapshot,w:Nat,m:Nat,no:Eq[matches(s,e),False])->Eq[publish(s,e,w,m),s]:
    return rewrite(no,Refl())

def detached_cannot_publish(l:Nat,f:Nat,m:Nat,r:Right,n:Nat,e:Snapshot,w:Nat,c:Nat)->Eq[
        publish(detach(S(Native(),l,f,m,True,r,n)),e,w,c),
        detach(S(Native(),l,f,m,True,r,n))]:
    return Refl()

def closed_cannot_publish(l:Nat,f:Nat,m:Nat,b:Bool,r:Right,n:Nat,e:Snapshot,w:Nat,c:Nat)->Eq[
        publish(close(S(Native(),l,f,m,b,r,n)),e,w,c),
        close(S(Native(),l,f,m,b,r,n))]:
    return Refl()

def library_cannot_publish(l:Nat,f:Nat,m:Nat,b:Bool,r:Right,n:Nat,e:Snapshot,w:Nat,c:Nat)->Eq[
        publish(S(Library(),l,f,m,b,r,n),e,w,c),S(Library(),l,f,m,b,r,n)]:
    return Refl()

def losing_wrapper_leaves_original_custody(s:State)->Eq[discard(s),s]:
    return Refl()

def claim_conserves(r:Right)->Eq[outstanding(claim_right(r)),outstanding(r)]:
    match r:
        case Live(): return Refl()
        case _: return Refl()

def publish_conserves(s:State,e:Snapshot,w:Nat,m:Nat)->Eq[total(publish(s,e,w,m)),total(s)]:
    match matches(s,e):
        case True: return Refl()
        case False: return Refl()

def detach_conserves(s:State)->Eq[total(detach(s)),total(s)]:
    match s:
        case S(Native(),_,_,_,True,_,_): return Refl()
        case S(Native(),_,_,_,False,_,_): return Refl()
        case S(Library(),_,_,_,_,_,_): return Refl()
        case S(Detached(),_,_,_,_,_,_): return Refl()
        case S(Closed(),_,_,_,_,_,_): return Refl()

def close_conserves(s:State)->Eq[total(close(s)),total(s)]:
    match s:
        case S(Native(),_,_,_,_,r,_): return rewrite(claim_conserves(r),Refl())
        case S(Library(),_,_,_,_,r,_): return rewrite(claim_conserves(r),Refl())
        case S(Detached(),_,_,_,_,_,_): return Refl()
        case S(Closed(),_,_,_,_,_,_): return Refl()

def retirement_conserves(s:State)->Eq[total(retire(s)),total(s)]:
    match s:
        case S(_,_,_,_,_,Live(),_): return Refl()
        case S(_,_,_,_,_,Pending(),_): return linear()
        case S(_,_,_,_,_,Spent(),_): return Refl()
        case S(_,_,_,_,_,Standard(),_): return Refl()

def step_conserves(s:State,m:Move)->Eq[total(step(s,m)),total(s)]:
    match m:
        case Publish(expected,wrapper,metadata): return publish_conserves(s,expected,wrapper,metadata)
        case Discard(): return Refl()
        case Detach(): return detach_conserves(s)
        case Close(): return close_conserves(s)
        case Retire(): return retirement_conserves(s)

def arbitrary_transactions_conserve(s:State,moves:list[Move])->Eq[total(run(s,moves)),total(s)]:
    match moves:
        case []: return Refl()
        case [first,*rest]:
            return trans(arbitrary_transactions_conserve(step(s,first),rest),step_conserves(s,first))

def close_claim_once(s:State)->Eq[close(close(s)),close(s)]:
    match s:
        case S(Native(),_,_,_,_,_,_): return Refl()
        case S(Library(),_,_,_,_,_,_): return Refl()
        case S(Detached(),_,_,_,_,_,_): return Refl()
        case S(Closed(),_,_,_,_,_,_): return Refl()

def retire_once(s:State)->Eq[retire(retire(s)),retire(s)]:
    match s:
        case S(_,_,_,_,_,Live(),_): return Refl()
        case S(_,_,_,_,_,Pending(),_): return Refl()
        case S(_,_,_,_,_,Spent(),_): return Refl()
        case S(_,_,_,_,_,Standard(),_): return Refl()
