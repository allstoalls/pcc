"""Derive the callback entry from a stopped physical hold and source capture.

The same selected row identities survive the actual Answered hold
because neither the array nor node-owner words are touched by it. That
hold gives exact counted credits, and its physical observation feeds
the fresh raw record capture. Ordinary object identities are unchanged
through both operations. The initial heap for a released callback is
now tied to those two source cuts.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,cong,trans,sym
from pcc.proof.memory import Memory,World,Flags,Out,Link,At,Null,Gone,is_gone
from pcc.proof.collection import Edge
from pcc.proof.collector_ground import Ground,Site,Parted,Kept,touched
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadBlank,SpreadGone,SpreadObject,Answered,raised,node_free,index_of,link_now
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_batch import length
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_collector_hold_history import hold_all
from pcc.proof.gc_actual_hold_history import hold_lives
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_hold_cell_agreement import observed_hold_cells
from pcc.proof.gc_hold_physical_registry import hold_storage
from pcc.proof.gc_callback_capture_observed import capture_ready
from pcc.proof.gc_callback_capture_run_observed import Ready


def with_memory(s:Ground,m:Memory)->Ground:
    return Site(s.w,s.k,s.thing,s.spot,m)


def kept_rows(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],m:Memory,array:Nat,start:Nat,i:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,array,start,i,items],kept:Kept[s,g,counts,m],apart:Parted[s],
        desk:Pi[Nat,lambda o:Eq[touched(s,array,o),False]])->Spread[with_memory(s,m),array,start,i,items]:
    match items,rows:
        case Nil(),SpreadEnd():return SpreadEnd()
        case Cons(Nothing(),rest),SpreadBlank(word,more):
            return SpreadBlank(link_now(s,g,counts,m,array,start+i*8,Link(Null()),kept,desk(start+i*8),word),
                kept_rows(s,g,counts,m,array,start,suc(i),rest,more,kept,apart,desk))
        case Cons(Nothing(),rest),SpreadGone(n,word,empty,free,more):
            return SpreadGone(n,link_now(s,g,counts,m,array,start+i*8,Link(At(n,0)),kept,desk(start+i*8),word),
                link_now(s,g,counts,m,n,0,Link(Null()),kept,free,empty),free,
                kept_rows(s,g,counts,m,array,start,suc(i),rest,more,kept,apart,desk))
        case Cons(Just(u),rest),SpreadObject(known,word,owner,more):
            node=s.k.node(u)
            return SpreadObject(known,link_now(s,g,counts,m,array,start+i*8,Link(At(node,0)),kept,desk(start+i*8),word),
                link_now(s,g,counts,m,node,0,Link(At(u,0)),kept,node_free(s,node,apart,index_of(s,apart,u,known)),owner),
                kept_rows(s,g,counts,m,array,start,suc(i),rest,more,kept,apart,desk))


class Entry[s:Ground,h:Heap,r:Registry,m:Memory,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        array:Nat,start:Nat,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class CapturedEntry[s:Ground,h:Heap,r:Registry,m:Memory,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        array:Nat,start:Nat,items:List[Maybe[Nat]]](Entry[s,h,r,m,edges,cells,objects,array,start,items]):
    held:Pi[Nat,lambda q:Eq[hold_all(h,items).held(q),listed(q,items)]]
    holds:SourceHistory[h,hold_all(h,items)]
    registry:RegistryHistory[r,Image(m,r.block_of,r.read)]
    once:Once(items)
    capture:Ready[with_memory(s,m),Image(m,r.block_of,r.read),hold_all(h,items),edges,cells,objects,array,start,items]


def held_capture(w:World,k:Layout,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),live:ObjectLive(h,r.memory,objects),
        array:Nat,start:Nat,items:List[Maybe[Nat]],rows:Spread[row_ground(w,k,h.live,r.memory),array,start,0,items],
        apart:Parted[row_ground(w,k,h.live,r.memory)],desk:Pi[Nat,lambda o:Eq[touched(row_ground(w,k,h.live,r.memory),array,o),False]],
        g:Fn[Nat,Flags],code:Int,out:Out[Int],
        answer:Answered[row_ground(w,k,h.live,r.memory),g,raised(h.counts,items),code,out],once:Once(items),
        listed_live:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[h.live(q),True]]],
        fresh_holds:Pi[Nat,lambda q:Eq[h.held(q),False]],
        array_apart:Eq[array==answer.after.next,False],fresh:Eq[answer.after.heap(answer.after.next)(0),Gone()],
        success:Eq[w.room(answer.after.next),True],positive:Eq[0<length(items),True],bounded:Eq[length(items)<=576460752303423487,True],
        cell_apart:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],Eq[cells.block(q)==answer.after.next,False]]],
        roster:Eq[objects(answer.after.next),False])->Entry[row_ground(w,k,h.live,r.memory),h,r,answer.after,edges,cells,objects,array,start,items]:
    s=row_ground(w,k,h.live,r.memory)
    held=observed_hold_cells(w,k,h,r,edges,items,cells,g,code,out,answer,prior,agreement,once,listed_live,fresh_holds)
    observed: ObjectLive(hold_all(h,items),answer.after,objects)=lambda q:trans(
        hold_lives(h,items,q),trans(live(q),sym(cong(lambda v:objects(q) and v,
            hold_storage(w,k,h,r.memory,items,g,code,out,answer,prior.heap.words,lambda x:x,q)))))
    copies=kept_rows(s,g,raised(h.counts,items),answer.after,array,start,0,items,rows,answer.kept,apart,desk)
    capture=capture_ready(with_memory(s,answer.after),Image(answer.after,r.block_of,r.read),hold_all(h,items),edges,cells,objects,
        held.left,held.right.left,observed,Refl(),array,start,items,copies,array_apart,fresh,success,positive,bounded,
        cell_apart,roster)
    return CapturedEntry(held.right.right.right.right,held.right.right.left,held.right.right.right.left,once,capture)
