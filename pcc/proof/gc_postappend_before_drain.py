"""Retired node storage and intervening polls keep the actual private tail.

The production source appends dropped holds, ends the subset and resumes
the world, then reads/frees its retired node array, polling in the loop.
Only after that does it drain the FIFO and survivor holds. These rules
frame the pending FIFO/array through each admitted postappend physical
operation rather than commuting the node frees with the append.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,suc
from pcc.proof.prelude import Eq,List,Nil,Cons,And,Both,Unit,Tt,trans,cong,sym
from pcc.proof.arithmetic import zero_add
from pcc.proof.memory import Memory,Out,At,Link,Done,bind,load_ptr,free,is_gone
from pcc.proof.collector_refinement import reads_ptr,step
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_free import Named,NamedNext
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueApart,queue_framed,after_cell_free,owner_rows
from pcc.proof.gc_deferred_fifo_state import PendingFIFO,AtFIFO
from pcc.proof.gc_private_raw_free_observed import private_free,free_word
from pcc.proof.gc_private_tail_named_frame import suffix_frame
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_mixed_lifecycle_live import mixed_live,mixed_roster
from pcc.proof.gc_callback_private_block_frame import MixedApart
from pcc.proof.gc_deferred_queue_callback_frame import QueueHistoryApart,queue_callback_frame
from pcc.proof.gc_private_tail_callback_frame import callback_suffix
from pcc.proof.gc_private_tail_callback_transition import actual_segment
from pcc.proof.gc_private_tail_credit_history import PrivateRun,private_budget_run
from pcc.proof.gc_source_mutator_history import source_run
from pcc.proof.callback_hold_ownership import append
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.gc_callback_append_frame import after_private
from pcc.proof.gc_callback_append_run import Run
from pcc.proof.gc_callback_append_actual_suffix import dropped_items
from pcc.proof.callback_hold_ownership_source import Record


class NodePending[bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class AtNodes[bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        NodePending[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects]):
    pending:PendingFIFO[bag,fifo,fifo,survivors,h,r,edges,cells,objects]
    array:Named[r.memory,desk,start,i,nodes]


def append_nodes(m:Memory,b:Nat,count:Nat,bag:Nat,index:Nat,records:List[Record],end:Memory,final:Nat,
        run:Run[m,b,count,0,bag,index,dropped_items(records),end,final],desk:Nat,start:Nat,nodes:List[Nat],
        named:Named[m,desk,start,0,nodes],apart:And[Eq[desk==bag,False],Eq[desk==b,False]])->Named[
            retired_memory(end,b),desk,start,0,nodes]:
    return suffix_frame(m,retired_memory(end,b),desk,start,0,nodes,named,
        lambda o:after_private(m,b,count,bag,index,dropped_items(records),end,final,run,desk,o,apart))


def free_node(bag:Nat,desk:Nat,start:Nat,i:Nat,node:Nat,rest:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        prior:NodePending[bag,desk,start,i,Cons(node,rest),fifo,survivors,h,r,edges,cells,objects],
        present:Eq[is_gone(r.memory.heap(node)(0)),False],desk_apart:Eq[desk==node,False],bag_apart:Eq[bag==node,False],
        queue_apart:QueueApart(node,fifo),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==node,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[r.block_of(r.read(key))==node,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[cells.block(key)==node,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q==node,False]]])->And[
            Eq[bind(load_ptr(r.memory,At(desk,start+i*8),0),lambda image:lambda p:free(image,p)),Done(retired_memory(r.memory,node),Tt())],
            NodePending[bag,desk,start,suc(i),rest,fifo,survivors,h,
                Image(retired_memory(r.memory,node),r.block_of,r.read),edges,cells,objects]]:
    pending=prior.pending
    retired=private_free(h,r,edges,cells,node,pending.observed,pending.agreed,objects,pending.live,present,
        counted_apart,resident_apart,cell_apart,object_apart)
    after=retired_memory(r.memory,node)
    match prior.array:
        case NamedNext(word,more):
            actual=trans(cong(lambda read:bind(read,lambda image:lambda p:free(image,p)),
                reads_ptr(r.memory,At(desk,start+i*8),0,At(node,0),word)),retired.left)
            remaining=suffix_frame(r.memory,after,desk,start,suc(i),rest,more,lambda o:free_word(r.memory,node,desk,o,desk_apart))
            array=suffix_frame(r.memory,after,bag,0,0,survivors,pending.array,lambda o:free_word(r.memory,node,bag,o,bag_apart))
            queue=after_cell_free(r.memory,node,fifo,pending.queue,queue_apart)
            return Both(actual,AtNodes(AtFIFO(retired.right.left,retired.right.right.left,retired.right.right.right.left,
                queue,array,pending.budget),remaining))


def poll_nodes(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        prior:NodePending[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,actual:Mixed[h,r,edges,cells,end,final,last,out],
        queue_history:QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,fifo),
        bag_history:MixedApart(h,r,edges,cells,end,final,last,out,actual,bag),
        desk_history:MixedApart(h,r,edges,cells,end,final,last,out,actual,desk),
        owned:PrivateRun(h,end,append(owner_rows(fifo),survivors),source_run(h,end,actual_segment(h,r,edges,cells,end,final,last,out,
            actual,prior.pending.observed,prior.pending.agreed))))->NodePending[bag,desk,start,i,nodes,fifo,survivors,end,final,last,out,
                mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)]:
    pending=prior.pending
    result=mixed_observed(h,r,edges,cells,end,final,last,out,pending.observed,pending.agreed,actual)
    live=mixed_live(h,r,edges,cells,end,final,last,out,actual,pending.observed,pending.agreed,objects,pending.live)
    queue=queue_framed(r.memory,final.memory,fifo,pending.queue,queue_callback_frame(h,r,edges,cells,end,final,last,out,actual,fifo,queue_history))
    array=callback_suffix(h,r,edges,cells,end,final,last,out,actual,bag,0,0,survivors,pending.array,bag_history)
    node_array=callback_suffix(h,r,edges,cells,end,final,last,out,actual,desk,start,i,nodes,prior.array,desk_history)
    reserve=private_budget_run(h,end,append(owner_rows(fifo),survivors),source_run(h,end,actual_segment(h,r,edges,cells,end,final,last,out,
        actual,pending.observed,pending.agreed)),owned,pending.budget)
    return AtNodes(AtFIFO(result.left,result.right.left,live,queue,array,reserve),node_array)


def free_desk(bag:Nat,desk:Nat,start:Nat,i:Nat,fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        prior:NodePending[bag,desk,start,i,Nil(),fifo,survivors,h,r,edges,cells,objects],
        present:Eq[is_gone(r.memory.heap(desk)(0)),False],bag_apart:Eq[bag==desk,False],
        queue_apart:QueueApart(desk,fifo),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==desk,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[r.block_of(r.read(key))==desk,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[cells.block(key)==desk,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q==desk,False]]])->And[
            Eq[free(r.memory,At(desk,0)),Done(retired_memory(r.memory,desk),Tt())],
            PendingFIFO[bag,fifo,fifo,survivors,h,Image(retired_memory(r.memory,desk),r.block_of,r.read),edges,cells,objects]]:
    pending=prior.pending
    retired=private_free(h,r,edges,cells,desk,pending.observed,pending.agreed,objects,pending.live,present,
        counted_apart,resident_apart,cell_apart,object_apart)
    array=suffix_frame(r.memory,retired_memory(r.memory,desk),bag,0,0,survivors,pending.array,
        lambda o:free_word(r.memory,desk,bag,o,bag_apart))
    queue=after_cell_free(r.memory,desk,fifo,pending.queue,queue_apart)
    return Both(retired.left,AtFIFO(retired.right.left,retired.right.right.left,retired.right.right.right.left,queue,array,pending.budget))


class PreludeRun[bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class PreludeEnd[bag:Nat,desk:Nat,start:Nat,i:Nat,fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        PreludeRun[bag,desk,start,i,Nil(),fifo,survivors,h,r,edges,cells,objects,i,h,r,edges,cells,objects]):pass


@dataclass(frozen=True)
class PreludeNode[bag:Nat,desk:Nat,start:Nat,i:Nat,node:Nat,rest:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](
        PreludeRun[bag,desk,start,i,Cons(node,rest),fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known]):
    present:Eq[is_gone(r.memory.heap(node)(0)),False]
    desk_apart:Eq[desk==node,False]
    bag_apart:Eq[bag==node,False]
    queue_apart:QueueApart(node,fifo)
    counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[q==node,False]]]
    resident_apart:Pi[Nat,lambda key:Fn[Eq[r.read(key)==0,False],Eq[r.block_of(r.read(key))==node,False]]]
    cell_apart:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[cells.block(key)==node,False]]]
    object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],Eq[q==node,False]]]
    tail:PreludeRun[bag,desk,start,suc(i),rest,fifo,survivors,h,Image(retired_memory(r.memory,node),r.block_of,r.read),edges,cells,objects,
        end_i,end,final,last,out,known]


@dataclass(frozen=True)
class PreludePoll[bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](
        PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known]):
    middle:Heap
    mid_registry:Registry
    mid_edges:List[Edge]
    mid_cells:CellTable
    actual:Mixed[h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells]
    queue_history:QueueHistoryApart(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,fifo)
    bag_history:MixedApart(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,bag)
    desk_history:MixedApart(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,desk)
    owned:Pi[NodePending[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects],lambda prior:
        PrivateRun(h,middle,append(owner_rows(fifo),survivors),source_run(h,middle,
            actual_segment(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,
                prior.pending.observed,prior.pending.agreed)))]
    tail:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,middle,mid_registry,mid_edges,mid_cells,
        mixed_roster(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,objects),end_i,end,final,last,out,known]


def nodes_drained(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        prior:NodePending[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects],
        history:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known])->NodePending[
            bag,desk,start,end_i,Nil(),fifo,survivors,end,final,last,out,known]:
    match nodes,history:
        case Nil(),PreludeEnd():return prior
        case Cons(node,rest),PreludeNode(present,desk_apart,bag_apart,queue_apart,counted_apart,resident_apart,cell_apart,object_apart,tail):
            removed=free_node(bag,desk,start,i,node,rest,fifo,survivors,h,r,edges,cells,objects,prior,
                present,desk_apart,bag_apart,queue_apart,counted_apart,resident_apart,cell_apart,object_apart)
            return nodes_drained(bag,desk,start,suc(i),rest,fifo,survivors,h,Image(retired_memory(r.memory,node),r.block_of,r.read),
                edges,cells,objects,end_i,end,final,last,out,known,removed.right,tail)
        case _,PreludePoll(middle,mid_registry,mid_edges,mid_cells,actual,queue_history,bag_history,desk_history,owned,tail):
            next=poll_nodes(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,prior,
                middle,mid_registry,mid_edges,mid_cells,actual,queue_history,bag_history,desk_history,owned(prior))
            return nodes_drained(bag,desk,start,i,nodes,fifo,survivors,middle,mid_registry,mid_edges,mid_cells,
                mixed_roster(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,objects),end_i,end,final,last,out,known,next,tail)


def prelude_finished(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        prior:NodePending[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects],
        history:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known],
        present:Eq[is_gone(final.memory.heap(desk)(0)),False],bag_apart:Eq[bag==desk,False],queue_apart:QueueApart(desk,fifo),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==desk,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[final.read(key)==0,False],Eq[final.block_of(final.read(key))==desk,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==desk,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[known(q),True],Eq[q==desk,False]]])->And[
            Eq[free(final.memory,At(desk,0)),Done(retired_memory(final.memory,desk),Tt())],
            PendingFIFO[bag,fifo,fifo,survivors,end,Image(retired_memory(final.memory,desk),final.block_of,final.read),last,out,known]]:
    return free_desk(bag,desk,start,end_i,fifo,survivors,end,final,last,out,known,
        nodes_drained(bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known,prior,history),
        present,bag_apart,queue_apart,counted_apart,resident_apart,cell_apart,object_apart)


from pcc.proof.runtime import linear
from pcc.proof.collector_dispose import Deal
from pcc.proof.collector_plan import nodes_of
from pcc.proof.collector_settle import left_of
from pcc.proof.collector_finish import size_of
from pcc.proof.collector_batch import length
from pcc.proof.callback_hold_ownership_source import outcomes
from pcc.proof.callback_hold_ownership import releases
from pcc.proof.callback_append_release_source import append_records
from pcc.proof.gc_revalidated_batch_once import revalidated_objects
from pcc.proof.gc_callback_release_suffix import ActualVerdicts
from pcc.proof.gc_callback_actual_append_release_run import returned_count
from pcc.proof.gc_ready_initial_fifo import PhysicalCut,tail_heap,joined_queue


def begin_nodes(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects],records:List[Record],verdicts:ActualVerdicts[d.j.freed,records],
        b:Nat,count:Nat,end:Memory,final:Nat,
        run:Run[r.memory,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),dropped_items(records),end,final],
        appended:And[Eq[append_records(length(dropped_items(records)),r.memory,At(b,0),count,d.j.bag,
                size_of(left_of(d.j.freed,revalidated_objects(records)))),Done(retired_memory(end,b),final)],
            PendingFIFO[d.j.bag,joined_queue(early,late),joined_queue(early,late),releases(outcomes(records)),tail_heap(d,late),
                Image(retired_memory(end,b),r.block_of,r.read),edges,cells,objects]],
        desk_frame:Pi[Nat,lambda o:Eq[r.memory.heap(d.j.desk)(o),cut.logical.cut.memory.heap(d.j.desk)(o)]],
        desk_apart:And[Eq[d.j.desk==d.j.bag,False],Eq[d.j.desk==b,False]])->And[
            Eq[final,size_of(releases(outcomes(records)))],
            NodePending[d.j.bag,d.j.desk,d.j.start,0,nodes_of(d.j.s.k,d.j.freed,d.items),joined_queue(early,late),releases(outcomes(records)),
                tail_heap(d,late),Image(retired_memory(end,b),r.block_of,r.read),edges,cells,objects]]:
    index=size_of(left_of(d.j.freed,revalidated_objects(records)))
    nodes=nodes_of(d.j.s.k,d.j.freed,d.items)
    framed=suffix_frame(cut.logical.cut.memory,r.memory,d.j.desk,d.j.start,0,nodes,cut.logical.cut.nodes,desk_frame)
    named=append_nodes(r.memory,b,count,d.j.bag,index,records,end,final,run,d.j.desk,d.j.start,nodes,framed,desk_apart)
    size=returned_count(d,records,verdicts,r.memory,b,count,end,final,run)
    return Both(size,AtNodes(appended.right,named))


def prelude_cursor(bag:Nat,desk:Nat,start:Nat,i:Nat,nodes:List[Nat],fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:PreludeRun[bag,desk,start,i,nodes,fifo,survivors,h,r,edges,cells,objects,end_i,end,final,last,out,known])->Eq[end_i,i+size_of(nodes)]:
    match nodes,history:
        case Nil(),PreludeEnd():return linear()
        case Cons(node,rest),PreludeNode(_,_,_,_,_,_,_,_,tail):
            return linear(prelude_cursor(bag,desk,start,suc(i),rest,fifo,survivors,h,Image(retired_memory(r.memory,node),r.block_of,r.read),
                edges,cells,objects,end_i,end,final,last,out,known,tail))
        case _,PreludePoll(middle,mid_registry,mid_edges,mid_cells,actual,_,_,_,_,tail):
            return prelude_cursor(bag,desk,start,i,nodes,fifo,survivors,middle,mid_registry,mid_edges,mid_cells,
                mixed_roster(h,r,edges,cells,middle,mid_registry,mid_edges,mid_cells,actual,objects),end_i,end,final,last,out,known,tail)


from pcc.proof.gc_survivor_tail_run import SurvivorDrain,NoSurvivors,NextSurvivor
from pcc.proof.gc_private_tail_debit_observation import debit_registry
from pcc.proof.heap_safety import Release,perform


def survivor_cursor(bag:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:SurvivorDrain[bag,i,rows,h,r,edges,cells,objects,end_i,end,final,last,out,known])->Eq[end_i,i+size_of(rows)]:
    match rows,history:
        case Nil(),NoSurvivors():return linear()
        case Cons(u,rest),NextSurvivor(middle,mid_registry,mid_edges,mid_cells,step,tail):
            return linear(survivor_cursor(bag,suc(i),rest,middle,mid_registry,mid_edges,mid_cells,
                mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,step.callback,objects),
                end_i,end,final,last,out,known,tail))


# The source free loop's actual collected count is the first return
# component of the preceding logical clear/free projection. Its actual
# source-event cursor consumes precisely that many retired node pointers.
from pcc.proof.collector_dispose import nodes_total
from pcc.proof.gc_disposal_before_append import result_counts
from pcc.proof.runtime import nonneg


def actual_node_limit(d:Deal,bag:Nat,fifo:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:PreludeRun[bag,d.j.desk,d.j.start,0,nodes_of(d.j.s.k,d.j.freed,d.items),fifo,survivors,h,r,edges,cells,objects,
            end_i,end,final,last,out,known])->Eq[nonneg(end_i),result_counts(d).left]:
    cursor=prelude_cursor(bag,d.j.desk,d.j.start,0,nodes_of(d.j.s.k,d.j.freed,d.items),fifo,survivors,h,r,edges,cells,objects,
        end_i,end,final,last,out,known,history)
    return cong(lambda n:nonneg(n),trans(cursor,sym(nodes_total(d.j.s.k,d.j.freed,d.items))))


def begin_null_nodes(d:Deal,out:Out[Unit],early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PhysicalCut[d,out,early,late,r,edges,cells,objects],
        pending:PendingFIFO[d.j.bag,joined_queue(early,late),joined_queue(early,late),left_of(d.j.freed,d.items),
            tail_heap(d,late),r,edges,cells,objects],
        desk_frame:Pi[Nat,lambda o:Eq[r.memory.heap(d.j.desk)(o),cut.logical.cut.memory.heap(d.j.desk)(o)]])->NodePending[
            d.j.bag,d.j.desk,d.j.start,0,nodes_of(d.j.s.k,d.j.freed,d.items),joined_queue(early,late),left_of(d.j.freed,d.items),
            tail_heap(d,late),r,edges,cells,objects]:
    nodes=nodes_of(d.j.s.k,d.j.freed,d.items)
    named=suffix_frame(cut.logical.cut.memory,r.memory,d.j.desk,d.j.start,0,nodes,cut.logical.cut.nodes,desk_frame)
    return AtNodes(pending,named)
