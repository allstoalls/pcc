"""One coherent pending survivor state after a terminal callback.

The heap, allocation registry, physical reference graph, cell table,
private pointer words and owner credits are all indexed by the same
observed cut. Advancing the cursor requires the exact checked decrement
then the actual admitted callback segment, not the frozen old heap.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,suc
from pcc.proof.prelude import Eq,List,Cons,And,Both,Tt
from pcc.proof.memory import At,Done,bind,load_ptr,release
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.collector_free import Named
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_private_tail_credit_history import Budget,PrivateRun
from pcc.proof.gc_private_tail_debit_observation import debit_registry,row_observed
from pcc.proof.gc_private_tail_callback_transition import actual_segment,pending_after_callback
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_callback_private_block_frame import MixedApart
from pcc.proof.gc_source_mutator_history import source_run


class Pending[b:Nat,i:Nat,rows:List[Nat]](Data):pass


@dataclass(frozen=True)
class AtRow[b:Nat,i:Nat,rows:List[Nat]](Pending[b,i,rows]):
    heap:Heap
    registry:Registry
    edges:List[Edge]
    cells:CellTable
    observed:JointObservation[heap,registry,edges]
    agreed:CellAgreement(heap,registry.memory,cells)
    named:Named[registry.memory,b,0,i,rows]
    budget:Budget(heap,rows)


def debit(b:Nat,i:Nat,u:Nat,rest:List[Nat],pending:Pending[b,i,Cons(u,rest)],away:Eq[b==u,False])->Pending[b,suc(i),rest]:
    actual=row_observed(pending.heap,pending.registry,pending.edges,pending.cells,b,i,u,rest,
        pending.observed,pending.agreed,pending.named,away,pending.budget)
    return AtRow(perform(pending.heap,Release(u)),debit_registry(pending.heap,pending.registry,u),pending.edges,pending.cells,
        actual.right.left,actual.right.right.left,actual.right.right.right.left,actual.right.right.right.right.left)


def callback_next(b:Nat,i:Nat,rows:List[Nat],pending:Pending[b,i,rows],end:Heap,final:Registry,last:List[Edge],out:CellTable,
        actual:Mixed[pending.heap,pending.registry,pending.edges,pending.cells,end,final,last,out],
        apart:MixedApart(pending.heap,pending.registry,pending.edges,pending.cells,end,final,last,out,actual,b),
        owned:PrivateRun(pending.heap,end,rows,source_run(pending.heap,end,actual_segment(pending.heap,pending.registry,pending.edges,
            pending.cells,end,final,last,out,actual,pending.observed,pending.agreed))))->Pending[b,i,rows]:
    next=pending_after_callback(pending.heap,pending.registry,pending.edges,pending.cells,end,final,last,out,actual,pending.observed,
        pending.agreed,b,i,rows,pending.named,apart,pending.budget,owned)
    return AtRow(end,final,last,out,next.left,next.right.left,next.right.right.left,next.right.right.right)
