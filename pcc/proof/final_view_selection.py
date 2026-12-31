"""Same-memory physical final selection and scalar preparation composition."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Int,Fn,Pi,nonneg,suc
from pcc.proof.prelude import Eq,Refl,Tt,Unit,List,Cons,Nil,Maybe,Nothing,Just,trans
from pcc.proof.memory import World,Memory,Ptr,At,Done,Out
from pcc.proof.collector_refinement import Layout,Indexed
from pcc.proof.positive_export_admission import (
    RowRun,Skip,StillDead,BlankRow,GoneRow,MarkedRow,OtherRow,DeadRow,
)
from pcc.proof.view_prepare_frame_source import PrepRow,NoBase,PlainView,StorageView,prepare_one
from pcc.proof.view_prepare_frame import (
    PreparedRow,PreparedRows,NoPreparedRows,NextPreparedRow,row_executes,prepare_nodes,
)
from pcc.proof.final_view_prepare import blank_row,gone_row,marked_row,other_row,selected_row,loop_body,loop_end
from pcc.proof.final_view_prepare_source import prepare_memoryview_row_then,prepare_memoryview_exports_loop1

from pcc.proof.view_prepare_scalar import scalar_view,actual_base,storage_of,scalar_call_equivalent
from pcc.proof.view_prepare_scalar_source import pcc_memoryview_gc_prepare_clear,export_storage
from pcc.proof.prelude import cong

def candidate_view(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,observed_end:Memory,
        row:RowRun[fuel,w,m,array,start,i,result,StillDead(),observed_end])->Nat:
    match row:
        case DeadRow(_,v,_,_,_,_,_,_,_,_,_,_,_):return v

class Selection[k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        picked:Maybe[PrepRow],after:Memory](Data):pass

@dataclass(frozen=True)
class SkipSelection[k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]]](
    Selection[k,w,m,array,start,i,prepare,Nothing(),m]):
    observed:RowRun[0,w,m,array,start,i,nonneg(0),Skip(),m]

@dataclass(frozen=True)
class ChooseSelection[k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        row:PrepRow,after:Memory](Selection[k,w,m,array,start,i,prepare,Just(row),after]):
    observed:RowRun[0,w,m,array,start,i,nonneg(0),StillDead(),m]
    same_view:Eq[candidate_view(0,w,m,array,start,i,nonneg(0),m,observed),scalar_view(row)]
    scalar:PreparedRow[k,m,row,after]
    call:Eq[prepare(m)(At(candidate_view(0,w,m,array,start,i,nonneg(0),m,observed),0)),prepare_one(m,row)]

def skip_runs(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],observed_end:Memory,observed:RowRun[fuel,w,m,array,start,i,result,Skip(),observed_end])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(observed_end)]:
    match observed:
        case BlankRow(word):return blank_row(w,m,array,start,i,prepare,finish,word)
        case GoneRow(node,word,owner):return gone_row(w,m,array,start,i,prepare,finish,node,word,owner)
        case MarkedRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state):
            return marked_row(w,m,array,start,i,prepare,finish,node,v,b1,b2,b3,b4,b5,b6,word,owner,state)
        case OtherRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state,tag_value,tag,other):
            return other_row(w,m,array,start,i,prepare,finish,node,v,b1,b2,b3,b4,b5,b6,word,owner,state,tag_value,tag,other)

def choose_runs(k:Layout,fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],row:PrepRow,after:Memory,observed_end:Memory,
        observed:RowRun[fuel,w,m,array,start,i,result,StillDead(),observed_end],scalar:PreparedRow[k,m,row,after],
        call:Eq[prepare(m)(At(candidate_view(fuel,w,m,array,start,i,result,observed_end,observed),0)),prepare_one(m,row)])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(after)]:
    match observed:
        case DeadRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state,tag,_):
            return selected_row(w,m,array,start,i,prepare,finish,node,v,b1,b2,b3,b4,b5,b6,
                word,owner,state,tag,after,trans(call,row_executes(k,m,row,after,scalar)))

def selection_runs(k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        finish:Fn[Memory,Out[Unit]],picked:Maybe[PrepRow],after:Memory,
        choice:Selection[k,w,m,array,start,i,prepare,picked,after])->Eq[
        prepare_memoryview_row_then(w,m,At(array,start),nonneg(i),prepare,finish),finish(after)]:
    match picked,choice:
        case Nothing(),SkipSelection(observed):return skip_runs(0,w,m,array,start,i,nonneg(0),prepare,finish,m,observed)
        case Just(row),ChooseSelection(observed,_,scalar,call):
            return choose_runs(k,0,w,m,array,start,i,nonneg(0),prepare,finish,row,after,m,observed,scalar,call)

class SelectionTrace[k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        rows:List[PrepRow],after:Memory](Data):pass

@dataclass(frozen=True)
class SelectionEnd[k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,prepare:Fn[Memory,Ptr,Out[Unit]]](
    SelectionTrace[k,w,m,array,start,i,n,suc(fuel),prepare,Nil(),m]):
    past:Eq[nonneg(i)<nonneg(n),False]

@dataclass(frozen=True)
class SelectionSkip[k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        rows:List[PrepRow],after:Memory](SelectionTrace[k,w,m,array,start,i,n,suc(fuel),prepare,rows,after]):
    inside:Eq[nonneg(i)<nonneg(n),True]
    row:Selection[k,w,m,array,start,i,prepare,Nothing(),m]
    tail:SelectionTrace[k,w,m,array,start,suc(i),n,fuel,prepare,rows,after]

@dataclass(frozen=True)
class SelectionChoose[k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        row:PrepRow,rest:List[PrepRow],after:Memory](
    SelectionTrace[k,w,m,array,start,i,n,suc(fuel),prepare,Cons(row,rest),after]):
    inside:Eq[nonneg(i)<nonneg(n),True]
    middle:Memory
    selected:Selection[k,w,m,array,start,i,prepare,Just(row),middle]
    tail:SelectionTrace[k,w,middle,array,start,suc(i),n,fuel,prepare,rest,after]

def trace_executes(k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        rows:List[PrepRow],after:Memory,trace:SelectionTrace[k,w,m,array,start,i,n,fuel,prepare,rows,after])->Eq[
        prepare_memoryview_exports_loop1(fuel,w,m,At(array,start),nonneg(n),nonneg(i),prepare),Done(after,Tt())]:
    match rows,trace:
        case Nil(),SelectionEnd(past):return loop_end(fuel-1,w,m,array,start,i,n,prepare,past)
        case _,SelectionSkip(inside,row,tail):
            f=fuel-1
            return trans(loop_body(f,w,m,array,start,i,n,prepare,inside),
                trans(selection_runs(k,w,m,array,start,i,prepare,
                    lambda next:prepare_memoryview_exports_loop1(f,w,next,At(array,start),nonneg(n),nonneg(i)+nonneg(1),prepare),
                    Nothing(),m,row),
                    trace_executes(k,w,m,array,start,suc(i),n,f,prepare,rows,after,tail)))
        case Cons(row,rest),SelectionChoose(inside,middle,selected,tail):
            f=fuel-1
            return trans(loop_body(f,w,m,array,start,i,n,prepare,inside),
                trans(selection_runs(k,w,m,array,start,i,prepare,
                    lambda next:prepare_memoryview_exports_loop1(f,w,next,At(array,start),nonneg(n),nonneg(i)+nonneg(1),prepare),
                    Just(row),middle,selected),
                    trace_executes(k,w,middle,array,start,suc(i),n,f,prepare,rest,after,tail)))

def trace_scalar_frame(k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,prepare:Fn[Memory,Ptr,Out[Unit]],
        rows:List[PrepRow],after:Memory,trace:SelectionTrace[k,w,m,array,start,i,n,fuel,prepare,rows,after])->PreparedRows[k,m,rows,after]:
    match rows,trace:
        case Nil(),SelectionEnd(_):return NoPreparedRows()
        case _,SelectionSkip(_,_,tail):return trace_scalar_frame(k,w,m,array,start,suc(i),n,fuel-1,prepare,rows,after,tail)
        case Cons(row,rest),SelectionChoose(_,middle,ChooseSelection(_,_,scalar,_),tail):
            return NextPreparedRow(middle,scalar,
                trace_scalar_frame(k,w,middle,array,start,suc(i),n,fuel-1,prepare,rest,after,tail))

def actual_selection_nodes(k:Layout,w:World,index:Indexed[w,k],m:Memory,array:Nat,start:Nat,n:Nat,fuel:Nat,
        prepare:Fn[Memory,Ptr,Out[Unit]],rows:List[PrepRow],after:Memory,
        trace:SelectionTrace[k,w,m,array,start,0,n,fuel,prepare,rows,after])->Pi[Nat,lambda v:Fn[
        Eq[k.tracked(v),True],Eq[after.heap(k.node(v))(16),m.heap(k.node(v))(16)]]]:
    return prepare_nodes(w,k,index,m,rows,after,trace_scalar_frame(k,w,m,array,start,0,n,fuel,prepare,rows,after,trace))


def scalar_call(w:World,epoch:Int,payload:Fn[Memory,Ptr,Out[Ptr]])->Fn[Memory,Ptr,Out[Unit]]:
    return lambda m:lambda view:pcc_memoryview_gc_prepare_clear(w,m,view,epoch,payload)

def actual_choose(k:Layout,w:World,m:Memory,array:Nat,start:Nat,i:Nat,row:PrepRow,after:Memory,
        observed:RowRun[0,w,m,array,start,i,nonneg(0),StillDead(),m],
        same_view:Eq[candidate_view(0,w,m,array,start,i,nonneg(0),m,observed),scalar_view(row)],
        scalar:PreparedRow[k,m,row,after],epoch:Int,held:Eq[epoch<nonneg(0),False],
        payload:Fn[Memory,Ptr,Out[Ptr]],
        resolved:Eq[export_storage(w,m,actual_base(k,m,row,after,scalar),payload),Done(m,storage_of(row))])->Selection[
        k,w,m,array,start,i,scalar_call(w,epoch,payload),Just(row),after]:
    return ChooseSelection(observed,same_view,scalar,trans(
        cong(lambda v:pcc_memoryview_gc_prepare_clear(w,m,At(v,0),epoch,payload),same_view),
        scalar_call_equivalent(k,w,m,row,after,scalar,epoch,held,payload,resolved)))
