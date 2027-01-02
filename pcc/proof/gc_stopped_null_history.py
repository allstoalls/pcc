"""A selected actual owned slot is NULL after the finite stopped history.

The exact Ready layout guarantees the actual selected visit occurs in
the source history. Its source event writes the slot NULL; the ordinary
target header is Count, so cannot overwrite that Link. Deferred append
pair/tail separation follows from the source event's physical queue
premises, with explicit new-raw-block freshness. Later NULL stores are
idempotent even on the same word; numeric metadata and header writes
cannot alias a current Link. Raw unclassified operations and FIFO
appends retain only their needed physical suffix frames. No final
cleared-word observation is supplied independently.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Type,nonneg,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,And,Both,Or,Inl,Inr,Unit,Tt,trans,sym,monus
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,Field,put
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.collector_settle import turn_around
from pcc.proof.collector_dispose import Deal,Ready,doomed
from pcc.proof.collection import Member,First,Later
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word
from pcc.proof.gc_set_metadata_rows import null_store_retains
from pcc.proof.gc_stopped_history_retained_word import link_count_apart
from pcc.proof.gc_deferred_clear_transfer import cleared_word,nonempty_append_outside
from pcc.proof.gc_deferred_queue_empty_frame import empty_append_outside
from pcc.proof.gc_deferred_queue_link_tail import last_apart,last_cell
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow
from pcc.proof.gc_stopped_overlay_header_words import HeaderOverlay,physical_count,clear_header_frame,debited
from pcc.proof.gc_ready_stopped_visit_inventory import Visit,Other,PlainOwned,OwnedDebit,BaseDebit,append_visits,ready_clear_visits
from pcc.proof.gc_ready_visit_membership import visit_join_side
from pcc.proof.gc_stopped_located_history import EventShape,ZeroVisit,OneVisit,event_shape
from pcc.proof.gc_ready_owned_visit_coverage import SlotCovered,PlainCovered,DebitCovered,history_owned_slot_covered
from pcc.proof.gc_stopped_overlay_finite_history import (Context,Point,AtPoint,SourceEvent,RawFrame,NonownedVisit,PlainVisit,ListTupleMetadata,
    OrdinaryField,OrdinaryClass,SkippedField,DeferredEmpty,DeferredNonempty,AtSite,AtShape,DebitRoute,VisitorRoute,InstanceBaseRoute,
    History,HistoryEnd,HistoryNext,Cut,event_cut,deferred_visit,event_visits,history_visits)


def site_of_visit(row:Visit)->Maybe[WordAddress]:
    match row:
        case Other(_,_):return Nothing()
        case PlainOwned(b,o,_):return Just(Word(b,o))
        case OwnedDebit(b,o,_):return Just(Word(b,o))
        case BaseDebit(_,b,o,_):return Just(Word(b,o))


def first_site(rows:List[Visit])->Maybe[WordAddress]:
    match rows:
        case Nil():return Nothing()
        case Cons(row,_):return site_of_visit(row)


def covered_event_site(rows:List[Visit],shape:EventShape[rows],b:Nat,o:Nat,covered:SlotCovered[rows,b,o])->Eq[
        first_site(rows),Just(Word(b,o))]:
    match rows,shape,covered:
        case Nil(),ZeroVisit(),PlainCovered(_,here):return impossible(here)
        case Nil(),ZeroVisit(),DebitCovered(_,here):return impossible(here)
        case Cons(_,Nil()),OneVisit(),PlainCovered(_,First()):return Refl()
        case Cons(_,Nil()),OneVisit(),DebitCovered(_,First()):return Refl()
        case Cons(_,Nil()),OneVisit(),PlainCovered(_,Later(tail)):return impossible(tail)
        case Cons(_,Nil()),OneVisit(),DebitCovered(_,Later(tail)):return impossible(tail)


def deferred_site(b:Nat,o:Nat,v:Nat,route:DebitRoute[b,o])->Eq[first_site(Cons(deferred_visit(b,o,v,route),Nil())),Just(Word(b,o))]:
    match route:
        case VisitorRoute():return Refl()
        case InstanceBaseRoute():return Refl()


def post_debit_null(m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],b:Nat,o:Nat,v:Nat,
        headers:HeaderOverlay(m,keep,f,late),source:Eq[m.heap(b)(o),Link(At(v,0))],live:Eq[keep(v),True])->Eq[
            debited(cleared_word(m,b,o),f,late,v).heap(b)(o),Link(Null())]:
    cleared=cleared_word(m,b,o)
    first=put_here(m,b,o,Link(Null()))
    count=physical_count(f,late,v)
    target=clear_header_frame(m,keep,f,late,b,o,v,source,headers)(v)(live)
    apart=link_count_apart(cleared,b,o,v,0,Null(),nonneg(count),first,target)
    return trans(put_away(cleared,v,0,Count(nonneg(monus(count,1))),b,o,apart),first)


def FreshSelected(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],b:Nat)->Type:
    match e:
        case DeferredEmpty(_,_,_,_,_,_,_,_,_,_,_):return Eq[b==a.memory.next,False]
        case DeferredNonempty(_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_):return Eq[b==a.memory.next,False]
        case _:return Unit


def event_post_null(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],cut:Cut(c,a),b:Nat,o:Nat,
        selected:Eq[first_site(event_visits(c,a,z,e)),Just(Word(b,o))],fresh:FreshSelected(c,a,z,e,b))->Eq[z.memory.heap(b)(o),Link(Null())]:
    match a,e:
        case _,RawFrame(_,_,_,_,_,_):return impossible(selected)
        case _,NonownedVisit(_,_,_,_):return impossible(selected)
        case _,ListTupleMetadata(_,_,_,_,_,_,_,_,_,_):return impossible(selected)
        case AtPoint(_,m,_,_),PlainVisit(AtSite(q,p,Refl(),Refl()),_,_,_,_,_,_):
            match selected:
                case Refl():return put_here(m,b,o,Link(Null()))
        case AtPoint(f,m,late,Cons(v,_)),OrdinaryField(AtSite(q,p,Refl(),Refl()),_,source,live,_,_,_,_,_,_,_,_,_):
            match selected:
                case Refl():return post_debit_null(m,c.keep,f,late,b,o,v,cut.headers,source,live)
        case AtPoint(f,m,late,Cons(v,_)),OrdinaryClass(AtSite(q,_,Refl(),Refl()),source,live,_,_,_,_):
            match selected:
                case Refl():return post_debit_null(m,c.keep,f,late,b,16,v,cut.headers,source,live)
        case AtPoint(_,m,_,Cons(_,_)),SkippedField(AtSite(q,p,Refl(),Refl()),_,_,_,_,_,_,_,_,_,_):
            match selected:
                case Refl():return put_here(m,b,o,Link(Null()))
        case AtPoint(_,m,Nil(),Cons(v,_)),DeferredEmpty(AtSite(q,p,Refl(),Refl()),route,_,_,_,_,_,_,_,pair_away,_):
            exact=trans(sym(deferred_site(q,p,v,route)),selected)
            match exact:
                case Refl():
                    first=put_here(m,b,o,Link(Null()))
                    return trans(empty_append_outside(cleared_word(m,b,o),c.p,v,b,o,
                        Both(fresh,trans(turn_around(b,c.p),pair_away))),first)
        case AtPoint(_,m,_,Cons(v,_)),DeferredNonempty(AtSite(q,p,Refl(),Refl()),AtShape(cell,u,rest,Refl(),Refl(),Refl()),route,_,_,_,_,_,_,_,_,pair_away,_,_,_,slot_apart,_):
            exact=trans(sym(deferred_site(q,p,v,route)),selected)
            match exact:
                case Refl():
                    first=put_here(m,b,o,Link(Null()))
                    tail_away=trans(turn_around(b,last_cell(cell,rest)),last_apart(b,cell,u,rest,slot_apart))
                    return trans(nonempty_append_outside(cleared_word(m,b,o),c.p,cell,rest,v,b,o,
                        Both(fresh,Both(trans(turn_around(b,c.p),pair_away),tail_away))),first)


def PreserveNull(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],q:Nat,o:Nat)->Type:
    match e:
        case RawFrame(_,_,_,_,_,_):return Eq[z.memory.heap(q)(o),a.memory.heap(q)(o)]
        case DeferredEmpty(_,_,_,_,_,_,_,_,_,_,_):return And[Eq[q==a.memory.next,False],Eq[q==c.p,False]]
        case DeferredNonempty(_,AtShape(cell,_,rest,_,_,_),_,_,_,_,_,_,_,_,_,_,_,_,_,_,_):
            return And[Eq[q==a.memory.next,False],And[Eq[q==c.p,False],Eq[q==last_cell(cell,rest),False]]]
        case _:return Unit


def debit_preserves_null(m:Memory,c:Context,late:List[QueueRow],f:Fn[Nat,Nat],b:Nat,j:Nat,v:Nat,q:Nat,o:Nat,
        source:Eq[m.heap(b)(j),Link(At(v,0))],word:Eq[m.heap(q)(o),Link(Null())],live:Eq[c.keep(v),True],
        headers:HeaderOverlay(m,c.keep,f,late))->Eq[debited(cleared_word(m,b,j),f,late,v).heap(q)(o),m.heap(q)(o)]:
    cleared=cleared_word(m,b,j)
    first=null_store_retains(m,b,j,q,o,word)
    count=physical_count(f,late,v)
    target=clear_header_frame(m,c.keep,f,late,b,j,v,source,headers)(v)(live)
    apart=link_count_apart(cleared,q,o,v,0,Null(),nonneg(count),trans(first,word),target)
    return trans(put_away(cleared,v,0,Count(nonneg(monus(count,1))),q,o,apart),first)


def event_preserves_null(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],cut:Cut(c,a),q:Nat,o:Nat,
        word:Eq[a.memory.heap(q)(o),Link(Null())],admitted:PreserveNull(c,a,z,e,q,o))->Eq[z.memory.heap(q)(o),a.memory.heap(q)(o)]:
    match a,e:
        case _,RawFrame(_,_,_,_,_,_):return admitted
        case _,NonownedVisit(_,_,_,_):return Refl()
        case AtPoint(_,m,_,_),PlainVisit(AtSite(b,j,Refl(),Refl()),_,_,_,_,_,_):return null_store_retains(m,b,j,q,o,word)
        case AtPoint(_,m,_,_),ListTupleMetadata(AtSite(b,_,Refl(),Refl()),_,n,_,_,_,length,_,_,_):
            return put_away(m,b,16,Count(nonneg(0)),q,o,link_count_apart(m,q,o,b,16,Null(),n,word,length))
        case AtPoint(f,m,late,Cons(v,_)),OrdinaryField(AtSite(b,j,Refl(),Refl()),_,source,live,_,_,_,_,_,_,_,_,_):
            return debit_preserves_null(m,c,late,f,b,j,v,q,o,source,word,live,cut.headers)
        case AtPoint(f,m,late,Cons(v,_)),OrdinaryClass(AtSite(b,_,Refl(),Refl()),source,live,_,_,_,_):
            return debit_preserves_null(m,c,late,f,b,16,v,q,o,source,word,live,cut.headers)
        case AtPoint(_,m,_,Cons(_,_)),SkippedField(AtSite(b,j,Refl(),Refl()),_,_,_,_,_,_,_,_,_,_):return null_store_retains(m,b,j,q,o,word)
        case AtPoint(_,m,Nil(),Cons(v,_)),DeferredEmpty(AtSite(b,j,Refl(),Refl()),_,_,_,_,_,_,_,_,_,_):
            return trans(empty_append_outside(cleared_word(m,b,j),c.p,v,q,o,admitted),null_store_retains(m,b,j,q,o,word))
        case AtPoint(_,m,_,Cons(v,_)),DeferredNonempty(AtSite(b,j,Refl(),Refl()),AtShape(cell,_,rest,Refl(),Refl(),Refl()),_,_,_,_,_,_,_,_,_,_,_,_,_,_,_):
            return trans(nonempty_append_outside(cleared_word(m,b,j),c.p,cell,rest,v,q,o,admitted),null_store_retains(m,b,j,q,o,word))


def NullSuffix(c:Context,a:Point,z:Point,h:History[c,a,z],q:Nat,o:Nat)->Type:
    match h:
        case HistoryEnd():return Unit
        case HistoryNext(mid,event,tail):return And[PreserveNull(c,a,mid,event,q,o),NullSuffix(c,mid,z,tail,q,o)]


def history_keeps_null(c:Context,a:Point,z:Point,h:History[c,a,z],cut:Cut(c,a),q:Nat,o:Nat,
        word:Eq[a.memory.heap(q)(o),Link(Null())],admitted:NullSuffix(c,a,z,h,q,o))->Eq[z.memory.heap(q)(o),Link(Null())]:
    match h:
        case HistoryEnd():return word
        case HistoryNext(mid,event,tail):
            first=event_preserves_null(c,a,mid,event,cut,q,o,word,admitted.left)
            return history_keeps_null(c,mid,z,tail,event_cut(c,a,mid,event,cut).right,q,o,trans(first,word),admitted.right)


def ClearAdmission(c:Context,a:Point,z:Point,h:History[c,a,z],q:Nat,o:Nat)->Type:
    match h:
        case HistoryEnd():return Unit
        case HistoryNext(mid,event,tail):return And[FreshSelected(c,a,mid,event,q),And[
            PreserveNull(c,a,mid,event,q,o),ClearAdmission(c,mid,z,tail,q,o)]]


def admission_suffix(c:Context,a:Point,z:Point,h:History[c,a,z],q:Nat,o:Nat,admitted:ClearAdmission(c,a,z,h,q,o))->NullSuffix(c,a,z,h,q,o):
    match h:
        case HistoryEnd():return Tt()
        case HistoryNext(mid,event,tail):return Both(admitted.right.left,admission_suffix(c,mid,z,tail,q,o,admitted.right.right))


def cut_coverage_side(a:List[Visit],b:List[Visit],q:Nat,o:Nat,covered:SlotCovered[append_visits(a,b),q,o])->Or[SlotCovered[a,q,o],SlotCovered[b,q,o]]:
    match covered:
        case PlainCovered(value,here):
            match visit_join_side(a,b,PlainOwned(q,o,value),here):
                case Inl(first):return Inl(PlainCovered(value,first))
                case Inr(later):return Inr(PlainCovered(value,later))
        case DebitCovered(v,here):
            match visit_join_side(a,b,OwnedDebit(q,o,v),here):
                case Inl(first):return Inl(DebitCovered(v,first))
                case Inr(later):return Inr(DebitCovered(v,later))


def history_clears_covered(c:Context,a:Point,z:Point,h:History[c,a,z],cut:Cut(c,a),q:Nat,o:Nat,
        covered:SlotCovered[history_visits(c,a,z,h),q,o],admitted:ClearAdmission(c,a,z,h,q,o))->Eq[z.memory.heap(q)(o),Link(Null())]:
    match h,covered:
        case HistoryEnd(),PlainCovered(_,here):return impossible(here)
        case HistoryEnd(),DebitCovered(_,here):return impossible(here)
        case HistoryNext(mid,event,tail),_:
            next=event_cut(c,a,mid,event,cut)
            match cut_coverage_side(event_visits(c,a,mid,event),history_visits(c,mid,z,tail),q,o,covered):
                case Inl(first):
                    site=covered_event_site(event_visits(c,a,mid,event),event_shape(c,a,mid,event),q,o,first)
                    word=event_post_null(c,a,mid,event,cut,q,o,site,admitted.left)
                    return history_keeps_null(c,mid,z,tail,next.right,q,o,word,admission_suffix(c,mid,z,tail,q,o,admitted.right.right))
                case Inr(later):return history_clears_covered(c,mid,z,tail,next.right,q,o,later,admitted.right.right)


def actual_ready_owned_word_null(d:Deal,r:Ready[d],c:Context,a:Point,z:Point,h:History[c,a,z],order:Eq[history_visits(c,a,z,h),ready_clear_visits(d,r)],
        cut:Cut(c,a),u:Nat,member:Member[Just(u),d.items],dying:Eq[doomed(d,u),True],b:Nat,o:Nat,
        selected:Member[Field(At(b,o),nonneg(1)),d.j.s.w.slots_of(At(u,0))],admitted:ClearAdmission(c,a,z,h,b,o))->Eq[z.memory.heap(b)(o),Link(Null())]:
    covered=history_owned_slot_covered(d,r,c,a,z,h,order,u,member,dying,b,o,selected)
    return history_clears_covered(c,a,z,h,cut,b,o,covered,admitted)
