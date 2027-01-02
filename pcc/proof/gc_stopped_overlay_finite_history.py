"""Induct on exact stopped source actions, not supplied post-cut witnesses.

Each event has an actual source operation and exact raw-word observations.
The next physical memory, late FIFO rows, logical counts and remaining
debits are indices fixed by the event. Its cut is *derived* by the
source-step theorems. The history theorem constructs the terminal
overlay/budget/queue cut without accepting any independently chosen
terminal count or FIFO. Whole source-loop event coverage remains separate.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Type,Data,nonneg
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,Unit,subst,sym,trans,cong
from pcc.proof.memory import Memory,World,Ptr,At,Null,Link,Count,Done,Out,bind,is_null,is_tagged
from pcc.proof.collector_refinement import one_if
from pcc.proof.collector_clear import spends,drop
from pcc.proof.collector_disposal_source import pcc_gc_cycle_is_unreachable,pcc_gc_cycle_clear_slot
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.gc_instance_class_deferred_source import class_then_pay,class_then_enqueue
from pcc.proof.gc_instance_class_deferred_route import class_deferred_is_existing_append
from pcc.proof.gc_deferred_clear_branch_source import clear_then_enqueue
from pcc.proof.gc_deferred_clear_transfer import join_rows,cleared_word
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueFrame,QueueApart
from pcc.proof.gc_deferred_queue_link_tail import Distinct,append_row
from pcc.proof.gc_deferred_queue_append_empty import appended_empty
from pcc.proof.gc_deferred_queue_append_nonempty import appended_nonempty
from pcc.proof.gc_stopped_overlay_header_words import physical_count,debited
from pcc.proof.gc_stopped_overlay_source_steps import StoppedCut,framed_step,deferred_empty_step,deferred_nonempty_step
from pcc.proof.gc_stopped_overlay_exact_frames import nonowned_visit,plain_visit,counted_visit,forced_visit,counted_class
from pcc.proof.gc_list_tuple_clear_metadata_frame import actual_list_tuple_metadata_step,after_metadata
from pcc.proof.gc_list_tuple_clear_metadata_source import list_tuple_metadata


class DebitRoute[b:Nat,o:Nat](Data):pass


@dataclass(frozen=True)
class VisitorRoute[b:Nat,o:Nat](DebitRoute[b,o]):pass


@dataclass(frozen=True)
class InstanceBaseRoute[b:Nat](DebitRoute[b,16]):pass


def enqueue_source(b:Nat,o:Nat,route:DebitRoute[b,o],w:World,m:Memory,p:Nat)->Out[Unit]:
    match route:
        case VisitorRoute():return clear_then_enqueue(w,m,b,o,p)
        case InstanceBaseRoute():return class_then_enqueue(w,m,b,p)


def source_enqueue_eq(b:Nat,o:Nat,route:DebitRoute[b,o],w:World,m:Memory,p:Nat)->Eq[
        enqueue_source(b,o,route,w,m,p),clear_then_enqueue(w,m,b,o,p)]:
    match route:
        case VisitorRoute():return Refl()
        case InstanceBaseRoute():return class_deferred_is_existing_append(w,m,b,p)


class Context(Data):pass


@dataclass(frozen=True)
class StoppedContext(Context):
    p:Nat
    early:List[QueueRow]
    keep:Fn[Nat,Bool]
    skip:Fn[Nat,Bool]
    reserved:Fn[Nat,Nat]


class Point(Data):pass


@dataclass(frozen=True)
class AtPoint(Point):
    f:Fn[Nat,Nat]
    memory:Memory
    late:List[QueueRow]
    kids:List[Nat]


def Cut(c:Context,a:Point)->Type:
    return StoppedCut[c.p,c.early,a.late,c.keep,c.skip,c.reserved,a.f,a.memory,a.kids]


class Site[b:Nat,o:Nat](Data):pass


@dataclass(frozen=True)
class AtSite[b:Nat,o:Nat](Site[b,o]):
    block:Nat
    offset:Nat
    block_eq:Eq[block,b]
    offset_eq:Eq[offset,o]


class Shape[cell:Nat,u:Nat,rest:List[QueueRow]](Data):pass


@dataclass(frozen=True)
class AtShape[cell:Nat,u:Nat,rest:List[QueueRow]](Shape[cell,u,rest]):
    first:Nat
    owner:Nat
    tail:List[QueueRow]
    first_eq:Eq[first,cell]
    owner_eq:Eq[owner,u]
    tail_eq:Eq[tail,rest]


def paid_point(c:Context,a:Point,v:Nat,to:Memory,late:List[QueueRow],kids:List[Nat])->Point:
    return AtPoint(spends(c.skip,a.f,v),to,late,kids)


class SourceEvent[c:Context,a:Point,z:Point](Data):pass


@dataclass(frozen=True)
class RawFrame[c:Context,f:Fn[Nat,Nat],m:Memory,late:List[QueueRow],kids:List[Nat],after:Memory](
        SourceEvent[c,AtPoint(f,m,late,kids),AtPoint(f,after,late,kids)]):
    operation:Fn[Memory,Out[Unit]]
    observed:Eq[operation(m),Done(after,Tt())]
    counts:Pi[Nat,lambda q:Fn[Eq[c.keep(q),True],Eq[after.heap(q)(0),m.heap(q)(0)]]]
    rows:QueueFrame(m,after,join_rows(c.early,late))
    first:Eq[after.heap(c.p)(0),m.heap(c.p)(0)]
    last:Eq[after.heap(c.p)(8),m.heap(c.p)(8)]


@dataclass(frozen=True)
class NonownedVisit[c:Context,a:Point](SourceEvent[c,a,a]):
    w:World
    place:Ptr
    role:Int
    other:Eq[role==nonneg(1),False]


@dataclass(frozen=True)
class PlainVisit[c:Context,f:Fn[Nat,Nat],m:Memory,late:List[QueueRow],b:Nat,o:Nat,kids:List[Nat]](
        SourceEvent[c,AtPoint(f,m,late,kids),AtPoint(f,cleared_word(m,b,o),late,kids)]):
    site:Site[b,o]
    w:World
    q:Ptr
    word:Eq[m.heap(b)(o),Link(q)]
    plain:Eq[is_null(q) or is_tagged(q),True]
    pair_away:Eq[c.p==b,False]
    cell_away:QueueApart(b,join_rows(c.early,late))


@dataclass(frozen=True)
class ListTupleMetadata[c:Context,f:Fn[Nat,Nat],m:Memory,late:List[QueueRow],obj:Nat,kids:List[Nat]](
        SourceEvent[c,AtPoint(f,m,late,kids),AtPoint(f,after_metadata(m,obj),late,kids)]):
    site:Site[obj,16]
    n:Int
    old_length:Int
    tag:Int
    handled:Int
    header:Eq[m.heap(obj)(0),Count(n)]
    length:Eq[m.heap(obj)(16),Count(old_length)]
    type_word:Eq[m.heap(obj)(8),Count(tag)]
    kind:Eq[tag==nonneg(5) or tag==nonneg(7),True]
    visited:Eq[handled==nonneg(0),False]


@dataclass(frozen=True)
class OrdinaryField[c:Context,f:Fn[Nat,Nat],m:Memory,late:List[QueueRow],b:Nat,o:Nat,v:Nat,kids:List[Nat]](
        SourceEvent[c,AtPoint(f,m,late,Cons(v,kids)),AtPoint(spends(c.skip,f,v),debited(cleared_word(m,b,o),f,late,v),late,kids)]):
    site:Site[b,o]
    w:World
    word:Eq[m.heap(b)(o),Link(At(v,0))]
    live:Eq[c.keep(v),True]
    debit:Eq[c.skip(v),False]
    nonterminal:Eq[2<=physical_count(f,late,v),True]
    dead:Bool
    tag:Int
    query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))]
    tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)]
    bypass:Eq[dead and not deferred_kind(tag),False]
    pair_away:Eq[c.p==b,False]
    cell_away:QueueApart(b,join_rows(c.early,late))


@dataclass(frozen=True)
class OrdinaryClass[c:Context,f:Fn[Nat,Nat],m:Memory,late:List[QueueRow],owner:Nat,v:Nat,kids:List[Nat]](
        SourceEvent[c,AtPoint(f,m,late,Cons(v,kids)),AtPoint(spends(c.skip,f,v),debited(cleared_word(m,owner,16),f,late,v),late,kids)]):
    site:Site[owner,16]
    word:Eq[m.heap(owner)(16),Link(At(v,0))]
    live:Eq[c.keep(v),True]
    debit:Eq[c.skip(v),False]
    nonterminal:Eq[2<=physical_count(f,late,v),True]
    source_count:Int
    source_header:Eq[m.heap(owner)(0),Count(source_count)]


@dataclass(frozen=True)
class SkippedField[c:Context,f:Fn[Nat,Nat],m:Memory,late:List[QueueRow],b:Nat,o:Nat,v:Nat,kids:List[Nat]](
        SourceEvent[c,AtPoint(f,m,late,Cons(v,kids)),AtPoint(spends(c.skip,f,v),cleared_word(m,b,o),late,kids)]):
    site:Site[b,o]
    w:World
    word:Eq[m.heap(b)(o),Link(At(v,0))]
    skipped:Eq[c.skip(v),True]
    dead:Bool
    tag:Int
    query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))]
    tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)]
    bypass:Eq[dead and not deferred_kind(tag),True]
    pair_away:Eq[c.p==b,False]
    cell_away:QueueApart(b,join_rows(c.early,late))


@dataclass(frozen=True)
class DeferredEmpty[p:Nat,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],m:Memory,b:Nat,o:Nat,v:Nat,kids:List[Nat]](
        SourceEvent[StoppedContext(p,Nil(),keep,skip,reserved),AtPoint(f,m,Nil(),Cons(v,kids)),
            AtPoint(spends(skip,f,v),appended_empty(cleared_word(m,b,o),p,v),Cons(Row(m.next,v),Nil()),kids)]):
    site:Site[b,o]
    route:DebitRoute[b,o]
    w:World
    word:Eq[m.heap(b)(o),Link(At(v,0))]
    live:Eq[keep(v),True]
    debit:Eq[skip(v),False]
    last_header:Eq[m.heap(v)(0),Count(nonneg(1))]
    success:Eq[w.room(m.next),True]
    pair_new:Eq[p==m.next,False]
    pair_away:Eq[p==b,False]
    fresh:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[q==m.next,False]]]


@dataclass(frozen=True)
class DeferredNonempty[c:Context,f:Fn[Nat,Nat],m:Memory,late:List[QueueRow],b:Nat,o:Nat,v:Nat,cell:Nat,u:Nat,rest:List[QueueRow],kids:List[Nat]](
        SourceEvent[c,AtPoint(f,m,late,Cons(v,kids)),AtPoint(spends(c.skip,f,v),
            appended_nonempty(cleared_word(m,b,o),c.p,cell,rest,v),append_row(late,m.next,v),kids)]):
    site:Site[b,o]
    shape:Shape[cell,u,rest]
    route:DebitRoute[b,o]
    w:World
    split:Eq[join_rows(c.early,late),Cons(Row(cell,u),rest)]
    word:Eq[m.heap(b)(o),Link(At(v,0))]
    live:Eq[c.keep(v),True]
    debit:Eq[c.skip(v),False]
    last_header:Eq[m.heap(v)(0),Count(nonneg(1))]
    success:Eq[w.room(m.next),True]
    pair_new:Eq[c.p==m.next,False]
    pair_away:Eq[c.p==b,False]
    distinct:Distinct(Cons(Row(cell,u),rest))
    fresh_rows:QueueApart(m.next,Cons(Row(cell,u),rest))
    pair_apart:QueueApart(c.p,Cons(Row(cell,u),rest))
    slot_apart:QueueApart(b,Cons(Row(cell,u),rest))
    fresh:Pi[Nat,lambda q:Fn[Eq[c.keep(q),True],Eq[q==m.next,False]]]


def event_operation(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z])->Fn[Memory,Out[Unit]]:
    match e:
        case RawFrame(action,_,_,_,_,_):return action
        case NonownedVisit(w,place,role,_):return lambda m:pcc_gc_cycle_clear_slot(w,m,place,role,Null())
        case PlainVisit(AtSite(b,o,_,_),w,_,_,_,_,_):return lambda m:pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null())
        case ListTupleMetadata(AtSite(obj,_,_,_),_,_,_,_,_,_,_,_,_):return lambda m:list_tuple_metadata(m,obj)
        case OrdinaryField(AtSite(b,o,_,_),w,_,_,_,_,_,_,_,_,_,_,_):
            return lambda m:pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null())
        case OrdinaryClass(AtSite(b,_,_,_),_,_,_,_,_,_):return lambda m:class_then_pay(m,b)
        case SkippedField(AtSite(b,o,_,_),w,_,_,_,_,_,_,_,_,_):
            return lambda m:pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null())
        case DeferredEmpty(AtSite(b,o,Refl(),Refl()),route,w,_,_,_,_,_,_,_,_):
            return lambda m:enqueue_source(b,o,route,w,m,c.p)
        case DeferredNonempty(AtSite(b,o,Refl(),Refl()),_,route,w,_,_,_,_,_,_,_,_,_,_,_,_,_):
            return lambda m:enqueue_source(b,o,route,w,m,c.p)


def event_counts(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z])->Eq[drop(c.skip,a.f,a.kids),drop(c.skip,z.f,z.kids)]:
    match e:
        case RawFrame(_,_,_,_,_,_):return Refl()
        case NonownedVisit(_,_,_,_):return Refl()
        case PlainVisit(_,_,_,_,_,_,_):return Refl()
        case ListTupleMetadata(_,_,_,_,_,_,_,_,_,_):return Refl()
        case OrdinaryField(_,_,_,_,_,_,_,_,_,_,_,_,_):return Refl()
        case OrdinaryClass(_,_,_,_,_,_,_):return Refl()
        case SkippedField(_,_,_,_,_,_,_,_,_,_,_):return Refl()
        case DeferredEmpty(_,_,_,_,_,_,_,_,_,_,_):return Refl()
        case DeferredNonempty(_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_):return Refl()


def event_cut(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],cut:Cut(c,a))->And[Eq[event_operation(c,a,z,e)(a.memory),Done(z.memory,Tt())],Cut(c,z)]:
    match a,e:
        case AtPoint(f,m,late,kids),RawFrame(action,observed,counts,rows,first,last):
            return Both(observed,framed_step(c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,z.memory,kids,cut,action,observed,counts,rows,first,last))
        case AtPoint(f,m,late,kids),NonownedVisit(w,place,role,other):
            return nonowned_visit(w,c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,kids,cut,place,role,other)
        case AtPoint(f,m,late,kids),PlainVisit(AtSite(b,o,Refl(),Refl()),w,q,word,plain,pair_away,cell_away):
            return plain_visit(w,c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,b,o,q,kids,cut,word,plain,pair_away,cell_away)
        case AtPoint(f,m,late,kids),ListTupleMetadata(AtSite(obj,_,Refl(),Refl()),n,old_length,tag,handled,header,length,type_word,kind,visited):
            return actual_list_tuple_metadata_step(c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,obj,n,old_length,tag,handled,kids,cut,header,length,type_word,kind,visited)
        case AtPoint(f,m,late,Cons(v,kids)),OrdinaryField(AtSite(b,o,Refl(),Refl()),w,word,live,debit,nonterminal,dead,tag,query,tagword,bypass,pair_away,cell_away):
            return counted_visit(w,c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,b,o,v,kids,cut,word,live,debit,nonterminal,dead,tag,query,tagword,bypass,pair_away,cell_away)
        case AtPoint(f,m,late,Cons(v,kids)),OrdinaryClass(AtSite(b,_,Refl(),Refl()),word,live,debit,nonterminal,n,header):
            return counted_class(c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,b,v,n,kids,cut,header,word,live,debit,nonterminal)
        case AtPoint(f,m,late,Cons(v,kids)),SkippedField(AtSite(b,o,Refl(),Refl()),w,word,skipped,dead,tag,query,tagword,bypass,pair_away,cell_away):
            return forced_visit(w,c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,b,o,v,kids,cut,word,skipped,dead,tag,query,tagword,bypass,pair_away,cell_away)
        case AtPoint(f,m,Nil(),Cons(v,kids)),DeferredEmpty(AtSite(b,o,Refl(),Refl()),route,w,word,live,debit,last_header,success,pair_new,pair_away,fresh):
            actual=deferred_empty_step(w,c.p,c.keep,c.skip,c.reserved,f,m,b,o,v,kids,cut,word,live,debit,last_header,success,pair_new,pair_away,fresh)
            return Both(trans(source_enqueue_eq(b,o,route,w,m,c.p),actual.left),actual.right.right)
        case AtPoint(f,m,late,Cons(v,kids)),DeferredNonempty(AtSite(b,o,Refl(),Refl()),AtShape(cell,u,rest,Refl(),Refl(),Refl()),route,w,split,word,live,debit,last_header,success,pair_new,pair_away,distinct,fresh_rows,pair_apart,slot_apart,fresh):
            actual=deferred_nonempty_step(w,c.p,c.early,late,c.keep,c.skip,c.reserved,f,m,b,o,v,cell,u,rest,kids,cut,split,word,live,debit,last_header,success,pair_new,pair_away,distinct,fresh_rows,pair_apart,slot_apart,fresh)
            return Both(trans(source_enqueue_eq(b,o,route,w,m,c.p),actual.left),actual.right.right.right)


class History[c:Context,a:Point,z:Point](Data):pass


@dataclass(frozen=True)
class HistoryEnd[c:Context,a:Point](History[c,a,a]):pass


@dataclass(frozen=True)
class HistoryNext[c:Context,a:Point,z:Point](History[c,a,z]):
    middle:Point
    event:SourceEvent[c,a,middle]
    tail:History[c,middle,z]


def history_operation(c:Context,a:Point,z:Point,h:History[c,a,z])->Fn[Memory,Out[Unit]]:
    match h:
        case HistoryEnd():return lambda m:Done(m,Tt())
        case HistoryNext(mid,event,tail):
            return lambda m:bind(event_operation(c,a,mid,event)(m),lambda after:lambda _:history_operation(c,mid,z,tail)(after))


def history_counts(c:Context,a:Point,z:Point,h:History[c,a,z])->Eq[drop(c.skip,a.f,a.kids),drop(c.skip,z.f,z.kids)]:
    match h:
        case HistoryEnd():return Refl()
        case HistoryNext(mid,event,tail):return trans(event_counts(c,a,mid,event),history_counts(c,mid,z,tail))


def history_cut(c:Context,a:Point,z:Point,h:History[c,a,z],cut:Cut(c,a))->And[Eq[history_operation(c,a,z,h)(a.memory),Done(z.memory,Tt())],Cut(c,z)]:
    match h:
        case HistoryEnd():return Both(Refl(),cut)
        case HistoryNext(mid,event,tail):
            first=event_cut(c,a,mid,event,cut)
            rest=history_cut(c,mid,z,tail,first.right)
            return Both(trans(cong(lambda result:bind(result,lambda after:lambda _:history_operation(c,mid,z,tail)(after)),first.left),rest.left),rest.right)


# Preserve physical source identity, not merely its debit target. A
# generic framed non-debit action contributes no owned/base visit; its
# separate source/frame witness is retained in the actual history.
from pcc.proof.gc_ready_stopped_visit_inventory import Visit,Other,PlainOwned,OwnedDebit,BaseDebit,append_visits


def deferred_visit(b:Nat,o:Nat,v:Nat,route:DebitRoute[b,o])->Visit:
    match route:
        case VisitorRoute():return OwnedDebit(b,o,v)
        case InstanceBaseRoute():return BaseDebit(b,b,16,v)


def event_visits(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z])->List[Visit]:
    match a,e:
        case _,RawFrame(_,_,_,_,_,_):return Nil()
        case _,NonownedVisit(_,place,role,_):return Cons(Other(place,role),Nil())
        case _,PlainVisit(AtSite(b,o,_,_),_,q,_,_,_,_):return Cons(PlainOwned(b,o,q),Nil())
        case _,ListTupleMetadata(_,_,_,_,_,_,_,_,_,_):return Nil()
        case AtPoint(_,_,_,Cons(v,_)),OrdinaryField(AtSite(b,o,_,_),_,_,_,_,_,_,_,_,_,_,_,_):return Cons(OwnedDebit(b,o,v),Nil())
        case AtPoint(_,_,_,Cons(v,_)),OrdinaryClass(AtSite(b,_,_,_),_,_,_,_,_,_):return Cons(BaseDebit(b,b,16,v),Nil())
        case AtPoint(_,_,_,Cons(v,_)),SkippedField(AtSite(b,o,_,_),_,_,_,_,_,_,_,_,_,_):return Cons(OwnedDebit(b,o,v),Nil())
        case AtPoint(_,_,_,Cons(v,_)),DeferredEmpty(AtSite(b,o,Refl(),Refl()),route,_,_,_,_,_,_,_,_,_):
            return Cons(deferred_visit(b,o,v,route),Nil())
        case AtPoint(_,_,_,Cons(v,_)),DeferredNonempty(AtSite(b,o,Refl(),Refl()),_,route,_,_,_,_,_,_,_,_,_,_,_,_,_,_):
            return Cons(deferred_visit(b,o,v,route),Nil())


def history_visits(c:Context,a:Point,z:Point,h:History[c,a,z])->List[Visit]:
    match h:
        case HistoryEnd():return Nil()
        case HistoryNext(mid,event,tail):return append_visits(event_visits(c,a,mid,event),history_visits(c,mid,z,tail))


from pcc.proof.collector_clear import joined
from pcc.proof.gc_ready_stopped_visit_inventory import visit_kids,visit_append_kids


def deferred_visit_kid(b:Nat,o:Nat,v:Nat,route:DebitRoute[b,o])->Eq[visit_kids(Cons(deferred_visit(b,o,v,route),Nil())),Cons(v,Nil())]:
    match route:
        case VisitorRoute():return Refl()
        case InstanceBaseRoute():return Refl()


def event_visit_inventory(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z])->Eq[a.kids,joined(visit_kids(event_visits(c,a,z,e)),z.kids)]:
    match a,e:
        case _,RawFrame(_,_,_,_,_,_):return Refl()
        case _,NonownedVisit(_,_,_,_):return Refl()
        case _,PlainVisit(_,_,_,_,_,_,_):return Refl()
        case _,ListTupleMetadata(_,_,_,_,_,_,_,_,_,_):return Refl()
        case _,OrdinaryField(_,_,_,_,_,_,_,_,_,_,_,_,_):return Refl()
        case _,OrdinaryClass(_,_,_,_,_,_,_):return Refl()
        case _,SkippedField(_,_,_,_,_,_,_,_,_,_,_):return Refl()
        case AtPoint(_,_,_,Cons(v,kids)),DeferredEmpty(AtSite(b,o,Refl(),Refl()),route,_,_,_,_,_,_,_,_,_):
            return sym(cong(lambda xs:joined(xs,kids),deferred_visit_kid(b,o,v,route)))
        case AtPoint(_,_,_,Cons(v,kids)),DeferredNonempty(AtSite(b,o,Refl(),Refl()),_,route,_,_,_,_,_,_,_,_,_,_,_,_,_,_):
            return sym(cong(lambda xs:joined(xs,kids),deferred_visit_kid(b,o,v,route)))


def joined_assoc_counts(a:List[Nat],b:List[Nat],c:List[Nat])->Eq[joined(joined(a,b),c),joined(a,joined(b,c))]:
    match a:
        case Nil():return Refl()
        case Cons(v,rest):return cong(lambda xs:Cons(v,xs),joined_assoc_counts(rest,b,c))


def history_inventory(c:Context,a:Point,z:Point,h:History[c,a,z])->Eq[a.kids,joined(visit_kids(history_visits(c,a,z,h)),z.kids)]:
    match h:
        case HistoryEnd():return Refl()
        case HistoryNext(mid,event,tail):
            first=event_visits(c,a,mid,event)
            rest=history_visits(c,mid,z,tail)
            return trans(event_visit_inventory(c,a,mid,event),trans(cong(lambda ks:joined(visit_kids(first),ks),history_inventory(c,mid,z,tail)),
                trans(sym(joined_assoc_counts(visit_kids(first),visit_kids(rest),z.kids)),
                    sym(cong(lambda ks:joined(ks,z.kids),visit_append_kids(first,rest))))))


# Every new late row comes from a selected retained allocation identity.
# The fixed keep mask cannot change while the world is stopped. Carry
# this derived fact through the very same event history, rather than
# reasserting QueueLive at the cut before drain.
from pcc.proof.runtime import linear,rewrite,impossible
from pcc.proof.prelude import Inl,Inr
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_clear import refs_to
from pcc.proof.gc_deferred_queue_physical_rows import owner_rows
from pcc.proof.gc_deferred_clear_transfer import owner_append_one
from pcc.proof.callback_hold_ownership import append,refs_append


def LateLive(keep:Fn[Nat,Bool],rows:List[QueueRow])->Type:
    return Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,owner_rows(rows)),True],Eq[keep(q),True]]]


def no_late_target(keep:Fn[Nat,Bool],q:Nat,present:Eq[1<=refs_to(q,owner_rows(Nil())),True])->Eq[keep(q),True]:
    return impossible(present)


def empty_late_live(keep:Fn[Nat,Bool])->LateLive(keep,Nil()):return lambda q:lambda present:no_late_target(keep,q,present)


def kept_append_row(keep:Fn[Nat,Bool],rows:List[QueueRow],cell:Nat,v:Nat,prior:LateLive(keep,rows),live:Eq[keep(v),True],
        q:Nat,present:Eq[1<=refs_to(q,owner_rows(append_row(rows,cell,v))),True])->Eq[keep(q),True]:
    match look(q==v):
        case Inl(yes):
            match nat_eq_true(q,v,yes):
                case Refl():return live
        case Inr(no):
            named=cong(lambda xs:refs_to(q,xs),owner_append_one(rows,cell,v))
            split=refs_append(q,owner_rows(rows),Cons(v,Nil()))
            same:Eq[refs_to(q,owner_rows(rows))+refs_to(q,Cons(v,Nil())),refs_to(q,owner_rows(rows))]=rewrite(no,linear())
            return prior(q)(trans(sym(cong(lambda n:1<=n,trans(named,trans(split,same)))),present))


def event_late_live(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],prior:LateLive(c.keep,a.late))->LateLive(c.keep,z.late):
    match a,e:
        case _,RawFrame(_,_,_,_,_,_):return prior
        case _,NonownedVisit(_,_,_,_):return prior
        case _,PlainVisit(_,_,_,_,_,_,_):return prior
        case _,ListTupleMetadata(_,_,_,_,_,_,_,_,_,_):return prior
        case _,OrdinaryField(_,_,_,_,_,_,_,_,_,_,_,_,_):return prior
        case _,OrdinaryClass(_,_,_,_,_,_,_):return prior
        case _,SkippedField(_,_,_,_,_,_,_,_,_,_,_):return prior
        case AtPoint(_,m,Nil(),Cons(v,_)),DeferredEmpty(_,_,_,_,live,_,_,_,_,_,_):
            return lambda q:lambda present:kept_append_row(c.keep,Nil(),m.next,v,prior,live,q,present)
        case AtPoint(_,m,late,Cons(v,_)),DeferredNonempty(_,_,_,_,_,_,live,_,_,_,_,_,_,_,_,_,_):
            return lambda q:lambda present:kept_append_row(c.keep,late,m.next,v,prior,live,q,present)


def history_late_live(c:Context,a:Point,z:Point,h:History[c,a,z],prior:LateLive(c.keep,a.late))->LateLive(c.keep,z.late):
    match h:
        case HistoryEnd():return prior
        case HistoryNext(mid,event,tail):return history_late_live(c,mid,z,tail,event_late_live(c,a,mid,event,prior))
