"""Induct on source events, deriving each private tail invariant.

The event records below do not assume the next PendingFIFO or
SurvivorPending. They carry the actual Mixed callback history and its
per-event private-block separation/credit obligations, and the exact
source admission for the read/debit/free. Induction invokes the checked
one-step operations from the preceding pending cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,suc,linear,rewrite,impossible
from pcc.proof.prelude import Eq,List,Cons,Nil,And,Both,Tt,Refl,trans,sym,cong,Inl,Inr
from pcc.proof.memory import Memory,Cell,Ptr,At,Null,Link,Done,free,is_gone,load_ptr
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Release,perform
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster,mixed_live
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueApart,QueueWords,QueueEnd,QueueNext,head,owner_rows,queue_framed
from pcc.proof.gc_deferred_queue_callback_frame import QueueHistoryApart,queue_callback_frame
from pcc.proof.gc_callback_private_block_frame import MixedApart
from pcc.proof.gc_private_tail_credit_history import PrivateRun,to_pays
from pcc.proof.gc_private_tail_callback_transition import actual_segment
from pcc.proof.gc_source_mutator_history import source_run
from pcc.proof.callback_hold_ownership import append
from pcc.proof.gc_checked_debit_full_observation import debit_registry
from pcc.proof.gc_deferred_fifo_state import PendingFIFO,fifo_cut,fifo_callback_free
from pcc.proof.gc_survivor_tail_run import SurvivorPending,enter_survivors,survivor_cut,survivor_callback,free_survivor_array
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.collector_refinement import reads_ptr,look
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.gc_refcount_word_agreement import CountWords,flipped_false
from pcc.proof.gc_cached_root_physical_history import live_count_apart
from pcc.proof.collector_clear import can_pay
from pcc.proof.collector_yard import every


def row_count(rows:List[QueueRow])->Nat:
    match rows:
        case Nil():return 0
        case Cons(_,rest):return suc(row_count(rest))


def linked_pointer(word:Cell)->Ptr:
    match word:
        case Link(p):return p
        case _:return Null()


def same_chain_size(m:Memory,a:List[QueueRow],b:List[QueueRow],left:QueueWords[m,a],right:QueueWords[m,b],
        same:Eq[head(a),head(b)])->Eq[row_count(a),row_count(b)]:
    # The next pointer is an actual word, not a list label. Two finite
    # null-terminated readings from one physical head have equal length.
    match a,b,left,right:
        case Nil(),Nil(),QueueEnd(),QueueEnd():return Refl()
        case Nil(),Cons(Row(_, _),_),QueueEnd(),QueueNext(_,_,_):return impossible(same)
        case Cons(Row(_, _),_),Nil(),QueueNext(_,_,_),QueueEnd():return impossible(same)
        case Cons(Row(c,u),xs),Cons(Row(d,v),ys),QueueNext(next_a,_,a_tail),QueueNext(next_b,_,b_tail):
            match same:
                case Refl():
                    next_same:Eq[Link(head(xs)),Link(head(ys))]=trans(sym(next_a),next_b)
                    return cong(lambda n:suc(n),same_chain_size(m,xs,ys,a_tail,b_tail,cong(linked_pointer,next_same)))


def head_absent_from_shorter(m:Memory,cell:Nat,u:Nat,rest:List[QueueRow],full:QueueWords[m,Cons(Row(cell,u),rest)],
        suffix:List[QueueRow],words:QueueWords[m,suffix],shorter:Eq[row_count(suffix)<row_count(Cons(Row(cell,u),rest)),True])->QueueApart(cell,suffix):
    match suffix,words:
        case Nil(),QueueEnd():return Tt()
        case Cons(Row(other,v),tail),QueueNext(_,_,next):
            match look(other==cell):
                case Inr(no):return Both(no,head_absent_from_shorter(m,cell,u,rest,full,tail,next,linear(shorter)))
                case Inl(yes):
                    same=cong(lambda q:At(q,0),sym(nat_eq_true(other,cell,yes)))
                    sizes=same_chain_size(m,Cons(Row(cell,u),rest),Cons(Row(other,v),tail),full,words,same)
                    conflict:Eq[1<=0,True]=linear(shorter,sizes)
                    return impossible(conflict)


def actual_head_distinct(m:Memory,cell:Nat,u:Nat,rest:List[QueueRow],queue:QueueWords[m,Cons(Row(cell,u),rest)])->QueueApart(cell,rest):
    match queue:
        case QueueNext(_,_,tail):
            return head_absent_from_shorter(m,cell,u,rest,queue,rest,tail,linear())


def counted_queue_apart(h:Heap,m:Memory,u:Nat,rows:List[QueueRow],words:CountWords(h,m),live:Eq[h.live(u),True],
        queue:QueueWords[m,rows])->QueueApart(u,rows):
    # Every raw FIFO cell has a Link at word zero. Every live managed
    # owner has a Count at word zero. Actual physical facts force the
    # disjointness, even when the same managed owner occurs in many rows.
    match rows,queue:
        case Nil(),QueueEnd():return Tt()
        case Cons(Row(cell,_),rest),QueueNext(following,_,tail):
            different=live_count_apart(h,m,cell,head(rest),following,words,u,live)
            return Both(flipped_false(u,cell,different),counted_queue_apart(h,m,u,rest,words,live,tail))


def fifo_debit_apart(bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        pending:PendingFIFO[bag,Cons(Row(cell,u),rest),Cons(Row(cell,u),rest),survivors,h,r,edges,cells,objects])->QueueApart(
            u,Cons(Row(cell,u),rest)):
    tail=append(owner_rows(rest),survivors)
    paid=to_pays(h,Cons(u,tail),pending.budget)
    owned:Eq[1<=h.owners(u),True]=linear(can_pay(lambda v:every(v),h.owners,u,tail,paid,Refl()))
    live=pending.observed.heap.good.owned(u)(owned)
    return counted_queue_apart(h,r.memory,u,Cons(Row(cell,u),rest),pending.observed.heap.words,live,pending.queue)


def raw_object_apart(h:Heap,m:Memory,objects:Fn[Nat,Bool],live:ObjectLive(h,m,objects),words:CountWords(h,m),
        cell:Nat,p:Ptr,word:Eq[m.heap(cell)(0),Link(p)],q:Nat,known:Eq[objects(q),True])->Eq[q==cell,False]:
    match look(q==cell):
        case Inr(no):return no
        case Inl(yes):
            same=nat_eq_true(q,cell,yes)
            actual=trans(cong(lambda b:m.heap(b)(0),same),word)
            present:Eq[not is_gone(m.heap(q)(0)),True]=trans(cong(lambda c:not is_gone(c),actual),Refl())
            alive:Eq[h.live(q),True]=trans(live(q),rewrite(known,present))
            return live_count_apart(h,m,cell,p,word,words,q,alive)


def raw_cell_apart(h:Heap,m:Memory,cells:CellTable,agreement:CellAgreement(h,m,cells),words:CountWords(h,m),
        cell:Nat,p:Ptr,word:Eq[m.heap(cell)(0),Link(p)],key:Nat,known:Eq[cells.known(key),True])->Eq[cells.block(key)==cell,False]:
    match look(cells.block(key)==cell):
        case Inr(no):return no
        case Inl(yes):
            same=nat_eq_true(cells.block(key),cell,yes)
            actual=trans(cong(lambda b:m.heap(b)(0),same),word)
            present:Eq[not is_gone(m.heap(cells.block(key))(0)),True]=trans(cong(lambda c:not is_gone(c),actual),Refl())
            alive=trans(agreement(key)(known).left,trans(sym(agreement(key)(known).right),present))
            return live_count_apart(h,m,cell,p,word,words,cells.block(key),alive)


def first_queue_word(m:Memory,cell:Nat,u:Nat,rest:List[QueueRow],queue:QueueWords[m,Cons(Row(cell,u),rest)])->Eq[
        m.heap(cell)(0),Link(head(rest))]:
    match queue:
        case QueueNext(following,_,_):return following


def callback_raw_apart(bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        cut:PendingFIFO[bag,Cons(Row(cell,u),rest),rest,survivors,h,r,edges,cells,objects],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,actual:Mixed[h,r,edges,cells,end,final,last,out],
        queue_history:QueueHistoryApart(h,r,edges,cells,end,final,last,out,actual,Cons(Row(cell,u),rest)))->And[
            Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==cell,False]]],
            And[Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==cell,False]]],
                Pi[Nat,lambda q:Fn[Eq[mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects)(q),True],Eq[q==cell,False]]]]]:
    observed=mixed_observed(h,r,edges,cells,end,final,last,out,cut.observed,cut.agreed,actual)
    live=mixed_live(h,r,edges,cells,end,final,last,out,actual,cut.observed,cut.agreed,objects,cut.live)
    rows=Cons(Row(cell,u),rest)
    queue=queue_framed(r.memory,final.memory,rows,cut.queue,
        queue_callback_frame(h,r,edges,cells,end,final,last,out,actual,rows,queue_history))
    word=first_queue_word(final.memory,cell,u,rest,queue)
    words=observed.left.heap.words
    return Both(lambda q:lambda yes:live_count_apart(end,final.memory,cell,head(rest),word,words,q,yes),
        Both(lambda key:lambda known:raw_cell_apart(end,final.memory,out,observed.right.left,words,cell,head(rest),word,key,known),
            lambda q:lambda known:raw_object_apart(end,final.memory,mixed_roster(h,r,edges,cells,end,final,last,out,actual,objects),
                live,words,cell,head(rest),word,q,known)))


class SourceFIFO[bag:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class FIFOEnd[bag:Nat,survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        SourceFIFO[bag,Nil(),survivors,h,r,edges,cells,objects,h,r,edges,cells,objects]):pass


@dataclass(frozen=True)
class FIFOStep[bag:Nat,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](
        SourceFIFO[bag,Cons(Row(cell,u),rest),survivors,h,r,edges,cells,objects,end,final,last,out,known]):
    middle:Heap
    mid_registry:Registry
    mid_edges:List[Edge]
    mid_cells:CellTable
    callback:Mixed[perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells]
    bag_away:Eq[bag==u,False]
    queue_history:QueueHistoryApart(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,
        callback,Cons(Row(cell,u),rest))
    array_history:MixedApart(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,callback,bag)
    two:Eq[bag==cell,False]
    owned:Pi[PendingFIFO[bag,Cons(Row(cell,u),rest),rest,survivors,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects],
        lambda cut:PrivateRun(perform(h,Release(u)),middle,append(owner_rows(rest),survivors),
            source_run(perform(h,Release(u)),middle,actual_segment(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,
                middle,mid_registry,mid_edges,mid_cells,callback,cut.observed,cut.agreed)))]
    resident_apart:Pi[Nat,lambda key:Fn[Eq[mid_registry.read(key)==0,False],Eq[mid_registry.block_of(mid_registry.read(key))==cell,False]]]
    tail:SourceFIFO[bag,rest,survivors,middle,Image(retired_memory(mid_registry.memory,cell),mid_registry.block_of,mid_registry.read),
        mid_edges,mid_cells,mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,
            callback,objects),end,final,last,out,known]


def source_fifo_drained(bag:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        pending:PendingFIFO[bag,rows,rows,survivors,h,r,edges,cells,objects],
        history:SourceFIFO[bag,rows,survivors,h,r,edges,cells,objects,end,final,last,out,known])->PendingFIFO[
            bag,Nil(),Nil(),survivors,end,final,last,out,known]:
    match rows,history:
        case Nil(),FIFOEnd():return pending
        case Cons(Row(cell,u),rest),FIFOStep(middle,mid_registry,mid_edges,mid_cells,callback,bag_away,
                queue_history,array_history,two,owned,resident_apart,tail):
            apart=fifo_debit_apart(bag,cell,u,rest,survivors,h,r,edges,cells,objects,pending)
            cut=fifo_cut(bag,cell,u,rest,survivors,h,r,edges,cells,objects,pending,apart,bag_away)
            distinct=actual_head_distinct(r.memory,cell,u,rest,pending.queue)
            frames=callback_raw_apart(bag,cell,u,rest,survivors,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects,
                cut.right,middle,mid_registry,mid_edges,mid_cells,callback,queue_history)
            done=fifo_callback_free(bag,cell,u,rest,survivors,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects,
                cut.right,middle,mid_registry,mid_edges,mid_cells,callback,queue_history,array_history,distinct,two,owned(cut.right),
                frames.left,resident_apart,frames.right.left,frames.right.right)
            return source_fifo_drained(bag,rest,survivors,middle,Image(retired_memory(mid_registry.memory,cell),mid_registry.block_of,mid_registry.read),
                mid_edges,mid_cells,mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,
                    callback,objects),end,final,last,out,known,done.right,tail)


class SourceSurvivors[b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class SurvivorsEnd[b:Nat,i:Nat,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        SourceSurvivors[b,i,Nil(),h,r,edges,cells,objects,i,h,r,edges,cells,objects]):pass


@dataclass(frozen=True)
class SurvivorsStep[b:Nat,i:Nat,u:Nat,rest:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool]](
        SourceSurvivors[b,i,Cons(u,rest),h,r,edges,cells,objects,end_i,end,final,last,out,known]):
    middle:Heap
    mid_registry:Registry
    mid_edges:List[Edge]
    mid_cells:CellTable
    away:Eq[b==u,False]
    callback:Mixed[perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells]
    apart:MixedApart(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,callback,b)
    owned:Pi[SurvivorPending[b,suc(i),rest,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects],lambda cut:
        PrivateRun(perform(h,Release(u)),middle,rest,source_run(perform(h,Release(u)),middle,
            actual_segment(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,
                callback,cut.observed,cut.agreed)))]
    tail:SourceSurvivors[b,suc(i),rest,middle,mid_registry,mid_edges,mid_cells,
        mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,callback,objects),
        end_i,end,final,last,out,known]


def source_survivors_drained(b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        pending:SurvivorPending[b,i,rows,h,r,edges,cells,objects],
        history:SourceSurvivors[b,i,rows,h,r,edges,cells,objects,end_i,end,final,last,out,known])->SurvivorPending[b,end_i,Nil(),end,final,last,out,known]:
    match rows,history:
        case Nil(),SurvivorsEnd():return pending
        case Cons(u,rest),SurvivorsStep(middle,mid_registry,mid_edges,mid_cells,away,callback,apart,owned,tail):
            cut=survivor_cut(b,i,u,rest,h,r,edges,cells,objects,pending,away)
            next=survivor_callback(b,suc(i),rest,perform(h,Release(u)),debit_registry(h,r,u),edges,cells,objects,cut.right,
                middle,mid_registry,mid_edges,mid_cells,callback,apart,owned(cut.right))
            return source_survivors_drained(b,suc(i),rest,middle,mid_registry,mid_edges,mid_cells,
                mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,callback,objects),
                end_i,end,final,last,out,known,next,tail)


def source_tail_finished(b:Nat,fifo:List[QueueRow],rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        middle:Heap,mid_registry:Registry,mid_edges:List[Edge],mid_cells:CellTable,mid_known:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        initial:PendingFIFO[b,fifo,fifo,rows,h,r,edges,cells,objects],fifo_run:SourceFIFO[b,fifo,rows,h,r,edges,cells,objects,middle,mid_registry,
            mid_edges,mid_cells,mid_known],survivor_run:SourceSurvivors[b,0,rows,middle,mid_registry,mid_edges,mid_cells,mid_known,end_i,end,final,last,out,known],
        cext_pending:Nat,no_marks:Eq[mid_registry.memory.heap(cext_pending)(0),Link(Null())],
        present:Eq[is_gone(final.memory.heap(b)(0)),False],
        counted_apart:Pi[Nat,lambda q:Fn[Eq[end.live(q),True],Eq[q==b,False]]],
        resident_apart:Pi[Nat,lambda key:Fn[Eq[final.read(key)==0,False],Eq[final.block_of(final.read(key))==b,False]]],
        cell_apart:Pi[Nat,lambda key:Fn[Eq[out.known(key),True],Eq[out.block(key)==b,False]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[known(q),True],Eq[q==b,False]]])->And[
            Eq[load_ptr(mid_registry.memory,At(cext_pending,0),0),Done(mid_registry.memory,Null())],
            And[Eq[free(final.memory,At(b,0)),Done(retired_memory(final.memory,b),Tt())],
                And[JointObservation[end,Image(retired_memory(final.memory,b),final.block_of,final.read),last],
                    And[CellAgreement(end,retired_memory(final.memory,b),out),ObjectLive(end,retired_memory(final.memory,b),known)]]]]:
    empty=source_fifo_drained(b,fifo,rows,h,r,edges,cells,objects,middle,mid_registry,mid_edges,mid_cells,mid_known,initial,fifo_run)
    done=source_survivors_drained(b,0,rows,middle,mid_registry,mid_edges,mid_cells,mid_known,end_i,end,final,last,out,known,
        enter_survivors(b,rows,middle,mid_registry,mid_edges,mid_cells,mid_known,empty),survivor_run)
    # The source loads cext_marks once after draining the FIFO. Null
    # selects the ordinary py_decref arm for every survivor; the marked
    # Thread/C-extension watch route is not this theorem.
    mark_read=reads_ptr(mid_registry.memory,At(cext_pending,0),0,Null(),no_marks)
    return Both(mark_read,free_survivor_array(b,end_i,end,final,last,out,known,done,present,counted_apart,resident_apart,cell_apart,object_apart))


# The source loops consume exactly one private record/owner per accepted
# event. Counting structural debits is not a bound on callback work.
from pcc.proof.collector_finish import size_of


def fifo_debits(bag:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:SourceFIFO[bag,rows,survivors,h,r,edges,cells,objects,end,final,last,out,known])->Nat:
    match rows,history:
        case Nil(),FIFOEnd():return 0
        case Cons(Row(cell,u),rest),FIFOStep(middle,mid_registry,mid_edges,mid_cells,callback,_,_,_,_,_,_,tail):
            return suc(fifo_debits(bag,rest,survivors,middle,Image(retired_memory(mid_registry.memory,cell),mid_registry.block_of,mid_registry.read),
                mid_edges,mid_cells,mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,
                    callback,objects),end,final,last,out,known,tail))


def exact_fifo_debits(bag:Nat,rows:List[QueueRow],survivors:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:SourceFIFO[bag,rows,survivors,h,r,edges,cells,objects,end,final,last,out,known])->Eq[
            fifo_debits(bag,rows,survivors,h,r,edges,cells,objects,end,final,last,out,known,history),row_count(rows)]:
    match rows,history:
        case Nil(),FIFOEnd():return Refl()
        case Cons(Row(cell,u),rest),FIFOStep(middle,mid_registry,mid_edges,mid_cells,callback,_,_,_,_,_,_,tail):
            return cong(lambda n:suc(n),exact_fifo_debits(bag,rest,survivors,middle,
                Image(retired_memory(mid_registry.memory,cell),mid_registry.block_of,mid_registry.read),mid_edges,mid_cells,
                mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,
                    callback,objects),end,final,last,out,known,tail))


def exact_survivor_cursor(b:Nat,i:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:SourceSurvivors[b,i,rows,h,r,edges,cells,objects,end_i,end,final,last,out,known])->Eq[end_i,i+size_of(rows)]:
    match rows,history:
        case Nil(),SurvivorsEnd():return linear()
        case Cons(u,rest),SurvivorsStep(middle,mid_registry,mid_edges,mid_cells,_,callback,_,_,tail):
            return linear(exact_survivor_cursor(b,suc(i),rest,middle,mid_registry,mid_edges,mid_cells,
                mixed_roster(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,middle,mid_registry,mid_edges,mid_cells,callback,objects),
                end_i,end,final,last,out,known,tail))


from pcc.proof.arithmetic import zero_add


def actual_survivor_limit(final_count:Nat,b:Nat,rows:List[Nat],h:Heap,r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        end_i:Nat,end:Heap,final:Registry,last:List[Edge],out:CellTable,known:Fn[Nat,Bool],
        history:SourceSurvivors[b,0,rows,h,r,edges,cells,objects,end_i,end,final,last,out,known],
        exact:Eq[final_count,size_of(rows)])->Eq[end_i,final_count]:
    return trans(exact_survivor_cursor(b,0,rows,h,r,edges,cells,objects,end_i,end,final,last,out,known,history),
        trans(zero_add(size_of(rows)),sym(exact)))
