"""One actual checked drop advances the shared heap, registry, cell and object rosters.

Neither terminal reclamation nor callback mutation is included in this
cut. The physical header has changed once, possibly to zero, while
storage and logical allocation identity remain at the exact same
incarnation. Later source retirement is separately admitted.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn
from pcc.proof.prelude import Eq,List,And,Both,Tt
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.checked_count_words_source import checked_drop
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,Lifecycle,CheckedDropped,LifecycleEnd,lifecycle_observed
from pcc.proof.gc_lifecycle_live_identity import lifecycle_live
from pcc.proof.gc_legacy_cell_frame import legacy_cells


def debit_registry(h:Heap,r:Registry,u:Nat)->Registry:
    return Image(checked_drop(r.memory,u,h.counts(u)),r.block_of,r.read)


def full_drop(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,u:Nat,owned:Eq[1<=h.owners(u),True],positive:Eq[1<=h.counts(u),True],
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),objects:Fn[Nat,Bool],
        live:ObjectLive(h,r.memory,objects))->And[JointObservation[perform(h,Release(u)),debit_registry(h,r,u),edges],
            And[CellAgreement(perform(h,Release(u)),debit_registry(h,r,u).memory,cells),
                And[ObjectLive(perform(h,Release(u)),debit_registry(h,r,u).memory,objects),RegistryHistory[r,debit_registry(h,r,u)]]]]:
    middle=perform(h,Release(u))
    next=debit_registry(h,r,u)
    source:Lifecycle[h,r,edges,middle,next,edges]=CheckedDropped(u,owned,positive,LifecycleEnd())
    observed=lifecycle_observed(h,r,edges,middle,next,edges,prior,source)
    return Both(observed.left,Both(legacy_cells(h,r,edges,middle,next,edges,source,prior,cells,agreement,Tt()),
        Both(lifecycle_live(h,r,edges,middle,next,edges,source,objects,prior,live),observed.right.right)))
