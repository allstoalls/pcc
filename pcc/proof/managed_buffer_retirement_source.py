"""One-owner transfer and ordered resource clear, source-bound."""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.prelude import List, Cons, Nil

# Stage ordinals: held, weak cut, closed views, detached record,
# deferred scope closed, table released, world released, record released,
# world restored, table restored, deferred scope restored,
# identities revalidated, verdict rechecked, late finalizers settled,
# exported views retained again. Other orderings reject.
def source_steps() -> List[Nat]:
    return Cons(0,Cons(1,Cons(2,Cons(3,Cons(4,Cons(5,Cons(6,Cons(7,Cons(8,Cons(9,Cons(10,Cons(11,Cons(12,Cons(13,Nil()))))))))))))))

def eligible(selected:Bool, external:Nat, leases:Nat, graph:Nat)->Bool:
    return selected and external==0 and leases==0 and graph==0

def closed_count(views:Nat, remaining:Nat)->Nat:
    match views,remaining:
        case 0,_:
            return remaining
        case _,0:
            return 0
        case _,_:
            return closed_count(views-1,remaining-1)

def slot_owner(active:Bool)->Nat:
    return 1 if active else 0

def detached_owner(active:Bool, detached:Bool)->Nat:
    return 1 if active and detached else 0

def resource_release(detached:Nat)->Nat:
    return detached-1 if detached>0 else 0
