"""Unique physical PccBufferMeta roster addresses, preserved by local moves.

Reuse the existing deterministic null-ended chain proof. The global
head is the abstract starting sentinel. Every linked row is live and
nonzero; raw allocator freshness during prepend is explicit. Removing
a selected row does not make a new address, and reclassification changes
only its manager marker. The raw row is freed only after unlinking.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Empty,cong,subst,sym
from pcc.proof.collection import Member,First,Later
from pcc.proof.collector_rings import Chain
from pcc.proof.weak_chain_unique import Distinct,DistinctEmpty,DistinctHead,chain_distinct
from pcc.proof.buffer_lease_roster_source import Lease,Row,row_address,reclassify,join_rows

def addresses(rows:List[Lease])->List[Nat]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):return Cons(row_address(row),addresses(rest))

def actual_roster_unique(next:Fn[Nat,Nat],head_sentinel:Nat,rows:List[Lease],
        chain:Chain[next,head_sentinel,addresses(rows),0],
        live:Pi[Nat,lambda address:Fn[Member[address,addresses(rows)],Eq[address==0,False]]])->Distinct[addresses(rows)]:
    return chain_distinct(next,head_sentinel,addresses(rows),chain,live)

def fresh_prepend(row:Lease,rest:List[Lease],prior:Distinct[addresses(rest)],
        fresh:Fn[Member[row_address(row),addresses(rest)],Empty])->Distinct[addresses(Cons(row,rest))]:
    return DistinctHead(fresh,prior)

def reclass_addresses(prefix:List[Lease],row:Lease,rest:List[Lease],manager:Nat)->Eq[
        addresses(join_rows(prefix,Cons(reclassify(row,manager),rest))),
        addresses(join_rows(prefix,Cons(row,rest)))]:
    match prefix:
        case Nil():
            match row:
                case Row(_,_,_,_):return Refl()
        case Cons(head,more):
            return cong(lambda tail:Cons(row_address(head),tail),reclass_addresses(more,row,rest,manager))

def reclass_keeps_distinct(prefix:List[Lease],row:Lease,rest:List[Lease],manager:Nat,
        prior:Distinct[addresses(join_rows(prefix,Cons(row,rest)))])->Distinct[
        addresses(join_rows(prefix,Cons(reclassify(row,manager),rest)))]:
    return subst(lambda ids:Distinct[ids],sym(reclass_addresses(prefix,row,rest,manager)),prior)

def unlink_keeps_member(prefix:List[Lease],removed:Lease,rest:List[Lease],address:Nat,
        member:Member[address,addresses(join_rows(prefix,rest))])->Member[
        address,addresses(join_rows(prefix,Cons(removed,rest)))]:
    match prefix:
        case Nil():return Later(member)
        case Cons(head,more):
            match member:
                case First():return First()
                case Later(below):return Later(unlink_keeps_member(more,removed,rest,address,below))

def unlink_keeps_distinct(prefix:List[Lease],removed:Lease,rest:List[Lease],
        prior:Distinct[addresses(join_rows(prefix,Cons(removed,rest)))])->Distinct[
        addresses(join_rows(prefix,rest))]:
    match prefix,prior:
        case (Nil(),DistinctHead(_,tail)):return tail
        case (Cons(head,more),DistinctHead(absent,tail)):
            return DistinctHead(lambda member:absent(unlink_keeps_member(more,removed,rest,row_address(head),member)),
                unlink_keeps_distinct(more,removed,rest,tail))
