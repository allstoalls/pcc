"""The exact heap verdict produces the physical candidate array.

The successful actual marker's memory image retains the newly allocated
raw array. Running the source selection loop produces exactly the
candidate sequence already used to regroup its graph. The row's
uniqueness and exact unmarked membership come from that same marker.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,suc
from pcc.proof.prelude import Eq,List,Unit,Maybe,Refl
from pcc.proof.memory import Flags,World,Memory,Out,Ptr,At
from pcc.proof.collection import Edge
from pcc.proof.collector_refinement import Layout,Indexed
from pcc.proof.collector_walk import Line
from pcc.proof.collector_select import Picked,picked
from pcc.proof.collector_batch import Whole,length
from pcc.proof.collector_selection import tests
from pcc.proof.collector_disposal_source import collect_select_loop2
from pcc.proof.materialized_census import View,as_batch
from pcc.proof.gc_fresh_exact_disposal import ExactCensus
from pcc.proof.gc_candidate_before_mark import allocated,ClearBeyond,selected_after_actual_mark


def exact_physical_candidate(w:World,k:Layout,early:Memory,cap:Nat,v:View,p:Ptr,
        refs:Fn[Nat,List[Nat]],ext:List[Edge],total:Fn[Nat,Nat],roots:Fn[Nat,Bool],out:Out[Unit],
        proof:ExactCensus[k,allocated(early,cap),v,refs,ext,total,roots,out],
        spare:Nat,index:Indexed[w,k],line:Line[w,k,early,refs,total,p,as_batch(v.items)],
        clear:ClearBeyond(early),nonnode:Eq[k.is_node(early.next),False],
        fits:Eq[length(as_batch(v.items))<=cap,True])->Picked[
        k,proof.original.after,early.next,0,0,picked(tests(Whole()),proof.original.g,total,as_batch(v.items)),
        collect_select_loop2(spare+suc(length(as_batch(v.items))),w,proof.original.after,At(early.next,0),nonneg(0),p)]:
    return selected_after_actual_mark(w,k,early,cap,proof.original.after,proof.original.g,refs,total,p,
        as_batch(v.items),spare,index,line,clear,nonnode,proof.original.kept_,proof.original.states,proof.original.names,fits)
