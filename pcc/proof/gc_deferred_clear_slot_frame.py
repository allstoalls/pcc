"""Actual raw FIFO append frames the cleared and unchanged managed slots.

The selected clear's post-read witness is transported through the actual
allocation and queue link updates, not inferred from the logical graph.
Raw field storage (e.g. a container's external table) is not necessarily
the allocation's managed object header, so its exact raw-block separation
remains explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Pi,Fn,Type,nonneg
from pcc.proof.prelude import Eq,List,And,trans
from pcc.proof.memory import Memory,At,Field,Slot
from pcc.proof.collection import Member
from pcc.proof.collector_refinement import Layout,Reads
from pcc.proof.gc_field_reads_publication import Rebound
from pcc.proof.gc_clear_owned_slot_observation import removed_refs,cleared_reads,cleared
from pcc.proof.gc_deferred_clear_transfer import nonempty_append_outside
from pcc.proof.gc_deferred_queue_append_empty import appended_empty
from pcc.proof.gc_deferred_queue_empty_frame import empty_append_outside
from pcc.proof.gc_deferred_queue_append_nonempty import appended_nonempty
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow
from pcc.proof.gc_deferred_queue_link_tail import last_cell
from pcc.proof.weak_metadata_reads import preserve_reads


def EmptySlotsApart(m:Memory,p:Nat,slots:List[Slot])->Type:
    return Pi[Nat,lambda q:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[
        Member[Field(At(q,o),role),slots],Eq[role==nonneg(3),False],
        And[Eq[q==m.next,False],Eq[q==p,False]]]]]]


def NonemptySlotsApart(m:Memory,p:Nat,c:Nat,rest:List[QueueRow],slots:List[Slot])->Type:
    return Pi[Nat,lambda q:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[
        Member[Field(At(q,o),role),slots],Eq[role==nonneg(3),False],
        And[Eq[q==m.next,False],And[Eq[q==p,False],Eq[q==last_cell(c,rest),False]]]]]]]


def empty_append_reads(k:Layout,m:Memory,p:Nat,v:Nat,slots:List[Slot],refs:List[Nat],old:Reads[k,m,slots,refs],
        apart:EmptySlotsApart(m,p,slots))->Reads[k,appended_empty(m,p,v),slots,refs]:
    return preserve_reads(k,m,appended_empty(m,p,v),slots,refs,old,
        lambda q:lambda o:lambda role:lambda member:lambda strong:
            empty_append_outside(m,p,v,q,o,apart(q)(o)(role)(member)(strong)))


def nonempty_append_reads(k:Layout,m:Memory,p:Nat,c:Nat,rest:List[QueueRow],v:Nat,slots:List[Slot],refs:List[Nat],old:Reads[k,m,slots,refs],
        apart:NonemptySlotsApart(m,p,c,rest,slots))->Reads[k,appended_nonempty(m,p,c,rest,v),slots,refs]:
    return preserve_reads(k,m,appended_nonempty(m,p,c,rest,v),slots,refs,old,
        lambda q:lambda o:lambda role:lambda member:lambda strong:
            nonempty_append_outside(m,p,c,rest,v,q,o,apart(q)(o)(role)(member)(strong)))


def actual_empty_clear_reads(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,p:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys],apart:EmptySlotsApart(m,p,slots))->Reads[
            k,appended_empty(cleared(m,b,o),p,v),slots,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)]:
    return empty_append_reads(k,cleared(m,b,o),p,v,slots,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit),
        cleared_reads(k,m,b,o,v,new,slots,xs,ys,edit),apart)


def actual_nonempty_clear_reads(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,p:Nat,c:Nat,rest:List[QueueRow],slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys],apart:NonemptySlotsApart(m,p,c,rest,slots))->Reads[
            k,appended_nonempty(cleared(m,b,o),p,c,rest,v),slots,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)]:
    return nonempty_append_reads(k,cleared(m,b,o),p,c,rest,v,slots,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit),
        cleared_reads(k,m,b,o,v,new,slots,xs,ys,edit),apart)
