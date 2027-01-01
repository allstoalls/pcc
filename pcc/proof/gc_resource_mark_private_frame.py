"""Keep the actual resource mark traces' non-scratch physical words.

Each applied resource/positive-export mark supplies a source-checked
ending frame to the same origin. Skipped rows supply identity. Frame
composition yields preservation relative to the actual trace input,
not an independently assumed final candidate array or node owner.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Fn,Bool,Pi,suc
from pcc.proof.prelude import Eq,List,Nil,Cons,trans,sym
from pcc.proof.memory import World,Memory,Flags
from pcc.proof.collector_refinement import Layout,Frame,scratch_word,and_left_false,and_false
from pcc.proof.buffer_lease_roster_source import Lease,Row
from pcc.proof.buffer_lease_physical_trace import RosterTrace,NoRows,SkipRow,SkipExternal,ApplyRow,CheckedStep
from pcc.proof.positive_export_admission import AdmissionEvent,Skip,StillDead,Retain,admission_change
from pcc.proof.positive_export_overlay import Overlay,OverlayEnd,OverlaySkip,OverlayDead,OverlayRetain


def roster_frame(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],prior:Frame(k,origin,m))->Frame(k,origin,after):
    match rows,trace:
        case Nil(),NoRows():return prior
        case Cons(row,rest),SkipRow(_,tail):
            return roster_frame(w,k,active,refs,origin,left,rest,m,f,after,g,tail,prior)
        case Cons(Row(address,owner,True,0),rest),SkipExternal(_,tail):
            return roster_frame(w,k,active,refs,origin,left,rest,m,f,after,g,tail,prior)
        case Cons(Row(address,owner,True,0),rest),ApplyRow(middle,mid,_,_,CheckedStep(_,_,_,frame,_,_,_),tail):
            return roster_frame(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail,frame)


def overlay_frame(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,events:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:Overlay[w,k,active,refs,origin,left,array,start,i,n,fuel,m,result,events,f,after,g],
        prior:Frame(k,origin,m))->Frame(k,origin,after):
    match events,trace:
        case Nil(),OverlayEnd(_):return prior
        case Cons(Skip(),rest),OverlaySkip(_,_,tail):
            return overlay_frame(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,result,rest,f,after,g,tail,prior)
        case Cons(StillDead(),rest),OverlayDead(_,_,tail):
            return overlay_frame(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,
                admission_change(StillDead(),result),rest,f,after,g,tail,prior)
        case Cons(Retain(v),rest),OverlayRetain(_,middle,mid,_,_,_,_,CheckedStep(_,_,_,frame,_,_,_),_,tail):
            return overlay_frame(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,middle,
                admission_change(Retain(v),result),rest,mid,after,g,tail,frame)


def relative_frame(k:Layout,origin:Memory,m:Memory,after:Memory,prior:Frame(k,origin,m),final:Frame(k,origin,after))->Frame(k,m,after):
    return lambda b:lambda o:lambda untouched:trans(final(b)(o)(untouched),sym(prior(b)(o)(untouched)))


def raw_frame(k:Layout,m:Memory,after:Memory,frame:Frame(k,m,after),desk:Nat,o:Nat,raw:Eq[k.is_node(desk),False])->Eq[
        after.heap(desk)(o),m.heap(desk)(o)]:
    return frame(desk)(o)(and_left_false(k.is_node(desk),scratch_word(o),raw))


def node_owner_frame(k:Layout,m:Memory,after:Memory,frame:Frame(k,m,after),b:Nat)->Eq[after.heap(b)(0),m.heap(b)(0)]:
    return frame(b)(0)(and_false(k.is_node(b)))
