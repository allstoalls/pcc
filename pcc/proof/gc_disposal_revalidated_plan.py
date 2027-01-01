"""Construct a disposal plan for actual revalidated rows, including holes.

Revalidation keeps only the captured object with a matching current
node/owner/hold. An empty or dropped record writes a null array cell.
The certified physical row therefore admits a blank but never an
unvalidated stale node. The plan's prefix freshness follows from the
previous revalidation uniqueness theorem.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,suc,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Nothing,Both,Inl,Inr,trans
from pcc.proof.arithmetic import nat_eq_refl,band_right,not_true
from pcc.proof.memory import At,Link,Null,Flags
from pcc.proof.collector_refinement import look,or_right,bor_left
from pcc.proof.collector_ground import Parted
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_plan import Job,Plan,PlanEnd,PlanBlank,PlanLeft,PlanFreed,Closing
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_yard import joins
from pcc.proof.callback_hold_ownership_source import Record,Captured,EmptyRecord,valid
from pcc.proof.gc_revalidated_batch_once import revalidated_objects
from pcc.proof.gc_disposal_fresh_plan import planned_final,row_laid,absent_suffix


class RecordsWords[j:Job,i:Nat,records:List[Record]](Data):
    """Actual post-revalidation node pointer and owner words per record."""


@dataclass(frozen=True)
class RecordsEnd[j:Job,i:Nat](RecordsWords[j,i,Nil()]):pass


@dataclass(frozen=True)
class RecordsEmpty[j:Job,i:Nat,rest:List[Record]](RecordsWords[j,i,Cons(EmptyRecord(),rest)]):
    word:Eq[j.s.base.heap(j.desk)(j.start+i*8),Link(Null())]
    more:RecordsWords[j,suc(i),rest]


@dataclass(frozen=True)
class RecordsDropped[j:Job,i:Nat,r:Record,rest:List[Record]](RecordsWords[j,i,Cons(r,rest)]):
    rejected:Eq[valid(r),False]
    word:Eq[j.s.base.heap(j.desk)(j.start+i*8),Link(Null())]
    more:RecordsWords[j,suc(i),rest]


@dataclass(frozen=True)
class RecordsKept[j:Job,i:Nat,u:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,rest:List[Record]](
        RecordsWords[j,i,Cons(Captured(u,saved,current,owner,held,retire),rest)]):
    accepted:Eq[valid(Captured(u,saved,current,owner,held,retire)),True]
    known:Eq[j.s.k.tracked(u),True]
    # The fresh index lookup and identity check give these actual words.
    word:Eq[j.s.base.heap(j.desk)(j.start+i*8),Link(At(j.s.k.node(u),0))]
    object_word:Eq[j.s.base.heap(j.s.k.node(u))(0),Link(At(u,0))]
    more:RecordsWords[j,suc(i),rest]


class StableRows[j:Job,i:Nat,items:List[Maybe[Nat]]](Data):
    """A blank or a currently validated tracked node, never a stale pointer."""


@dataclass(frozen=True)
class StableEnd[j:Job,i:Nat](StableRows[j,i,Nil()]):pass


@dataclass(frozen=True)
class StableBlank[j:Job,i:Nat,rest:List[Maybe[Nat]]](StableRows[j,i,Cons(Nothing(),rest)]):
    word:Eq[j.s.base.heap(j.desk)(j.start+i*8),Link(Null())]
    more:StableRows[j,suc(i),rest]


@dataclass(frozen=True)
class StableObject[j:Job,i:Nat,u:Nat,rest:List[Maybe[Nat]]](StableRows[j,i,Cons(Just(u),rest)]):
    known:Eq[j.s.k.tracked(u),True]
    word:Eq[j.s.base.heap(j.desk)(j.start+i*8),Link(At(j.s.k.node(u),0))]
    owner:Eq[j.s.base.heap(j.s.k.node(u))(0),Link(At(u,0))]
    more:StableRows[j,suc(i),rest]


def rows_from_records(j:Job,i:Nat,records:List[Record],words:RecordsWords[j,i,records])->StableRows[
        j,i,revalidated_objects(records)]:
    match records,words:
        case Nil(),RecordsEnd():return StableEnd()
        case Cons(EmptyRecord(),rest),RecordsEmpty(word,more):
            return StableBlank(word,rows_from_records(j,suc(i),rest,more))
        case Cons(EmptyRecord(),rest),RecordsDropped(_,word,more):
            return StableBlank(word,rows_from_records(j,suc(i),rest,more))
        case Cons(Captured(_,_,_,_,_,_),rest),RecordsDropped(rejected,word,more):
            return rewrite(rejected,StableBlank(word,rows_from_records(j,suc(i),rest,more)))
        case Cons(Captured(u,_,_,_,_,_),rest),RecordsKept(accepted,known,word,owner,more):
            return rewrite(accepted,StableObject(known,word,owner,rows_from_records(j,suc(i),rest,more)))


def plan_revalidated(j:Job,g:Fn[Nat,Flags],off:Fn[Nat,Bool],i:Nat,items:List[Maybe[Nat]],apart:Parted[j.s],
        rows:StableRows[j,i,items],unique:Once(items),
        excludes:Pi[Nat,lambda v:Fn[Eq[listed(v,items),True],Eq[off(v),False]]],
        choice:Pi[Nat,lambda v:Fn[Eq[listed(v,items),True],Eq[unmarked(g(v)) and not deferred_kind(j.kind(v)),j.freed(v)]]],
        closing:Pi[Nat,lambda v:Fn[Eq[listed(v,items),True],Eq[j.freed(v),True],
            Closing[j,v,j.s.w.slots_of(At(v,0)),j.bases(v)]]],
        desk_node:Eq[j.s.k.is_node(j.desk),False],bag_node:Eq[j.s.k.is_node(j.bag),False],
        desk_thing:Eq[j.s.thing(j.desk),False],bag_thing:Eq[j.s.thing(j.bag),False])->Plan[j,g,off,i,items,planned_final(j,off,items)]:
    match items,rows:
        case Nil(),StableEnd():return PlanEnd()
        case Cons(Nothing(),rest),StableBlank(word,more):
            return PlanBlank(word,plan_revalidated(j,g,off,suc(i),rest,apart,more,unique,excludes,choice,closing,
                desk_node,bag_node,desk_thing,bag_thing))
        case Cons(Just(u),rest),StableObject(known,word,owner,more):
            match unique:
                case Both(not_again,once):
                    present=bor_left(u==u,listed(u,rest),nat_eq_refl(u))
                    fresh=excludes(u)(present)
                    row=row_laid(j,g,i,u,apart,known,word,owner,choice(u)(present),desk_node,bag_node,desk_thing,bag_thing)
                    match look(j.freed(u)):
                        case Inl(goes):
                            direct=not_true(deferred_kind(j.kind(u)),band_right(unmarked(g(u)),not deferred_kind(j.kind(u)),trans(choice(u)(present),goes)))
                            return rewrite(goes,PlanFreed(row,goes,direct,fresh,closing(u)(present)(goes),
                                plan_revalidated(j,g,joins(off,u),suc(i),rest,apart,more,once,
                                    lambda v:lambda there:absent_suffix(off,u,rest,excludes,not_again,v,there),
                                    lambda v:lambda there:choice(v)(or_right(v==u,listed(v,rest),there)),
                                    lambda v:lambda there:lambda yes:closing(v)(or_right(v==u,listed(v,rest),there))(yes),
                                    desk_node,bag_node,desk_thing,bag_thing)))
                        case Inr(stays):
                            return rewrite(stays,PlanLeft(row,stays,fresh,
                                plan_revalidated(j,g,off,suc(i),rest,apart,more,once,
                                    lambda v:lambda there:excludes(v)(or_right(v==u,listed(v,rest),there)),
                                    lambda v:lambda there:choice(v)(or_right(v==u,listed(v,rest),there)),
                                    lambda v:lambda there:lambda yes:closing(v)(or_right(v==u,listed(v,rest),there))(yes),
                                    desk_node,bag_node,desk_thing,bag_thing)))
