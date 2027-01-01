"""Connect the same Ready/clear/free/append cut to the physical pending FIFO.

The ordinary disposal projection consumes a logical debit. A real
stopped last-owner transfer does not consume its header word: one owner
per FIFO row newly appended after Ready must be overlaid on that projection.
Rows already outstanding at Ready are existing counted ordinary owners,
not another overlay. The source
history still has to establish that precise overlay and the physical
edge/object/cell roster. We explicitly retain those premises, rather
than equating the logical and physical memory images.

At this cut neither the appended survivor holds nor queued owners have
been returned. Both are paid by the same model: Ready held bits, the exact ordinary-owner
ledger for earlier rows and dropped holds, and the new queue row
multiplicities construct the combined Budget.
Append writes/free only private metadata, so its exact row trace carries
all managed observations and queue words into the pending tail.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,nonneg,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Unit,Tt,trans,cong,sym,subst,Inl,Inr
from pcc.proof.arithmetic import band_left,band_right,not_true
from pcc.proof.memory import Memory,Cell,Count,At,Null,Ptr,Link,Done,is_gone,Out
from pcc.proof.collection import Edge,tally
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_batch import length
from pcc.proof.collector_dispose import Deal,Ready,after,remains,twice_less,two_true
from pcc.proof.collector_clear import refs_to
from pcc.proof.collector_settle import left_of,Once
from pcc.proof.collector_finish import size_of
from pcc.proof.collector_free import Named
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import append,refs_append,dropped,releases,survivors
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_callback_release_suffix import ActualVerdicts,real_survivors
from pcc.proof.gc_disposal_before_append import BeforeAppend,SourceAppend
from pcc.proof.gc_rechecked_ready_prefix import ReadySource
from pcc.proof.gc_disposal_pre_release_model import pre_release_model,pre_release_good,pre_release_count
from pcc.proof.gc_private_tail_hold_transfer import privateized,privateized_sound
from pcc.proof.gc_private_tail_initial_budget import remaining_held
from pcc.proof.collector_refinement import look
from pcc.proof.gc_deferred_owner_heap_overlay import queued,QueueLive,queued_sound
from pcc.proof.gc_private_tail_credit_history import Budget
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,owner_rows,head,QueueWords,QueueApart,QueueFrame,queue_framed
from pcc.proof.gc_deferred_queue_link_tail import last_cell as tail_cell
from pcc.proof.gc_deferred_fifo_state import PendingFIFO,AtFIFO
from pcc.proof.gc_registry_source_history import Registry,Image,Residents,RegistryHistory,history_residents
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_disposal_cell_registry_frame import PhysicalCells
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_ordinary_physical_history import EdgeWords,Observed
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_private_tail_named_frame import suffix_frame
from pcc.proof.gc_callback_append_actual_suffix import dropped_items,actual_combined_array
from pcc.proof.gc_callback_append_run import Run
from pcc.proof.gc_callback_append_frame import after_private,append_observed
from pcc.proof.callback_append_release_source import append_records
from pcc.proof.managed_registry_heap import retired_memory


def tail_heap(d:Deal,new_rows:List[QueueRow])->Heap:
    return queued(privateized(pre_release_model(d)),owner_rows(new_rows))


def joined_queue(early:List[QueueRow],late:List[QueueRow])->List[QueueRow]:
    match early:
        case Nil():return late
        case Cons(row,rest):return Cons(row,joined_queue(rest,late))


def last_cell(rows:List[QueueRow])->Ptr:
    match rows:
        case Nil():return Null()
        case Cons(Row(cell,_),rest):return At(tail_cell(cell,rest),0)


def joined_owners(early:List[QueueRow],late:List[QueueRow])->Eq[owner_rows(joined_queue(early,late)),append(owner_rows(early),owner_rows(late))]:
    match early:
        case Nil():return Refl()
        case Cons(Row(_,owner),rest):return cong(lambda xs:Cons(owner,xs),joined_owners(rest,late))


def queue_refs_split(early:List[QueueRow],late:List[QueueRow],q:Nat)->Eq[
        refs_to(q,owner_rows(joined_queue(early,late))),refs_to(q,owner_rows(early))+refs_to(q,owner_rows(late))]:
    return trans(cong(lambda xs:refs_to(q,xs),joined_owners(early,late)),refs_append(q,owner_rows(early),owner_rows(late)))


def early_overlay_overcounts(d:Deal,early:List[QueueRow],late:List[QueueRow],q:Nat,
        present:Eq[1<=refs_to(q,owner_rows(early)),True])->Eq[
            tail_heap(d,late).counts(q)<tail_heap(d,joined_queue(early,late)).counts(q),True]:
    # The physical Ready count already contains the early owner. A second
    # full queue overlay cannot equal the source's correct late-only count.
    return linear(queue_refs_split(early,late,q),present)


def combined_budget_at(d:Deal,ready:Ready[d],early:List[QueueRow],late:List[QueueRow],records:List[Record],
        verdicts:ActualVerdicts[d.j.freed,records],same:Eq[d.items,revalidated_objects(records)],
        ordinary:Fn[Nat,Nat],ledger:Pi[Nat,lambda q:Eq[
            d.owners(q),refs_to(q,owner_rows(early))+refs_to(q,dropped(outcomes(records)))+ordinary(q)]],q:Nat)->Eq[
            refs_to(q,append(owner_rows(joined_queue(early,late)),releases(outcomes(records))))<=tail_heap(d,late).owners(q),True]:
    normal=trans(cong(lambda xs:refs_to(q,xs),sym(real_survivors(d.j.freed,records,verdicts))),
        trans(cong(lambda xs:refs_to(q,left_of(d.j.freed,xs)),sym(same)),remaining_held(d,ready,q)))
    rows=refs_append(q,owner_rows(joined_queue(early,late)),releases(outcomes(records)))
    split=queue_refs_split(early,late,q)
    holds=refs_append(q,survivors(outcomes(records)),dropped(outcomes(records)))
    match look(pre_release_model(d).held(q)):
        case Inl(yes):
            one:Eq[refs_to(q,survivors(outcomes(records))),1]=trans(normal,cong(lambda bit:tally(bit,0),yes))
            return rewrite(yes,linear(rows,split,holds,one,ledger(q)))
        case Inr(no):
            zero:Eq[refs_to(q,survivors(outcomes(records))),0]=trans(normal,cong(lambda bit:tally(bit,0),no))
            return rewrite(no,linear(rows,split,holds,zero,ledger(q)))


def combined_budget(d:Deal,ready:Ready[d],early:List[QueueRow],late:List[QueueRow],records:List[Record],
        verdicts:ActualVerdicts[d.j.freed,records],same:Eq[d.items,revalidated_objects(records)],
        ordinary:Fn[Nat,Nat],ledger:Pi[Nat,lambda q:Eq[
            d.owners(q),refs_to(q,owner_rows(early))+refs_to(q,dropped(outcomes(records)))+ordinary(q)]])->Budget(
            tail_heap(d,late),append(owner_rows(joined_queue(early,late)),releases(outcomes(records)))):
    return lambda q:combined_budget_at(d,ready,early,late,records,verdicts,same,ordinary,ledger,q)


def add_queue_count(word:Cell,n:Nat)->Cell:
    match word:
        case Count(value):return Count(value+nonneg(n))
        case _:return word


def live_after(d:Deal,fifo:List[QueueRow],same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]],v:Nat,
        live:Eq[tail_heap(d,fifo).live(v),True])->Eq[remains(d.j.s.thing,d.j.freed,v),True]:
    gone=not_true(d.j.freed(v),band_left(not d.j.freed(v),d.live(v),live))
    thing=trans(sym(same(v)),band_right(not d.j.freed(v),d.live(v),live))
    return two_true(d.j.s.thing(v),d.j.freed(v),thing,gone)


def overlay_word(d:Deal,ready:Ready[d],fifo:List[QueueRow],prefix:BeforeAppend[d],m:Memory,
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]],
        overlay:Pi[Nat,lambda q:Fn[Eq[tail_heap(d,fifo).live(q),True],
            Eq[m.heap(q)(0),add_queue_count(prefix.memory.heap(q)(0),refs_to(q,owner_rows(fifo)))]]],
        q:Nat,live:Eq[tail_heap(d,fifo).live(q),True])->Eq[m.heap(q)(0),Count(nonneg(tail_heap(d,fifo).counts(q))) ]:
    kept=live_after(d,fifo,same,q,live)
    gone=not_true(d.j.freed(q),band_right(d.j.s.thing(q),not d.j.freed(q),kept))
    old=prefix.counted(q)(kept)
    delta=refs_to(q,owner_rows(fifo))
    return trans(overlay(q)(live),trans(cong(lambda word:add_queue_count(word,delta),old),
        cong(lambda n:Count(nonneg(n+delta)),pre_release_count(d,ready,q,gone))))


def overlay_count_words(d:Deal,ready:Ready[d],fifo:List[QueueRow],prefix:BeforeAppend[d],m:Memory,
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]],
        overlay:Pi[Nat,lambda q:Fn[Eq[tail_heap(d,fifo).live(q),True],
            Eq[m.heap(q)(0),add_queue_count(prefix.memory.heap(q)(0),refs_to(q,owner_rows(fifo)))]]])->CountWords(tail_heap(d,fifo),m):
    return lambda q:lambda live:overlay_word(d,ready,fifo,prefix,m,same,overlay,q,live)


# Shared physical observations before _append_dropped_holds, not after
# the separate node-retirement loop. Both source witnesses end at this
# exact logical clear/free cut; the overlay relation records the source
# difference in physical header words.
class PhysicalCut[d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class PhysicalReady[d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        PhysicalCut[d,out,early,late,r,edges,cells,objects]):
    ready:ReadySource[d,out]
    logical:SourceAppend[d,out]
    same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]]
    overlay:Pi[Nat,lambda q:Fn[Eq[tail_heap(d,late).live(q),True],
        Eq[r.memory.heap(q)(0),add_queue_count(logical.cut.memory.heap(q)(0),refs_to(q,owner_rows(late)))]]]
    bag_frame:Pi[Nat,lambda o:Eq[r.memory.heap(d.j.bag)(o),logical.cut.memory.heap(d.j.bag)(o)]]
    graph:EdgeWords(tail_heap(d,late),edges)
    first:Registry
    first_memory:Eq[first.memory,d.m]
    first_residents:Residents(first)
    history:RegistryHistory[first,r]
    object_live:ObjectLive(tail_heap(d,late),r.memory,objects)
    physical_cells:PhysicalCells(r.memory,cells)
    cell_object:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[objects(cells.block(key)),True]]]
    pending_pair:Nat
    early_head:Eq[d.m.heap(pending_pair)(0),Link(head(early))]
    early_tail:Eq[d.m.heap(pending_pair)(8),Link(last_cell(early))]
    early_queue:QueueWords[d.m,early]
    current_head:Eq[r.memory.heap(pending_pair)(0),Link(head(joined_queue(early,late)))]
    current_tail:Eq[r.memory.heap(pending_pair)(8),Link(last_cell(joined_queue(early,late)))]
    queue:QueueWords[r.memory,joined_queue(early,late)]
    queue_live:QueueLive(privateized(pre_release_model(d)),owner_rows(late))


def observed_heap(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects])->JointObservation[tail_heap(d,late),r,edges]:
    good=queued_sound(privateized(pre_release_model(d)),owner_rows(late),
        privateized_sound(pre_release_model(d),pre_release_good(d,cut.ready.ready)),cut.queue_live)
    words=overlay_count_words(d,cut.ready.ready,late,cut.logical.cut,r.memory,cut.same,cut.overlay)
    return JointObserved(Observed(good,words,cut.graph),history_residents(cut.first,r,cut.history,cut.first_residents))


def observed_cells(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects])->CellAgreement(tail_heap(d,late),r.memory,cells):
    return lambda key:lambda known:Both(trans(cut.object_live(cells.block(key)),trans(
        cong(lambda bit:bit and not is_gone(r.memory.heap(cells.block(key))(0)),cut.cell_object(key)(known)),
        cut.physical_cells(key)(known))),cut.physical_cells(key)(known))


def queue_after_append(m:Memory,b:Nat,count:Nat,bag:Nat,index:Nat,records:List[Record],end:Memory,final:Nat,
        run:Run[m,b,count,0,bag,index,dropped_items(records),end,final],rows:List[QueueRow],
        apart_bag:QueueApart(bag,rows),apart_b:QueueApart(b,rows))->QueueFrame(m,retired_memory(end,b),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(cell,_),rest):return Both(lambda o:after_private(m,b,count,bag,index,dropped_items(records),end,final,
            run,cell,o,Both(apart_bag.left,apart_b.left)),queue_after_append(m,b,count,bag,index,records,end,final,run,rest,apart_bag.right,apart_b.right))


def observed_normal_prefix(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects],records:List[Record],same:Eq[d.items,revalidated_objects(records)])->Named[
            r.memory,d.j.bag,0,0,left_of(d.j.freed,revalidated_objects(records))]:
    framed=suffix_frame(cut.logical.cut.memory,r.memory,d.j.bag,0,0,left_of(d.j.freed,d.items),
        cut.logical.cut.survivors,cut.bag_frame)
    return subst(lambda items:Named[r.memory,d.j.bag,0,0,left_of(d.j.freed,items)],same,framed)


def append_to_pending(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects],records:List[Record],verdicts:ActualVerdicts[d.j.freed,records],
        same:Eq[d.items,revalidated_objects(records)],ordinary:Fn[Nat,Nat],
        ledger:Pi[Nat,lambda q:Eq[d.owners(q),refs_to(q,owner_rows(early))+refs_to(q,dropped(outcomes(records)))+ordinary(q)]],
        b:Nat,count:Nat,end:Memory,final:Nat,
        run:Run[r.memory,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),dropped_items(records),end,final],
        apart:Eq[d.j.bag==b,False],record_live:Eq[is_gone(end.heap(b)(0)),False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[tail_heap(d,late).live(q),True],And[Eq[q==d.j.bag,False],Eq[q==b,False]]]],
        resident_apart:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],And[
            Eq[r.block_of(r.read(q))==d.j.bag,False],Eq[r.block_of(r.read(q))==b,False]]]],
        cell_apart:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],And[Eq[cells.block(q)==d.j.bag,False],Eq[cells.block(q)==b,False]]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],And[Eq[q==d.j.bag,False],Eq[q==b,False]]]],
        queue_bag:QueueApart(d.j.bag,joined_queue(early,late)),queue_record:QueueApart(b,joined_queue(early,late)))->And[
            Eq[append_records(length(dropped_items(records)),r.memory,At(b,0),count,d.j.bag,
                size_of(left_of(d.j.freed,revalidated_objects(records)))),Done(retired_memory(end,b),final)],
            PendingFIFO[d.j.bag,joined_queue(early,late),joined_queue(early,late),releases(outcomes(records)),tail_heap(d,late),
                Image(retired_memory(end,b),r.block_of,r.read),edges,cells,objects]]:
    index=size_of(left_of(d.j.freed,revalidated_objects(records)))
    appended=actual_combined_array(r.memory,b,count,d.j.bag,index,records,end,final,d.j.freed,verdicts,
        run,observed_normal_prefix(d,out,early,late,r,edges,cells,objects,cut,records,same),Refl(),apart,record_live)
    observed=append_observed(tail_heap(d,late),r,edges,b,count,d.j.bag,index,dropped_items(records),end,final,run,
        observed_heap(d,out,early,late,r,edges,cells,objects,cut),cells,observed_cells(d,out,early,late,r,edges,cells,objects,cut),
        objects,cut.object_live,counted_apart,resident_apart,cell_apart,object_apart)
    queue=queue_framed(r.memory,retired_memory(end,b),joined_queue(early,late),cut.queue,
        queue_after_append(r.memory,b,count,d.j.bag,index,records,end,final,run,joined_queue(early,late),queue_bag,queue_record))
    budget=combined_budget(d,cut.ready.ready,early,late,records,verdicts,same,ordinary,ledger)
    return Both(appended.left,AtFIFO(observed.left,observed.right.right.left,observed.right.right.right,
        queue,appended.right,budget))


from pcc.proof.gc_disposal_before_append import observed_before_append


def physical_from_ready(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        ready:ReadySource[d,out],
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]],
        overlay:Pi[Nat,lambda q:Fn[Eq[tail_heap(d,late).live(q),True],
            Eq[r.memory.heap(q)(0),add_queue_count(observed_before_append(d,out,ready).cut.memory.heap(q)(0),refs_to(q,owner_rows(late)))]]],
        bag_frame:Pi[Nat,lambda o:Eq[r.memory.heap(d.j.bag)(o),observed_before_append(d,out,ready).cut.memory.heap(d.j.bag)(o)]],
        graph:EdgeWords(tail_heap(d,late),edges),first:Registry,first_memory:Eq[first.memory,d.m],
        first_residents:Residents(first),history:RegistryHistory[first,r],
        live:ObjectLive(tail_heap(d,late),r.memory,objects),physical_cells:PhysicalCells(r.memory,cells),
        cell_object:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[objects(cells.block(key)),True]]],
        pending_pair:Nat,early_head:Eq[d.m.heap(pending_pair)(0),Link(head(early))],
        early_tail:Eq[d.m.heap(pending_pair)(8),Link(last_cell(early))],early_queue:QueueWords[d.m,early],
        current_head:Eq[r.memory.heap(pending_pair)(0),Link(head(joined_queue(early,late)))],
        current_tail:Eq[r.memory.heap(pending_pair)(8),Link(last_cell(joined_queue(early,late)))],
        queue:QueueWords[r.memory,joined_queue(early,late)],
        queue_live:QueueLive(privateized(pre_release_model(d)),owner_rows(late)))->PhysicalCut[d,out,early,late,r,edges,cells,objects]:
    return PhysicalReady(ready,observed_before_append(d,out,ready),same,overlay,bag_frame,graph,
        first,first_memory,first_residents,history,live,physical_cells,cell_object,pending_pair,early_head,early_tail,early_queue,current_head,current_tail,queue,queue_live)


# The no-captured-record branch of _append_dropped_holds is a real NULL
# argument, not an allocated empty record block. It neither writes nor
# frees metadata. Only the retained held bits and the deferred FIFO owners
# are outstanding; no dropped callback-hold ledger is added.
def ordinary_budget_at(d:Deal,ready:Ready[d],early:List[QueueRow],late:List[QueueRow],
        ordinary:Fn[Nat,Nat],ledger:Pi[Nat,lambda q:Eq[d.owners(q),refs_to(q,owner_rows(early))+ordinary(q)]],
        q:Nat)->Eq[refs_to(q,append(owner_rows(joined_queue(early,late)),left_of(d.j.freed,d.items)))<=tail_heap(d,late).owners(q),True]:
    normal=remaining_held(d,ready,q)
    rows=refs_append(q,owner_rows(joined_queue(early,late)),left_of(d.j.freed,d.items))
    split=queue_refs_split(early,late,q)
    match look(pre_release_model(d).held(q)):
        case Inl(yes):
            one:Eq[refs_to(q,left_of(d.j.freed,d.items)),1]=trans(normal,cong(lambda bit:tally(bit,0),yes))
            return rewrite(yes,linear(rows,split,one,ledger(q)))
        case Inr(no):
            zero:Eq[refs_to(q,left_of(d.j.freed,d.items)),0]=trans(normal,cong(lambda bit:tally(bit,0),no))
            return rewrite(no,linear(rows,split,zero,ledger(q)))


def ordinary_budget(d:Deal,ready:Ready[d],early:List[QueueRow],late:List[QueueRow],
        ordinary:Fn[Nat,Nat],ledger:Pi[Nat,lambda q:Eq[d.owners(q),refs_to(q,owner_rows(early))+ordinary(q)]])->Budget(
            tail_heap(d,late),append(owner_rows(joined_queue(early,late)),left_of(d.j.freed,d.items))):
    return lambda q:ordinary_budget_at(d,ready,early,late,ordinary,ledger,q)


def null_append_pending(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects],ordinary:Fn[Nat,Nat],
        ledger:Pi[Nat,lambda q:Eq[d.owners(q),refs_to(q,owner_rows(early))+ordinary(q)]],fuel:Nat,count:Nat)->And[
            Eq[append_records(fuel,r.memory,Null(),count,d.j.bag,size_of(left_of(d.j.freed,d.items))),
                Done(r.memory,size_of(left_of(d.j.freed,d.items)))],
            PendingFIFO[d.j.bag,joined_queue(early,late),joined_queue(early,late),left_of(d.j.freed,d.items),tail_heap(d,late),r,edges,cells,objects]]:
    named=suffix_frame(cut.logical.cut.memory,r.memory,d.j.bag,0,0,left_of(d.j.freed,d.items),
        cut.logical.cut.survivors,cut.bag_frame)
    return Both(Refl(),AtFIFO(observed_heap(d,out,early,late,r,edges,cells,objects,cut),
        observed_cells(d,out,early,late,r,edges,cells,objects,cut),cut.object_live,cut.queue,named,
        ordinary_budget(d,cut.ready.ready,early,late,ordinary,ledger)))
