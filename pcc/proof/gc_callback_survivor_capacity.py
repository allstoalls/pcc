"""Bound the physical survivor-array suffix by original callback records.

Every input row has exactly one of four dispositions. The first disposal
loop writes the normal survivors, the second writes only dropped holds.
Both consume disjoint row outcomes; no extra capacity is needed for a
second copy of the batch.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,linear,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,sym
from pcc.proof.arithmetic import zero_add
from pcc.proof.callback_hold_ownership_source import Record,Outcome,NoHold,Consumed,Survivor,Dropped,outcomes
from pcc.proof.callback_hold_ownership import survivors,dropped,consumed,append,releases
from pcc.proof.collector_finish import size_of


def record_count(records:List[Record])->Nat:
    match records:
        case Nil():return 0
        case Cons(_,rest):return suc(record_count(rest))


def row_count(rows:List[Outcome])->Nat:
    match rows:
        case Nil():return 0
        case Cons(_,rest):return suc(row_count(rest))


def no_holds(rows:List[Outcome])->Nat:
    match rows:
        case Nil():return 0
        case Cons(NoHold(),rest):return suc(no_holds(rest))
        case Cons(_,rest):return no_holds(rest)


def outcome_count(records:List[Record])->Eq[row_count(outcomes(records)),record_count(records)]:
    match records:
        case Nil():return Refl()
        case Cons(_,rest):return linear(outcome_count(rest))


def partition_count(rows:List[Outcome])->Eq[
        size_of(survivors(rows))+size_of(dropped(rows))+size_of(consumed(rows))+no_holds(rows),row_count(rows)]:
    match rows:
        case Nil():return Refl()
        case Cons(NoHold(),rest):return linear(partition_count(rest))
        case Cons(Consumed(_),rest):return linear(partition_count(rest))
        case Cons(Survivor(_),rest):return linear(partition_count(rest))
        case Cons(Dropped(_),rest):return linear(partition_count(rest))


def append_size(a:List[Nat],b:List[Nat])->Eq[size_of(append(a,b)),size_of(a)+size_of(b)]:
    match a:
        case Nil():return sym(zero_add(size_of(b)))
        case Cons(_,rest):return linear(append_size(rest,b))


def releases_fit(records:List[Record])->Eq[size_of(releases(outcomes(records)))<=record_count(records),True]:
    return linear(append_size(survivors(outcomes(records)),dropped(outcomes(records))),
        partition_count(outcomes(records)),outcome_count(records))


def is_drop(row:Outcome)->Bool:
    match row:
        case Dropped(_):return True
        case _:return False


class WritesFit[rows:List[Outcome],used:Nat,cap:Nat](Data):
    """Every append that occurs is at an index below capacity."""


@dataclass(frozen=True)
class WritesEnd[used:Nat,cap:Nat](WritesFit[Nil(),used,cap]):
    fits:Eq[used<=cap,True]


@dataclass(frozen=True)
class WritesKeep[o:Outcome,rest:List[Outcome],used:Nat,cap:Nat](WritesFit[Cons(o,rest),used,cap]):
    skip:Eq[is_drop(o),False]
    more:WritesFit[rest,used,cap]


@dataclass(frozen=True)
class WritesDrop[obj:Nat,rest:List[Outcome],used:Nat,cap:Nat](WritesFit[Cons(Dropped(obj),rest),used,cap]):
    index:Eq[used<cap,True]
    more:WritesFit[rest,suc(used),cap]


def append_writes_fit(rows:List[Outcome],used:Nat,cap:Nat,
        fits:Eq[used+size_of(dropped(rows))<=cap,True])->WritesFit[rows,used,cap]:
    match rows:
        case Nil():return WritesEnd(linear(fits))
        case Cons(NoHold(),rest):return WritesKeep(Refl(),append_writes_fit(rest,used,cap,fits))
        case Cons(Consumed(_),rest):return WritesKeep(Refl(),append_writes_fit(rest,used,cap,fits))
        case Cons(Survivor(_),rest):return WritesKeep(Refl(),append_writes_fit(rest,used,cap,fits))
        case Cons(Dropped(obj),rest):
            return WritesDrop(linear(fits),append_writes_fit(rest,suc(used),cap,linear(fits)))


def complete_suffix_fits(records:List[Record],cap:Nat,count:Eq[record_count(records)<=cap,True])->WritesFit[
        outcomes(records),size_of(survivors(outcomes(records))),cap]:
    return append_writes_fit(outcomes(records),size_of(survivors(outcomes(records))),cap,
        linear(partition_count(outcomes(records)),outcome_count(records),count))


def signed_survivor_bytes(count:Nat,admitted:Eq[count<1152921504606846975,True])->Eq[(count+1)*8<=9223372036854775807,True]:
    return linear(admitted)
