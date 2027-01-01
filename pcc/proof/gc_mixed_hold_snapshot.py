"""Connect actual mixed allocation history and actual holds to a stopped deal.

The observed collector hold result updates the same physical memory,
registry, modeled hold bits and count words. The exact completed-object
roster derives snapshot liveness including ordinary reusable cell
identities; no independent post-hold model bitmap or count equality is
assumed. Root protections and full actual roster/cut coverage remain
separate witnesses, as do later callback and retirement cuts.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,And,Both,List,trans,sym,subst,cong
from pcc.proof.memory import Memory,Flags,Count,Out,is_gone
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collection import Edge
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_hold import Answered,raised
from pcc.proof.collector_settle import Once
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_root_inventory_ledger import SlotCredits,GroupCredits,FrameCredits,inventory_refs,roots_from_inventory
from pcc.proof.gc_root_publication_ledger import Ledger
from pcc.proof.gc_snapshot_physical_agreement import sound_from_physical_snapshot
from pcc.proof.gc_registry_source_history import Registry,Image,Residents,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_sources,join_registries
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster,mixed_live
from pcc.proof.gc_actual_hold_history import hold_lives
from pcc.proof.gc_collector_hold_history import hold_all
from pcc.proof.gc_hold_physical_registry import hold_registry,hold_storage


def stopped_mixed_hold(d:Deal,start:Heap,initial_r:Registry,edges:List[Edge],initial_cells:CellTable,
        h:Heap,r:Registry,cells:CellTable,initial:JointObservation[start,initial_r,edges],
        cell_start:CellAgreement(start,initial_r.memory,initial_cells),objects:Fn[Nat,Bool],
        object_start:ObjectLive(start,initial_r.memory,objects),
        history:Mixed[start,initial_r,edges,initial_cells,h,r,snapshot_edges(d),cells],
        g:Fn[Nat,Flags],code:Int,out:Out[Int],
        answer:Answered[row_ground(d.j.s.w,d.j.s.k,h.live,r.memory),g,raised(h.counts,d.items),code,out],
        once:Once(d.items),live:Pi[Nat,lambda q:Fn[Eq[listed(q,d.items),True],Eq[h.live(q),True]]],
        fresh:Pi[Nat,lambda q:Eq[h.held(q),False]],
        same_memory:Eq[answer.after,d.j.s.base],
        actual_roster:Pi[Nat,lambda q:Eq[d.live(q),
            mixed_roster(start,initial_r,edges,initial_cells,h,r,snapshot_edges(d),cells,history,objects)(q)
                and not is_gone(answer.after.heap(q)(0))]],
        header:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.base.heap(q)(0),Count(nonneg(d.counts(q)))]]],
        absent:Pi[Nat,lambda q:Fn[Eq[d.live(q),False],Eq[d.counts(q),0]]],
        roots:Roots,own:Fn[Nat,Flags],same_roots:Pi[Nat,lambda q:Eq[d.rooted(q),is_root(roots,own,q)]],
        pins:SlotCredits[hold_all(h,d.items),roots.pins],stack:FrameCredits[hold_all(h,d.items),roots.stack],
        frames:GroupCredits[hold_all(h,d.items),roots.frames],waiting:GroupCredits[hold_all(h,d.items),roots.waiting],
        handles:SlotCredits[hold_all(h,d.items),roots.handles],
        temporary:Nat,other:Fn[Nat,Nat],
        ledger:Ledger(hold_all(h,d.items),inventory_refs(hold_all(h,d.items),roots,pins,stack,frames,waiting,handles),temporary,other))->And[
            SourceHistory[start,hold_all(h,d.items)],And[RegistryHistory[initial_r,Image(answer.after,r.block_of,r.read)],
                And[Residents(Image(answer.after,r.block_of,r.read)),Sound[before(observed_deal(d))]]]]:
    merged=mixed_observed(start,initial_r,edges,initial_cells,h,r,snapshot_edges(d),cells,initial,cell_start,history)
    universe=mixed_roster(start,initial_r,edges,initial_cells,h,r,snapshot_edges(d),cells,history,objects)
    before_live=mixed_live(start,initial_r,edges,initial_cells,h,r,snapshot_edges(d),cells,history,initial,cell_start,objects,object_start)
    acquired=hold_registry(d.j.s.w,d.j.s.k,h,r,snapshot_edges(d),d.items,g,code,out,answer,merged.left,once,live,fresh)
    model=hold_all(h,d.items)
    liveness:ObjectLive(model,answer.after,universe)=lambda q:trans(hold_lives(h,d.items,q),
        trans(before_live(q),sym(cong(lambda seen:universe(q) and seen,
            hold_storage(d.j.s.w,d.j.s.k,h,r.memory,d.items,g,code,out,answer,merged.left.heap.words,lambda x:x,q)))))
    same_lives:Pi[Nat,lambda q:Eq[d.live(q),model.live(q)]]=lambda q:trans(actual_roster(q),sym(liveness(q)))
    words:CountWords(model,d.j.s.base)=subst(lambda m:CountWords(model,m),same_memory,acquired.left.heap.words)
    good=acquired.left.heap.good
    root_live:Pi[Nat,lambda q:Fn[Eq[d.rooted(q),True],Eq[model.live(q),True]]]=lambda q:lambda here:roots_from_inventory(
        model,roots,own,good,temporary,other,pins,stack,frames,waiting,handles,ledger,q,trans(sym(same_roots(q)),here))
    return Both(join_sources(start,h,model,merged.right.right.left,acquired.right.left),
        Both(join_registries(initial_r,r,Image(answer.after,r.block_of,r.read),merged.right.right.right,acquired.right.right.left),
            Both(acquired.left.resident,sound_from_physical_snapshot(d,model,good,words,same_lives,header,absent,
                acquired.left.heap.graph,lambda q:sym(acquired.right.right.right(q)),root_live))))
