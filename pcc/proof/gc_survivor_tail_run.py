"""Continue the exact drained FIFO into each actual survivor release.

Both private mechanisms use one heap/registry/physical graph, cell table,
and logical object-identity roster. No independent pre-survivor heap
or post-callback observation may be substituted for the previous cut.
The current pointer is read and its counted credit returned before the
callback; only the still outstanding row suffix is reserved during that
callback. Final raw storage free is a distinct physical operation.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,suc,linear
from pcc.proof.prelude import Eq,List,Nil,Cons,And,Both,Tt,Refl
from pcc.proof.memory import At,Done,bind,load_ptr,release,free,is_gone
from pcc.proof.collection import Edge,into
from pcc.proof.collector_clear import can_pay
from pcc.proof.collector_yard import every
from pcc.proof.collector_free import Named,NamedEnd
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_private_tail_credit_history import Budget,PrivateRun,to_pays
from pcc.proof.gc_private_tail_debit_observation import row_observed,debit_registry
from pcc.proof.gc_private_tail_count_step import header_positive
from pcc.proof.gc_checked_debit_full_observation import full_drop
from pcc.proof.gc_private_tail_callback_transition import actual_segment,pending_after_callback
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_mixed_lifecycle_live import mixed_live,mixed_roster
from pcc.proof.gc_callback_private_block_frame import MixedApart
from pcc.proof.gc_source_mutator_history import source_run
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow
from pcc.proof.gc_deferred_fifo_state import PendingFIFO
from pcc.proof.gc_deferred_fifo_run import Drain,drained
from pcc.proof.gc_private_raw_free_observed import private_free
from pcc.proof.managed_registry_heap import retired_memory


class SurvivorPending[b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class SurvivorAt[b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        SurvivorPending[b,i,rows,h,r,edges,cells,objects]):
    observed:JointObservation[h,r,edges]
    agreed:CellAgreement(h,r.memory,cells)
    live:ObjectLive(h,r.memory,objects)
    array:Named[r.memory,b,0,i,rows]
    budget:Budget(h,rows)


def enter_survivors(b:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        empty:PendingFIFO[b,Nil(),Nil(),rows,h,r,edges,cells,objects])->SurvivorPending[b,0,rows,h,r,edges,cells,objects]:
    return SurvivorAt(empty.observed,empty.agreed,empty.live,empty.array,empty.budget)


def fifo_to_survivors(b:Nat,fifo:List[QueueRow],rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        initial:PendingFIFO[b,fifo,fifo,rows,h,r,edges,cells,objects],
        history:Drain[b,fifo,rows,h,r,edges,cells,objects,end,final,last,out,known])->SurvivorPending[b,0,rows,end,final,last,out,known]:
    return enter_survivors(b,rows,end,final,last,out,known,
        drained(b,fifo,rows,h,r,edges,cells,objects,end,final,last,out,known,initial,history))


def survivor_cut(b:Nat,i:Nat,u:Nat,rest:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        pending:SurvivorPending[b,i,Cons(u,rest),h,r,edges,cells,objects],away:Eq[b==u,False])->And[
            Eq[bind(load_ptr(r.memory,At(b,i*8),0),lambda image:lambda p:release(image,p)),Done(debit_registry(h,r,u).memory,Tt())],
            SurvivorPending[b,suc(i),rest,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects]]:
    cut=row_observed(h,r,edges,cells,b,i,u,rest,pending.observed,pending.agreed,pending.array,away,pending.budget)
    pay=to_pays(h,Cons(u,rest),pending.budget)
    good=pending.observed.heap.good
    owned:Eq[1<=h.owners(u),True]=linear(can_pay(lambda v:every(v),h.owners,u,rest,pay,Refl()))
    positive=header_positive(h.counts(u),h.owners(u),into(h.edges,u),h.held(u),owned,good.exact(u))
    observed=full_drop(h,r,edges,cells,u,owned,positive,pending.observed,pending.agreed,objects,pending.live)
    return Both(cut.left,SurvivorAt(cut.right.left,cut.right.right.left,observed.right.right.left,
        cut.right.right.right.left,cut.right.right.right.right.left))


def survivor_callback(b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        pending:SurvivorPending[b,i,rows,h,r,edges,cells,objects],end:Heap,final:Registry,last:List[Edge],out:CellTable,
        actual:Mixed[h,r,edges,cells,end,final,last,out],apart:MixedApart(h,r,edges,cells,end,final,last,out,actual,b),
        owned:PrivateRun(h,end,rows,source_run(h,end,actual_segment(h,r,edges,cells,end,final,last,out,actual,pending.observed,pending.agreed))))->SurvivorPending[
            b,i,rows,end,final,last,out,mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)]:
    after=pending_after_callback(h,r,edges,cells,end,final,last,out,actual,pending.observed,pending.agreed,
        b,i,rows,pending.array,apart,pending.budget,owned)
    live=mixed_live(h,r,edges,cells,end,final,last,out,actual,pending.observed,pending.agreed,objects,pending.live)
    return SurvivorAt(after.left,after.right.left,live,after.right.right.left,after.right.right.right)


class SurvivalStep[b:Nat,i:Nat,u:Nat,rest:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable](Data):pass


@dataclass(frozen=True)
class ActualSurvivor[b:Nat,i:Nat,u:Nat,rest:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable](
        SurvivalStep[b,i,u,rest,h,r,edges,cells,objects,end,final,last,out]):
    read:Eq[bind(load_ptr(r.memory,At(b,i*8),0),lambda image:lambda p:release(image,p)),Done(debit_registry(h,r,u).memory,Tt())]
    callback:Mixed[perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out]
    pending:SurvivorPending[b,suc(i),rest,end,final,last,out,
        mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out,callback,objects)]


def observed_step(b:Nat,i:Nat,u:Nat,rest:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,
        debit:And[Eq[bind(load_ptr(r.memory,At(b,i*8),0),lambda image:lambda p:release(image,p)),Done(debit_registry(h,r,u).memory,Tt())],
            SurvivorPending[b,suc(i),rest,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects]],
        callback:Mixed[perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out],
        apart:MixedApart(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out,callback,b),
        owned:PrivateRun(perform(h,Release(u)),end,rest,source_run(perform(h,Release(u)),end,actual_segment(perform(h,Release(u)),
            debit_registry(h,r,u),edges,cells,end,final,last,out,callback,debit.right.observed,debit.right.agreed))))->SurvivalStep[
                b,i,u,rest,h,r,edges,cells,objects,end,final,last,out]:
    return ActualSurvivor(debit.left,callback,survivor_callback(b,suc(i),rest,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects,
        debit.right,end,final,last,out,callback,apart,owned))


class SurvivorDrain[b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class NoSurvivors[b:Nat,i:Nat,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        SurvivorDrain[b,i,Nil(),h,r,edges,cells,objects,i,h,r,edges,cells,objects]):pass


@dataclass(frozen=True)
class NextSurvivor[b:Nat,i:Nat,u:Nat,rest:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](
        SurvivorDrain[b,i,Cons(u,rest),h,r,edges,cells,objects,end_i,end,final,last,out,known]):
    middle:Heap
    mid_registry:Registry
    mid_edges:List[Edge]
    mid_cells:CellTable
    step:SurvivalStep[b,i,u,rest,h,r,edges,cells,objects,middle,mid_registry,mid_edges,mid_cells]
    tail:SurvivorDrain[b,suc(i),rest,middle,mid_registry,mid_edges,mid_cells,
        mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,step.callback,objects),
        end_i,end,final,last,out,known]


def survivor_drained(b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        pending:SurvivorPending[b,i,rows,h,r,edges,cells,objects],
        history:SurvivorDrain[b,i,rows,h,r,edges,cells,objects,end_i,end,final,last,out,known])->SurvivorPending[b,end_i,Nil(),end,final,last,out,known]:
    match rows,history:
        case Nil(),NoSurvivors():return pending
        case Cons(u,rest),NextSurvivor(middle,mid_registry,mid_edges,mid_cells,step,tail):
            return survivor_drained(b,suc(i),rest,middle,mid_registry,mid_edges,mid_cells,
                mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,step.callback,objects),
                end_i,end,final,last,out,known,step.pending,tail)


def both_drained(b:Nat,fifo:List[QueueRow],rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        middle:Heap,mid_registry:Registry,mid_edges:List[Edge],mid_cells:CellTable,mid_known:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        initial:PendingFIFO[b,fifo,fifo,rows,h,r,edges,cells,objects],
        fifo_history:Drain[b,fifo,rows,h,r,edges,cells,objects,middle,mid_registry,mid_edges,mid_cells,mid_known],
        survivor_history:SurvivorDrain[b,0,rows,middle,mid_registry,mid_edges,mid_cells,mid_known,end_i,end,final,last,out,known])->SurvivorPending[
            b,end_i,Nil(),end,final,last,out,known]:
    return survivor_drained(b,0,rows,middle,mid_registry,mid_edges,mid_cells,mid_known,end_i,end,final,last,out,known,
        fifo_to_survivors(b,fifo,rows,h,r,edges,cells,objects,middle,mid_registry,mid_edges,mid_cells,mid_known,initial,fifo_history),survivor_history)


def free_survivor_array(b:Nat,i:Nat,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        drained:SurvivorPending[b,i,Nil(),h,r,edges,cells,objects],present:Eq[is_gone(r.memory.heap(b)(0)),False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==b,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[r.block_of(r.read(key))==b,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[cells.block(key)==b,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q==b,False]]])->And[
            Eq[free(r.memory,At(b,0)),Done(retired_memory(r.memory,b),Tt())],
            And[JointObservation[h,Image(retired_memory(r.memory,b),r.block_of,r.read),edges],
                And[CellAgreement(h,retired_memory(r.memory,b),cells),ObjectLive(h,retired_memory(r.memory,b),objects)]]]:
    after=private_free(h,r,edges,cells,b,drained.observed,drained.agreed,objects,drained.live,present,
        counted_apart,resident_apart,cell_apart,object_apart)
    return Both(after.left,Both(after.right.left,Both(after.right.right.left,after.right.right.right.left)))


def free_mark_block(b:Nat,mark:Nat,i:Nat,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        drained:SurvivorPending[b,i,Nil(),h,r,edges,cells,objects],present:Eq[is_gone(r.memory.heap(mark)(0)),False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==mark,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[r.block_of(r.read(key))==mark,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[cells.block(key)==mark,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q==mark,False]]])->And[
            Eq[free(r.memory,At(mark,0)),Done(retired_memory(r.memory,mark),Tt())],
            SurvivorPending[b,i,Nil(),h,Image(retired_memory(r.memory,mark),r.block_of,r.read),edges,cells,objects]]:
    after=private_free(h,r,edges,cells,mark,drained.observed,drained.agreed,objects,drained.live,present,
        counted_apart,resident_apart,cell_apart,object_apart)
    return Both(after.left,SurvivorAt(after.right.left,after.right.right.left,after.right.right.right.left,NamedEnd(),drained.budget))


def completed_tail(b:Nat,fifo:List[QueueRow],rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        middle:Heap,mid_registry:Registry,mid_edges:List[Edge],mid_cells:CellTable,mid_known:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        initial:PendingFIFO[b,fifo,fifo,rows,h,r,edges,cells,objects],
        fifo_history:Drain[b,fifo,rows,h,r,edges,cells,objects,middle,mid_registry,mid_edges,mid_cells,mid_known],
        survivor_history:SurvivorDrain[b,0,rows,middle,mid_registry,mid_edges,mid_cells,mid_known,end_i,end,final,last,out,known],
        present:Eq[is_gone(final.memory.heap(b)(0)),False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==b,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[final.read(key)==0,False],Eq[final.block_of(final.read(key))==b,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==b,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[known(q),True],Eq[q==b,False]]])->And[
            Eq[free(final.memory,At(b,0)),Done(retired_memory(final.memory,b),Tt())],
            And[JointObservation[end,Image(retired_memory(final.memory,b),final.block_of,final.read),last],
                And[CellAgreement(end,retired_memory(final.memory,b),out),ObjectLive(end,retired_memory(final.memory,b),known)]]]:
    drained=both_drained(b,fifo,rows,h,r,edges,cells,objects,middle,mid_registry,mid_edges,mid_cells,mid_known,
        end_i,end,final,last,out,known,initial,fifo_history,survivor_history)
    return free_survivor_array(b,end_i,end,final,last,out,known,drained,present,counted_apart,resident_apart,cell_apart,object_apart)
