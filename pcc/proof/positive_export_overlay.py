"""Join the actual positive-export admission loop to the graph mark verdict.

The root tokens below reuse the mark-sequence abstraction. They are NOT
physical lease-list members, external lease counts or distinct addresses.
A selected positive-count view can have internal or pending ownership.
Each retained event has the actual typed candidate row and a checked
source mark step on the very same before/after memory; all subsequent
rows read that ending memory. The stable graph/frame premises are explicit.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Bool,Int,Fn,Pi,nonneg,suc
from pcc.proof.prelude import Eq,Refl,Cons,Nil,List,And,Both,cong,trans,sym
from pcc.proof.memory import World,Memory,Flags,Bits,State,At,Done
from pcc.proof.collection import Edge,Member,Ref
from pcc.proof.collector_refinement import Layout,covered,chosen,Scratched,state_of
from pcc.proof.arithmetic import band_left
from pcc.proof.collector_progress import seen
from pcc.proof.collector_safety import Marked
from pcc.proof.buffer_lease_roster_source import Lease,Row,external_seen
from pcc.proof.buffer_lease_physical_trace import PhysicalStep,RosterTrace,NoRows,ApplyRow,trace_augments_verdict
from pcc.proof.positive_export_admission import (
    AdmissionEvent,Skip,StillDead,Retain,RowRun,RetainedRow,AdmissionTrace,AdmissionEnd,AdmissionNext,
    admission_change,classify,actual_admission_classified,
)
from pcc.proof.positive_export_admission_source import retain_exported_views

def logical_root_tokens(events:List[AdmissionEvent])->List[Lease]:
    match events:
        case Nil():return Nil()
        case Cons(Skip(),rest):return logical_root_tokens(rest)
        case Cons(StillDead(),rest):return logical_root_tokens(rest)
        case Cons(Retain(v),rest):return Cons(Row(0,v,True,0),logical_root_tokens(rest))

def retained_root(events:List[AdmissionEvent],v:Nat)->Bool:
    return external_seen(logical_root_tokens(events),v)

def observed_root(events:List[AdmissionEvent],v:Nat)->Bool:
    match events:
        case Nil():return False
        case Cons(Skip(),rest):return observed_root(rest,v)
        case Cons(StillDead(),rest):return observed_root(rest,v)
        case Cons(Retain(u),rest):return u==v or observed_root(rest,v)

def and_true(a:Bool)->Eq[a and True,a]:
    match a:
        case True:return Refl()
        case False:return Refl()

def root_tokens_exact(events:List[AdmissionEvent],v:Nat)->Eq[retained_root(events,v),observed_root(events,v)]:
    match events:
        case Nil():return Refl()
        case Cons(Skip(),rest):return root_tokens_exact(rest,v)
        case Cons(StillDead(),rest):return root_tokens_exact(rest,v)
        case Cons(Retain(u),rest):
            return trans(cong(lambda hit:hit or retained_root(rest,v),and_true(u==v)),
                cong(lambda more:u==v or more,root_tokens_exact(rest,v)))

def retained_node(fuel:Nat,w:World,m:Memory,array:Nat,start:Nat,i:Nat,result:Int,v:Nat,after:Memory,
        row:RowRun[fuel,w,m,array,start,i,result,Retain(v),after])->Nat:
    match row:
        case RetainedRow(node,_,_,_,_,_,_,_,_,_,_,_,_,_):return node

def flags_injective(a:Flags,b:Flags,e:Eq[State(a),State(b)])->Eq[a,b]:
    match e:
        case Refl():return Refl()

def sampled_unmarked(fuel:Nat,w:World,k:Layout,active:Flags,m:Memory,f:Fn[Nat,Flags],left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,result:Int,v:Nat,after:Memory,
        row:RowRun[fuel,w,m,array,start,i,result,Retain(v),after],
        identity:Eq[retained_node(fuel,w,m,array,start,i,result,v,after,row),k.node(v)],
        scratch:Scratched[k,active,f,m,left],included:Eq[covered(k,active,f,v),True])->Eq[seen(f(v)),False]:
    tracked=band_left(k.tracked(v),chosen(active,f(v)),included)
    match row:
        case RetainedRow(node,b1,b2,b3,b4,b5,b6,_,_,state,_,_,_,_):
            return cong(seen,flags_injective(f(v),Bits(False,b1,b2,b3,b4,b5,b6),
                trans(sym(state_of(scratch,v,tracked)),
                    trans(sym(cong(lambda b:m.heap(b)(16),identity)),state))))

class Overlay[w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,events:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]](Data):pass

@dataclass(frozen=True)
class OverlayEnd[w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,f:Fn[Nat,Flags]](
    Overlay[w,k,active,refs,origin,left,array,start,i,n,suc(fuel),m,result,Nil(),f,m,f]):
    past:Eq[nonneg(i)<nonneg(n),False]

@dataclass(frozen=True)
class OverlaySkip[w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,rest:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]](
    Overlay[w,k,active,refs,origin,left,array,start,i,n,suc(fuel),m,result,Cons(Skip(),rest),f,after,g]):
    inside:Eq[nonneg(i)<nonneg(n),True]
    row:RowRun[suc(fuel),w,m,array,start,i,result,Skip(),m]
    tail:Overlay[w,k,active,refs,origin,left,array,start,suc(i),n,fuel,m,result,rest,f,after,g]

@dataclass(frozen=True)
class OverlayDead[w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,rest:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]](
    Overlay[w,k,active,refs,origin,left,array,start,i,n,suc(fuel),m,result,Cons(StillDead(),rest),f,after,g]):
    inside:Eq[nonneg(i)<nonneg(n),True]
    row:RowRun[suc(fuel),w,m,array,start,i,result,StillDead(),m]
    tail:Overlay[w,k,active,refs,origin,left,array,start,suc(i),n,fuel,m,admission_change(StillDead(),result),rest,f,after,g]

@dataclass(frozen=True)
class OverlayRetain[w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,v:Nat,rest:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]](
    Overlay[w,k,active,refs,origin,left,array,start,i,n,suc(fuel),m,result,Cons(Retain(v),rest),f,after,g]):
    inside:Eq[nonneg(i)<nonneg(n),True]
    middle:Memory
    mid:Fn[Nat,Flags]
    row:RowRun[suc(fuel),w,m,array,start,i,result,Retain(v),middle]
    chosen:Eq[covered(k,active,f,v),True]
    identity:Eq[retained_node(suc(fuel),w,m,array,start,i,result,v,middle,row),k.node(v)]
    scratch_before:Scratched[k,active,f,m,left]
    mark:PhysicalStep[w,k,active,refs,origin,left,m,f,v,middle,mid]
    same_fuel:Eq[mark.fuel,suc(fuel)]
    tail:Overlay[w,k,active,refs,origin,left,array,start,suc(i),n,fuel,middle,admission_change(Retain(v),result),rest,mid,after,g]

def actual_rows(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,events:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[w,k,active,refs,origin,left,array,start,i,n,fuel,m,result,events,f,after,g])->AdmissionTrace[
        w,array,start,i,n,fuel,m,result,events,after]:
    match events,overlay:
        case Nil(),OverlayEnd(past):return AdmissionEnd(past)
        case Cons(Skip(),rest),OverlaySkip(inside,row,tail):
            return AdmissionNext(inside,m,row,actual_rows(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,result,rest,f,after,g,tail))
        case Cons(StillDead(),rest),OverlayDead(inside,row,tail):
            return AdmissionNext(inside,m,row,actual_rows(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,
                admission_change(StillDead(),result),rest,f,after,g,tail))
        case Cons(Retain(v),rest),OverlayRetain(inside,middle,mid,row,chosen,identity,scratch_before,mark,same_fuel,tail):
            return AdmissionNext(inside,middle,row,actual_rows(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,
                middle,admission_change(Retain(v),result),rest,mid,after,g,tail))

def actual_marks(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,events:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[w,k,active,refs,origin,left,array,start,i,n,fuel,m,result,events,f,after,g])->RosterTrace[
        w,k,active,refs,origin,left,logical_root_tokens(events),m,f,after,g]:
    match events,overlay:
        case Nil(),OverlayEnd(_):return NoRows()
        case Cons(Skip(),rest),OverlaySkip(_,_,tail):
            return actual_marks(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,result,rest,f,after,g,tail)
        case Cons(StillDead(),rest),OverlayDead(_,_,tail):
            return actual_marks(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,
                admission_change(StillDead(),result),rest,f,after,g,tail)
        case Cons(Retain(v),rest),OverlayRetain(_,middle,mid,row,chosen,identity,scratch_before,mark,_,tail):
            unmarked=sampled_unmarked(fuel,w,k,active,m,f,left,array,start,i,result,v,middle,row,identity,scratch_before,chosen)
            return ApplyRow(middle,mid,chosen,unmarked,mark,actual_marks(w,k,active,refs,origin,left,
                array,start,suc(i),n,fuel-1,middle,admission_change(Retain(v),result),rest,mid,after,g,tail))

def joined_admission(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,n:Nat,fuel:Nat,m:Memory,events:List[AdmissionEvent],f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[w,k,active,refs,origin,left,array,start,0,n,fuel,m,nonneg(0),events,f,after,g],
        batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        original:Marked[batch,edges,counts,held,rooted,finalized,lambda v:seen(f(v))],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,f,v),True]]],
        edge_ref:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],Eq[batch(u),True],Member[v,refs(u)]]]])->And[
        Eq[retain_exported_views(fuel,w,m,At(array,start),nonneg(n)),Done(after,classify(events,False,False))],
        Marked[batch,edges,counts,held,lambda v:rooted(v) or retained_root(events,v),finalized,lambda v:seen(g(v))]]:
    return Both(
        actual_admission_classified(w,array,start,n,fuel,m,events,after,
            actual_rows(w,k,active,refs,origin,left,array,start,0,n,fuel,m,nonneg(0),events,f,after,g,overlay)),
        trace_augments_verdict(w,k,active,refs,origin,left,logical_root_tokens(events),m,f,after,g,
            actual_marks(w,k,active,refs,origin,left,array,start,0,n,fuel,m,nonneg(0),events,f,after,g,overlay),
            batch,edges,counts,held,rooted,finalized,original,cover,edge_ref))

# If the actual admission result is not negative, there was no mark
# event. This is precisely the no-rearm branch's physical frame.
from pcc.proof.runtime import impossible
from pcc.proof.positive_export_admission import status

def has_retention(events:List[AdmissionEvent])->Bool:
    match events:
        case Nil():return False
        case Cons(Skip(),rest):return has_retention(rest)
        case Cons(StillDead(),rest):return has_retention(rest)
        case Cons(Retain(_),_):return True

def status_negative(retained:Bool,dead:Bool)->Eq[status(retained,dead)<nonneg(0),retained]:
    match retained,dead:
        case True,_:return Refl()
        case False,True:return Refl()
        case False,False:return Refl()

def classified_negative(events:List[AdmissionEvent],retained:Bool,dead:Bool)->Eq[
        classify(events,retained,dead)<nonneg(0),retained or has_retention(events)]:
    match events:
        case Nil():
            match retained:
                case True:return status_negative(True,dead)
                case False:return status_negative(False,dead)
        case Cons(Skip(),rest):return classified_negative(rest,retained,dead)
        case Cons(StillDead(),rest):return classified_negative(rest,retained,True)
        case Cons(Retain(_),rest):
            match retained:
                case True:return classified_negative(rest,True,dead)
                case False:return classified_negative(rest,True,dead)

def no_mark_frame(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,events:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[w,k,active,refs,origin,left,array,start,i,n,fuel,m,result,events,f,after,g],
        none:Eq[has_retention(events),False])->And[Eq[after,m],Eq[g,f]]:
    match events,overlay:
        case Nil(),OverlayEnd(_):return Both(Refl(),Refl())
        case Cons(Skip(),rest),OverlaySkip(_,_,tail):
            return no_mark_frame(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,result,rest,f,after,g,tail,none)
        case Cons(StillDead(),rest),OverlayDead(_,_,tail):
            return no_mark_frame(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,
                admission_change(StillDead(),result),rest,f,after,g,tail,none)
        case Cons(Retain(_),_),OverlayRetain(_,_,_,_,_,_,_,_,_,_):return impossible(none)

def nonnegative_admission_frame(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,n:Nat,fuel:Nat,m:Memory,events:List[AdmissionEvent],f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[w,k,active,refs,origin,left,array,start,0,n,fuel,m,nonneg(0),events,f,after,g],
        no_rearm:Eq[classify(events,False,False)<nonneg(0),False])->And[Eq[after,m],Eq[g,f]]:
    return no_mark_frame(w,k,active,refs,origin,left,array,start,0,n,fuel,m,nonneg(0),events,f,after,g,
        overlay,trans(sym(classified_negative(events,False,False)),no_rearm))

# An active selected view is not assumed to be an external lease-list
# member. Its real tracked identity supplies the additional live root.
from pcc.proof.prelude import Inl,Inr
from pcc.proof.collection import or_cases,reclaimed
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.heap_safety import State as HeapState,Sound,Good,retire
from pcc.proof.collector_safety import disposal_is_safe

def observed_root_live(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,i:Nat,n:Nat,fuel:Nat,m:Memory,result:Int,events:List[AdmissionEvent],
        f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[w,k,active,refs,origin,left,array,start,i,n,fuel,m,result,events,f,after,g],
        live:Fn[Nat,Bool],known:Pi[Nat,lambda v:Fn[Eq[k.tracked(v),True],Eq[live(v),True]]],
        v:Nat,hit:Eq[observed_root(events,v),True])->Eq[live(v),True]:
    match events,overlay:
        case Nil(),OverlayEnd(_):return impossible(hit)
        case Cons(Skip(),rest),OverlaySkip(_,_,tail):
            return observed_root_live(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,result,rest,f,after,g,tail,live,known,v,hit)
        case Cons(StillDead(),rest),OverlayDead(_,_,tail):
            return observed_root_live(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,m,
                admission_change(StillDead(),result),rest,f,after,g,tail,live,known,v,hit)
        case Cons(Retain(u),rest),OverlayRetain(_,middle,mid,_,included,_,_,_,_,tail):
            match or_cases(u==v,observed_root(rest,v),hit):
                case Inl(same):
                    match nat_eq_true(u,v,same):
                        case Refl():return known(v)(band_left(k.tracked(v),chosen(active,f(v)),included))
                case Inr(more):return observed_root_live(w,k,active,refs,origin,left,array,start,suc(i),n,fuel-1,
                    middle,admission_change(Retain(u),result),rest,mid,after,g,tail,live,known,v,more)

def more_root_live(live:Fn[Nat,Bool],rooted:Fn[Nat,Bool],extra:Fn[Nat,Bool],
        old:Pi[Nat,lambda v:Fn[Eq[rooted(v),True],Eq[live(v),True]]],
        new:Pi[Nat,lambda v:Fn[Eq[extra(v),True],Eq[live(v),True]]],
        v:Nat,hit:Eq[rooted(v) or extra(v),True])->Eq[live(v),True]:
    match or_cases(rooted(v),extra(v),hit):
        case Inl(here):return old(v)(here)
        case Inr(here):return new(v)(here)

def augment_sound(live:Fn[Nat,Bool],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
        rooted:Fn[Nat,Bool],extra:Fn[Nat,Bool],edges:List[Edge],
        good:Sound[HeapState(live,owners,counts,held,rooted,edges)],
        extra_live:Pi[Nat,lambda v:Fn[Eq[extra(v),True],Eq[live(v),True]]])->Sound[
        HeapState(live,owners,counts,held,lambda v:rooted(v) or extra(v),edges)]:
    match good:
        case Good(exact,sources,targets,owned,borrowed,holds):
            return Good(exact,sources,targets,owned,
                lambda v:lambda hit:more_root_live(live,rooted,extra,borrowed,extra_live,v,hit),holds)

def overlay_safe(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        array:Nat,start:Nat,n:Nat,fuel:Nat,m:Memory,events:List[AdmissionEvent],f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[w,k,active,refs,origin,left,array,start,0,n,fuel,m,nonneg(0),events,f,after,g],
        live:Fn[Nat,Bool],owners:Fn[Nat,Nat],batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        original:Marked[batch,edges,counts,held,rooted,finalized,lambda v:seen(f(v))],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,f,v),True]]],
        edge_ref:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],Eq[batch(u),True],Member[v,refs(u)]]]],
        good:Sound[HeapState(live,owners,counts,held,rooted,edges)],
        known:Pi[Nat,lambda v:Fn[Eq[k.tracked(v),True],Eq[live(v),True]]])->And[
        Eq[retain_exported_views(fuel,w,m,At(array,start),nonneg(n)),Done(after,classify(events,False,False))],
        Sound[retire(HeapState(live,owners,counts,held,lambda v:rooted(v) or retained_root(events,v),edges),
            lambda v:reclaimed(batch,lambda x:seen(g(x)),v))]]:
    match joined_admission(w,k,active,refs,origin,left,array,start,n,fuel,m,events,f,after,g,overlay,
            batch,edges,counts,held,rooted,finalized,original,cover,edge_ref):
        case Both(run,marks):
            sound=augment_sound(live,owners,counts,held,rooted,lambda v:retained_root(events,v),edges,good,
                lambda v:lambda hit:observed_root_live(w,k,active,refs,origin,left,array,start,0,n,fuel,m,nonneg(0),events,f,after,g,
                    overlay,live,known,v,trans(sym(root_tokens_exact(events,v)),hit)))
            return Both(run,disposal_is_safe(live,owners,counts,held,lambda v:rooted(v) or retained_root(events,v),
                edges,batch,finalized,lambda v:seen(g(v)),sound,marks))
