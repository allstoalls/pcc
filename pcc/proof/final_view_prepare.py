"""Real conditional final preparation control flow and physical row selection."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,Tt,Unit
from pcc.proof.memory import World,Memory,Ptr,Flags,Bits,At,Link,Null,Count,State,Done,Out
from pcc.proof.collector_refinement import reads_ptr,reads_count,reads_flags,step
from pcc.proof.positive_export_admission_source import retain_exported_views
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates
from pcc.proof.final_view_prepare_source import (
    prepare_memoryview_exports,prepare_memoryview_exports_loop1,prepare_memoryview_row,
    prepare_memoryview_row_then,
)

def no_candidates(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,n:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],middle:Memory,
        admission:Eq[retain_exported_views(fuel,w,m,At(array,start),nonneg(n)),Done(middle,nonneg(0))])->Eq[
        prepare_memoryview_exports(fuel,w,m,At(array,start),nonneg(n),prepare),Done(middle,Tt())]:
    return step(admission,Refl())

def dead_candidates(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,n:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        middle:Memory,after:Memory,
        admission:Eq[retain_exported_views(fuel,w,m,At(array,start),nonneg(n)),Done(middle,nonneg(1))],
        selected:Eq[prepare_memoryview_exports_loop1(fuel,w,middle,At(array,start),nonneg(n),nonneg(0),prepare),
            Done(after,Tt())])->Eq[prepare_memoryview_exports(fuel,w,m,At(array,start),nonneg(n),prepare),Done(after,Tt())]:
    return rewrite(admission,rewrite(selected,Refl()))

def retained_candidates(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,n:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        middle:Memory,rearmed:Memory,after:Memory,
        admission:Eq[retain_exported_views(fuel,w,m,At(array,start),nonneg(n)),Done(middle,nonneg(0)-nonneg(1))],
        rearm:Eq[rearm_raw_weak_candidates(fuel,w,middle,At(array,start),nonneg(n)),Done(rearmed,Tt())],
        selected:Eq[prepare_memoryview_exports_loop1(fuel,w,rearmed,At(array,start),nonneg(n),nonneg(0),prepare),
            Done(after,Tt())])->Eq[prepare_memoryview_exports(fuel,w,m,At(array,start),nonneg(n),prepare),Done(after,Tt())]:
    return rewrite(admission,rewrite(rearm,rewrite(selected,Refl())))

def blank_row(w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],word:Eq[m.heap(array)(start+i*8),Link(Null())])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(m)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,Null(),word),Refl())

def gone_row(w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],node:Nat,word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],
        owner:Eq[m.heap(node)(0),Link(Null())])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(m)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,Null(),owner),Refl()))

def marked_row(w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],node:Nat,v:Nat,b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(True,b1,b2,b3,b4,b5,b6))])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(m)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_flags(m,At(node,0),16,Bits(True,b1,b2,b3,b4,b5,b6),state),Refl())))

def other_row(w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],node:Nat,v:Nat,b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],
        tag_value:Int,tag:Eq[m.heap(v)(8),Count(tag_value)],other:Eq[tag_value==nonneg(19),False])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(m)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_flags(m,At(node,0),16,Bits(False,b1,b2,b3,b4,b5,b6),state),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_count(m,At(v,0),8,tag_value,tag),rewrite(other,Refl()))))))

def selected_row(w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],node:Nat,v:Nat,b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],tag:Eq[m.heap(v)(8),Count(nonneg(19))],
        after:Memory,called:Eq[prepare(m)(At(v,0)),Done(after,Tt())])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(after)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_flags(m,At(node,0),16,Bits(False,b1,b2,b3,b4,b5,b6),state),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_count(m,At(v,0),8,nonneg(19),tag),rewrite(called,Refl()))))))

def loop_body(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        inside:Eq[nonneg(i)<nonneg(n),True])->Eq[
        prepare_memoryview_exports_loop1(suc(fuel),w,m,At(array,start),nonneg(n),nonneg(i),prepare),
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,
            lambda next:prepare_memoryview_exports_loop1(fuel,w,next,At(array,start),nonneg(n),nonneg(i)+nonneg(1),prepare))]:
    return rewrite(inside,Refl())

def loop_end(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        end:Eq[nonneg(i)<nonneg(n),False])->Eq[
        prepare_memoryview_exports_loop1(suc(fuel),w,m,At(array,start),nonneg(n),nonneg(i),prepare),Done(m,Tt())]:
    return rewrite(end,Refl())
