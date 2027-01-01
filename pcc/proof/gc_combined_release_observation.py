"""The actual combined release produces the next physical heap observation.

The counted release model gives up normal and dropped holds once. Its
actual Let and PostRelease proofs describe the same source outcome;
therefore the header frame, model Sound, registry residents, cell roster
and physical object identity all belong to the same ending memory.
Arbitrary zero-count terminal work is a subsequent source history,
not silently included in the decrement-only projection.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Unit,Tt,cong,trans,sym
from pcc.proof.memory import Memory,Out,Done
from pcc.proof.collection import Edge,inside
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.arithmetic import band_left,band_right,both
from pcc.proof.collector_dispose import Deal,after,remains,twice_less
from pcc.proof.collector_finish import Owed,Let
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import dropped
from pcc.proof.gc_drop_owner_rows import drop_owners
from pcc.proof.gc_actual_callback_post_release import PostRelease,final_model
from pcc.proof.gc_actual_callback_release_counts import combined_counts
from pcc.proof.gc_disposal_pre_release_model import pre_release_model
from pcc.proof.gc_release_registry_storage_frame import release_storage
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_ordinary_physical_history import Observed,EdgeWords
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,HeaderFrame,Next,Stop,step_residents
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.managed_registry_heap import physical_live


def owner_release_live(h:Heap,rows:List[Nat],v:Nat)->Eq[drop_owners(h,rows).live(v),h.live(v)]:
    match rows:
        case Nil():return Refl()
        case Cons(u,rest):return owner_release_live(perform(h,Release(u)),rest,v)


def owner_release_edges(h:Heap,rows:List[Nat])->Eq[drop_owners(h,rows).edges,h.edges]:
    match rows:
        case Nil():return Refl()
        case Cons(u,rest):return owner_release_edges(perform(h,Release(u)),rest)


def release_live(d:Deal,records:List[Record],v:Nat)->Eq[final_model(d,records).live(v),pre_release_model(d).live(v)]:
    return owner_release_live(after(d),dropped(outcomes(records)),v)


def release_edges(d:Deal,records:List[Record])->Eq[final_model(d,records).edges,pre_release_model(d).edges]:
    return owner_release_edges(after(d),dropped(outcomes(records)))


def output_memory(fallback:Memory,out:Out[Unit])->Memory:
    match out:
        case Done(m,_):return m
        case _:return fallback


class AfterRelease[d:Deal,records:List[Record],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],out:Out[Unit]](Data):pass


@dataclass(frozen=True)
class ObservedRelease[d:Deal,records:List[Record],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],out:Out[Unit]](
        AfterRelease[d,records,r,edges,cells,objects,out]):
    memory:Memory
    ended:Eq[out,Done(memory,Tt())]
    observed:JointObservation[final_model(d,records),Image(memory,r.block_of,r.read),edges]
    cells_agree:CellAgreement(final_model(d,records),memory,cells)
    object_live:ObjectLive(final_model(d,records),memory,objects)
    registry:RegistryHistory[r,Image(memory,r.block_of,r.read)]


def remaining_live(d:Deal,records:List[Record],roster:Pi[Nat,lambda v:Eq[d.j.s.thing(v),d.live(v)]],v:Nat,
        live:Eq[final_model(d,records).live(v),True])->Eq[remains(d.j.s.thing,d.j.freed,v),True]:
    prior=trans(sym(release_live(d,records,v)),live)
    return both(trans(roster(v),band_right(not d.j.freed(v),d.live(v),prior)),band_left(not d.j.freed(v),d.live(v),prior))


def actual_release_observed(d:Deal,records:List[Record],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        prior:JointObservation[pre_release_model(d),r,edges],cell_before:CellAgreement(pre_release_model(d),r.memory,cells),
        object_before:ObjectLive(pre_release_model(d),r.memory,objects),
        roster:Pi[Nat,lambda v:Eq[d.j.s.thing(v),d.live(v)]],
        old:Owed[lambda v:remains(d.j.s.thing,d.j.freed,v),r.memory,twice_less(d),r.memory],
        out:Out[Unit],actual:Let[lambda v:remains(d.j.s.thing,d.j.freed,v),r.memory,combined_counts(d,records),out],
        post:PostRelease[lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,records),out])->AfterRelease[d,records,r,edges,cells,objects,out]:
    same:Eq[actual.after,post.image]=cong(lambda x:output_memory(r.memory,x),trans(sym(actual.ended),post.ended))
    storage:Pi[Fn[Nat,Nat],lambda keys:Pi[Nat,lambda key:Eq[physical_live(post.image,keys,key),physical_live(r.memory,keys,key)]]]=(
        lambda keys:lambda key:trans(cong(lambda m:physical_live(m,keys,key),sym(same)),
            release_storage(lambda v:remains(d.j.s.thing,d.j.freed,v),r.memory,twice_less(d),combined_counts(d,records),
                r.memory,actual.after,old,actual.owed,keys,key)))
    words:CountWords(final_model(d,records),post.image)=lambda v:lambda live:post.counted(v)(remaining_live(d,records,roster,v,live))
    frame=HeaderFrame(post.image)
    resident=step_residents(r,frame,lambda key:storage(r.block_of)(key),prior.resident)
    graph:EdgeWords(final_model(d,records),edges)=lambda batch:lambda q:trans(prior.heap.graph(batch)(q),cong(lambda es:inside(batch,es,q),sym(release_edges(d,records))))
    observed:JointObservation[final_model(d,records),Image(post.image,r.block_of,r.read),edges]=JointObserved(Observed(post.sound,words,graph),resident)
    return ObservedRelease(post.image,post.ended,observed,
        lambda key:lambda known:Both(trans(release_live(d,records,cells.block(key)),cell_before(key)(known).left),
            trans(storage(cells.block)(key),cell_before(key)(known).right)),
        lambda v:trans(release_live(d,records,v),trans(object_before(v),
            cong(lambda bit:objects(v) and bit,sym(storage(lambda q:q)(v))))),
        Next(frame,lambda key:storage(r.block_of)(key),Stop()))
