"""Physical rows of the conservative final positive-export admission pass."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,rewrite,linear,suc
from pcc.proof.prelude import Eq,Refl,Tt,Unit
from pcc.proof.memory import World,Memory,Flags,Bits,At,Link,Null,Count,State,Done,Out,load_number,as_count
from pcc.proof.collector_refinement import reads_ptr,reads_count,reads_flags,step
from pcc.proof.collector_source import pcc_gc_cycle_mark_reachable
from pcc.proof.positive_export_admission_source import retain_exported_row,retain_exported_row_then,retain_exported_views_loop1,pcc_memoryview_gc_has_exports

def blank_row(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,finish:Fn[Memory,Int,Out[Int]],
        word:Eq[m.heap(array)(start+i*8),Link(Null())])->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),finish),finish(m)(result)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,Null(),word),Refl())

def gone_row(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,finish:Fn[Memory,Int,Out[Int]],node:Nat,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],
        owner:Eq[m.heap(node)(0),Link(Null())])->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),finish),finish(m)(result)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,Null(),owner),Refl()))

def marked_row(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,finish:Fn[Memory,Int,Out[Int]],node:Nat,v:Nat,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],
        owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(True,b1,b2,b3,b4,b5,b6))])->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),finish),finish(m)(result)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_flags(m,At(node,0),16,Bits(True,b1,b2,b3,b4,b5,b6),state),Refl())))

def exports_zero(w:World,m:Memory,v:Nat,word:Eq[m.heap(v)(72),Count(nonneg(0))])->Eq[
        pcc_memoryview_gc_has_exports(w,m,At(v,0)),Done(m,nonneg(0))]:
    return step(reads_count(m,At(v,0),72,nonneg(0),word),Refl())

def exports_positive(w:World,m:Memory,v:Nat,prior:Nat,word:Eq[m.heap(v)(72),Count(nonneg(prior+1))])->Eq[
        pcc_memoryview_gc_has_exports(w,m,At(v,0)),Done(m,nonneg(1))]:
    return step(reads_count(m,At(v,0),72,nonneg(prior+1),word),Refl())

def retained_view_row(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,finish:Fn[Memory,Int,Out[Int]],node:Nat,v:Nat,prior:Nat,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],
        owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],
        tag:Eq[m.heap(v)(8),Count(nonneg(19))],
        exports:Eq[m.heap(v)(72),Count(nonneg(prior+1))],ending:Memory,
        marked:Eq[pcc_gc_cycle_mark_reachable(fuel,w,m,At(v,0)),Done(ending,Tt())])->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),finish),finish(ending)(nonneg(0)-nonneg(1))]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_flags(m,At(node,0),16,Bits(False,b1,b2,b3,b4,b5,b6),state),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_count(m,At(v,0),8,nonneg(19),tag),
        rewrite(exports_positive(w,m,v,prior,exports),rewrite(marked,Refl())))))))

def no_exports_result(result:Int)->Int:
    return nonneg(1) if result==nonneg(0) else result

def non_view_row(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,finish:Fn[Memory,Int,Out[Int]],node:Nat,v:Nat,tag_value:Int,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],
        owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],
        tag:Eq[m.heap(v)(8),Count(tag_value)],not_view:Eq[tag_value==nonneg(19),False])->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),finish),finish(m)(result)]:
    return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_flags(m,At(node,0),16,Bits(False,b1,b2,b3,b4,b5,b6),state),
        rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
        rewrite(reads_count(m,At(v,0),8,tag_value,tag),
        rewrite(not_view,Refl()))))))

def dead_view_row(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,finish:Fn[Memory,Int,Out[Int]],node:Nat,v:Nat,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],
        owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],
        tag:Eq[m.heap(v)(8),Count(nonneg(19))],
        exports:Eq[m.heap(v)(72),Count(nonneg(0))])->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),finish),finish(m)(no_exports_result(result))]:
    match result:
        case nonneg(0):
            return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
                rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
                rewrite(reads_flags(m,At(node,0),16,Bits(False,b1,b2,b3,b4,b5,b6),state),
                rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
                rewrite(reads_count(m,At(v,0),8,nonneg(19),tag),
                rewrite(exports_zero(w,m,v,exports),Refl()))))))
        case nonneg(_):
            return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
                rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
                rewrite(reads_flags(m,At(node,0),16,Bits(False,b1,b2,b3,b4,b5,b6),state),
                rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
                rewrite(reads_count(m,At(v,0),8,nonneg(19),tag),
                rewrite(exports_zero(w,m,v,exports),Refl()))))))
        case _:
            return rewrite(reads_ptr(m,At(array,start+i*8),0,At(node,0),word),
                rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
                rewrite(reads_flags(m,At(node,0),16,Bits(False,b1,b2,b3,b4,b5,b6),state),
                rewrite(reads_ptr(m,At(node,0),0,At(v,0),owner),
                rewrite(reads_count(m,At(v,0),8,nonneg(19),tag),
                rewrite(exports_zero(w,m,v,exports),Refl()))))))


def row_default_continuation(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int)->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),lambda next:lambda r:Done(next,r)),
        retain_exported_row(fuel,w,m,At(array,start),result,nonneg(i))]:
    return Refl()

def loop_body(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,result:Int,
        inside:Eq[nonneg(i)<nonneg(n),True])->Eq[
        retain_exported_views_loop1(suc(fuel),w,m,At(array,start),nonneg(n),result,nonneg(i)),
        retain_exported_row_then(suc(fuel),w,m,At(array,start),result,nonneg(i),
            lambda next:lambda r:retain_exported_views_loop1(fuel,w,next,At(array,start),nonneg(n),r,nonneg(i)+nonneg(1)))]:
    return rewrite(inside,Refl())

def ended_loop(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,n:Nat,result:Int,
        past:Eq[nonneg(i)<nonneg(n),False])->Eq[
        retain_exported_views_loop1(suc(fuel),w,m,At(array,start),nonneg(n),result,nonneg(i)),Done(m,result)]:
    return rewrite(past,Refl())

from dataclasses import dataclass
from pcc.proof.runtime import Data,Pi
from pcc.proof.prelude import List,Cons,Nil,trans
from pcc.proof.positive_export_admission_source import retain_exported_views

class AdmissionEvent(Data):pass
@dataclass(frozen=True)
class Skip(AdmissionEvent):pass
@dataclass(frozen=True)
class StillDead(AdmissionEvent):pass
@dataclass(frozen=True)
class Retain(AdmissionEvent):
    view:Nat

def admission_change(event:AdmissionEvent,result:Int)->Int:
    match event:
        case Skip():return result
        case StillDead():return no_exports_result(result)
        case Retain(_):return nonneg(0)-nonneg(1)

def admission_fold(events:List[AdmissionEvent],result:Int)->Int:
    match events:
        case Nil():return result
        case Cons(event,rest):return admission_fold(rest,admission_change(event,result))

# Each physical row witness must work for the ACTUAL loop continuation.
# It cannot return a disconnected output from the source row.
class RowRun[fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,event:AdmissionEvent,after:Memory](Data):pass
@dataclass(frozen=True)
class BlankRow[fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int](
    RowRun[fuel,w,m,array,start,i,result,Skip(),m]):
    word:Eq[m.heap(array)(start+i*8),Link(Null())]

@dataclass(frozen=True)
class GoneRow[fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int](
    RowRun[fuel,w,m,array,start,i,result,Skip(),m]):
    node:Nat
    word:Eq[m.heap(array)(start+i*8),Link(At(node,0))]
    owner:Eq[m.heap(node)(0),Link(Null())]

@dataclass(frozen=True)
class MarkedRow[fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int](
    RowRun[fuel,w,m,array,start,i,result,Skip(),m]):
    node:Nat
    v:Nat
    b1:Bool
    b2:Bool
    b3:Bool
    b4:Bool
    b5:Bool
    b6:Bool
    word:Eq[m.heap(array)(start+i*8),Link(At(node,0))]
    owner:Eq[m.heap(node)(0),Link(At(v,0))]
    state:Eq[m.heap(node)(16),State(Bits(True,b1,b2,b3,b4,b5,b6))]

@dataclass(frozen=True)
class OtherRow[fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int](
    RowRun[fuel,w,m,array,start,i,result,Skip(),m]):
    node:Nat
    v:Nat
    b1:Bool
    b2:Bool
    b3:Bool
    b4:Bool
    b5:Bool
    b6:Bool
    word:Eq[m.heap(array)(start+i*8),Link(At(node,0))]
    owner:Eq[m.heap(node)(0),Link(At(v,0))]
    state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))]
    tag_value:Int
    tag:Eq[m.heap(v)(8),Count(tag_value)]
    not_view:Eq[tag_value==nonneg(19),False]

@dataclass(frozen=True)
class DeadRow[fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int](
    RowRun[fuel,w,m,array,start,i,result,StillDead(),m]):
    node:Nat
    v:Nat
    b1:Bool
    b2:Bool
    b3:Bool
    b4:Bool
    b5:Bool
    b6:Bool
    word:Eq[m.heap(array)(start+i*8),Link(At(node,0))]
    owner:Eq[m.heap(node)(0),Link(At(v,0))]
    state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))]
    tag:Eq[m.heap(v)(8),Count(nonneg(19))]
    exports:Eq[m.heap(v)(72),Count(nonneg(0))]

@dataclass(frozen=True)
class RetainedRow[fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,v:Nat,after:Memory](
    RowRun[fuel,w,m,array,start,i,result,Retain(v),after]):
    node:Nat
    b1:Bool
    b2:Bool
    b3:Bool
    b4:Bool
    b5:Bool
    b6:Bool
    word:Eq[m.heap(array)(start+i*8),Link(At(node,0))]
    owner:Eq[m.heap(node)(0),Link(At(v,0))]
    state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))]
    prior:Nat
    tag:Eq[m.heap(v)(8),Count(nonneg(19))]
    exports:Eq[m.heap(v)(72),Count(nonneg(prior+1))]
    marked:Eq[pcc_gc_cycle_mark_reachable(fuel,w,m,At(v,0)),Done(after,Tt())]

def row_runs(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,event:AdmissionEvent,after:Memory,
        row:RowRun[fuel,w,m,array,start,i,result,event,after],finish:Fn[Memory,Int,Out[Int]])->Eq[
        retain_exported_row_then(fuel,w,m,At(array,start),result,nonneg(i),finish),
        finish(after)(admission_change(event,result))]:
    match event,row:
        case Skip(),BlankRow(word):
            return blank_row(fuel,w,m,array,start,i,result,finish,word)
        case Skip(),GoneRow(node,word,owner):
            return gone_row(fuel,w,m,array,start,i,result,finish,node,word,owner)
        case Skip(),MarkedRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state):
            return marked_row(fuel,w,m,array,start,i,result,finish,node,v,b1,b2,b3,b4,b5,b6,word,owner,state)
        case Skip(),OtherRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state,tag_value,tag,not_view):
            return non_view_row(fuel,w,m,array,start,i,result,finish,node,v,tag_value,b1,b2,b3,b4,b5,b6,
                word,owner,state,tag,not_view)
        case StillDead(),DeadRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state,tag,exports):
            return dead_view_row(fuel,w,m,array,start,i,result,finish,node,v,b1,b2,b3,b4,b5,b6,
                word,owner,state,tag,exports)
        case Retain(v),RetainedRow(node,b1,b2,b3,b4,b5,b6,word,owner,state,prior,tag,exports,marked):
            return retained_view_row(fuel,w,m,array,start,i,result,finish,node,v,prior,b1,b2,b3,b4,b5,b6,
                word,owner,state,tag,exports,after,marked)

def blank_observed(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,
        word:Eq[m.heap(array)(start+i*8),Link(Null())])->RowRun[fuel,w,m,array,start,i,result,Skip(),m]:
    return BlankRow(word)

def dead_observed(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,node:Nat,v:Nat,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],
        tag:Eq[m.heap(v)(8),Count(nonneg(19))],exports:Eq[m.heap(v)(72),Count(nonneg(0))])->RowRun[
        fuel,w,m,array,start,i,result,StillDead(),m]:
    return DeadRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state,tag,exports)

def retained_observed(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,node:Nat,v:Nat,prior:Nat,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],
        tag:Eq[m.heap(v)(8),Count(nonneg(19))],exports:Eq[m.heap(v)(72),Count(nonneg(prior+1))],ending:Memory,
        marked:Eq[pcc_gc_cycle_mark_reachable(fuel,w,m,At(v,0)),Done(ending,Tt())])->RowRun[
        fuel,w,m,array,start,i,result,Retain(v),ending]:
    return RetainedRow(node,b1,b2,b3,b4,b5,b6,word,owner,state,prior,tag,exports,marked)

class AdmissionTrace[w:World,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,
        events:List[AdmissionEvent],after:Memory](Data):pass
@dataclass(frozen=True)
class AdmissionEnd[w:World,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int](
    AdmissionTrace[w,array,start,i,n,suc(fuel),m,result,Nil(),m]):
    past:Eq[nonneg(i)<nonneg(n),False]
@dataclass(frozen=True)
class AdmissionNext[w:World,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,event:AdmissionEvent,
        rest:List[AdmissionEvent],after:Memory](
    AdmissionTrace[w,array,start,i,n,suc(fuel),m,result,Cons(event,rest),after]):
    inside:Eq[nonneg(i)<nonneg(n),True]
    middle:Memory
    row:RowRun[suc(fuel),w,m,array,start,i,result,event,middle]
    tail:AdmissionTrace[w,array,start,suc(i),n,fuel,middle,admission_change(event,result),rest,after]

def trace_runs(w:World,array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,events:List[AdmissionEvent],
        after:Memory,trace:AdmissionTrace[w,array,start,i,n,fuel,m,result,events,after])->Eq[
        retain_exported_views_loop1(fuel,w,m,At(array,start),nonneg(n),result,nonneg(i)),
        Done(after,admission_fold(events,result))]:
    match events,trace:
        case Nil(),AdmissionEnd(past):return ended_loop(fuel-1,w,m,array,start,i,n,result,past)
        case Cons(event,rest),AdmissionNext(inside,middle,row,tail):
            f=fuel-1
            return trans(loop_body(f,w,m,array,start,i,n,result,inside),
                trans(row_runs(suc(f),w,m,array,start,i,result,event,middle,row,lambda next:lambda r:retain_exported_views_loop1(f,w,next,At(array,start),
                    nonneg(n),r,nonneg(i)+nonneg(1))),
                    trace_runs(w,array,start,suc(i),n,f,middle,admission_change(event,result),rest,after,tail)))

def actual_admission(w:World,array:Nat,start:Nat,n:Nat,fuel:Nat,m:Memory,events:List[AdmissionEvent],
        after:Memory,trace:AdmissionTrace[w,array,start,0,n,fuel,m,nonneg(0),events,after])->Eq[
        retain_exported_views(fuel,w,m,At(array,start),nonneg(n)),Done(after,admission_fold(events,nonneg(0)))]:
    return step(trace_runs(w,array,start,0,n,fuel,m,nonneg(0),events,after,trace),Refl())

def gone_observed(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,node:Nat,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],
        owner:Eq[m.heap(node)(0),Link(Null())])->RowRun[fuel,w,m,array,start,i,result,Skip(),m]:
    return GoneRow(node,word,owner)

def marked_observed(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,node:Nat,v:Nat,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(True,b1,b2,b3,b4,b5,b6))])->RowRun[
        fuel,w,m,array,start,i,result,Skip(),m]:
    return MarkedRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state)

def non_view_observed(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,node:Nat,v:Nat,tag_value:Int,
        b1:Bool,b2:Bool,b3:Bool,b4:Bool,b5:Bool,b6:Bool,
        word:Eq[m.heap(array)(start+i*8),Link(At(node,0))],owner:Eq[m.heap(node)(0),Link(At(v,0))],
        state:Eq[m.heap(node)(16),State(Bits(False,b1,b2,b3,b4,b5,b6))],
        tag:Eq[m.heap(v)(8),Count(tag_value)],not_view:Eq[tag_value==nonneg(19),False])->RowRun[
        fuel,w,m,array,start,i,result,Skip(),m]:
    return OtherRow(node,v,b1,b2,b3,b4,b5,b6,word,owner,state,tag_value,tag,not_view)

# Classification of the complete, dynamically observed roster. A negative
# result is sticky even when a later unexported view is still dead.
from pcc.proof.prelude import cong

def status(retained:Bool,dead:Bool)->Int:
    return nonneg(0)-nonneg(1) if retained else (nonneg(1) if dead else nonneg(0))

def classify(events:List[AdmissionEvent],retained:Bool,dead:Bool)->Int:
    match events:
        case Nil():return status(retained,dead)
        case Cons(Skip(),rest):return classify(rest,retained,dead)
        case Cons(StillDead(),rest):return classify(rest,retained,True)
        case Cons(Retain(_),rest):return classify(rest,True,dead)

def dead_updates(retained:Bool,dead:Bool)->Eq[
        no_exports_result(status(retained,dead)),status(retained,True)]:
    match retained,dead:
        case True,_:return Refl()
        case False,True:return Refl()
        case False,False:return Refl()

def fold_classified(events:List[AdmissionEvent],retained:Bool,dead:Bool)->Eq[
        admission_fold(events,status(retained,dead)),classify(events,retained,dead)]:
    match events:
        case Nil():return Refl()
        case Cons(Skip(),rest):return fold_classified(rest,retained,dead)
        case Cons(StillDead(),rest):
            return trans(cong(lambda result:admission_fold(rest,result),dead_updates(retained,dead)),
                fold_classified(rest,retained,True))
        case Cons(Retain(_),rest):return fold_classified(rest,True,dead)

def actual_admission_classified(w:World,array:Nat,start:Nat,n:Nat,fuel:Nat,m:Memory,events:List[AdmissionEvent],
        after:Memory,trace:AdmissionTrace[w,array,start,0,n,fuel,m,nonneg(0),events,after])->Eq[
        retain_exported_views(fuel,w,m,At(array,start),nonneg(n)),
        Done(after,classify(events,False,False))]:
    return trans(actual_admission(w,array,start,n,fuel,m,events,after,trace),
        cong(lambda result:Done(after,result),fold_classified(events,False,False)))
