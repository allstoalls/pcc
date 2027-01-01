"""The observed hold pass advances the same physical heap and raw registry.

For the actual row ground there are no cleared slots. A live object keeps
a Count header and every nonobject header is untouched. Thus no raw
registry resident disappears during hold acquisition. The selected
counted credits and exact hold roster are derived from the actual
Answered result, not separately assumed.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,List,Maybe,Nil,Cons,Nothing,Just,Inl,Inr,cong,trans,sym
from pcc.proof.memory import Memory,World,Flags,Out,Count,is_gone
from pcc.proof.collection import Edge,inside
from pcc.proof.collector_refinement import Layout,look,and_false,and_left_false,both_false
from pcc.proof.collector_ground import touched
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_hold import Answered,raised
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.heap_safety import Heap,Hold,perform
from pcc.proof.gc_actual_hold_history import actual_hold_history
from pcc.proof.gc_collector_hold_history import hold_all
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Next,Stop,HeaderFrame,step_residents
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.managed_registry_heap import physical_live


def hold_edges(h:Heap,items:List[Maybe[Nat]])->Eq[hold_all(h,items).edges,h.edges]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return hold_edges(h,rest)
        case Cons(Just(v),rest):return hold_edges(perform(h,Hold(v)),rest)


def header_untouched(w:World,k:Layout,h:Heap,m:Memory,v:Nat,no:Eq[h.live(v),False])->Eq[
        touched(row_ground(w,k,h.live,m),v,0),False]:
    return both_false(k.is_node(v) and False,(h.live(v) and True) or False,and_false(k.is_node(v)),
        both_false(h.live(v) and True,False,and_left_false(h.live(v),True,no),Refl()))


def hold_storage(w:World,k:Layout,h:Heap,m:Memory,items:List[Maybe[Nat]],g:Fn[Nat,Flags],code:Int,out:Out[Int],
        answer:Answered[row_ground(w,k,h.live,m),g,raised(h.counts,items),code,out],
        words:CountWords(h,m),keys:Fn[Nat,Nat],key:Nat)->Eq[
            physical_live(answer.after,keys,key),physical_live(m,keys,key)]:
    v=keys(key)
    match look(h.live(v)):
        case Inl(yes):
            return trans(cong(lambda c:not is_gone(c),answer.kept.counted(v)(yes)),
                sym(cong(lambda c:not is_gone(c),words(v)(yes))))
        case Inr(no):
            return cong(lambda c:not is_gone(c),answer.kept.same(v)(0)(header_untouched(w,k,h,m,v,no)))


def hold_registry(w:World,k:Layout,h:Heap,r:Registry,edges:List[Edge],items:List[Maybe[Nat]],
        g:Fn[Nat,Flags],code:Int,out:Out[Int],
        answer:Answered[row_ground(w,k,h.live,r.memory),g,raised(h.counts,items),code,out],
        prior:JointObservation[h,r,edges],once:Once(items),
        live:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[h.live(q),True]]],
        fresh:Pi[Nat,lambda q:Eq[h.held(q),False]])->And[
            JointObservation[hold_all(h,items),Image(answer.after,r.block_of,r.read),edges],
            And[SourceHistory[h,hold_all(h,items)],
                And[RegistryHistory[r,Image(answer.after,r.block_of,r.read)],
                    Pi[Nat,lambda q:Eq[hold_all(h,items).held(q),listed(q,items)]]]]]:
    actual=actual_hold_history(row_ground(w,k,h.live,r.memory),h,g,items,code,out,answer,
        prior.heap.good,once,live,fresh,lambda q:Refl())
    action=HeaderFrame(answer.after)
    frame:Pi[Nat,lambda key:Eq[physical_live(answer.after,r.block_of,key),
        physical_live(r.memory,r.block_of,key)]]=lambda key:hold_storage(w,k,h,r.memory,items,g,code,out,answer,prior.heap.words,r.block_of,key)
    graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[inside(batch,edges,q),inside(batch,hold_all(h,items).edges,q)]]]=lambda batch:lambda q:trans(
        prior.heap.graph(batch)(q),cong(lambda es:inside(batch,es,q),sym(hold_edges(h,items))))
    observed:JointObservation[hold_all(h,items),Image(answer.after,r.block_of,r.read),edges]=JointObserved(
        Observed(actual.right.left,actual.right.right.left,graph),step_residents(r,action,frame,prior.resident))
    return Both(observed,Both(actual.left,Both(Next(action,frame,Stop()),actual.right.right.right)))
