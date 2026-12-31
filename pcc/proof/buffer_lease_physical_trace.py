"""Compose the lease roster with actual collector mark calls.

Every non-skipped row has the physical source function's ending memory,
scratch/frame, growth and reachability evidence. Memory and flag state
thread through the trace: a later row cannot use an earlier verdict.
The underlying valid stopped roster and layout/refinement premises,
including the source worklist fuel premise, remain explicit.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Int,Bool,Fn,Pi,impossible
from pcc.proof.prelude import Eq,Refl,Cons,Nil,List,Inl,Inr,Or,Tt,absurd,trans
from pcc.proof.collection import or_cases,clash
from pcc.proof.arithmetic import band_left,band_right,nat_eq_true,both
from pcc.proof.memory import World,Memory,Flags,At,Done
from pcc.proof.collector_refinement import Layout,Frame,Scratched,covered
from pcc.proof.collector_progress import Grown,grown_same,grown_twice,seen,seen_stays,covered_stays,Settled,settled_stays,room
from pcc.proof.collector_marking import Known
from pcc.proof.collector_reach import fixed,Reach,mark_reachable_marks
from pcc.proof.collector_source import pcc_gc_cycle_mark_reachable
from pcc.proof.buffer_lease_roster_source import Lease,Row,external_hit,external_seen

class PhysicalStep[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    before:Memory,f:Fn[Nat,Flags],owner:Nat,after:Memory,g:Fn[Nat,Flags]
](Data): pass

@dataclass(frozen=True)
class CheckedStep[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    before:Memory,f:Fn[Nat,Flags],owner:Nat,after:Memory,g:Fn[Nat,Flags]
](PhysicalStep[w,k,active,refs,origin,left,before,f,owner,after,g]):
    fuel:Nat
    ending:Eq[pcc_gc_cycle_mark_reachable(fuel,w,before,At(owner,0)),Done(after,Tt())]
    scratch:Scratched[k,active,g,after,left]
    frame:Frame(k,origin,after)
    growth:Grown(f,g)
    leaves:Pi[Nat,lambda v:Fn[Eq[seen(g(v)),True],Or[Eq[seen(f(v)),True],Settled(k,active,refs,g,v)]]]
    seed:Fn[Eq[covered(k,active,f,owner),True],Eq[seen(g(owner)),True]]

class Observed[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    before:Memory,f:Fn[Nat,Flags],owner:Nat
](Data): pass

@dataclass(frozen=True)
class ActualMark[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    before:Memory,f:Fn[Nat,Flags],owner:Nat
](Observed[w,k,active,refs,origin,left,before,f,owner]):
    after:Memory
    g:Fn[Nat,Flags]
    checked:PhysicalStep[w,k,active,refs,origin,left,before,f,owner,after,g]

def observe_source_step(fuel:Nat,w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],every:List[Nat],
        origin:Memory,left:Fn[Nat,Int],before:Memory,f:Fn[Nat,Flags],owner:Nat,
        known:Known[fixed(w,k,active,refs,every,origin,left,before)],
        scratch:Scratched[k,active,f,before,left],frame:Frame(k,origin,before),
        enough:Eq[room(k,active,f,every)<fuel,True])->Observed[w,k,active,refs,origin,left,before,f,owner]:
    match mark_reachable_marks(fuel,w,k,active,refs,every,origin,left,before,f,owner,
            known,scratch,frame,enough):
        case Reach(after,g,ended,scratch2,frame2,growth,leaves,sees):
            return ActualMark(after,g,CheckedStep(fuel,ended,scratch2,frame2,growth,leaves,sees))

def markable(r:Lease)->Bool:
    match r:
        case Row(_,_,view,manager):return view and manager==0

class RosterTrace[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]
](Data): pass

@dataclass(frozen=True)
class NoRows[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    m:Memory,f:Fn[Nat,Flags]
](RosterTrace[w,k,active,refs,origin,left,Nil(),m,f,m,f]): pass

@dataclass(frozen=True)
class SkipRow[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    r:Lease,rest:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]
](RosterTrace[w,k,active,refs,origin,left,Cons(r,rest),m,f,after,g]):
    skipped:Eq[markable(r),False]
    tail:RosterTrace[w,k,active,refs,origin,left,rest,m,f,after,g]

# The source's is_unreachable guard skips an otherwise-external row when
# its owner is outside the chosen batch or already marked.
@dataclass(frozen=True)
class SkipExternal[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    address:Nat,owner:Nat,rest:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]
](RosterTrace[w,k,active,refs,origin,left,Cons(Row(address,owner,True,0),rest),m,f,after,g]):
    reason:Or[Eq[covered(k,active,f,owner),False],Eq[seen(f(owner)),True]]
    tail:RosterTrace[w,k,active,refs,origin,left,rest,m,f,after,g]

@dataclass(frozen=True)
class ApplyRow[
    w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
    address:Nat,owner:Nat,rest:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags]
](RosterTrace[w,k,active,refs,origin,left,Cons(Row(address,owner,True,0),rest),m,f,after,g]):
    middle:Memory
    mid:Fn[Nat,Flags]
    covered_owner:Eq[covered(k,active,f,owner),True]
    not_yet_marked:Eq[seen(f(owner)),False]
    checked:PhysicalStep[w,k,active,refs,origin,left,m,f,owner,middle,mid]
    tail:RosterTrace[w,k,active,refs,origin,left,rest,middle,mid,after,g]

def trace_growth(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g])->Grown(f,g):
    match rows,trace:
        case (Nil(),NoRows()):return grown_same(f)
        case (Cons(row,rest),SkipRow(_,tail)):
            return trace_growth(w,k,active,refs,origin,left,rest,m,f,after,g,tail)
        case (Cons(Row(address,owner,True,0),rest),SkipExternal(_,tail)):
            return trace_growth(w,k,active,refs,origin,left,rest,m,f,after,g,tail)
        case (Cons(Row(address,owner,True,0),rest),ApplyRow(middle,mid,_,_,CheckedStep(_,_,_,_,growth,_,_),tail)):
            return grown_twice(f,mid,g,growth,
                trace_growth(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail))

def trace_preserves_mark(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],v:Nat,old:Eq[seen(f(v)),True])->Eq[seen(g(v)),True]:
    return seen_stays(f(v),g(v),trace_growth(w,k,active,refs,origin,left,rows,m,f,after,g,trace)(v),old)

def hit_is_markable(row:Lease,v:Nat,hit:Eq[external_hit(row,v),True])->Eq[markable(row),True]:
    match row:
        case Row(_,owner,view,manager):
            named=band_left(view and owner==v,manager==0,hit)
            return both(band_left(view,owner==v,named),band_right(view and owner==v,manager==0,hit))

def external_owner_same(address:Nat,owner:Nat,v:Nat,
        hit:Eq[external_hit(Row(address,owner,True,0),v),True])->Eq[owner,v]:
    return nat_eq_true(owner,v,band_right(True,owner==v,
        band_left(True and owner==v,0==0,hit)))

def trace_external_seed(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],v:Nat,
        external:Eq[external_seen(rows,v),True],chosen:Eq[covered(k,active,f,v),True])->Eq[seen(g(v)),True]:
    match rows,trace:
        case (Nil(),NoRows()):return impossible(external)
        case (Cons(row,rest),SkipRow(no,tail)):
            match or_cases(external_hit(row,v),external_seen(rest,v),external):
                case Inl(hit):return absurd(clash(markable(row),hit_is_markable(row,v,hit),no))
                case Inr(more):return trace_external_seed(w,k,active,refs,origin,left,rest,m,f,after,g,tail,v,more,chosen)
        case (Cons(Row(address,owner,True,0),rest),SkipExternal(reason,tail)):
            match or_cases(external_hit(Row(address,owner,True,0),v),external_seen(rest,v),external):
                case Inl(hit):
                    match external_owner_same(address,owner,v,hit):
                        case Refl():
                            match reason:
                                case Inl(outside):return absurd(clash(covered(k,active,f,v),chosen,outside))
                                case Inr(already):return trace_preserves_mark(w,k,active,refs,origin,left,rest,m,f,after,g,tail,v,already)
                case Inr(more):return trace_external_seed(w,k,active,refs,origin,left,rest,m,f,after,g,tail,v,more,chosen)
        case (Cons(Row(address,owner,True,0),rest),ApplyRow(middle,mid,_,_,CheckedStep(_,_,_,_,growth,_,seed),tail)):
            match or_cases(external_hit(Row(address,owner,True,0),v),external_seen(rest,v),external):
                case Inl(hit):
                    match external_owner_same(address,owner,v,hit):
                        case Refl():return trace_preserves_mark(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail,v,seed(chosen))
                case Inr(more):return trace_external_seed(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail,v,more,
                    trans(covered_stays(k,active,f,mid,growth,v),chosen))

def trace_leaves(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],v:Nat,
        marked:Eq[seen(g(v)),True])->Or[Eq[seen(f(v)),True],Settled(k,active,refs,g,v)]:
    match rows,trace:
        case (Nil(),NoRows()):return Inl(marked)
        case (Cons(row,rest),SkipRow(_,tail)):
            return trace_leaves(w,k,active,refs,origin,left,rest,m,f,after,g,tail,v,marked)
        case (Cons(Row(address,owner,True,0),rest),SkipExternal(_,tail)):
            return trace_leaves(w,k,active,refs,origin,left,rest,m,f,after,g,tail,v,marked)
        case (Cons(Row(address,owner,True,0),rest),ApplyRow(middle,mid,_,_,CheckedStep(_,_,_,_,_,leaves,_),tail)):
            match trace_leaves(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail,v,marked):
                case Inr(done):return Inr(done)
                case Inl(old):
                    match leaves(v)(old):
                        case Inl(earlier):return Inl(earlier)
                        case Inr(settled):return Inr(settled_stays(k,active,refs,mid,g,
                            trace_growth(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail),v,settled))

# The trace extends the existing actual recheck verdict without losing
# previously proven seeds or closure. Newly marked sources are settled by
# the actual reach worklist. The same stopped layout maps graph edges to
# the reported physical references and selected batch to covered flags.
from pcc.proof.collection import Edge,Ref,Member,kept,inside,or_left,or_right,reclaimed
from pcc.proof.candidate_revalidation import positive,residual
from pcc.proof.collector_safety import Marked,Marks,disposal_is_safe
from pcc.proof.heap_safety import Sound,State,retire

def other_seed(batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
               finalized:Fn[Nat,Bool],v:Nat)->Bool:
    return positive(residual(counts(v),inside(batch,edges,v),held(v))) or (not batch(v) or (counts(v)==0 and not finalized(v)))

def augmented_seed_mark(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],
        batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        original:Marked[batch,edges,counts,held,rooted,finalized,lambda v:seen(f(v))],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,f,v),True]]],
        v:Nat,chosen:Eq[batch(v),True],
        seed:Eq[kept(batch,edges,counts,held,lambda x:rooted(x) or external_seen(rows,x),finalized,v),True])->Eq[seen(g(v)),True]:
    other=other_seed(batch,edges,counts,held,finalized,v)
    match original:
        case Marks(seeds,_):
            match or_cases(rooted(v) or external_seen(rows,v),other,seed):
                case Inl(root):
                    match or_cases(rooted(v),external_seen(rows,v),root):
                        case Inl(old):return trace_preserves_mark(w,k,active,refs,origin,left,rows,m,f,after,g,trace,v,
                            seeds(v)(chosen)(or_left(rooted(v),other,old)))
                        case Inr(new):return trace_external_seed(w,k,active,refs,origin,left,rows,m,f,after,g,trace,v,new,cover(v)(chosen))
                case Inr(nonroot):return trace_preserves_mark(w,k,active,refs,origin,left,rows,m,f,after,g,trace,v,
                    seeds(v)(chosen)(or_right(rooted(v),other,nonroot)))

def augmented_spreads(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],
        batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        original:Marked[batch,edges,counts,held,rooted,finalized,lambda v:seen(f(v))],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,f,v),True]]],
        edge_ref:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],Eq[batch(u),True],Member[v,refs(u)]]]],
        u:Nat,v:Nat,edge:Member[Ref(u,v),edges],source_in:Eq[batch(u),True],target_in:Eq[batch(v),True],
        marked:Eq[seen(g(u)),True])->Eq[seen(g(v)),True]:
    match original:
        case Marks(_,spreads):
            match trace_leaves(w,k,active,refs,origin,left,rows,m,f,after,g,trace,u,marked):
                case Inl(old):return trace_preserves_mark(w,k,active,refs,origin,left,rows,m,f,after,g,trace,v,
                    spreads(u)(v)(edge)(source_in)(target_in)(old))
                case Inr(settled):return settled(v)(edge_ref(u)(v)(edge)(source_in))(
                    trans(covered_stays(k,active,f,g,trace_growth(w,k,active,refs,origin,left,rows,m,f,after,g,trace),v),cover(v)(target_in)))

def trace_augments_verdict(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],
        batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        original:Marked[batch,edges,counts,held,rooted,finalized,lambda v:seen(f(v))],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,f,v),True]]],
        edge_ref:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],Eq[batch(u),True],Member[v,refs(u)]]]])->Marked[
        batch,edges,counts,held,lambda v:rooted(v) or external_seen(rows,v),finalized,lambda v:seen(g(v))]:
    return Marks(lambda v:lambda chosen:lambda seed:augmented_seed_mark(w,k,active,refs,origin,left,rows,m,f,after,g,trace,
                    batch,edges,counts,held,rooted,finalized,original,cover,v,chosen,seed),
                 lambda u:lambda v:lambda edge:lambda source_in:lambda target_in:lambda marked:
                    augmented_spreads(w,k,active,refs,origin,left,rows,m,f,after,g,trace,
                    batch,edges,counts,held,rooted,finalized,original,cover,edge_ref,u,v,edge,source_in,target_in,marked))

def roster_disposal_safe(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],
        live:Fn[Nat,Bool],owners:Fn[Nat,Nat],batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        original:Marked[batch,edges,counts,held,rooted,finalized,lambda v:seen(f(v))],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,f,v),True]]],
        edge_ref:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],Eq[batch(u),True],Member[v,refs(u)]]]],
        exact:Sound[State(live,owners,counts,held,lambda v:rooted(v) or external_seen(rows,v),edges)])->Sound[
        retire(State(live,owners,counts,held,lambda v:rooted(v) or external_seen(rows,v),edges),
              lambda v:reclaimed(batch,lambda x:seen(g(x)),v))]:
    return disposal_is_safe(live,owners,counts,held,lambda v:rooted(v) or external_seen(rows,v),edges,
        batch,finalized,lambda v:seen(g(v)),exact,
        trace_augments_verdict(w,k,active,refs,origin,left,rows,m,f,after,g,trace,batch,edges,counts,held,rooted,finalized,original,cover,edge_ref))

# The actual batch recheck's graph supplies the edge-to-physical-ref
# correspondence instead of assuming it on an arbitrary graph.
from pcc.proof.collector_recheck import batch_edge
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.prelude import Maybe

def actual_batch_edges(refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],others:List[Edge],
        none:Pi[Nat,lambda v:Eq[inside(lambda u:listed(u,items),others,v),0]])->Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[
        Member[Ref(u,v),graph(refs,items,others)],Eq[listed(u,items),True],Member[v,refs(u)]]]]:
    return lambda u:lambda v:lambda edge:lambda chosen:batch_edge(refs,items,others,
        lambda x:listed(x,items),u,v,none(v),edge,chosen)

# Root liveness at an acquisition/adoption transfer is justified by its
# counted owner, published counted edge, or registered borrowed frame.
# Reuse the original sound heap rather than separately assuming soundness
# of an augmented root roster.
from pcc.proof.buffer_lease_roster import LiveLease,augment_external_roots_sound

def roster_disposal_from_heap(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g],
        live:Fn[Nat,Bool],owners:Fn[Nat,Nat],batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        original:Marked[batch,edges,counts,held,rooted,finalized,lambda v:seen(f(v))],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,f,v),True]]],
        edge_ref:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],Eq[batch(u),True],Member[v,refs(u)]]]],
        good:Sound[State(live,owners,counts,held,rooted,edges)],
        witnesses:Pi[Nat,lambda v:Fn[Eq[external_seen(rows,v),True],LiveLease[edges,owners,rooted,v]]])->Sound[
        retire(State(live,owners,counts,held,lambda v:rooted(v) or external_seen(rows,v),edges),
              lambda v:reclaimed(batch,lambda x:seen(g(x)),v))]:
    return roster_disposal_safe(w,k,active,refs,origin,left,rows,m,f,after,g,trace,
        live,owners,batch,edges,counts,held,rooted,finalized,original,cover,edge_ref,
        augment_external_roots_sound(rows,live,owners,counts,held,rooted,edges,good,witnesses))

# In particular, the starting Marked is the *actual* recheck's result
# when this roster scan follows an unlocked callback. It is not a
# certificate of the earlier snapshot, and trace indexing enforces that
# the physical scan starts at the newly checked memory and flag roster.
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_source import recheck_batch

def after_actual_recheck_safe(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],initial:Memory,left:Fn[Nat,Int],
        rows:List[Lease],fuel:Nat,desk:Nat,start:Nat,qty:Int,base:Fn[Nat,Flags],
        live:Fn[Nat,Bool],owners:Fn[Nat,Nat],batch:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        verdict:Judged[k,initial,batch,edges,counts,held,rooted,finalized,base,
            recheck_batch(fuel,w,initial,At(desk,start),qty)],
        after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,initial,left,rows,verdict.after,verdict.g,after,g],
        cover:Pi[Nat,lambda v:Fn[Eq[batch(v),True],Eq[covered(k,active,verdict.g,v),True]]],
        edge_ref:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],Eq[batch(u),True],Member[v,refs(u)]]]],
        good:Sound[State(live,owners,counts,held,rooted,edges)],
        witnesses:Pi[Nat,lambda v:Fn[Eq[external_seen(rows,v),True],LiveLease[edges,owners,rooted,v]]])->Sound[
        retire(State(live,owners,counts,held,lambda v:rooted(v) or external_seen(rows,v),edges),
              lambda v:reclaimed(batch,lambda x:seen(g(x)),v))]:
    return roster_disposal_from_heap(w,k,active,refs,initial,left,rows,verdict.after,verdict.g,after,g,trace,
        live,owners,batch,edges,counts,held,rooted,finalized,verdict.done,cover,edge_ref,good,witnesses)
