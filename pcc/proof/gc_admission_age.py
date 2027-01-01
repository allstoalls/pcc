"""A full build charges each admission to its original or new track epoch.

The old-object filter is not a frozen-at-start membership test. Young
survivors can age during an active full build. With one admission
credit per track epoch, later successful tracking buys a new credit,
admission consumes it, and untracking may retire an unused credit.
The corrected population bound includes active-cycle tracking events;
it still requires actual epoch history coverage, exact start population,
and does not bound physical slot work, retries or wall time.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,suc,linear
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,monus
from pcc.proof.arithmetic import band_left,band_right,monus_back
from pcc.proof.gc_admission_age_source import new_young,after_examined_survivor,can_admit


def fresh_excluded()->Eq[can_admit(True,new_young(),True),False]:
    return Refl()


def promoted_while_building_is_eligible()->Eq[can_admit(True,after_examined_survivor(True),True),True]:
    return Refl()


def duplicate_insert_excluded()->Eq[can_admit(True,False,False),False]:
    return Refl()



class EpochEvent(Data):pass


@dataclass(frozen=True)
class Track(EpochEvent):pass


@dataclass(frozen=True)
class Admit(EpochEvent):pass


@dataclass(frozen=True)
class Expire(EpochEvent):pass


def new_tracks(events:List[EpochEvent])->Nat:
    match events:
        case Nil():return 0
        case Cons(Track(),rest):return suc(new_tracks(rest))
        case Cons(Admit(),rest):return new_tracks(rest)
        case Cons(Expire(),rest):return new_tracks(rest)


def admissions(events:List[EpochEvent])->Nat:
    match events:
        case Nil():return 0
        case Cons(Admit(),rest):return suc(admissions(rest))
        case Cons(Track(),rest):return admissions(rest)
        case Cons(Expire(),rest):return admissions(rest)


def expired(events:List[EpochEvent])->Nat:
    match events:
        case Nil():return 0
        case Cons(Expire(),rest):return suc(expired(rest))
        case Cons(Track(),rest):return expired(rest)
        case Cons(Admit(),rest):return expired(rest)


def remaining(n:Nat,events:List[EpochEvent])->Nat:
    match events:
        case Nil():return n
        case Cons(Track(),rest):return remaining(suc(n),rest)
        case Cons(Admit(),rest):return remaining(monus(n,1),rest)
        case Cons(Expire(),rest):return remaining(monus(n,1),rest)


def admissible(n:Nat,events:List[EpochEvent])->Bool:
    match events:
        case Nil():return True
        case Cons(Track(),rest):return admissible(suc(n),rest)
        case Cons(Admit(),rest):return 1<=n and admissible(monus(n,1),rest)
        case Cons(Expire(),rest):return 1<=n and admissible(monus(n,1),rest)


def conserved(n:Nat,events:List[EpochEvent],valid:Eq[admissible(n,events),True])->Eq[
        n+new_tracks(events),admissions(events)+expired(events)+remaining(n,events)]:
    match events:
        case Nil():return linear()
        case Cons(Track(),rest):return linear(conserved(suc(n),rest,valid))
        case Cons(Admit(),rest):
            live=band_left(1<=n,admissible(monus(n,1),rest),valid)
            tail=band_right(1<=n,admissible(monus(n,1),rest),valid)
            return linear(conserved(monus(n,1),rest,tail),monus_back(n,1,live))
        case Cons(Expire(),rest):
            live=band_left(1<=n,admissible(monus(n,1),rest),valid)
            tail=band_right(1<=n,admissible(monus(n,1),rest),valid)
            return linear(conserved(monus(n,1),rest,tail),monus_back(n,1,live))


def actual_admitted_bound(n:Nat,events:List[EpochEvent],valid:Eq[admissible(n,events),True])->Eq[
        admissions(events)<=n+new_tracks(events),True]:
    return linear(conserved(n,events,valid))


def paid_with_active_tracking(start:Nat,before:Nat,events:List[EpochEvent],
        valid:Eq[admissible(start,events),True],paid:Eq[start<=5*before+3,True])->Eq[
            admissions(events)<=5*(before+new_tracks(events))+3,True]:
    return linear(actual_admitted_bound(start,events,valid),paid)
