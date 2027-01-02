"""The exact stopped source history consumes the actual Ready owner labels.

A role-one visit to a raw backing block is attributed to its logical
owner from ListsDead, not to that block. The separate base schedule
keeps the owner explicitly named by ClosingClass. Label erasure is
exactly the existing physical visit sequence. Its equality with the
actual stopped history constructs a finite ordered event/owner zipper;
there is no independently chosen owner for each event.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Or,Inl,Inr,trans,sym,cong
from pcc.proof.collection import Member,First,Later
from pcc.proof.collector_dispose import Deal,Ready
from pcc.proof.gc_ready_stopped_visit_inventory import Visit,Other,PlainOwned,OwnedDebit,BaseDebit,append_visits,ready_clear_visits,ready_base_visits
from pcc.proof.gc_ready_stopped_owner_groups import VisitGroup,OwnedGroup,ready_owner_groups,flatten_groups,ready_groups_flatten
from pcc.proof.gc_stopped_overlay_finite_history import (Context,Point,AtPoint,SourceEvent,RawFrame,NonownedVisit,PlainVisit,ListTupleMetadata,
    OrdinaryField,OrdinaryClass,SkippedField,DeferredEmpty,DeferredNonempty,AtSite,History,HistoryEnd,HistoryNext,deferred_visit,event_visits,history_visits)


class Located(Data):pass


@dataclass(frozen=True)
class OwnedVisit(Located):
    owner:Nat
    visit:Visit


@dataclass(frozen=True)
class BaseVisit(Located):
    visit:Visit


def row_of(x:Located)->Visit:
    match x:
        case OwnedVisit(_,row):return row
        case BaseVisit(row):return row


def erase(xs:List[Located])->List[Visit]:
    match xs:
        case Nil():return Nil()
        case Cons(x,rest):return Cons(row_of(x),erase(rest))


def join_labels(a:List[Located],b:List[Located])->List[Located]:
    match a:
        case Nil():return b
        case Cons(x,rest):return Cons(x,join_labels(rest,b))


def erase_join(a:List[Located],b:List[Located])->Eq[erase(join_labels(a,b)),append_visits(erase(a),erase(b))]:
    match a:
        case Nil():return Refl()
        case Cons(x,rest):return cong(lambda rows:Cons(row_of(x),rows),erase_join(rest,b))


def label_owner(u:Nat,rows:List[Visit])->List[Located]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):return Cons(OwnedVisit(u,row),label_owner(u,rest))


def label_owner_erases(u:Nat,rows:List[Visit])->Eq[erase(label_owner(u,rows)),rows]:
    match rows:
        case Nil():return Refl()
        case Cons(row,rest):return cong(lambda xs:Cons(row,xs),label_owner_erases(u,rest))


def label_groups(groups:List[VisitGroup])->List[Located]:
    match groups:
        case Nil():return Nil()
        case Cons(OwnedGroup(u,rows),rest):return join_labels(label_owner(u,rows),label_groups(rest))


def groups_erase(groups:List[VisitGroup])->Eq[erase(label_groups(groups)),flatten_groups(groups)]:
    match groups:
        case Nil():return Refl()
        case Cons(OwnedGroup(u,rows),rest):
            a=label_owner(u,rows)
            b=label_groups(rest)
            return trans(erase_join(a,b),trans(cong(lambda xs:append_visits(xs,erase(b)),label_owner_erases(u,rows)),
                cong(lambda ys:append_visits(rows,ys),groups_erase(rest))))


def label_bases(rows:List[Visit])->List[Located]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):return Cons(BaseVisit(row),label_bases(rest))


def bases_erase(rows:List[Visit])->Eq[erase(label_bases(rows)),rows]:
    match rows:
        case Nil():return Refl()
        case Cons(row,rest):return cong(lambda xs:Cons(row,xs),bases_erase(rest))


def location_side(a:List[Located],b:List[Located],row:Located,here:Member[row,join_labels(a,b)])->Or[Member[row,a],Member[row,b]]:
    match a,here:
        case Nil(),_:return Inr(here)
        case Cons(_,rest),First():return Inl(First())
        case Cons(_,rest),Later(tail):
            match location_side(rest,b,row,tail):
                case Inl(first):return Inl(Later(first))
                case Inr(later):return Inr(later)


def located_owner_row(u:Nat,rows:List[Visit],v:Nat,row:Visit,here:Member[OwnedVisit(v,row),label_owner(u,rows)])->And[Eq[v,u],Member[row,rows]]:
    match rows,here:
        case Nil(),_:return impossible(here)
        case Cons(_,rest),First():return Both(Refl(),First())
        case Cons(_,rest),Later(tail):
            exact=located_owner_row(u,rest,v,row,tail)
            return Both(exact.left,Later(exact.right))


class Occurrence[groups:List[VisitGroup],u:Nat,row:Visit](Data):pass


@dataclass(frozen=True)
class OwnerOccurrence[groups:List[VisitGroup],u:Nat,row:Visit](Occurrence[groups,u,row]):
    visits:List[Visit]
    group:Member[OwnedGroup(u,visits),groups]
    here:Member[row,visits]


def located_group(groups:List[VisitGroup],u:Nat,row:Visit,here:Member[OwnedVisit(u,row),label_groups(groups)])->Occurrence[groups,u,row]:
    match groups:
        case Nil():return impossible(here)
        case Cons(OwnedGroup(v,visits),rest):
            match location_side(label_owner(v,visits),label_groups(rest),OwnedVisit(u,row),here):
                case Inl(first):
                    exact=located_owner_row(v,visits,u,row,first)
                    match exact.left:
                        case Refl():return OwnerOccurrence(visits,First(),exact.right)
                case Inr(later):
                    exact=located_group(rest,u,row,later)
                    return OwnerOccurrence(exact.visits,Later(exact.group),exact.here)


def located_base_row(rows:List[Visit],row:Visit,here:Member[BaseVisit(row),label_bases(rows)])->Member[row,rows]:
    match rows,here:
        case Nil(),_:return impossible(here)
        case Cons(_,rest),First():return First()
        case Cons(_,rest),Later(tail):return Later(located_base_row(rest,row,tail))


class EventShape[rows:List[Visit]](Data):pass


@dataclass(frozen=True)
class ZeroVisit(EventShape[Nil()]):pass


@dataclass(frozen=True)
class OneVisit[row:Visit](EventShape[Cons(row,Nil())]):pass


def event_shape(c:Context,a:Point,z:Point,e:SourceEvent[c,a,z])->EventShape[event_visits(c,a,z,e)]:
    match a,e:
        case _,RawFrame(_,_,_,_,_,_):return ZeroVisit()
        case _,NonownedVisit(_,_,_,_):return OneVisit()
        case _,PlainVisit(_,_,_,_,_,_,_):return OneVisit()
        case _,ListTupleMetadata(_,_,_,_,_,_,_,_,_,_):return ZeroVisit()
        case AtPoint(_,_,_,Cons(_,_)),OrdinaryField(_,_,_,_,_,_,_,_,_,_,_,_,_):return OneVisit()
        case AtPoint(_,_,_,Cons(_,_)),OrdinaryClass(_,_,_,_,_,_,_):return OneVisit()
        case AtPoint(_,_,_,Cons(_,_)),SkippedField(_,_,_,_,_,_,_,_,_,_,_):return OneVisit()
        case AtPoint(_,_,_,Cons(_,_)),DeferredEmpty(AtSite(_,_,Refl(),Refl()),_,_,_,_,_,_,_,_,_,_):return OneVisit()
        case AtPoint(_,_,_,Cons(_,_)),DeferredNonempty(AtSite(_,_,Refl(),Refl()),_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_):return OneVisit()


class LocatedHistory[c:Context,a:Point,z:Point,h:History[c,a,z],rows:List[Located]](Data):pass


@dataclass(frozen=True)
class LocatedEnd[c:Context,a:Point](LocatedHistory[c,a,a,HistoryEnd(),Nil()]):pass


@dataclass(frozen=True)
class NoLocation[c:Context,a:Point,mid:Point,z:Point,event:SourceEvent[c,a,mid],tail:History[c,mid,z],rows:List[Located]](
        LocatedHistory[c,a,z,HistoryNext(mid,event,tail),rows]):
    none:Eq[event_visits(c,a,mid,event),Nil()]
    suffix:LocatedHistory[c,mid,z,tail,rows]


@dataclass(frozen=True)
class OneLocation[c:Context,a:Point,mid:Point,z:Point,event:SourceEvent[c,a,mid],tail:History[c,mid,z],head:Located,rows:List[Located]](
        LocatedHistory[c,a,z,HistoryNext(mid,event,tail),Cons(head,rows)]):
    one:Eq[event_visits(c,a,mid,event),Cons(row_of(head),Nil())]
    suffix:LocatedHistory[c,mid,z,tail,rows]


# An event has zero or one visitor rows. Split the erased physical
# inventory against its exact source shape before recursive descent.
class LocationStep[visits:List[Visit],tail_visits:List[Visit],rows:List[Located]](Data):pass


@dataclass(frozen=True)
class SkipLocation[visits:List[Visit],tail_visits:List[Visit],rows:List[Located]](LocationStep[visits,tail_visits,rows]):
    none:Eq[visits,Nil()]
    suffix:Eq[tail_visits,erase(rows)]


@dataclass(frozen=True)
class TakeLocation[visits:List[Visit],tail_visits:List[Visit],head:Located,rest:List[Located]](LocationStep[visits,tail_visits,Cons(head,rest)]):
    one:Eq[visits,Cons(row_of(head),Nil())]
    suffix:Eq[tail_visits,erase(rest)]


def split_location(visits:List[Visit],tail_visits:List[Visit],rows:List[Located],shape:EventShape[visits],
        same:Eq[append_visits(visits,tail_visits),erase(rows)])->LocationStep[visits,tail_visits,rows]:
    match visits,shape,rows:
        case Nil(),ZeroVisit(),_:return SkipLocation(Refl(),same)
        case Cons(_,Nil()),OneVisit(),Nil():return impossible(same)
        case Cons(v,Nil()),OneVisit(),Cons(location,rest):
            match same:
                case Refl():return TakeLocation(Refl(),Refl())


def locate_history(c:Context,a:Point,z:Point,h:History[c,a,z],rows:List[Located],
        same:Eq[history_visits(c,a,z,h),erase(rows)])->LocatedHistory[c,a,z,h,rows]:
    match h,rows:
        case HistoryEnd(),Nil():return LocatedEnd()
        case HistoryEnd(),Cons(_,rest):return impossible(same)
        case HistoryNext(mid,event,tail),_:
            match split_location(event_visits(c,a,mid,event),history_visits(c,mid,z,tail),rows,event_shape(c,a,mid,event),same):
                case SkipLocation(none,suffix):return NoLocation(none,locate_history(c,mid,z,tail,rows,suffix))
                case TakeLocation(one,suffix):
                    match rows:
                        case Cons(location,rest):return OneLocation(one,locate_history(c,mid,z,tail,rest,suffix))


def locate_ready_clear(d:Deal,r:Ready[d],c:Context,a:Point,z:Point,h:History[c,a,z],
        actual:Eq[history_visits(c,a,z,h),ready_clear_visits(d,r)])->LocatedHistory[c,a,z,h,label_groups(ready_owner_groups(d,r))]:
    return locate_history(c,a,z,h,label_groups(ready_owner_groups(d,r)),
        trans(actual,sym(trans(groups_erase(ready_owner_groups(d,r)),ready_groups_flatten(d,r)))))


def locate_ready_bases(d:Deal,r:Ready[d],c:Context,a:Point,z:Point,h:History[c,a,z],
        actual:Eq[history_visits(c,a,z,h),ready_base_visits(d,r)])->LocatedHistory[c,a,z,h,label_bases(ready_base_visits(d,r))]:
    return locate_history(c,a,z,h,label_bases(ready_base_visits(d,r)),trans(actual,sym(bases_erase(ready_base_visits(d,r)))))


# The label in an actual Ready roster is enough to recover the original
# physical slot and source membership. The caller does not separately
# choose a ListsDead source object or a ClosingClass row.
from pcc.proof.memory import At,Ptr,Field,Link
from pcc.proof.runtime import nonneg
from pcc.proof.prelude import Just
from pcc.proof.collector_dispose import doomed
from pcc.proof.gc_ready_visit_membership import actual_ready_owned_visit,actual_ready_plain_visit,actual_ready_group_owner,actual_ready_base_visit


def located_ready_owned_slot(d:Deal,r:Ready[d],u:Nat,b:Nat,o:Nat,v:Nat,
        here:Member[OwnedVisit(u,OwnedDebit(b,o,v)),label_groups(ready_owner_groups(d,r))])->And[
            And[Member[Just(u),d.items],Eq[doomed(d,u),True]],And[
                Member[Field(At(b,o),nonneg(1)),d.j.s.w.slots_of(At(u,0))],Eq[d.j.s.base.heap(b)(o),Link(At(v,0))]]]:
    exact=located_group(ready_owner_groups(d,r),u,OwnedDebit(b,o,v),here)
    return Both(actual_ready_group_owner(d,r,u,exact.visits,exact.group),
        actual_ready_owned_visit(d,r,u,exact.visits,exact.group,b,o,v,exact.here))


def located_ready_plain_slot(d:Deal,r:Ready[d],u:Nat,b:Nat,o:Nat,q:Ptr,
        here:Member[OwnedVisit(u,PlainOwned(b,o,q)),label_groups(ready_owner_groups(d,r))])->And[
            And[Member[Just(u),d.items],Eq[doomed(d,u),True]],And[
                Member[Field(At(b,o),nonneg(1)),d.j.s.w.slots_of(At(u,0))],Eq[d.j.s.base.heap(b)(o),Link(q)]]]:
    exact=located_group(ready_owner_groups(d,r),u,PlainOwned(b,o,q),here)
    return Both(actual_ready_group_owner(d,r,u,exact.visits,exact.group),
        actual_ready_plain_visit(d,r,u,exact.visits,exact.group,b,o,q,exact.here))


def located_ready_base_slot(d:Deal,r:Ready[d],u:Nat,b:Nat,o:Nat,v:Nat,
        here:Member[BaseVisit(BaseDebit(u,b,o,v)),label_bases(ready_base_visits(d,r))])->And[
            Member[Just(u),d.items],And[Eq[d.j.freed(u),True],And[
                Member[Field(At(b,o),nonneg(2)),d.j.s.w.slots_of(At(u,0))],Eq[d.j.s.base.heap(b)(o),Link(At(v,0))]]]]:
    actual=located_base_row(ready_base_visits(d,r),BaseDebit(u,b,o,v),here)
    return actual_ready_base_visit(d,r,u,b,o,v,actual)


# Closed kernel controls exercise a raw external backing with two
# duplicate target counts: neither the backing identity nor a
# deduplication of the child sequence is allowed as the owner labels.
from pcc.proof.prelude import Empty


def external_owner_duplicate_order()->Eq[
        label_groups(Cons(OwnedGroup(7,Cons(OwnedDebit(90,16,3),Cons(OwnedDebit(90,24,3),Nil()))),
            Cons(OwnedGroup(8,Cons(OwnedDebit(91,0,3),Nil())),Nil()))),
        Cons(OwnedVisit(7,OwnedDebit(90,16,3)),Cons(OwnedVisit(7,OwnedDebit(90,24,3)),Cons(OwnedVisit(8,OwnedDebit(91,0,3)),Nil())))]:return Refl()


def external_backing_not_logical_owner(wrong:Eq[OwnedVisit(7,OwnedDebit(90,16,3)),OwnedVisit(90,OwnedDebit(90,16,3))])->Empty:
    return impossible(wrong)


def base_label_control()->Eq[label_bases(Cons(BaseDebit(7,7,16,3),Nil())),Cons(BaseVisit(BaseDebit(7,7,16,3)),Nil())]:return Refl()
