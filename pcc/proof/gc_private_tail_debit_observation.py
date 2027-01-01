"""One named survivor row produces the physical observation at its decrement cut.

The same private budget pays the physical row read and the checked drop
in the registry/heap history. The next pending words and budget frame
are derived from that exact write, before any user callback can run.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,suc,linear
from pcc.proof.prelude import Eq,Refl,List,Cons,And,Both,Tt
from pcc.proof.memory import At,Done,bind,load_ptr,release
from pcc.proof.collection import Edge,into
from pcc.proof.collector_clear import can_pay
from pcc.proof.collector_yard import every
from pcc.proof.collector_free import Named
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.checked_count_words_source import checked_drop
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,Lifecycle,CheckedDropped,LifecycleEnd,lifecycle_observed
from pcc.proof.gc_legacy_cell_frame import legacy_cells
from pcc.proof.gc_private_tail_count_step import next_count_cut,header_positive
from pcc.proof.gc_private_tail_credit_history import Budget,to_pays


def debit_registry(h:Heap,r:Registry,u:Nat)->Registry:
    return Image(checked_drop(r.memory,u,h.counts(u)),r.block_of,r.read)


def row_observed(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,b:Nat,i:Nat,u:Nat,rest:List[Nat],
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        named:Named[r.memory,b,0,i,Cons(u,rest)],away:Eq[b==u,False],budget:Budget(h,Cons(u,rest)))->And[
        Eq[bind(load_ptr(r.memory,At(b,i*8),0),lambda image:lambda p:release(image,p)),Done(debit_registry(h,r,u).memory,Tt())],
        And[JointObservation[perform(h,Release(u)),debit_registry(h,r,u),edges],
            And[CellAgreement(perform(h,Release(u)),debit_registry(h,r,u).memory,cells),
                And[Named[debit_registry(h,r,u).memory,b,0,suc(i),rest],
                    And[Budget(perform(h,Release(u)),rest),RegistryHistory[r,debit_registry(h,r,u)]]]]]]:
    pay=to_pays(h,Cons(u,rest),budget)
    good=prior.heap.good
    owned:Eq[1<=h.owners(u),True]=linear(can_pay(lambda v:every(v),h.owners,u,rest,pay,Refl()))
    positive=header_positive(h.counts(u),h.owners(u),into(h.edges,u),h.held(u),owned,good.exact(u))
    actual=next_count_cut(h,r.memory,b,i,u,rest,named,away,good,prior.heap.words,pay)
    mid=perform(h,Release(u))
    next=debit_registry(h,r,u)
    part:Lifecycle[h,r,edges,mid,next,edges]=CheckedDropped(u,owned,positive,LifecycleEnd())
    observed=lifecycle_observed(h,r,edges,mid,next,edges,prior,part)
    cell=legacy_cells(h,r,edges,mid,next,edges,part,prior,cells,agreement,Tt())
    return Both(actual.left,Both(observed.left,Both(cell,Both(actual.right.right.right.right,
        Both(lambda q:actual.right.right.right.left(q)(Refl()),observed.right.right)))))
