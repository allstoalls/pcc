"""The shared C integer cache has a counted publication interval.

The strong CAS transfers one existing counted owner into a permanent
table slot before any immortality change. All subsequent publishers
return the same identity and drop only their distinct private loser.
Completion is monotone and idempotent, and returns only an immortal
representation. A stopped ghost count ledger widens at the actual
flag transition, not earlier at CAS publication.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,And,Both,trans
from pcc.proof.memory import Memory,Cell,At,Count,put
from pcc.proof.runtime import nonneg
from pcc.proof.gc_immortal_header_shadow import Mirror,same_update
from pcc.proof.gc_immortal_shadow_transition import include,widen
from pcc.proof.capi_shared_integer_cache_source import (
    Slot,Empty,Occupied,Answer,publish,finish,returned,cache_credit,counted_credit,
)


def candidate_credit(slot:Slot,c:Nat)->Eq[publish(slot,c).transfer+publish(slot,c).release,1]:
    match slot:
        case Empty():return Refl()
        case Occupied(_,_):return Refl()


def won_before_immortal(c:Nat)->And[
        Eq[publish(Empty(),c),Answer(Occupied(c,False),c,1,0)],
        And[Eq[counted_credit(publish(Empty(),c).slot),1],
            Eq[returned(publish(Empty(),c).slot),Nothing()]]]:
    return Both(Refl(),Both(Refl(),Refl()))


def losing_candidate(q:Nat,c:Nat,permanent:Bool,distinct:Eq[c==q,False])->And[
        Eq[publish(Occupied(q,permanent),c),Answer(Occupied(q,permanent),q,0,1)],
        Eq[c==publish(Occupied(q,permanent),c).chosen,False]]:
    return Both(Refl(),distinct)


def complete(q:Nat,permanent:Bool)->And[
        Eq[cache_credit(finish(Occupied(q,permanent))),1],
        And[Eq[counted_credit(finish(Occupied(q,permanent))),0],
            Eq[returned(finish(Occupied(q,permanent))),Just(q)]]]:
    return Both(Refl(),Both(Refl(),Refl()))


def finished_again(slot:Slot)->Eq[finish(finish(slot)),finish(slot)]:
    match slot:
        case Empty():return Refl()
        case Occupied(_,_):return Refl()


def second_before_finish(a:Nat,b:Nat)->Eq[
        returned(finish(publish(publish(Empty(),a).slot,b).slot)),Just(a)]:
    return Refl()


def second_after_finish(a:Nat,b:Nat)->Eq[
        returned(finish(publish(finish(publish(Empty(),a).slot),b).slot)),Just(a)]:
    return Refl()


class Event(Data):pass


@dataclass(frozen=True)
class Offer(Event):
    candidate:Nat


@dataclass(frozen=True)
class Complete(Event):pass


def step(slot:Slot,event:Event)->Slot:
    match event:
        case Offer(c):return publish(slot,c).slot
        case Complete():return finish(slot)


def after(slot:Slot,events:List[Event])->Slot:
    match events:
        case Nil():return slot
        case Cons(event,rest):return after(step(slot,event),rest)


def identity(slot:Slot)->Maybe[Nat]:
    match slot:
        case Empty():return Nothing()
        case Occupied(q,_):return Just(q)


def identity_fixed(q:Nat,permanent:Bool,events:List[Event])->Eq[identity(after(Occupied(q,permanent),events)),Just(q)]:
    match events:
        case Nil():return Refl()
        case Cons(Offer(_),rest):return identity_fixed(q,permanent,rest)
        case Cons(Complete(),rest):return identity_fixed(q,True,rest)


def permanence_fixed(q:Nat,events:List[Event])->Eq[after(Occupied(q,True),events),Occupied(q,True)]:
    match events:
        case Nil():return Refl()
        case Cons(Offer(_),rest):return permanence_fixed(q,rest)
        case Cons(Complete(),rest):return permanence_fixed(q,rest)


def ghost_transition(immortals:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,flag:Cell,
        counted:Eq[immortals(q),False],physical:Eq[real.heap(q)(0),Count(nonneg(1))],
        prior:Mirror[immortals,real,ghost])->Mirror[
            include(immortals,q),put(real,At(q,12),0,flag),put(ghost,At(q,12),0,flag)]:
    changed=same_update(immortals,real,ghost,q,12,flag,prior)
    return widen(immortals,put(real,At(q,12),0,flag),put(ghost,At(q,12),0,flag),q,changed)
