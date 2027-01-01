"""The eventual free decision annotates revalidated identities, not memory.

The captured record's retire bit is a model annotation: the actual
callback record stores identity/state, not a future free decision.
Read the free predicate from the certified disposal and derive
ActualVerdicts rather than assume it independently. This does not
change any revalidated object, physical row word, or dropped suffix.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Nothing,Just,cong
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid
from pcc.proof.callback_hold_ownership import owners
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects,retained_object
from pcc.proof.gc_callback_append_actual_suffix import dropped_items
from pcc.proof.gc_callback_release_suffix import ActualVerdicts,VerdictEnd,VerdictEmpty,VerdictObject
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,RecordsEnd,RecordsEmpty,RecordsDropped,RecordsKept
from pcc.proof.collector_plan import Job


def annotated(freed:Fn[Nat,Bool],records:List[Record])->List[Record]:
    match records:
        case Nil():return Nil()
        case Cons(EmptyRecord(),rest):return Cons(EmptyRecord(),annotated(freed,rest))
        case Cons(Captured(q,saved,current,owner,held,_),rest):
            return Cons(Captured(q,saved,current,owner,held,freed(q)),annotated(freed,rest))


def actual_verdicts(freed:Fn[Nat,Bool],records:List[Record])->ActualVerdicts[freed,annotated(freed,records)]:
    match records:
        case Nil():return VerdictEnd()
        case Cons(EmptyRecord(),rest):return VerdictEmpty(actual_verdicts(freed,rest))
        case Cons(Captured(q,saved,current,owner,held,_),rest):
            return VerdictObject(lambda _:Refl(),actual_verdicts(freed,rest))


def same_original(freed:Fn[Nat,Bool],records:List[Record])->Eq[original_objects(annotated(freed,records)),original_objects(records)]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return cong(lambda xs:Cons(Nothing(),xs),same_original(freed,rest))
        case Cons(Captured(q,_,_,_,_,_),rest):return cong(lambda xs:Cons(Just(q),xs),same_original(freed,rest))


def same_revalidated(freed:Fn[Nat,Bool],records:List[Record])->Eq[revalidated_objects(annotated(freed,records)),revalidated_objects(records)]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return cong(lambda xs:Cons(Nothing(),xs),same_revalidated(freed,rest))
        case Cons(Captured(q,saved,current,owner,held,retire),rest):
            return cong(lambda xs:Cons(retained_object(Captured(q,saved,current,owner,held,retire)),xs),same_revalidated(freed,rest))


def same_dropped(freed:Fn[Nat,Bool],records:List[Record])->Eq[dropped_items(annotated(freed,records)),dropped_items(records)]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return cong(lambda xs:Cons(Nothing(),xs),same_dropped(freed,rest))
        case Cons(Captured(q,saved,current,owner,held,retire),rest):
            return cong(lambda xs:Cons(Nothing() if valid(Captured(q,saved,current,owner,held,retire)) else Just(q),xs),same_dropped(freed,rest))


def same_owners(freed:Fn[Nat,Bool],records:List[Record])->Eq[owners(annotated(freed,records)),owners(records)]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return same_owners(freed,rest)
        case Cons(Captured(q,_,_,_,_,_),rest):return cong(lambda xs:Cons(q,xs),same_owners(freed,rest))


def annotated_words(j:Job,freed:Fn[Nat,Bool],i:Nat,records:List[Record],rows:RecordsWords[j,i,records])->RecordsWords[
        j,i,annotated(freed,records)]:
    match records,rows:
        case Nil(),RecordsEnd():return RecordsEnd()
        case Cons(EmptyRecord(),rest),RecordsEmpty(word,more):
            return RecordsEmpty(word,annotated_words(j,freed,suc(i),rest,more))
        case Cons(EmptyRecord(),rest),RecordsDropped(rejected,word,more):
            return RecordsDropped(rejected,word,annotated_words(j,freed,suc(i),rest,more))
        case Cons(Captured(q,saved,current,owner,held,retire),rest),RecordsDropped(rejected,word,more):
            return RecordsDropped(rejected,word,annotated_words(j,freed,suc(i),rest,more))
        case Cons(Captured(q,saved,current,owner,held,retire),rest),RecordsKept(accepted,known,word,owner_word,more):
            return RecordsKept(accepted,known,word,owner_word,annotated_words(j,freed,suc(i),rest,more))
