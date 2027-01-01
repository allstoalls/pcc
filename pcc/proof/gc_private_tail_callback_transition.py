"""After an actual admitted callback segment the next named row is still live.

Physical array framing and credit conservation concern the same segment:
its mixed physical history determines the exact projected source moves.
Each owner-consuming move must debit an ordinary owner, not a pending
private credit. This is a real outstanding provenance obligation, not
an assumption that the final heap or pending budget is unchanged.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Eq,List,And,Both
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_callback_private_block_frame import MixedApart
from pcc.proof.gc_private_tail_callback_frame import callback_suffix
from pcc.proof.gc_private_tail_credit_history import Budget,PrivateRun,private_budget_run
from pcc.proof.gc_source_mutator_history import SourceHistory,source_run
from pcc.proof.collector_free import Named


def actual_segment(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        end:Heap,final:Registry,last:List[Edge],out:CellTable,
        run:Mixed[h,r,edges,cells,end,final,last,out],prior:JointObservation[h,r,edges],
        agreement:CellAgreement(h,r.memory,cells))->SourceHistory[h,end]:
    return mixed_observed(h,r,edges,cells,end,final,last,out,prior,agreement,run).right.right.left


def pending_after_callback(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        end:Heap,final:Registry,last:List[Edge],out:CellTable,
        run:Mixed[h,r,edges,cells,end,final,last,out],prior:JointObservation[h,r,edges],
        agreement:CellAgreement(h,r.memory,cells),b:Nat,i:Nat,rows:List[Nat],
        initial:Named[r.memory,b,0,i,rows],apart:MixedApart(h,r,edges,cells,end,final,last,out,run,b),
        budget:Budget(h,rows),owned:PrivateRun(h,end,rows,source_run(h,end,
            actual_segment(h,r,edges,cells,end,final,last,out,run,prior,agreement))))->And[
        JointObservation[end,final,last],And[CellAgreement(end,final.memory,out),
            And[Named[final.memory,b,0,i,rows],Budget(end,rows)]]]:
    observed=mixed_observed(h,r,edges,cells,end,final,last,out,prior,agreement,run)
    return Both(observed.left,Both(observed.right.left,Both(
        callback_suffix(h,r,edges,cells,end,final,last,out,run,b,0,i,rows,initial,apart),
        private_budget_run(h,end,rows,source_run(h,end,actual_segment(h,r,edges,cells,end,final,last,out,run,prior,agreement)),owned,budget))))
