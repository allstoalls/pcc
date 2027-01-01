"""Compose a finite source-observed FIFO drain before the survivor array.

Each accepted iteration records the exact saved-row read and checked
owner debit, an admitted mixed callback history from that very cut,
and the raw record free. The next pending state is indexed by the
actual resulting heap, registry memory, edges, cell roster and object
identity map. An empty drain adds no observation premise.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data
from pcc.proof.prelude import Eq,List,Cons,Nil,And,Tt
from pcc.proof.memory import At,Done,free
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row
from pcc.proof.gc_deferred_queue_read_release import read_release
from pcc.proof.gc_checked_debit_full_observation import debit_registry
from pcc.proof.gc_deferred_fifo_state import PendingFIFO
from pcc.proof.managed_registry_heap import retired_memory


class Iteration[bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable](Data):pass


@dataclass(frozen=True)
class ObservedIteration[bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable](Iteration[bag,cell,u,rest,survivors,h,r,edges,cells,objects,end,final,last,out]):
    read:Eq[read_release(r.memory,cell),Done(debit_registry(h,r,u).memory,Tt())]
    callback:Mixed[perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out]
    freed:Eq[free(final.memory,At(cell,0)),Done(retired_memory(final.memory,cell),Tt())]
    pending:PendingFIFO[bag,rest,rest,survivors,end,Image(retired_memory(final.memory,cell),final.block_of,final.read),last,out,
        mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out,callback,objects)]


def combine_after_cut(bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,callback:Mixed[perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out],
        read:And[Eq[read_release(r.memory,cell),Done(debit_registry(h,r,u).memory,Tt())],
            PendingFIFO[bag,Cons(Row(cell,u),rest),rest,survivors,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects]],
        free_after:And[Eq[free(final.memory,At(cell,0)),Done(retired_memory(final.memory,cell),Tt())],
            PendingFIFO[bag,rest,rest,survivors,end,Image(retired_memory(final.memory,cell),final.block_of,final.read),last,out,
                mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out,callback,objects)]])->Iteration[bag,cell,u,rest,survivors,h,r,edges,cells,objects,end,final,last,out]:
    return ObservedIteration(read.left,callback,free_after.left,free_after.right)


class Drain[bag:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class EmptyFIFO[bag:Nat,survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        Drain[bag,Nil(),survivors,h,r,edges,cells,objects,h,r,edges,cells,objects]):pass


@dataclass(frozen=True)
class NextFIFO[bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](Drain[bag,Cons(Row(cell,u),rest),survivors,h,r,edges,cells,objects,end,final,last,out,known]):
    middle:Heap
    callback_registry:Registry
    middle_edges:List[Edge]
    middle_cells:CellTable
    step:Iteration[bag,cell,u,rest,survivors,h,r,edges,cells,objects,middle,callback_registry,middle_edges,middle_cells]
    tail:Drain[bag,rest,survivors,middle,Image(retired_memory(callback_registry.memory,cell),callback_registry.block_of,callback_registry.read),middle_edges,middle_cells,
        mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,callback_registry,middle_edges,middle_cells,step.callback,objects),end,final,last,out,known]


def drained(bag:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        pending:PendingFIFO[bag,rows,rows,survivors,h,r,edges,cells,objects],history:Drain[bag,rows,survivors,h,r,edges,cells,objects,end,final,last,out,known])->PendingFIFO[bag,Nil(),Nil(),survivors,end,final,last,out,known]:
    match rows,history:
        case Nil(),EmptyFIFO():return pending
        case Cons(Row(cell,u),rest),NextFIFO(middle,callback_registry,middle_edges,middle_cells,step,tail):
            return drained(bag,rest,survivors,middle,Image(retired_memory(callback_registry.memory,cell),callback_registry.block_of,callback_registry.read),middle_edges,middle_cells,
                mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,callback_registry,middle_edges,middle_cells,step.callback,objects),end,final,last,out,known,step.pending,tail)
