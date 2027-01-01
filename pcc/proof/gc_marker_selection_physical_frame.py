"""Join the actual marker and selector's metadata-only writes to the heap.

The marker's Judged proof frames all nonscratch words of allocated
blocks. The selector frames everything outside its actual candidate
array. Counted object headers, exact logical allocation identities and
raw registry residents are therefore preserved, under the allocation
bounds and distinct scratch-array witness. This is not a free-standing
post-marker memory equality.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,List,Unit,Inl,Inr,trans,sym,cong
from pcc.proof.memory import Memory,Flags,Out,Count,is_gone
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_refinement import Layout,look,and_false
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_select import Picked
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,ResidentFrame,Next,Stop,step_residents
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.managed_registry_heap import physical_live


def selected_header(k:Layout,m:Memory,batch:Fn[Nat,Bool],graph:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
        rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],base:Fn[Nat,Flags],out:Out[Unit],
        judge:Judged[k,m,batch,graph,counts,held,rooted,finalized,base,out],
        array:Nat,off:Nat,index:Nat,us:List[Nat],selected:Out[Int],
        chosen:Picked[k,judge.after,array,off,index,us,selected],b:Nat,
        allocated:Eq[b<m.next,True],apart:Eq[b==array,False])->Eq[chosen.after.heap(b)(0),m.heap(b)(0)]:
    return trans(chosen.elsewhere(b)(0)(apart),judge.kept_(b)(0)(allocated)(and_false(k.is_node(b))))



def object_frame(h:Heap,m:Memory,nxt:Memory,objects:Fn[Nat,Bool],live:ObjectLive(h,m,objects),array:Nat,
        header:Pi[Nat,lambda b:Fn[Eq[b<m.next,True],Fn[Eq[b==array,False],Eq[nxt.heap(b)(0),m.heap(b)(0)]]]],
        q:Nat,bound:Fn[Eq[objects(q),True],And[Eq[q<m.next,True],Eq[q==array,False]]])->Eq[h.live(q),objects(q) and not is_gone(nxt.heap(q)(0))]:
    match look(objects(q)):
        case Inl(yes):return trans(live(q),sym(cong(lambda c:objects(q) and not is_gone(c),header(q)(bound(yes).left)(bound(yes).right))))
        case Inr(no):return trans(live(q),trans(cong(lambda b:b and not is_gone(m.heap(q)(0)),no),
            sym(cong(lambda b:b and not is_gone(nxt.heap(q)(0)),no))))


def physical_frame(k:Layout,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        batch:Fn[Nat,Bool],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        base:Fn[Nat,Flags],out:Out[Unit],
        judge:Judged[k,r.memory,batch,edges,counts,held,rooted,finalized,base,out],
        array:Nat,off:Nat,index:Nat,us:List[Nat],selected:Out[Int],
        chosen:Picked[k,judge.after,array,off,index,us,selected],
        prior:JointObservation[h,r,edges],cell:CellAgreement(h,r.memory,cells),live:ObjectLive(h,r.memory,objects),
        object_bound:Pi[Nat,lambda q:Fn[Eq[objects(q),True],And[Eq[q<r.memory.next,True],Eq[q==array,False]]]],
        counted_bound:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],And[Eq[q<r.memory.next,True],Eq[q==array,False]]]],
        resident_bound:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],
            And[Eq[r.block_of(r.read(q))<r.memory.next,True],Eq[r.block_of(r.read(q))==array,False]]]],
        cell_bound:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],And[Eq[cells.block(q)<r.memory.next,True],Eq[cells.block(q)==array,False]]]])->And[
            JointObservation[h,Image(chosen.after,r.block_of,r.read),edges],
            And[RegistryHistory[r,Image(chosen.after,r.block_of,r.read)],
                And[CellAgreement(h,chosen.after,cells),ObjectLive(h,chosen.after,objects)]]]:
    header:Pi[Nat,lambda b:Fn[Eq[b<r.memory.next,True],Fn[Eq[b==array,False],Eq[chosen.after.heap(b)(0),r.memory.heap(b)(0)]]]]=lambda b:lambda allocated:lambda apart:selected_header(
        k,r.memory,batch,edges,counts,held,rooted,finalized,base,out,judge,array,off,index,us,selected,chosen,b,allocated,apart)
    words:CountWords(h,chosen.after)=lambda q:lambda yes:trans(header(q)(counted_bound(q)(yes).left)(counted_bound(q)(yes).right),prior.heap.words(q)(yes))
    action=ResidentFrame(chosen.after)
    resident:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[physical_live(chosen.after,r.block_of,r.read(q)),physical_live(r.memory,r.block_of,r.read(q))]]]=lambda q:lambda nz:cong(
        lambda c:not is_gone(c),header(r.block_of(r.read(q)))(resident_bound(q)(nz).left)(resident_bound(q)(nz).right))
    after_cell:CellAgreement(h,chosen.after,cells)=lambda q:lambda yes:Both(cell(q)(yes).left,trans(
        cong(lambda c:not is_gone(c),header(cells.block(q))(cell_bound(q)(yes).left)(cell_bound(q)(yes).right)),cell(q)(yes).right))
    after_live:ObjectLive(h,chosen.after,objects)=lambda q:object_frame(h,r.memory,chosen.after,objects,live,array,header,q,object_bound(q))
    return Both(JointObserved(Observed(prior.heap.good,words,prior.heap.graph),step_residents(r,action,resident,prior.resident)),
        Both(Next(action,resident,Stop()),Both(after_cell,after_live)))
