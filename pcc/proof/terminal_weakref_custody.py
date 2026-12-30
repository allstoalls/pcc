"""Conservation and exclusion at terminal weakref callback transfer."""
from __future__ import annotations
from pcc.proof.terminal_weakref_custody_source import (
    Ticket, Prepared, Taken, Called, Released, detach, invoke, finish,
    field, queue, debit, total, hold, prepare, detach_all, invoke_all, release_all,
    fields, queues, holds, debits,
)
from pcc.proof.lock_handoff import Word, owns, unique_owner
from pcc.proof.prelude import Eq, Refl, And, Both
from pcc.proof.runtime import Nat, linear

def scan_and_detach_exclusion(w:Word,scanner:Nat,writer:Nat,
        read_claim:Eq[owns(w,scanner),True],write_claim:Eq[owns(w,writer),True])->Eq[scanner,writer]:
    return unique_owner(w,scanner,writer,read_claim,write_claim)

def conserved(t:Ticket)->Eq[total(t),1]:
    match t:
        case Prepared(): return Refl()
        case Taken(): return Refl()
        case Called(): return Refl()
        case Released(): return Refl()

def taken_field_absent()->And[Eq[field(detach(Prepared())),0],Eq[queue(detach(Prepared())),1]]:
    return Both(Refl(),Refl())

def all_detached(n:Nat)->And[Eq[fields(detach_all(prepare(n))),0],
        And[Eq[queues(detach_all(prepare(n))),n],Eq[holds(detach_all(prepare(n))),n]]]:
    match n:
        case 0: return Both(Refl(),Both(Refl(),Refl()))
        case _:
            match all_detached(n-1):
                case Both(a,Both(b,c)):
                    return Both(linear(a),Both(linear(b),linear(c)))

def all_called(n:Nat)->And[Eq[queues(invoke_all(detach_all(prepare(n)))),n],
        And[Eq[holds(invoke_all(detach_all(prepare(n)))),n],
            And[Eq[fields(invoke_all(detach_all(prepare(n)))),0],
                Eq[debits(invoke_all(detach_all(prepare(n)))),0]]]]:
    match n:
        case 0: return Both(Refl(),Both(Refl(),Both(Refl(),Refl())))
        case _:
            match all_called(n-1):
                case Both(a,Both(b,Both(c,d))):
                    return Both(linear(a),Both(linear(b),Both(linear(c),linear(d))))

def all_released(n:Nat)->And[Eq[debits(release_all(invoke_all(detach_all(prepare(n))))),n],
        And[Eq[queues(release_all(invoke_all(detach_all(prepare(n))))),0],
            Eq[holds(release_all(invoke_all(detach_all(prepare(n))))),0]]]:
    match n:
        case 0: return Both(Refl(),Both(Refl(),Refl()))
        case _:
            match all_released(n-1):
                case Both(a,Both(b,c)):
                    return Both(linear(a),Both(linear(b),linear(c)))

# Connect the transferred counted reference to the actual exact-collection
# marking theorem, not just a local balance of the queue. A private queue
# is not a GC node, so the transferred count is an outside owner.
from pcc.proof.collection import Edge, Exact, reclaimed
from pcc.proof.collector_safety import Marked
from pcc.proof.private_return import private_hold_survives_next_collection
from pcc.proof.prelude import List
from pcc.proof.runtime import Bool, Fn

def queued_callback_survives_nested_collection(
        batch:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        exact:Exact(edges,owners,counts,held),
        done:Marked[batch,edges,counts,held,rooted,finalized,marked],v:Nat,other:Nat,
        physical_owner:Eq[owners(v),other+queue(detach(Prepared()))])->Eq[reclaimed(batch,marked,v),False]:
    count:Eq[owners(v),other+1]=linear(physical_owner)
    return private_hold_survives_next_collection(batch,edges,owners,counts,held,
        rooted,finalized,marked,exact,done,v,other,0,count)
