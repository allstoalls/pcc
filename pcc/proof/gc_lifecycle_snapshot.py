"""A stopped disposal heap from the unified allocation/ownership history.

The actual final physical memory, complete visited edge roster, published
object identities, hold roster and protected stopped roots are the
witnesses. Model liveness, count agreement, edge membership and Sound
are derived rather than supplied as unrelated model-snapshot assumptions.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,And,Both,List,trans,sym,subst
from pcc.proof.memory import Memory,Count,Flags,is_gone
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory,Residents
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,Lifecycle,lifecycle_observed
from pcc.proof.gc_lifecycle_live_identity import roster_after,lifecycle_live
from pcc.proof.gc_snapshot_physical_agreement import sound_from_physical_snapshot
from pcc.proof.gc_root_owner_witnesses import RootSlots,RootGroups,RootFrames,protected_slots,protected_groups,protected_frames
from pcc.proof.gc_actual_root_roster_live import roster_live


def lifecycle_snapshot(d:Deal,start:Heap,registry:Registry,edges:List[Edge],h:Heap,final:Registry,
        initial:JointObservation[start,registry,edges],objects:Fn[Nat,Bool],
        initial_live:ObjectLive(start,registry.memory,objects),
        history:Lifecycle[start,registry,edges,h,final,snapshot_edges(d)],
        same_memory:Eq[final.memory,d.j.s.base],
        actual_roster:Pi[Nat,lambda q:Eq[d.live(q),roster_after(start,registry,edges,h,final,snapshot_edges(d),history,objects)(q)
            and not is_gone(final.memory.heap(q)(0))]],
        header:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.base.heap(q)(0),Count(nonneg(d.counts(q)))]]],
        absent:Pi[Nat,lambda q:Fn[Eq[d.live(q),False],Eq[d.counts(q),0]]],
        holds:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        roots:Roots,own:Fn[Nat,Flags],same_roots:Pi[Nat,lambda q:Eq[d.rooted(q),is_root(roots,own,q)]],
        pins:RootSlots[h,roots.pins],stack:RootFrames[h,roots.stack],frames:RootGroups[h,roots.frames],
        waiting:RootGroups[h,roots.waiting],handles:RootSlots[h,roots.handles])->And[
            SourceHistory[start,h],And[RegistryHistory[registry,final],And[Residents(final),Sound[before(observed_deal(d))]]]]:
    actual=lifecycle_observed(start,registry,edges,h,final,snapshot_edges(d),initial,history)
    good=actual.left.heap.good
    live=lifecycle_live(start,registry,edges,h,final,snapshot_edges(d),history,objects,initial,initial_live)
    same_lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]]=lambda q:trans(actual_roster(q),sym(live(q)))
    words:CountWords(h,d.j.s.base)=subst(lambda m:CountWords(h,m),same_memory,actual.left.heap.words)
    pin_live=protected_slots(h,roots.pins,good,pins)
    stack_live=protected_frames(h,roots.stack,good,stack)
    frame_live=protected_groups(h,roots.frames,good,frames)
    wait_live=protected_groups(h,roots.waiting,good,waiting)
    handle_live=protected_slots(h,roots.handles,good,handles)
    root_live:Pi[Nat,lambda q:Fn[Eq[d.rooted(q),True],Eq[h.live(q),True]]]=lambda q:lambda here:roster_live(h,roots,own,pin_live,stack_live,frame_live,wait_live,handle_live,q,trans(sym(same_roots(q)),here))
    return Both(actual.right.left,Both(actual.right.right,Both(actual.left.resident,
        sound_from_physical_snapshot(d,h,good,words,same_lives,header,absent,actual.left.heap.graph,holds,root_live))))
