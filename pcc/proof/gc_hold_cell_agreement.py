"""Carry the completed-cell roster through the actual stopped batch hold.

The source hold pass changes counts and collector metadata, not the
identity or physical presence of any completed cell. Consequently the
same observation can be used at the first released-world callback.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi
from pcc.proof.prelude import Eq,And,Both,List,Maybe,trans
from pcc.proof.memory import World,Flags,Out
from pcc.proof.collection import Edge
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_hold import Answered,raised
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_actual_hold_history import hold_lives
from pcc.proof.gc_collector_hold_history import hold_all
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_hold_physical_registry import hold_registry,hold_storage


def held_cells(w:World,k:Layout,h:Heap,r:Registry,edges:List[Edge],items:List[Maybe[Nat]],cells:CellTable,
        g:Fn[Nat,Flags],code:Int,out:Out[Int],
        answer:Answered[row_ground(w,k,h.live,r.memory),g,raised(h.counts,items),code,out],
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells))->CellAgreement(
            hold_all(h,items),answer.after,cells):
    return lambda q:lambda known:Both(trans(hold_lives(h,items,cells.block(q)),agreement(q)(known).left),
        trans(hold_storage(w,k,h,r.memory,items,g,code,out,answer,prior.heap.words,cells.block,q),
            agreement(q)(known).right))


def observed_hold_cells(w:World,k:Layout,h:Heap,r:Registry,edges:List[Edge],items:List[Maybe[Nat]],cells:CellTable,
        g:Fn[Nat,Flags],code:Int,out:Out[Int],
        answer:Answered[row_ground(w,k,h.live,r.memory),g,raised(h.counts,items),code,out],
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),once:Once(items),
        live:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[h.live(q),True]]],
        fresh:Pi[Nat,lambda q:Eq[h.held(q),False]])->And[
            JointObservation[hold_all(h,items),Image(answer.after,r.block_of,r.read),edges],
            And[CellAgreement(hold_all(h,items),answer.after,cells),
                And[SourceHistory[h,hold_all(h,items)],
                    And[RegistryHistory[r,Image(answer.after,r.block_of,r.read)],
                        Pi[Nat,lambda q:Eq[hold_all(h,items).held(q),listed(q,items)]]]]]]:
    actual=hold_registry(w,k,h,r,edges,items,g,code,out,answer,prior,once,live,fresh)
    return Both(actual.left,Both(held_cells(w,k,h,r,edges,items,cells,g,code,out,answer,prior,agreement),actual.right))
