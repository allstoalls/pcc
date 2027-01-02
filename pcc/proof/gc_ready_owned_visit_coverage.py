"""Every actual owned slot of a Ready doomed object has a source visit.

The forward located-history theorem identifies each actual event's
source row. This is its converse coverage direction: a role-one Field
member of the very same Ready layout and an actually listed doomed
object must occur in the exact physical clear schedule, with either a
plain pointer or an owned debit row. The later stopped history uses
the same visit equality, so this does not assume an independent
selected event or final cleared-word observation.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data,nonneg,impossible
from pcc.proof.prelude import Eq,List,Nil,Cons,Maybe,Just,Nothing,trans,sym,subst
from pcc.proof.memory import Ptr,At,Slot,Field
from pcc.proof.collection import Member,First,Later
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_clear import Cuts,CutOther,CutPlain,CutChild,Lists,ListsNothing,ListsAlive,ListsDead,plus
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_dispose import Deal,Ready,doomed,judged,nothing
from pcc.proof.gc_ready_stopped_visit_inventory import Visit,Other,PlainOwned,OwnedDebit,append_visits,cut_visits,clear_visits,ready_clear_visits
from pcc.proof.gc_ready_visit_membership import listed_from_member
from pcc.proof.gc_stopped_overlay_finite_history import Context,Point,History,history_visits


class SlotCovered[rows:List[Visit],b:Nat,o:Nat](Data):pass


@dataclass(frozen=True)
class PlainCovered[rows:List[Visit],b:Nat,o:Nat](SlotCovered[rows,b,o]):
    value:Ptr
    here:Member[PlainOwned(b,o,value),rows]


@dataclass(frozen=True)
class DebitCovered[rows:List[Visit],b:Nat,o:Nat](SlotCovered[rows,b,o]):
    target:Nat
    here:Member[OwnedDebit(b,o,target),rows]


def coverage_later(row:Visit,rows:List[Visit],b:Nat,o:Nat,covered:SlotCovered[rows,b,o])->SlotCovered[Cons(row,rows),b,o]:
    match covered:
        case PlainCovered(value,here):return PlainCovered(value,Later(here))
        case DebitCovered(v,here):return DebitCovered(v,Later(here))


def append_left(a:List[Visit],b:List[Visit],row:Visit,here:Member[row,a])->Member[row,append_visits(a,b)]:
    match a,here:
        case Cons(_,rest),First():return First()
        case Cons(_,rest),Later(tail):return Later(append_left(rest,b,row,tail))


def append_right(a:List[Visit],b:List[Visit],row:Visit,here:Member[row,b])->Member[row,append_visits(a,b)]:
    match a:
        case Nil():return here
        case Cons(_,rest):return Later(append_right(rest,b,row,here))


def cover_append_left(a:List[Visit],b:List[Visit],q:Nat,o:Nat,covered:SlotCovered[a,q,o])->SlotCovered[append_visits(a,b),q,o]:
    match covered:
        case PlainCovered(value,here):return PlainCovered(value,append_left(a,b,PlainOwned(q,o,value),here))
        case DebitCovered(v,here):return DebitCovered(v,append_left(a,b,OwnedDebit(q,o,v),here))


def cover_append_right(a:List[Visit],b:List[Visit],q:Nat,o:Nat,covered:SlotCovered[b,q,o])->SlotCovered[append_visits(a,b),q,o]:
    match covered:
        case PlainCovered(value,here):return PlainCovered(value,append_right(a,b,PlainOwned(q,o,value),here))
        case DebitCovered(v,here):return DebitCovered(v,append_right(a,b,OwnedDebit(q,o,v),here))


def cut_covers_owned(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],kids:List[Nat],end:Fn[Nat,Nat,Bool],
        cut:Cuts[s,done,slots,kids,end],b:Nat,o:Nat,member:Member[Field(At(b,o),nonneg(1)),slots])->SlotCovered[cut_visits(s,done,slots,kids,end,cut),b,o]:
    match slots,kids,cut,member:
        case Cons(Field(_,role),rest),_,CutOther(other,more),First():return impossible(other)
        case Cons(Field(place,role),rest),_,CutOther(_,more),Later(tail):
            return coverage_later(Other(place,role),cut_visits(s,done,rest,kids,end,more),b,o,cut_covers_owned(s,done,rest,kids,end,more,b,o,tail))
        case Cons(Field(At(q,p),role),rest),_,CutPlain(value,_,_,_,_,_,more),First():return PlainCovered(value,First())
        case Cons(Field(At(q,p),role),rest),_,CutPlain(value,_,_,_,_,_,more),Later(tail):
            return coverage_later(PlainOwned(q,p,value),cut_visits(s,plus(done,q,p),rest,kids,end,more),b,o,
                cut_covers_owned(s,plus(done,q,p),rest,kids,end,more,b,o,tail))
        case Cons(Field(At(q,p),role),rest),Cons(v,ks),CutChild(_,_,_,_,_,more),First():return DebitCovered(v,First())
        case Cons(Field(At(q,p),role),rest),Cons(v,ks),CutChild(_,_,_,_,_,more),Later(tail):
            return coverage_later(OwnedDebit(q,p,v),cut_visits(s,plus(done,q,p),rest,ks,end,more),b,o,
                cut_covers_owned(s,plus(done,q,p),rest,ks,end,more,b,o,tail))


def lists_cover_owned(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end],u:Nat,member:Member[Just(u),items],dying:Eq[dead(u),True],b:Nat,o:Nat,
        selected:Member[Field(At(b,o),nonneg(1)),s.w.slots_of(At(u,0))])->SlotCovered[clear_visits(s,refs,dead,done,items,end,rows),b,o]:
    match items,rows,member:
        case Cons(Nothing(),rest),ListsNothing(more),Later(tail):
            return lists_cover_owned(s,refs,dead,done,rest,end,more,u,tail,dying,b,o,selected)
        case Cons(Just(owner),rest),ListsAlive(no,more),First():
            clash:Eq[False,True]=trans(sym(no),dying)
            return impossible(clash)
        case Cons(Just(owner),rest),ListsAlive(_,more),Later(tail):
            return lists_cover_owned(s,refs,dead,done,rest,end,more,u,tail,dying,b,o,selected)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),First():
            a=cut_visits(s,done,s.w.slots_of(At(owner,0)),refs(owner),middle,cuts)
            z=clear_visits(s,refs,dead,middle,rest,end,more)
            return cover_append_left(a,z,b,o,cut_covers_owned(s,done,s.w.slots_of(At(owner,0)),refs(owner),middle,cuts,b,o,selected))
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),Later(tail):
            a=cut_visits(s,done,s.w.slots_of(At(owner,0)),refs(owner),middle,cuts)
            z=clear_visits(s,refs,dead,middle,rest,end,more)
            return cover_append_right(a,z,b,o,lists_cover_owned(s,refs,dead,middle,rest,end,more,u,tail,dying,b,o,selected))


def ready_owned_slot_covered(d:Deal,r:Ready[d],u:Nat,member:Member[Just(u),d.items],dying:Eq[doomed(d,u),True],b:Nat,o:Nat,
        selected:Member[Field(At(b,o),nonneg(1)),d.j.s.w.slots_of(At(u,0))])->SlotCovered[ready_clear_visits(d,r),b,o]:
    unmark=trans(judged(d,u,listed_from_member(u,d.items,member)),dying)
    return lists_cover_owned(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists,
        u,member,unmark,b,o,selected)


def history_owned_slot_covered(d:Deal,r:Ready[d],c:Context,a:Point,z:Point,h:History[c,a,z],order:Eq[history_visits(c,a,z,h),ready_clear_visits(d,r)],
        u:Nat,member:Member[Just(u),d.items],dying:Eq[doomed(d,u),True],b:Nat,o:Nat,
        selected:Member[Field(At(b,o),nonneg(1)),d.j.s.w.slots_of(At(u,0))])->SlotCovered[history_visits(c,a,z,h),b,o]:
    return subst(lambda rows:SlotCovered[rows,b,o],sym(order),ready_owned_slot_covered(d,r,u,member,dying,b,o,selected))
