"""Whole-view selection through the real source entry, not only its loop."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List
from pcc.proof.memory import World,Memory,Ptr,At,Global,State,Link
from pcc.proof.collector_refinement import Layout,no_flags,reads_flags,reads_ptr
from pcc.proof.collector_select import Picked,Pick
from pcc.proof.collector_disposal_source import collect_select,collect_select_loop2


def whole_selection_entry(w:World,k:Layout,m:Memory,array:Nat,cap:Nat,p:Ptr,fuel:Nat,us:List[Nat],
        active:Eq[m.globals(0),State(no_flags())],head:Eq[m.globals(6),Link(p)],
        loop:Picked[k,m,array,0,0,us,collect_select_loop2(fuel,w,m,At(array,0),nonneg(0),p)])->Picked[
            k,m,array,0,0,us,collect_select(fuel,w,m,nonneg(cap),At(array,0))]:
    match loop:
        case Pick(after,ended,row,low,elsewhere,names,next):
            return Pick(after,rewrite(reads_flags(m,Global(0),0,no_flags(),active),
                rewrite(reads_ptr(m,Global(6),0,p,head),rewrite(ended,Refl()))),
                row,low,elsewhere,names,next)
