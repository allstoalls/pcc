"""A shared physical FIFO and survivor pending cut.

At the checked count decrement the current raw queue cell remains
allocated but its private owner is consumed. The callback and physical
free then advance the raw cursor. Both intermediate observations carry
the exact same managed heap, registry, cell roster and survivor array;
no callback can consume a later private credit as its own reference.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data
from pcc.proof.prelude import Eq,List,Nil,Cons,And,Both,Tt
from pcc.proof.memory import At,Done,free
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.collector_free import Named
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_private_tail_credit_history import Budget,PrivateRun
from pcc.proof.gc_private_tail_callback_transition import actual_segment
from pcc.proof.gc_source_mutator_history import source_run
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster
from pcc.proof.gc_callback_private_block_frame import MixedApart
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueApart,owner_rows
from pcc.proof.gc_deferred_queue_read_release import read_release
from pcc.proof.gc_deferred_queue_debit_observed import observed_fifo_debit
from pcc.proof.gc_checked_debit_full_observation import debit_registry
from pcc.proof.gc_deferred_queue_callback_frame import QueueHistoryApart
from pcc.proof.gc_deferred_queue_callback_release import actual_callback_release
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.callback_hold_ownership import append


class PendingFIFO[bag:Nat,physical:List[QueueRow],credits:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class AtFIFO[bag:Nat,physical:List[QueueRow],credits:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](PendingFIFO[bag,physical,credits,survivors,h,r,edges,cells,objects]):
    observed:JointObservation[h,r,edges]
    agreed:CellAgreement(h,r.memory,cells)
    live:ObjectLive(h,r.memory,objects)
    queue:QueueWords[r.memory,physical]
    array:Named[r.memory,bag,0,0,survivors]
    budget:Budget(h,append(owner_rows(credits),survivors))


def fifo_cut(bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        pending:PendingFIFO[bag,Cons(Row(cell,u),rest),Cons(Row(cell,u),rest),survivors,h,r,edges,cells,objects],
        queue_apart:QueueApart(u,Cons(Row(cell,u),rest)),array_apart:Eq[bag==u,False])->And[
            Eq[read_release(r.memory,cell),Done(debit_registry(h,r,u).memory,Tt())],
            PendingFIFO[bag,Cons(Row(cell,u),rest),rest,survivors,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects]]:
    cut=observed_fifo_debit(h,r,edges,cells,cell,u,rest,bag,survivors,
        pending.queue,pending.array,queue_apart,array_apart,pending.observed,pending.agreed,objects,pending.live,pending.budget)
    return Both(cut.left,AtFIFO(cut.right.left,cut.right.right.left,cut.right.right.right.left,
        cut.right.right.right.right.right.left,cut.right.right.right.right.right.right.left,cut.right.right.right.right.right.right.right))


def fifo_callback_free(bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        pending:PendingFIFO[bag,Cons(Row(cell,u),rest),rest,survivors,h,r,edges,cells,objects],end:Heap,final:Registry,last:List[Edge],out:CellTable,
        actual:Mixed[h,r,edges,cells,end,final,last,out],
        queue_history:QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,Cons(Row(cell,u),rest)),
        array_history:MixedApart(h,r,edges,cells,end,final,last,out,actual,bag),
        distinct:QueueApart(cell,rest),two:Eq[bag==cell,False],
        other:PrivateRun(h,end,append(owner_rows(rest),survivors),source_run(h,end,
            actual_segment(h,r,edges,cells,end,final,last,out,actual,pending.observed,pending.agreed))),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==cell,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[final.read(key)==0,False],Eq[final.block_of(final.read(key))==cell,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==cell,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)(q),True],Eq[q==cell,False]]])->And[
            Eq[free(final.memory,At(cell,0)),Done(retired_memory(final.memory,cell),Tt())],
            PendingFIFO[bag,rest,rest,survivors,end,Image(retired_memory(final.memory,cell),final.block_of,final.read),last,out,
                mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)]]:
    cut=actual_callback_release(h,r,edges,cells,end,final,last,out,actual,
        pending.observed,pending.agreed,objects,pending.live,cell,u,rest,bag,survivors,pending.queue,pending.array,
        queue_history,array_history,distinct,two,pending.budget,other,counted_apart,resident_apart,cell_apart,object_apart)
    return Both(cut.left,AtFIFO(cut.right.left,cut.right.right.left,cut.right.right.right.left,
        cut.right.right.right.right.left,cut.right.right.right.right.right.left,cut.right.right.right.right.right.right))


def fifo_finished(bag:Nat,survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        pending:PendingFIFO[bag,Nil(),Nil(),survivors,h,r,edges,cells,objects])->And[Named[r.memory,bag,0,0,survivors],Budget(h,survivors)]:
    return Both(pending.array,pending.budget)
