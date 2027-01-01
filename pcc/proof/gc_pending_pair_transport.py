"""Carry the real deferred pending pair across append, polls and node frees."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Type,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Unit,Tt,trans,cong
from pcc.proof.memory import Memory,Cell,Link
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,head
from pcc.proof.gc_ready_initial_fifo import PhysicalCut,last_cell,joined_queue
from pcc.proof.gc_callback_append_frame import after_private
from pcc.proof.gc_callback_append_run import Run
from pcc.proof.gc_callback_append_actual_suffix import dropped_items
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_private_raw_free_observed import free_word
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster
from pcc.proof.gc_callback_private_block_frame import MixedApart,mixed_frame
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.gc_postappend_before_drain import PreludeRun,PreludeEnd,PreludeNode,PreludePoll
from pcc.proof.collector_dispose import Deal
from pcc.proof.memory import Out


def PairWords(m:Memory,p:Nat,rows:List[QueueRow])->Type:
    return And[Eq[m.heap(p)(0),Link(head(rows))],Eq[m.heap(p)(8),Link(last_cell(rows))]]


def append_pair(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects],b:Nat,count:Nat,index:Nat,records:List[Record],end:Memory,final:Nat,
        run:Run[r.memory,b,count,0,d.j.bag,index,dropped_items(records),end,final],
        apart:And[Eq[cut.pending_pair==d.j.bag,False],Eq[cut.pending_pair==b,False]])->PairWords(
            retired_memory(end,b),cut.pending_pair,joined_queue(early,late)):
    return Both(trans(after_private(r.memory,b,count,d.j.bag,index,dropped_items(records),end,final,run,cut.pending_pair,0,apart),cut.current_head),
        trans(after_private(r.memory,b,count,d.j.bag,index,dropped_items(records),end,final,run,cut.pending_pair,8,apart),cut.current_tail))


def PairProtected(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known],pair:Nat)->Type:
    match nodes,history:
        case Nil(),PreludeEnd():return Unit
        case Cons(node,rest),PreludeNode(_,_,_,_,_,_,_,_,tail):
            return And[Eq[pair==node,False],PairProtected(bag,desk,start,suc(i),rest,fifo,survivors,h,
                Image(retired_memory(r.memory,node),r.block_of,r.read),edges,cells,objects,end_i,end,final,last,out,known,tail,pair)]
        case _,PreludePoll(middle,mid_registry,mid_edges,mid_cells,actual,_,_,_,_,tail):
            return And[MixedApart(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,pair),
                PairProtected(bag,desk,start,i,nodes,fifo,survivors,middle,mid_registry,mid_edges,mid_cells,
                    mixed_roster(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,objects),
                    end_i,end,final,last,out,known,tail,pair)]


def pair_word_after(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known],
        pair:Nat,o:Nat,protected:PairProtected(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known,
            history,pair))->Eq[final.memory.heap(pair)(o),r.memory.heap(pair)(o)]:
    match nodes,history:
        case Nil(),PreludeEnd():return Refl()
        case Cons(node,rest),PreludeNode(_,_,_,_,_,_,_,_,tail):
            return trans(pair_word_after(bag,desk,start,suc(i),rest,fifo,survivors,h,Image(retired_memory(r.memory,node),r.block_of,r.read),
                edges,cells,objects,end_i,end,final,last,out,known,tail,pair,o,protected.right),free_word(r.memory,node,pair,o,protected.left))
        case _,PreludePoll(middle,mid_registry,mid_edges,mid_cells,actual,_,_,_,_,tail):
            return trans(pair_word_after(bag,desk,start,i,nodes,fifo,survivors,middle,mid_registry,mid_edges,mid_cells,
                mixed_roster(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,objects),end_i,end,final,last,out,known,tail,pair,o,
                    protected.right),mixed_frame(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,pair,o,protected.left))


def pair_after_desk(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known],
        pair:Nat,protected:PairProtected(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known,history,pair),
        initial:PairWords(r.memory,pair,fifo),desk_apart:Eq[pair==desk,False])->PairWords(retired_memory(final.memory,desk),pair,fifo):
    return Both(trans(free_word(final.memory,desk,pair,0,desk_apart),
        trans(pair_word_after(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known,
            history,pair,0,protected),initial.left)),
        trans(free_word(final.memory,desk,pair,8,desk_apart),
        trans(pair_word_after(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known,
            history,pair,8,protected),initial.right)))


# The desk has been freed before the actual borrowed-level release. A
# mutator history admitted across that release is not the old node loop;
# derive the same private invariants from its exact physical events.
from pcc.proof.memory import At,Done,load_ptr,is_null
from pcc.proof.runtime import Pi
from pcc.proof.collector_refinement import reads_ptr
from pcc.proof.gc_deferred_fifo_state import PendingFIFO,AtFIFO
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_mixed_lifecycle_live import mixed_live
from pcc.proof.gc_deferred_queue_physical_rows import owner_rows,queue_framed
from pcc.proof.gc_deferred_queue_callback_frame import QueueHistoryApart,queue_callback_frame
from pcc.proof.gc_private_tail_callback_frame import callback_suffix
from pcc.proof.gc_private_tail_callback_transition import actual_segment
from pcc.proof.gc_private_tail_credit_history import PrivateRun,private_budget_run
from pcc.proof.gc_source_mutator_history import source_run
from pcc.proof.callback_hold_ownership import append
from pcc.proof.private_return_source import release_needed,table_at_release,world_at_release,table_at_return,world_at_return
from pcc.proof.private_return import tail_returns_caller_depths
from pcc.proof.table_callback_handoff import releases_every_level,world_releases_every_level
from pcc.proof.collector_finish import size_of


def pending_bit(rows:List[QueueRow])->Nat:
    return 0 if is_null(head(rows)) else 1


def exact_pending_read(m:Memory,pair:Nat,rows:List[QueueRow],words:PairWords(m,pair,rows))->Eq[
        load_ptr(m,At(pair,0),0),Done(m,head(rows))]:
    return reads_ptr(m,At(pair,0),0,head(rows),words.left)


def tail_scope_open(final:Nat,rows:List[QueueRow],table:Nat,world:Nat)->And[
        Eq[table_at_release(final,pending_bit(rows),table),0 if release_needed(final,pending_bit(rows)) else table],
        Eq[world_at_release(final,pending_bit(rows),world),0 if release_needed(final,pending_bit(rows)) else world]]:
    match final,rows:
        case 0,Nil():return Both(Refl(),Refl())
        case 0,Cons(_, _):return Both(releases_every_level(table),world_releases_every_level(world))
        case _,_:
            return Both(releases_every_level(table),world_releases_every_level(world))


def actual_tail_open(final:Nat,survivors:List[Nat],rows:List[QueueRow],table:Nat,world:Nat,
        exact:Eq[final,size_of(survivors)])->And[
            Eq[table_at_release(final,pending_bit(rows),table),0 if release_needed(size_of(survivors),pending_bit(rows)) else table],
            Eq[world_at_release(final,pending_bit(rows),world),0 if release_needed(size_of(survivors),pending_bit(rows)) else world]]:
    opened=tail_scope_open(final,rows,table,world)
    return Both(trans(opened.left,cong(lambda n:0 if release_needed(n,pending_bit(rows)) else table,exact)),
        trans(opened.right,cong(lambda n:0 if release_needed(n,pending_bit(rows)) else world,exact)))


def actual_tail_restore(final:Nat,rows:List[QueueRow],table:Nat,world:Nat)->And[
        Eq[table_at_return(final,pending_bit(rows),table),table],Eq[world_at_return(final,pending_bit(rows),world),world]]:
    return tail_returns_caller_depths(final,pending_bit(rows),table,world)


def resumed_pending(bag:Nat,pair:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        before:PendingFIFO[bag,rows,rows,survivors,h,r,edges,cells,objects],pair_words:PairWords(r.memory,pair,rows),
        end:Heap,final:Registry,last:List[Edge],out:CellTable,actual:Mixed[h,r,edges,cells,end,final,last,out],
        queue_history:QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,rows),
        bag_history:MixedApart(h,r,edges,cells,end,final,last,out,actual,bag),
        pair_history:MixedApart(h,r,edges,cells,end,final,last,out,actual,pair),
        owned:PrivateRun(h,end,append(owner_rows(rows),survivors),source_run(h,end,actual_segment(h,r,edges,cells,end,final,last,out,
            actual,before.observed,before.agreed))))->And[
                PendingFIFO[bag,rows,rows,survivors,end,final,last,out,mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)],
                PairWords(final.memory,pair,rows)]:
    result=mixed_observed(h,r,edges,cells,end,final,last,out,before.observed,before.agreed,actual)
    live=mixed_live(h,r,edges,cells,end,final,last,out,actual,before.observed,before.agreed,objects,before.live)
    queue=queue_framed(r.memory,final.memory,rows,before.queue,queue_callback_frame(h,r,edges,cells,end,final,last,out,actual,rows,queue_history))
    array=callback_suffix(h,r,edges,cells,end,final,last,out,actual,bag,0,0,survivors,before.array,bag_history)
    budget=private_budget_run(h,end,append(owner_rows(rows),survivors),source_run(h,end,actual_segment(h,r,edges,cells,end,final,last,out,
        actual,before.observed,before.agreed)),owned,before.budget)
    return Both(AtFIFO(result.left,result.right.left,live,queue,array,budget),
        Both(trans(mixed_frame(h,r,edges,cells,end,final,last,out,actual,pair,0,pair_history),pair_words.left),
            trans(mixed_frame(h,r,edges,cells,end,final,last,out,actual,pair,8,pair_history),pair_words.right)))


# Compose the same node history and the same pending pair, not two
# independently chosen post-prelude snapshots.
from pcc.proof.gc_postappend_before_drain import NodePending,prelude_finished
from pcc.proof.gc_deferred_queue_physical_rows import QueueApart
from pcc.proof.memory import free,is_gone


def prelude_and_pair(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        prior:NodePending[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects],
        history:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known],
        pair:Nat,protected:PairProtected(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,
            end_i,end,final,last,out,known,history,pair),initial:PairWords(r.memory,pair,fifo),desk_apart:Eq[pair==desk,False],
        present:Eq[is_gone(final.memory.heap(desk)(0)),False],bag_apart:Eq[bag==desk,False],queue_apart:QueueApart(desk,fifo),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==desk,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[final.read(key)==0,False],Eq[final.block_of(final.read(key))==desk,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==desk,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[known(q),True],Eq[q==desk,False]]])->And[
            Eq[free(final.memory,At(desk,0)),Done(retired_memory(final.memory,desk),Tt())],
            And[PendingFIFO[bag,fifo,fifo,survivors,end,Image(retired_memory(final.memory,desk),final.block_of,final.read),last,out,known],
                PairWords(retired_memory(final.memory,desk),pair,fifo)]]:
    removed=prelude_finished(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known,
        prior,history,present,bag_apart,queue_apart,counted_apart,resident_apart,cell_apart,object_apart)
    pair_ends=pair_after_desk(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known,
        history,pair,protected,initial,desk_apart)
    return Both(removed.left,Both(removed.right,pair_ends))


from pcc.proof.gc_deferred_fifo_detach_observed import observed_detach
from pcc.proof.gc_deferred_queue_detach import detached
from pcc.proof.deferred_queue_words_source import detach_queue


def resume_and_detach(bag:Nat,pair:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        before:PendingFIFO[bag,rows,rows,survivors,h,r,edges,cells,objects],pair_words:PairWords(r.memory,pair,rows),
        end:Heap,final:Registry,last:List[Edge],out:CellTable,actual:Mixed[h,r,edges,cells,end,final,last,out],
        queue_history:QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,rows),
        bag_history:MixedApart(h,r,edges,cells,end,final,last,out,actual,bag),
        pair_history:MixedApart(h,r,edges,cells,end,final,last,out,actual,pair),
        owned:PrivateRun(h,end,append(owner_rows(rows),survivors),source_run(h,end,actual_segment(h,r,edges,cells,end,final,last,out,
            actual,before.observed,before.agreed))),
        queue_apart:QueueApart(pair,rows),bag_apart:Eq[bag==pair,False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==pair,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[final.read(key)==0,False],Eq[final.block_of(final.read(key))==pair,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==pair,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)(q),True],Eq[q==pair,False]]])->And[
            Eq[detach_queue(final.memory,At(pair,0)),Done(detached(final.memory,pair),head(rows))],
            PendingFIFO[bag,rows,rows,survivors,end,Image(detached(final.memory,pair),final.block_of,final.read),last,out,
                mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)]]:
    opened=resumed_pending(bag,pair,rows,survivors,h,r,edges,cells,objects,before,pair_words,end,final,last,out,actual,
        queue_history,bag_history,pair_history,owned)
    result=observed_detach(bag,pair,rows,survivors,end,final,last,out,mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects),
        opened.left,last_cell(rows),opened.right.left,opened.right.right,queue_apart,bag_apart,
        counted_apart,resident_apart,cell_apart,object_apart)
    return Both(result.left,result.right.left)


def actual_tail_gate(m:Memory,pair:Nat,rows:List[QueueRow],words:PairWords(m,pair,rows),
        final:Nat,survivors:List[Nat],table:Nat,world:Nat,exact:Eq[final,size_of(survivors)])->And[
            Eq[load_ptr(m,At(pair,0),0),Done(m,head(rows))],
            And[Eq[table_at_release(final,pending_bit(rows),table),0 if release_needed(size_of(survivors),pending_bit(rows)) else table],
                Eq[world_at_release(final,pending_bit(rows),world),0 if release_needed(size_of(survivors),pending_bit(rows)) else world]]]:
    return Both(exact_pending_read(m,pair,rows,words),actual_tail_open(final,survivors,rows,table,world,exact))


def null_append_pair(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects])->PairWords(r.memory,cut.pending_pair,joined_queue(early,late)):
    return Both(cut.current_head,cut.current_tail)
