"""A real FIFO row debit establishes one shared next physical observation.

The actual following/owner reads select the checked drop. The queue and
survivor array frames and combined outstanding credits all concern the
same physical memory at that count cut. The current record remains
allocated until the ensuing terminal callback finishes.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,nonneg,rewrite,linear
from pcc.proof.prelude import Eq,Refl,List,Cons,And,Both,Tt,monus
from pcc.proof.memory import Count,At,Done
from pcc.proof.collection import Edge,into
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.collector_clear import can_pay
from pcc.proof.collector_yard import every
from pcc.proof.collector_refinement import and_false
from pcc.proof.collector_free import Named
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_private_tail_credit_history import Budget,to_pays
from pcc.proof.gc_private_tail_count_step import header_positive
from pcc.proof.gc_private_tail_named_frame import suffix_frame
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueApart,owner_rows
from pcc.proof.gc_deferred_queue_debit import debit_queue
from pcc.proof.gc_deferred_queue_read_release import read_release,actual_read_release
from pcc.proof.gc_checked_debit_full_observation import debit_registry,full_drop
from pcc.proof.callback_hold_ownership import append


def observed_fifo_debit(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,cell:Nat,u:Nat,rest:List[QueueRow],bag:Nat,survivors:List[Nat],
        queue:QueueWords[r.memory,Cons(Row(cell,u),rest)],array:Named[r.memory,bag,0,0,survivors],
        queue_apart:QueueApart(u,Cons(Row(cell,u),rest)),array_apart:Eq[bag==u,False],
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),objects:Fn[Nat,Bool],live:ObjectLive(h,r.memory,objects),
        budget:Budget(h,append(owner_rows(Cons(Row(cell,u),rest)),survivors)))->And[
            Eq[read_release(r.memory,cell),Done(debit_registry(h,r,u).memory,Tt())],
            And[JointObservation[perform(h,Release(u)),debit_registry(h,r,u),edges],
            And[CellAgreement(perform(h,Release(u)),debit_registry(h,r,u).memory,cells),
            And[ObjectLive(perform(h,Release(u)),debit_registry(h,r,u).memory,objects),
            And[RegistryHistory[r,debit_registry(h,r,u)],
            And[QueueWords[debit_registry(h,r,u).memory,Cons(Row(cell,u),rest)],
            And[Named[debit_registry(h,r,u).memory,bag,0,0,survivors],Budget(perform(h,Release(u)),append(owner_rows(rest),survivors))]]]]]]]:
    good=prior.heap.good
    tail=append(owner_rows(rest),survivors)
    pay=to_pays(h,Cons(u,tail),budget)
    owned:Eq[1<=h.owners(u),True]=linear(can_pay(lambda v:every(v),h.owners,u,tail,pay,Refl()))
    positive=header_positive(h.counts(u),h.owners(u),into(h.edges,u),h.held(u),owned,good.exact(u))
    cut=debit_queue(h,r.memory,cell,u,rest,survivors,queue,queue_apart,good,prior.heap.words,budget)
    observed=full_drop(h,r,edges,cells,u,owned,positive,prior,agreement,objects,live)
    next=debit_registry(h,r,u)
    named=suffix_frame(r.memory,next.memory,bag,0,0,survivors,array,lambda o:put_away(r.memory,u,0,Count(nonneg(monus(h.counts(u),1))),bag,o,
        rewrite(array_apart,and_false(o==0))))
    return Both(actual_read_release(r.memory,cell,u,rest,queue,next.memory,cut.left),Both(observed.left,
        Both(observed.right.left,Both(observed.right.right.left,Both(observed.right.right.right,
            Both(cut.right.right.right.right,Both(named,cut.right.right.right.left)))))))
