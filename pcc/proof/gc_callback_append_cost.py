"""Exact source memory operation count for a completed append run.

Each row reads state once. A dropped row additionally reads its
captured object and writes one survivor slot. This counts these
source operations, not allocator cycles or wall-clock duration;
the final raw free is separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,linear,suc
from pcc.proof.prelude import Eq,Refl,And,Both,List,Maybe,Cons,Nil,Nothing,Just
from pcc.proof.memory import Memory
from pcc.proof.collector_batch import length
from pcc.proof.collector_finish import size_of
from pcc.proof.gc_callback_append_run import Run,End,Skip,Copy,copied,pushed,survivor_size


def operations(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final])->Nat:
    match items,run:
        case Nil(),End():return 0
        case Cons(Nothing(),rest),Skip(_,_,_,_,tail):
            return 1+operations(m,b,count,suc(i),bag,index,rest,end,final,tail)
        case Cons(Just(q),rest),Copy(_,_,_,_,tail):
            return 3+operations(pushed(m,bag,index,q),b,count,suc(i),bag,suc(index),rest,end,final,tail)


def exact_ops(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final])->Eq[
            operations(m,b,count,i,bag,index,items,end,final,run),length(items)+2*size_of(copied(items))]:
    match items,run:
        case Nil(),End():return Refl()
        case Cons(Nothing(),rest),Skip(_,_,_,_,tail):
            return linear(exact_ops(m,b,count,suc(i),bag,index,rest,end,final,tail))
        case Cons(Just(q),rest),Copy(_,_,_,_,tail):
            return linear(exact_ops(pushed(m,bag,index,q),b,count,suc(i),bag,suc(index),rest,end,final,tail))


def copies_fit(items:List[Maybe[Nat]])->Eq[size_of(copied(items))<=length(items),True]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return linear(copies_fit(rest))
        case Cons(Just(_),rest):return linear(copies_fit(rest))


def complete_append_cost(m:Memory,b:Nat,count:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,0,bag,index,items,end,final])->And[
            Eq[operations(m,b,count,0,bag,index,items,end,final,run)<=3*count,True],
            Eq[operations(m,b,count,0,bag,index,items,end,final,run),count+2*size_of(copied(items))]]:
    exact=exact_ops(m,b,count,0,bag,index,items,end,final,run)
    rows=survivor_size(m,b,count,0,bag,index,items,end,final,run)
    return Both(linear(exact,rows.right,copies_fit(items)),linear(exact,rows.right))
