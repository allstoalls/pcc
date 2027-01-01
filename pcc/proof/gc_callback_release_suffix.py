"""Identify the actual combined release array with normal and dropped holds.

The modeled disposal releases the still-valid survivors. The production
callback route appends dropped holds to that same array before releasing
it. The equality below prevents accounting for the surviving prefix
twice. The per-row retirement decision is a witness from the real free
loop, not an assumption that all originally captured nodes remain valid.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data,rewrite
from pcc.proof.prelude import List,Nil,Cons,Eq,Refl,cong,trans,sym,Inl,Inr
from pcc.proof.collector_refinement import look
from pcc.proof.collector_settle import left_of
from pcc.proof.collector_clear import drop,joined,drop_append
from pcc.proof.collector_yard import every
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid,outcomes
from pcc.proof.callback_hold_ownership import append,survivors,dropped,releases
from pcc.proof.gc_revalidated_batch_once import revalidated_objects


class ActualVerdicts[freed:Fn[Nat,Bool],records:List[Record]](Data):pass


@dataclass(frozen=True)
class VerdictEnd[freed:Fn[Nat,Bool]](ActualVerdicts[freed,Nil()]):pass


@dataclass(frozen=True)
class VerdictEmpty[freed:Fn[Nat,Bool],rest:List[Record]](ActualVerdicts[freed,Cons(EmptyRecord(),rest)]):
    more:ActualVerdicts[freed,rest]


@dataclass(frozen=True)
class VerdictObject[freed:Fn[Nat,Bool],obj:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,
        rest:List[Record]](ActualVerdicts[freed,Cons(Captured(obj,saved,current,owner,held,retire),rest)]):
    same:Fn[Eq[valid(Captured(obj,saved,current,owner,held,retire)),True],Eq[freed(obj),retire]]
    more:ActualVerdicts[freed,rest]


def real_survivors(freed:Fn[Nat,Bool],records:List[Record],actual:ActualVerdicts[freed,records])->Eq[
        left_of(freed,revalidated_objects(records)),survivors(outcomes(records))]:
    match records,actual:
        case Nil(),VerdictEnd():return Refl()
        case Cons(EmptyRecord(),rest),VerdictEmpty(more):return real_survivors(freed,rest,more)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest),VerdictObject(same,more):
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inr(no):return rewrite(no,real_survivors(freed,rest,more))
                case Inl(yes):
                    match retire:
                        case True:return rewrite(yes,rewrite(same(yes),real_survivors(freed,rest,more)))
                        case False:return rewrite(yes,rewrite(same(yes),cong(lambda xs:Cons(obj,xs),real_survivors(freed,rest,more))))


def same_append(a:List[Nat],b:List[Nat])->Eq[append(a,b),joined(a,b)]:
    match a:
        case Nil():return Refl()
        case Cons(u,rest):return cong(lambda xs:Cons(u,xs),same_append(rest,b))


def actual_suffix_count(freed:Fn[Nat,Bool],records:List[Record],actual:ActualVerdicts[freed,records],
        counts:Fn[Nat,Nat])->Eq[
        drop(lambda v:every(v),counts,releases(outcomes(records))),
        drop(lambda v:every(v),drop(lambda v:every(v),counts,left_of(freed,revalidated_objects(records))),
            dropped(outcomes(records)))]:
    front=survivors(outcomes(records))
    tail=dropped(outcomes(records))
    return trans(cong(lambda xs:drop(lambda v:every(v),counts,xs),same_append(front,tail)),
        trans(drop_append(lambda v:every(v),counts,front,tail),
            cong(lambda xs:drop(lambda v:every(v),drop(lambda v:every(v),counts,xs),tail),sym(real_survivors(freed,records,actual)))))
