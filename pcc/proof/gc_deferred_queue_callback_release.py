"""A real deferred-row callback and raw record free preserve all later credits.

The row's checked decrement is already complete. Its actual admitted
mixed callback changes the same heap, registry and cell roster; the
queue and survivor words remain framed. The current private record is
then physically freed without affecting the managed heap or pending
credits. This is the post-debit half of one actual FIFO loop iteration.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,List,Cons,And,Both,Refl,Tt,cong
from pcc.proof.memory import Memory,At,Done,free,is_gone
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_mixed_lifecycle_live import mixed_live,mixed_roster
from pcc.proof.gc_callback_private_block_frame import MixedApart
from pcc.proof.gc_private_tail_callback_transition import actual_segment
from pcc.proof.gc_private_tail_callback_frame import callback_suffix
from pcc.proof.gc_private_tail_named_frame import suffix_frame
from pcc.proof.gc_private_tail_credit_history import Budget,PrivateRun,private_budget_run
from pcc.proof.gc_source_mutator_history import source_run
from pcc.proof.collector_free import Named
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueApart,QueueNext,queue_framed,owner_rows
from pcc.proof.gc_deferred_queue_callback_frame import QueueHistoryApart,queue_callback_frame,free_current
from pcc.proof.gc_private_raw_free_observed import private_free
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.callback_hold_ownership import append


def raw_present(m:Memory,cell:Nat,owner:Nat,rest:List[QueueRow],q:QueueWords[m,Cons(Row(cell,owner),rest)])->Eq[is_gone(m.heap(cell)(0)),False]:
    match q:
        case QueueNext(next,_,_):return cong(is_gone,next)


def actual_callback_release(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        run:Mixed[h,r,edges,cells,end,final,last,out],prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        objects:Fn[Nat,Bool],object_before:ObjectLive(h,r.memory,objects),
        cell:Nat,owner:Nat,rest:List[QueueRow],bag:Nat,survivors:List[Nat],
        queue:QueueWords[r.memory,Cons(Row(cell,owner),rest)],array:Named[r.memory,bag,0,0,survivors],
        queue_apart:QueueHistoryApart(h,r,edges,cells,end,final,last,out,run,Cons(Row(cell,owner),rest)),
        array_apart:MixedApart(h,r,edges,cells,end,final,last,out,run,bag),distinct:QueueApart(cell,rest),two:Eq[bag==cell,False],
        budget:Budget(h,append(owner_rows(rest),survivors)),owned:PrivateRun(h,end,append(owner_rows(rest),survivors),source_run(h,end,
            actual_segment(h,r,edges,cells,end,final,last,out,run,prior,agreement))),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==cell,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[final.read(key)==0,False],Eq[final.block_of(final.read(key))==cell,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==cell,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[mixed_roster(h,r,edges,cells,end,final,last,out,run,objects)(q),True],Eq[q==cell,False]]])->And[
            Eq[free(final.memory,At(cell,0)),Done(retired_memory(final.memory,cell),Tt())],
            And[JointObservation[end,Image(retired_memory(final.memory,cell),final.block_of,final.read),last],
            And[CellAgreement(end,retired_memory(final.memory,cell),out),
                And[ObjectLive(end,retired_memory(final.memory,cell),mixed_roster(h,r,edges,cells,end,final,last,out,run,objects)),
                    And[QueueWords[retired_memory(final.memory,cell),rest],
                        And[Named[retired_memory(final.memory,cell),bag,0,0,survivors],Budget(end,append(owner_rows(rest),survivors))]]]]]]:
    actual=mixed_observed(h,r,edges,cells,end,final,last,out,prior,agreement,run)
    current=mixed_roster(h,r,edges,cells,end,final,last,out,run,objects)
    live=mixed_live(h,r,edges,cells,end,final,last,out,run,prior,agreement,objects,object_before)
    queue_after=queue_framed(r.memory,final.memory,Cons(Row(cell,owner),rest),queue,
        queue_callback_frame(h,r,edges,cells,end,final,last,out,run,Cons(Row(cell,owner),rest),queue_apart))
    freed=free_current(final.memory,cell,owner,rest,queue_after,distinct)
    observed=private_free(end,final,last,out,cell,actual.left,actual.right.left,current,live,
        raw_present(final.memory,cell,owner,rest,queue_after),counted_apart,resident_apart,cell_apart,object_apart)
    after_array=callback_suffix(h,r,edges,cells,end,final,last,out,run,bag,0,0,survivors,array,array_apart)
    named=suffix_frame(final.memory,retired_memory(final.memory,cell),bag,0,0,survivors,after_array,lambda o:rewrite(two,Refl()))
    reserve=private_budget_run(h,end,append(owner_rows(rest),survivors),source_run(h,end,
        actual_segment(h,r,edges,cells,end,final,last,out,run,prior,agreement)),owned,budget)
    return Both(freed.left,Both(observed.right.left,Both(observed.right.right.left,Both(observed.right.right.right.left,
        Both(freed.right,Both(named,reserve))))))
