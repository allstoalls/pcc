"""Physical callback history keeps the outstanding survivor-array suffix.

The source writes, object allocation/retirement and ordinary header
operations in an admitted mixed history must be separated from the
private array. This is the same per-event separation obligation as
for callback-record storage, now applied between survivor releases.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import List
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_callback_private_block_frame import MixedApart,mixed_frame
from pcc.proof.collector_free import Named
from pcc.proof.gc_private_tail_named_frame import suffix_frame


def callback_suffix(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        end:Heap,final:Registry,last:List[Edge],out:CellTable,
        run:Mixed[h,r,edges,cells,end,final,last,out],b:Nat,start:Nat,i:Nat,rows:List[Nat],
        named:Named[r.memory,b,start,i,rows],
        apart:MixedApart(h,r,edges,cells,end,final,last,out,run,b))->Named[final.memory,b,start,i,rows]:
    return suffix_frame(r.memory,final.memory,b,start,i,rows,named,
        lambda o:mixed_frame(h,r,edges,cells,end,final,last,out,run,b,o,apart))
