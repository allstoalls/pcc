"""Transport actual retained slot Reads through stopped source histories.

The history fixes exact writes. A retained Link word cannot alias an
actual Count header or list/tuple metadata length. The selected clear
word and raw FIFO allocation/pair/tail blocks need their actual physical
separation from this retained word (external backing slots included).
Unclassified raw non-debit operations retain exact word-frame premises.
The theorem transports real nonweak Reads, not a supplied final graph.
It covers untouched retained slots; replacing/removing the selected
owned slots and proving whole source roster/order remain separate.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,Type,Data,nonneg,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Unit,Tt,And,Both,Inl,Inr,trans,sym,monus
from pcc.proof.memory import Memory,Ptr,Slot,Field,At,Null,Link,Count,same_ptr
from pcc.proof.collection import Member,First,Later
from pcc.proof.collector_refinement import Layout,Reads,NoSlots,Plain,Strong,Weak,look
from pcc.proof.arithmetic import nat_eq_true,band_left,band_right
from pcc.proof.root_transfer import put_away
from pcc.proof.weak_metadata_reads import preserve_reads
from pcc.proof.gc_deferred_clear_transfer import cleared_word,nonempty_append_outside
from pcc.proof.gc_deferred_queue_empty_frame import empty_append_outside
from pcc.proof.gc_deferred_queue_link_tail import last_cell
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow
from pcc.proof.gc_stopped_overlay_header_words import HeaderOverlay,physical_count,clear_header_frame,debited
from pcc.proof.gc_stopped_overlay_finite_history import (Context,Point,AtPoint,SourceEvent,RawFrame,NonownedVisit,PlainVisit,ListTupleMetadata,OrdinaryField,OrdinaryClass,SkippedField,DeferredEmpty,DeferredNonempty,
    AtSite,AtShape,History,HistoryEnd,HistoryNext,Cut,event_cut)


def link_count_apart(m:Memory,q:Nat,o:Nat,b:Nat,j:Nat,value:Ptr,n:Int,link:Eq[m.heap(q)(o),Link(value)],count:Eq[m.heap(b)(j),Count(n)])->Eq[
        same_ptr(At(q,o),At(b,j)),False]:
    match look(same_ptr(At(q,o),At(b,j))):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(q,b,band_right(o==j,q==b,yes)),nat_eq_true(o,j,band_left(o==j,q==b,yes)):
                case Refl(),Refl():
                    clash:Eq[Link(value),Count(n)]=trans(sym(link),count)
                    return impossible(clash)


def ProtectedWord(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],q:Nat,o:Nat)->Type:
    match e:
        case RawFrame(_,_,_,_,_,_):return Eq[z.memory.heap(q)(o),a.memory.heap(q)(o)]
        case NonownedVisit(_,_,_,_):return Unit
        case PlainVisit(AtSite(b,j,_,_),_,_,_,_,_,_):return Eq[same_ptr(At(q,o),At(b,j)),False]
        case ListTupleMetadata(_,_,_,_,_,_,_,_,_,_):return Unit
        case OrdinaryField(AtSite(b,j,_,_),_,_,_,_,_,_,_,_,_,_,_,_):return Eq[same_ptr(At(q,o),At(b,j)),False]
        case OrdinaryClass(AtSite(b,_,_,_),_,_,_,_,_,_):return Eq[same_ptr(At(q,o),At(b,16)),False]
        case SkippedField(AtSite(b,j,_,_),_,_,_,_,_,_,_,_,_,_):return Eq[same_ptr(At(q,o),At(b,j)),False]
        case DeferredEmpty(AtSite(b,j,_,_),_,_,_,_,_,_,_,_,_,_):return And[Eq[same_ptr(At(q,o),At(b,j)),False],And[Eq[q==a.memory.next,False],Eq[q==c.p,False]]]
        case DeferredNonempty(AtSite(b,j,_,_),AtShape(cell,_,rest,_,_,_),_,_,_,_,_,_,_,_,_,_,_,_,_,_,_):
            return And[Eq[same_ptr(At(q,o),At(b,j)),False],And[Eq[q==a.memory.next,False],And[Eq[q==c.p,False],Eq[q==last_cell(cell,rest),False]]]]


def cleared_link_frame(m:Memory,b:Nat,j:Nat,q:Nat,o:Nat,apart:Eq[same_ptr(At(q,o),At(b,j)),False])->Eq[
        cleared_word(m,b,j).heap(q)(o),m.heap(q)(o)]:return put_away(m,b,j,Link(Null()),q,o,apart)


def clear_debit_retains(m:Memory,c:Context,late:List[QueueRow],f:Fn[Nat,Nat],b:Nat,j:Nat,v:Nat,q:Nat,o:Nat,value:Ptr,
        source_word:Eq[m.heap(b)(j),Link(At(v,0))],retained:Eq[m.heap(q)(o),Link(value)],live:Eq[c.keep(v),True],
        headers:HeaderOverlay(m,c.keep,f,late),away:Eq[same_ptr(At(q,o),At(b,j)),False])->Eq[
            debited(cleared_word(m,b,j),f,late,v).heap(q)(o),m.heap(q)(o)]:
    cleared=cleared_word(m,b,j)
    first=cleared_link_frame(m,b,j,q,o,away)
    count=physical_count(f,late,v)
    target=clear_header_frame(m,c.keep,f,late,b,j,v,source_word,headers)(v)(live)
    apart=link_count_apart(cleared,q,o,v,0,value,nonneg(count),trans(first,retained),target)
    return trans(put_away(cleared,v,0,Count(nonneg(monus(count,1))),q,o,apart),first)


def event_retained_word(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z],cut:Cut(c,a),q:Nat,o:Nat,value:Ptr,
        word:Eq[a.memory.heap(q)(o),Link(value)],apart:ProtectedWord(c,a,z,e,q,o))->Eq[z.memory.heap(q)(o),a.memory.heap(q)(o)]:
    match a,e:
        case _,RawFrame(_,_,_,_,_,_):return apart
        case _,NonownedVisit(_,_,_,_):return Refl()
        case AtPoint(_,m,_,_),PlainVisit(AtSite(b,j,Refl(),Refl()),_,_,_,_,_,_):return cleared_link_frame(m,b,j,q,o,apart)
        case AtPoint(_,m,_,_),ListTupleMetadata(AtSite(b,_,Refl(),Refl()),_,n,_,_,_,length,_,_,_):
            disjoint=link_count_apart(m,q,o,b,16,value,n,word,length)
            return put_away(m,b,16,Count(nonneg(0)),q,o,disjoint)
        case AtPoint(f,m,late,Cons(v,_)),OrdinaryField(AtSite(b,j,Refl(),Refl()),_,source,live,_,_,_,_,_,_,_,_,_):
            return clear_debit_retains(m,c,late,f,b,j,v,q,o,value,source,word,live,cut.headers,apart)
        case AtPoint(f,m,late,Cons(v,_)),OrdinaryClass(AtSite(b,_,Refl(),Refl()),source,live,_,_,_,_):
            return clear_debit_retains(m,c,late,f,b,16,v,q,o,value,source,word,live,cut.headers,apart)
        case AtPoint(_,m,_,Cons(_,_)),SkippedField(AtSite(b,j,Refl(),Refl()),_,_,_,_,_,_,_,_,_,_):
            return cleared_link_frame(m,b,j,q,o,apart)
        case AtPoint(_,m,Nil(),Cons(v,_)),DeferredEmpty(AtSite(b,j,Refl(),Refl()),_,_,_,_,_,_,_,_,_,_):
            cleared=cleared_word(m,b,j)
            return trans(empty_append_outside(cleared,c.p,v,q,o,apart.right),cleared_link_frame(m,b,j,q,o,apart.left))
        case AtPoint(_,m,_,Cons(v,_)),DeferredNonempty(AtSite(b,j,Refl(),Refl()),AtShape(cell,_,rest,Refl(),Refl(),Refl()),_,_,_,_,_,_,_,_,_,_,_,_,_,_,_):
            cleared=cleared_word(m,b,j)
            return trans(nonempty_append_outside(cleared,c.p,cell,rest,v,q,o,apart.right),cleared_link_frame(m,b,j,q,o,apart.left))


def ProtectedHistory(c:Context,a:Point,z:Point,h:History[c,a,z],q:Nat,o:Nat)->Type:
    match h:
        case HistoryEnd():return Unit
        case HistoryNext(mid,event,tail):return And[ProtectedWord(c,a,mid,event,q,o),ProtectedHistory(c,mid,z,tail,q,o)]


def history_retained_word(c:Context,a:Point,z:Point,h:History[c,a,z],cut:Cut(c,a),q:Nat,o:Nat,value:Ptr,
        word:Eq[a.memory.heap(q)(o),Link(value)],apart:ProtectedHistory(c,a,z,h,q,o))->Eq[z.memory.heap(q)(o),a.memory.heap(q)(o)]:
    match h:
        case HistoryEnd():return Refl()
        case HistoryNext(mid,event,tail):
            first=event_retained_word(c,a,mid,event,cut,q,o,value,word,apart.left)
            next=event_cut(c,a,mid,event,cut)
            return trans(history_retained_word(c,mid,z,tail,next.right,q,o,value,trans(first,word),apart.right),first)


class LinkAt[m:Memory,b:Nat,o:Nat](Data):pass


@dataclass(frozen=True)
class ActualLink[m:Memory,b:Nat,o:Nat](LinkAt[m,b,o]):
    value:Ptr
    word:Eq[m.heap(b)(o),Link(value)]


def read_link_word(k:Layout,m:Memory,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],b:Nat,o:Nat,role:Int,
        present:Member[Field(At(b,o),role),slots],not_weak:Eq[role==nonneg(3),False])->LinkAt[m,b,o]:
    match slots,reads,present:
        case Cons(Field(_, _),rest),Weak(weak,more),First():
            clash:Eq[True,False]=trans(sym(weak),not_weak)
            return impossible(clash)
        case Cons(Field(_, _),rest),Weak(_,more),Later(tail):return read_link_word(k,m,rest,refs,more,b,o,role,tail,not_weak)
        case Cons(Field(At(_, _),_),rest),Plain(value,_,_,word,_,more),First():return ActualLink(value,word)
        case Cons(Field(At(_, _),_),rest),Plain(_,_,_,_,_,more),Later(tail):return read_link_word(k,m,rest,refs,more,b,o,role,tail,not_weak)
        case Cons(Field(At(_, _),_),rest),Strong(_,_,word,more),First():
            match refs:
                case Cons(child,_):return ActualLink(At(child,0),word)
        case Cons(Field(At(_, _),_),rest),Strong(_,_,_,more),Later(tail):
            match refs:
                case Cons(_,next):return read_link_word(k,m,rest,next,more,b,o,role,tail,not_weak)


def frame_read_word(k:Layout,c:Context,a:Point,z:Point,h:History[c,a,z],cut:Cut(c,a),slots:List[Slot],refs:List[Nat],reads:Reads[k,a.memory,slots,refs],
        b:Nat,o:Nat,role:Int,present:Member[Field(At(b,o),role),slots],not_weak:Eq[role==nonneg(3),False],
        apart:ProtectedHistory(c,a,z,h,b,o))->Eq[z.memory.heap(b)(o),a.memory.heap(b)(o)]:
    row=read_link_word(k,a.memory,slots,refs,reads,b,o,role,present,not_weak)
    return history_retained_word(c,a,z,h,cut,b,o,row.value,row.word,apart)


def history_preserves_reads(k:Layout,c:Context,a:Point,z:Point,h:History[c,a,z],cut:Cut(c,a),slots:List[Slot],refs:List[Nat],reads:Reads[k,a.memory,slots,refs],
        protected:Pi[Nat,lambda b:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[Member[Field(At(b,o),role),slots],Eq[role==nonneg(3),False],
            ProtectedHistory(c,a,z,h,b,o)]]]])->Reads[k,z.memory,slots,refs]:
    return preserve_reads(k,a.memory,z.memory,slots,refs,reads,lambda b:lambda o:lambda role:lambda present:lambda strong:
        frame_read_word(k,c,a,z,h,cut,slots,refs,reads,b,o,role,present,strong,protected(b)(o)(role)(present)(strong)))


# Reconstruct the existing physical clear-edit witness from actual Reads
# and the exact selected role-1 slot, not from an independent edit or a
# guessed child occurrence. All other nonweak physical addresses must
# be separate (the source layout/provenance uniqueness obligation).
from pcc.proof.gc_field_reads_publication import FramedSlots,FrameEnd,FrameWeak,FramePlain,FrameStrong,Rebound,RebindHere,RebindWeak,RebindPlain,RebindStrong
from pcc.proof.gc_clear_owned_slot_observation import removed_refs,cleared_reads,actual_cleared_graph
from pcc.proof.heap_safety import Heap,Unlink,perform
from pcc.proof.collection import Edge
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.gc_ordinary_physical_history import EdgeWords


def AtOther(d:Nat,j:Nat,slots:List[Slot])->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[Member[Field(At(b,o),role),slots],Eq[role==nonneg(3),False],
        Eq[same_ptr(At(b,o),At(d,j)),False]]]]]


def frame_from_actual_reads(k:Layout,m:Memory,d:Nat,j:Nat,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        other:AtOther(d,j,slots))->FramedSlots[k,m,d,j,slots,refs]:
    match slots,refs,reads:
        case Nil(),Nil(),NoSlots():return FrameEnd()
        case Cons(Field(place,role),tail),_,Weak(weak,more):
            return FrameWeak(weak,frame_from_actual_reads(k,m,d,j,tail,refs,more,
                lambda b:lambda o:lambda r:lambda member:lambda strong:other(b)(o)(r)(Later(member))(strong)))
        case Cons(Field(At(b,o),role),tail),_,Plain(value,strong,apart,word,plain,more):
            return FramePlain(value,strong,apart,word,plain,other(b)(o)(role)(First())(strong),
                frame_from_actual_reads(k,m,d,j,tail,refs,more,
                    lambda q:lambda p:lambda r:lambda member:lambda nonweak:other(q)(p)(r)(Later(member))(nonweak)))
        case Cons(Field(At(b,o),role),tail),Cons(child,kids),Strong(strong,apart,word,more):
            return FrameStrong(strong,apart,word,other(b)(o)(role)(First())(strong),
                frame_from_actual_reads(k,m,d,j,tail,kids,more,
                    lambda q:lambda p:lambda r:lambda member:lambda nonweak:other(q)(p)(r)(Later(member))(nonweak)))


def AtSelectedOther(d:Nat,j:Nat,slots:List[Slot],selected:Member[Field(At(d,j),nonneg(1)),slots])->Type:
    match slots,selected:
        case Cons(Field(_,_),tail),First():return AtOther(d,j,tail)
        case Cons(Field(place,role),tail),Later(more):
            return And[Fn[Eq[role==nonneg(3),False],Eq[same_ptr(place,At(d,j)),False]],AtSelectedOther(d,j,tail,more)]


def clear_edit_from_actual_reads(k:Layout,m:Memory,d:Nat,j:Nat,v:Nat,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        selected:Member[Field(At(d,j),nonneg(1)),slots],word:Eq[m.heap(d)(j),Link(At(v,0))],other:AtSelectedOther(d,j,slots,selected))->Rebound[
            k,m,d,j,v,v,slots,refs,refs]:
    match slots,refs,reads,selected:
        case Cons(Field(_,_),tail),_,Weak(weak,more),First():return impossible(weak)
        case Cons(Field(At(_,_),_),tail),_,Plain(value,strong,apart,old,plain,more),First():
            match trans(sym(old),word):
                case Refl():return impossible(plain)
        case Cons(Field(At(_,_),_),tail),Cons(child,kids),Strong(strong,apart,old,more),First():
            match trans(sym(old),word):
                case Refl():return RebindHere(strong,apart,word,frame_from_actual_reads(k,m,d,j,tail,kids,more,other))
        case Cons(Field(p,role),tail),_,Weak(weak,more),Later(next):
            return RebindWeak(weak,clear_edit_from_actual_reads(k,m,d,j,v,tail,refs,more,next,word,other.right))
        case Cons(Field(At(b,o),role),tail),_,Plain(value,strong,apart,old,plain,more),Later(next):
            return RebindPlain(value,strong,apart,old,plain,other.left(strong),clear_edit_from_actual_reads(k,m,d,j,v,tail,refs,more,next,word,other.right))
        case Cons(Field(At(b,o),role),tail),Cons(child,kids),Strong(strong,apart,old,more),Later(next):
            return RebindStrong(strong,apart,old,other.left(strong),clear_edit_from_actual_reads(k,m,d,j,v,tail,kids,more,next,word,other.right))


def selected_removed_refs(k:Layout,m:Memory,d:Nat,j:Nat,v:Nat,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        selected:Member[Field(At(d,j),nonneg(1)),slots],word:Eq[m.heap(d)(j),Link(At(v,0))],other:AtSelectedOther(d,j,slots,selected))->List[Nat]:
    return removed_refs(k,m,d,j,v,v,slots,refs,refs,clear_edit_from_actual_reads(k,m,d,j,v,slots,refs,reads,selected,word,other))


def actual_selected_clear_reads(k:Layout,m:Memory,d:Nat,j:Nat,v:Nat,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        selected:Member[Field(At(d,j),nonneg(1)),slots],word:Eq[m.heap(d)(j),Link(At(v,0))],other:AtSelectedOther(d,j,slots,selected))->Reads[
            k,cleared_word(m,d,j),slots,selected_removed_refs(k,m,d,j,v,slots,refs,reads,selected,word,other)]:
    edit=clear_edit_from_actual_reads(k,m,d,j,v,slots,refs,reads,selected,word,other)
    return cleared_reads(k,m,d,j,v,v,slots,refs,refs,edit)


def actual_selected_clear_graph(h:Heap,k:Layout,m:Memory,d:Nat,j:Nat,v:Nat,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        selected:Member[Field(At(d,j),nonneg(1)),slots],word:Eq[m.heap(d)(j),Link(At(v,0))],other:AtSelectedOther(d,j,slots,selected),
        source:Nat,rest:List[Edge],prior:EdgeWords(h,join(from_object(source,refs),rest)))->EdgeWords(perform(h,Unlink(source,v)),
            join(from_object(source,selected_removed_refs(k,m,d,j,v,slots,refs,reads,selected,word,other)),rest)):
    edit=clear_edit_from_actual_reads(k,m,d,j,v,slots,refs,reads,selected,word,other)
    return actual_cleared_graph(h,k,m,d,j,v,v,slots,refs,refs,edit,source,rest,prior)


from pcc.proof.memory import is_null,is_tagged
from pcc.proof.root_transfer import put_here
from pcc.proof.gc_clear_owned_slot_observation import after_fields


def actual_plain_selected_reads(k:Layout,m:Memory,d:Nat,j:Nat,value:Ptr,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        selected:Member[Field(At(d,j),nonneg(1)),slots],word:Eq[m.heap(d)(j),Link(value)],plain:Eq[is_null(value) or is_tagged(value),True],
        other:AtSelectedOther(d,j,slots,selected))->Reads[k,cleared_word(m,d,j),slots,refs]:
    match slots,refs,reads,selected:
        case Cons(Field(_,_),tail),_,Weak(weak,more),First():return impossible(weak)
        case Cons(Field(At(_,_),_),tail),_,Plain(_,strong,apart,_,_,more),First():
            return Plain(Null(),strong,apart,put_here(m,d,j,Link(Null())),Refl(),
                after_fields(k,m,d,j,tail,refs,frame_from_actual_reads(k,m,d,j,tail,refs,more,other)))
        case Cons(Field(At(_,_),_),tail),Cons(child,kids),Strong(_,_,old,more),First():
            match trans(sym(word),old):
                case Refl():return impossible(plain)
        case Cons(Field(p,role),tail),_,Weak(weak,more),Later(next):
            return Weak(weak,actual_plain_selected_reads(k,m,d,j,value,tail,refs,more,next,word,plain,other.right))
        case Cons(Field(At(b,o),role),tail),_,Plain(old,strong,apart,was,stays,more),Later(next):
            return Plain(old,strong,apart,trans(put_away(m,d,j,Link(Null()),b,o,other.left(strong)),was),stays,
                actual_plain_selected_reads(k,m,d,j,value,tail,refs,more,next,word,plain,other.right))
        case Cons(Field(At(b,o),role),tail),Cons(child,kids),Strong(strong,apart,was,more),Later(next):
            return Strong(strong,apart,trans(put_away(m,d,j,Link(Null()),b,o,other.left(strong)),was),
                actual_plain_selected_reads(k,m,d,j,value,tail,kids,more,next,word,plain,other.right))


# Keep the actual logical source object of each visit as well: an
# external field's raw block is not that object's graph-edge source.
from pcc.proof.gc_ready_stopped_owner_groups import ready_owner_groups,ready_groups_flatten,ready_groups_edges


# Use those reconstructed actual Reads for the modified owning field on
# each admitted ordinary/selected deferred route; no re-observed child
# list. The raw separation premise is actual external storage provenance.
from pcc.proof.memory import put
from pcc.proof.gc_deferred_queue_append_empty import appended_empty
from pcc.proof.gc_deferred_queue_append_nonempty import appended_nonempty
from pcc.proof.gc_deferred_clear_slot_frame import EmptySlotsApart,NonemptySlotsApart,empty_append_reads,nonempty_append_reads


def header_write_frames_read(k:Layout,m:Memory,v:Nat,old:Int,new:Int,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        header:Eq[m.heap(v)(0),Count(old)],b:Nat,o:Nat,role:Int,member:Member[Field(At(b,o),role),slots],strong:Eq[role==nonneg(3),False])->Eq[
            put(m,At(v,0),0,Count(new)).heap(b)(o),m.heap(b)(o)]:
    observed=read_link_word(k,m,slots,refs,reads,b,o,role,member,strong)
    return put_away(m,v,0,Count(new),b,o,link_count_apart(m,b,o,v,0,observed.value,old,observed.word,header))


def header_write_preserves_reads(k:Layout,m:Memory,v:Nat,old:Int,new:Int,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        header:Eq[m.heap(v)(0),Count(old)])->Reads[k,put(m,At(v,0),0,Count(new)),slots,refs]:
    return preserve_reads(k,m,put(m,At(v,0),0,Count(new)),slots,refs,reads,lambda b:lambda o:lambda role:lambda member:lambda strong:
        header_write_frames_read(k,m,v,old,new,slots,refs,reads,header,b,o,role,member,strong))


def selected_normal_reads(k:Layout,m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],b:Nat,o:Nat,v:Nat,slots:List[Slot],refs:List[Nat],
        reads:Reads[k,m,slots,refs],selected:Member[Field(At(b,o),nonneg(1)),slots],word:Eq[m.heap(b)(o),Link(At(v,0))],
        others:AtSelectedOther(b,o,slots,selected),headers:HeaderOverlay(m,keep,f,late),live:Eq[keep(v),True])->Reads[
            k,debited(cleared_word(m,b,o),f,late,v),slots,selected_removed_refs(k,m,b,o,v,slots,refs,reads,selected,word,others)]:
    after=cleared_word(m,b,o)
    removed=selected_removed_refs(k,m,b,o,v,slots,refs,reads,selected,word,others)
    observed=actual_selected_clear_reads(k,m,b,o,v,slots,refs,reads,selected,word,others)
    target=clear_header_frame(m,keep,f,late,b,o,v,word,headers)(v)(live)
    count=physical_count(f,late,v)
    return header_write_preserves_reads(k,after,v,nonneg(count),nonneg(monus(count,1)),slots,removed,observed,target)


def selected_deferred_empty_reads(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,p:Nat,slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        selected:Member[Field(At(b,o),nonneg(1)),slots],word:Eq[m.heap(b)(o),Link(At(v,0))],others:AtSelectedOther(b,o,slots,selected),
        raw:EmptySlotsApart(m,p,slots))->Reads[k,appended_empty(cleared_word(m,b,o),p,v),slots,
            selected_removed_refs(k,m,b,o,v,slots,refs,reads,selected,word,others)]:
    after=cleared_word(m,b,o)
    removed=selected_removed_refs(k,m,b,o,v,slots,refs,reads,selected,word,others)
    observed=actual_selected_clear_reads(k,m,b,o,v,slots,refs,reads,selected,word,others)
    return empty_append_reads(k,after,p,v,slots,removed,observed,raw)


def selected_deferred_nonempty_reads(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,p:Nat,c:Nat,rest:List[QueueRow],slots:List[Slot],refs:List[Nat],
        reads:Reads[k,m,slots,refs],selected:Member[Field(At(b,o),nonneg(1)),slots],word:Eq[m.heap(b)(o),Link(At(v,0))],others:AtSelectedOther(b,o,slots,selected),
        raw:NonemptySlotsApart(m,p,c,rest,slots))->Reads[k,appended_nonempty(cleared_word(m,b,o),p,c,rest,v),slots,
            selected_removed_refs(k,m,b,o,v,slots,refs,reads,selected,word,others)]:
    after=cleared_word(m,b,o)
    removed=selected_removed_refs(k,m,b,o,v,slots,refs,reads,selected,word,others)
    observed=actual_selected_clear_reads(k,m,b,o,v,slots,refs,reads,selected,word,others)
    return nonempty_append_reads(k,after,p,c,rest,v,slots,removed,observed,raw)
