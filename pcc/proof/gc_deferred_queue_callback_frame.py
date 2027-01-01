"""Actual ordinary/raw/cell callback frames preserve every private FIFO row.

Separation is stated for each physical event and each live queue block.
It is not an independently asserted final queue equality. The current
record can then be freed while the saved following chain stays named.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Type
from pcc.proof.prelude import Eq,List,Nil,Cons,And,Both,Unit,Tt,cong
from pcc.proof.memory import Memory,At,Done,free,is_gone
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_callback_private_block_frame import MixedApart,mixed_frame
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueNext,QueueApart,QueueFrame,queue_framed,after_cell_free,head
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.collector_refinement import otherwise
from pcc.proof.prelude import Refl


def QueueHistoryApart(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        actual:Mixed[h,r,edges,cells,end,final,last,out],rows:List[QueueRow])->Type:
    match rows:
        case Nil():return Unit
        case Cons(Row(cell,_),rest):return And[MixedApart(h,r,edges,cells,end,final,last,out,actual,cell),
            QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,rest)]


def queue_callback_frame(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        actual:Mixed[h,r,edges,cells,end,final,last,out],rows:List[QueueRow],
        apart:QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,rows))->QueueFrame(r.memory,final.memory,rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(cell,_),rest):return Both(lambda o:mixed_frame(h,r,edges,cells,end,final,last,out,actual,cell,o,apart.left),
            queue_callback_frame(h,r,edges,cells,end,final,last,out,actual,rest,apart.right))


def free_current(m:Memory,cell:Nat,owner:Nat,rest:List[QueueRow],queue:QueueWords[m,Cons(Row(cell,owner),rest)],
        apart:QueueApart(cell,rest))->And[Eq[free(m,At(cell,0)),Done(retired_memory(m,cell),Tt())],
            QueueWords[retired_memory(m,cell),rest]]:
    match queue:
        case QueueNext(next,_,tail):return Both(otherwise(cong(is_gone,next),Refl()),after_cell_free(m,cell,rest,tail,apart))


def callback_then_free(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        actual:Mixed[h,r,edges,cells,end,final,last,out],cell:Nat,owner:Nat,rest:List[QueueRow],
        queue:QueueWords[r.memory,Cons(Row(cell,owner),rest)],apart:QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,Cons(Row(cell,owner),rest)),
        distinct:QueueApart(cell,rest))->And[Eq[free(final.memory,At(cell,0)),Done(retired_memory(final.memory,cell),Tt())],QueueWords[retired_memory(final.memory,cell),rest]]:
    observed=queue_framed(r.memory,final.memory,Cons(Row(cell,owner),rest),queue,
        queue_callback_frame(h,r,edges,cells,end,final,last,out,actual,Cons(Row(cell,owner),rest),apart))
    return free_current(final.memory,cell,owner,rest,observed,distinct)
