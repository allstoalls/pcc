"""The physical post-drain header observation determines release counts.

The exact source prefix and the registry/cell observation use the same
pre-release memory. The surviving object's header is therefore read
once by both proofs. Physical live identity and that header's existence
determine liveness, instead of independent model/count hypotheses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,trans,sym,cong,List
from pcc.proof.collection import Edge
from pcc.proof.memory import Memory,Cell,Count,is_gone
from pcc.proof.arithmetic import both
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_dispose import Deal,remains,twice_less
from pcc.proof.gc_disposal_pre_release import BeforeRelease
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_raw_live_identity import ObjectLive


def count_identity(a:Nat,b:Nat,same:Eq[Count(nonneg(a)),Count(nonneg(b))])->Eq[a,b]:
    match same:
        case Refl():return Refl()


def header(m:Memory,v:Nat)->Cell:
    return m.heap(v)(0)

def actual_remaining(d:Deal,prefix:BeforeRelease[d],h:Heap,r:Registry,edges:List[Edge],
        same:Eq[r.memory,prefix.memory],observed:JointObservation[h,r,edges],
        objects:Fn[Nat,Bool],identity:ObjectLive(h,r.memory,objects),
        admitted:Pi[Nat,lambda v:Fn[Eq[remains(d.j.s.thing,d.j.freed,v),True],Eq[objects(v),True]]],
        v:Nat,here:Eq[remains(d.j.s.thing,d.j.freed,v),True])->And[
            Eq[h.counts(v),twice_less(d)(v)],Eq[h.live(v),True]]:
    word=trans(cong(lambda m:header(m,v),same),prefix.owed.counted(v)(here))
    gone:Eq[is_gone(r.memory.heap(v)(0)),False]=cong(is_gone,word)
    live:Eq[h.live(v),True]=trans(identity(v),rewrite(admitted(v)(here),rewrite(gone,Refl())))
    return Both(count_identity(h.counts(v),twice_less(d)(v),trans(sym(observed.heap.words(v)(live)),word)),live)
