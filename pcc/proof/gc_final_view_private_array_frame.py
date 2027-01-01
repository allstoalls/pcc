"""Actual scalar view preparation preserves the private GC record array.

Unlike the existing node-only frame, this covers the raw candidate array
at every offset (including 32 and 40). The actual selected view and
resolved native payload must be disjoint from that raw allocation.
This is a geometry witness for the same source-selected row, not a
separately supplied post-prepare candidate array.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Data,Bool
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,trans
from pcc.proof.memory import Memory,World,Ptr,Out,Link,Null,At,Count,put
from pcc.proof.runtime import nonneg
from pcc.proof.prelude import Unit
from pcc.proof.collector_refinement import Layout,poked_other
from pcc.proof.view_prepare_frame_source import PrepRow,NoBase,PlainView,StorageView
from pcc.proof.view_prepare_frame import (
    PreparedRow,PreparedRows,NoPreparedRows,NextPreparedRow,EmptyBase,PlainPrepared,StoragePrepared,
)
from pcc.proof.final_view_selection import SelectionTrace,trace_scalar_frame


class Outside[desk:Nat,row:PrepRow](Data):pass


@dataclass(frozen=True)
class NoWrite[desk:Nat,v:Nat](Outside[desk,NoBase(v)]):pass


@dataclass(frozen=True)
class PlainAway[desk:Nat,v:Nat](Outside[desk,PlainView(v)]):
    view:Eq[desk==v,False]


@dataclass(frozen=True)
class StorageAway[desk:Nat,v:Nat,s:Nat,p:Nat](Outside[desk,StorageView(v,s,p)]):
    view:Eq[desk==v,False]
    storage:Eq[desk==s,False]


class AllOutside[desk:Nat,rows:List[PrepRow]](Data):pass


@dataclass(frozen=True)
class OutsideEnd[desk:Nat](AllOutside[desk,Nil()]):pass


@dataclass(frozen=True)
class OutsideNext[desk:Nat,row:PrepRow,rest:List[PrepRow]](AllOutside[desk,Cons(row,rest)]):
    one:Outside[desk,row]
    tail:AllOutside[desk,rest]


def row_array_frame(k:Layout,m:Memory,row:PrepRow,after:Memory,witness:PreparedRow[k,m,row,after],
        desk:Nat,o:Nat,separate:Outside[desk,row])->Eq[after.heap(desk)(o),m.heap(desk)(o)]:
    match row,witness,separate:
        case NoBase(_),EmptyBase(_,_),NoWrite():return Refl()
        case PlainView(v),PlainPrepared(_,_,_,_,_,_,_),PlainAway(view):
            return poked_other(m,v,32,Link(Null()),desk,o,view)
        case StorageView(v,s,p),StoragePrepared(_,_,_,_,_,_,_,_,_,_),StorageAway(view,storage):
            return trans(poked_other(put(m,At(s,0),40,Count(nonneg(p))),v,32,Link(Null()),desk,o,view),
                         poked_other(m,s,40,Count(nonneg(p)),desk,o,storage))


def rows_array_frame(k:Layout,m:Memory,rows:List[PrepRow],after:Memory,witness:PreparedRows[k,m,rows,after],
        desk:Nat,o:Nat,separate:AllOutside[desk,rows])->Eq[after.heap(desk)(o),m.heap(desk)(o)]:
    match rows,witness,separate:
        case Nil(),NoPreparedRows(),OutsideEnd():return Refl()
        case Cons(row,rest),NextPreparedRow(middle,one,tail),OutsideNext(apart,more):
            return trans(rows_array_frame(k,middle,rest,after,tail,desk,o,more),
                         row_array_frame(k,m,row,middle,one,desk,o,apart))


def actual_selection_array(k:Layout,w:World,m:Memory,array:Nat,start:Nat,n:Nat,fuel:Nat,
        prepare:Fn[Memory,Ptr,Out[Unit]],rows:List[PrepRow],after:Memory,
        trace:SelectionTrace[k,w,m,array,start,0,n,fuel,prepare,rows,after],
        separate:AllOutside[array,rows],o:Nat)->Eq[after.heap(array)(o),m.heap(array)(o)]:
    return rows_array_frame(k,m,rows,after,trace_scalar_frame(k,w,m,array,start,0,n,fuel,prepare,rows,after,trace),array,o,separate)
