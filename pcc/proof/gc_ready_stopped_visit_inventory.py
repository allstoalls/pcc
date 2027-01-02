"""Physical stopped visit identities in the actual Ready clear/free plans.

The prior kids_of list names targets but forgets which source slot owns
that count. Recover the physical owner/offset/role and visit order from
Cuts/Lists (same marking Reads) and Plan/Closing (same forced-free
source order). Their target projections are exactly the preexisting
clear/base debit inventory; no supplied alternative owner multiset.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,suc,nonneg
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,cong,trans,sym
from pcc.proof.memory import Ptr,At,Slot,Field,Flags
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_clear import Cuts,CutEnd,CutOther,CutPlain,CutChild,plus,Lists,ListsEnd,ListsNothing,ListsAlive,ListsDead,kids_of,joined,kids_alive,kids_dead
from pcc.proof.collector_plan import Job,Closing,ClosingNil,ClosingBorrowed,ClosingCut,ClosingBlank,ClosingClass,Plan,PlanEnd,PlanBlank,PlanGone,PlanLeft,PlanFreed
from pcc.proof.collector_yard import joins
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_dispose import Deal,Ready,doomed,judged,kids_agree,nothing
from pcc.proof.gc_stopped_reserved_debit_budget import owned_kids,base_kids


class Visit(Data):pass


@dataclass(frozen=True)
class Other(Visit):
    place:Ptr
    role:Int


@dataclass(frozen=True)
class PlainOwned(Visit):
    b:Nat
    o:Nat
    child:Ptr


@dataclass(frozen=True)
class OwnedDebit(Visit):
    b:Nat
    o:Nat
    target:Nat


@dataclass(frozen=True)
class BaseDebit(Visit):
    object:Nat
    b:Nat
    o:Nat
    target:Nat


def append_visits(a:List[Visit],b:List[Visit])->List[Visit]:
    match a:
        case Nil():return b
        case Cons(x,rest):return Cons(x,append_visits(rest,b))


def visit_kids(rows:List[Visit])->List[Nat]:
    match rows:
        case Nil():return Nil()
        case Cons(Other(_,_),rest):return visit_kids(rest)
        case Cons(PlainOwned(_,_,_),rest):return visit_kids(rest)
        case Cons(OwnedDebit(_,_,v),rest):return Cons(v,visit_kids(rest))
        case Cons(BaseDebit(_,_,_,v),rest):return Cons(v,visit_kids(rest))


def visit_append_kids(a:List[Visit],b:List[Visit])->Eq[visit_kids(append_visits(a,b)),joined(visit_kids(a),visit_kids(b))]:
    match a:
        case Nil():return Refl()
        case Cons(Other(_,_),rest):return visit_append_kids(rest,b)
        case Cons(PlainOwned(_,_,_),rest):return visit_append_kids(rest,b)
        case Cons(OwnedDebit(_,_,v),rest):return cong(lambda ks:Cons(v,ks),visit_append_kids(rest,b))
        case Cons(BaseDebit(_,_,_,v),rest):return cong(lambda ks:Cons(v,ks),visit_append_kids(rest,b))


def cut_visits(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],kids:List[Nat],end:Fn[Nat,Nat,Bool],cut:Cuts[s,done,slots,kids,end])->List[Visit]:
    match slots,kids,cut:
        case Nil(),Nil(),CutEnd():return Nil()
        case Cons(Field(place,role),rest),_,CutOther(_,more):return Cons(Other(place,role),cut_visits(s,done,rest,kids,end,more))
        case Cons(Field(At(b,o),_),rest),_,CutPlain(q,_,_,_,_,_,more):
            return Cons(PlainOwned(b,o,q),cut_visits(s,plus(done,b,o),rest,kids,end,more))
        case Cons(Field(At(b,o),_),rest),Cons(v,ks),CutChild(_,_,_,_,_,more):
            return Cons(OwnedDebit(b,o,v),cut_visits(s,plus(done,b,o),rest,ks,end,more))


def cut_visits_kids(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],kids:List[Nat],end:Fn[Nat,Nat,Bool],
        cut:Cuts[s,done,slots,kids,end])->Eq[visit_kids(cut_visits(s,done,slots,kids,end,cut)),kids]:
    match slots,kids,cut:
        case Nil(),Nil(),CutEnd():return Refl()
        case Cons(Field(place,role),rest),_,CutOther(_,more):return cut_visits_kids(s,done,rest,kids,end,more)
        case Cons(Field(At(b,o),role),rest),_,CutPlain(q,_,_,_,_,_,more):return cut_visits_kids(s,plus(done,b,o),rest,kids,end,more)
        case Cons(Field(At(b,o),role),rest),Cons(v,ks),CutChild(_,_,_,_,_,more):
            return cong(lambda xs:Cons(v,xs),cut_visits_kids(s,plus(done,b,o),rest,ks,end,more))


def clear_visits(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end])->List[Visit]:
    match items,rows:
        case Nil(),ListsEnd():return Nil()
        case Cons(Nothing(),rest),ListsNothing(more):return clear_visits(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsAlive(_,more):return clear_visits(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsDead(_,middle,cuts,more):
            return append_visits(cut_visits(s,done,s.w.slots_of(At(u,0)),refs(u),middle,cuts),clear_visits(s,refs,dead,middle,rest,end,more))


def clear_visits_kids(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end])->Eq[visit_kids(clear_visits(s,refs,dead,done,items,end,rows)),kids_of(dead,refs,items)]:
    match items,rows:
        case Nil(),ListsEnd():return Refl()
        case Cons(Nothing(),rest),ListsNothing(more):return clear_visits_kids(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsAlive(no,more):return trans(clear_visits_kids(s,refs,dead,done,rest,end,more),sym(kids_alive(dead,refs,u,rest,no)))
        case Cons(Just(u),rest),ListsDead(yes,middle,cuts,more):
            a=cut_visits(s,done,s.w.slots_of(At(u,0)),refs(u),middle,cuts)
            b=clear_visits(s,refs,dead,middle,rest,end,more)
            return trans(visit_append_kids(a,b),trans(cong(lambda ks:joined(ks,visit_kids(b)),
                cut_visits_kids(s,done,s.w.slots_of(At(u,0)),refs(u),middle,cuts)),trans(cong(lambda ks:joined(refs(u),ks),
                clear_visits_kids(s,refs,dead,middle,rest,end,more)),sym(kids_dead(dead,refs,u,rest,yes)))))


def ready_clear_visits(d:Deal,r:Ready[d])->List[Visit]:
    return clear_visits(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists)


def ready_clear_visit_kids(d:Deal,r:Ready[d])->Eq[visit_kids(ready_clear_visits(d,r)),owned_kids(d)]:
    return trans(clear_visits_kids(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists),
        kids_agree(lambda v:unmarked(d.g(v)),lambda v:doomed(d,v),d.owned,d.items,lambda v:lambda e:judged(d,v,e)))


def closing_visits(j:Job,u:Nat,slots:List[Slot],kids:List[Nat],closing:Closing[j,u,slots,kids])->List[Visit]:
    match slots,kids,closing:
        case Nil(),Nil(),ClosingNil():return Nil()
        case Cons(_,rest),_,ClosingBorrowed(_,_,more):return closing_visits(j,u,rest,kids,more)
        case Cons(_,rest),_,ClosingCut(_,_,_,_,more):return closing_visits(j,u,rest,kids,more)
        case Cons(_,rest),_,ClosingBlank(_,_,_,_,_,_,_,more):return closing_visits(j,u,rest,kids,more)
        case Cons(Field(At(b,o),_),rest),Cons(v,ks),ClosingClass(_,_,_,_,_,_,_,_,more):
            return Cons(BaseDebit(u,b,o,v),closing_visits(j,u,rest,ks,more))


def closing_visits_kids(j:Job,u:Nat,slots:List[Slot],kids:List[Nat],closing:Closing[j,u,slots,kids])->Eq[visit_kids(closing_visits(j,u,slots,kids,closing)),kids]:
    match slots,kids,closing:
        case Nil(),Nil(),ClosingNil():return Refl()
        case Cons(_,rest),_,ClosingBorrowed(_,_,more):return closing_visits_kids(j,u,rest,kids,more)
        case Cons(_,rest),_,ClosingCut(_,_,_,_,more):return closing_visits_kids(j,u,rest,kids,more)
        case Cons(_,rest),_,ClosingBlank(_,_,_,_,_,_,_,more):return closing_visits_kids(j,u,rest,kids,more)
        case Cons(Field(At(b,o),_),rest),Cons(v,ks),ClosingClass(_,_,_,_,_,_,_,_,more):return cong(lambda xs:Cons(v,xs),closing_visits_kids(j,u,rest,ks,more))


def base_visits(j:Job,g:Fn[Nat,Flags],off:Fn[Nat,Bool],i:Nat,items:List[Maybe[Nat]],final:Fn[Nat,Bool],plan:Plan[j,g,off,i,items,final])->List[Visit]:
    match items,plan:
        case Nil(),PlanEnd():return Nil()
        case Cons(Nothing(),rest),PlanBlank(_,more):return base_visits(j,g,off,suc(i),rest,final,more)
        case Cons(Nothing(),rest),PlanGone(_,_,_,_,_,_,more):return base_visits(j,g,off,suc(i),rest,final,more)
        case Cons(Just(u),rest),PlanLeft(_,_,_,more):return base_visits(j,g,off,suc(i),rest,final,more)
        case Cons(Just(u),rest),PlanFreed(_,_,_,_,closing,more):
            return append_visits(closing_visits(j,u,j.s.w.slots_of(At(u,0)),j.bases(u),closing),base_visits(j,g,joins(off,u),suc(i),rest,final,more))


def base_visits_kids(j:Job,g:Fn[Nat,Flags],off:Fn[Nat,Bool],i:Nat,items:List[Maybe[Nat]],final:Fn[Nat,Bool],
        plan:Plan[j,g,off,i,items,final])->Eq[visit_kids(base_visits(j,g,off,i,items,final,plan)),kids_of(j.freed,j.bases,items)]:
    match items,plan:
        case Nil(),PlanEnd():return Refl()
        case Cons(Nothing(),rest),PlanBlank(_,more):return base_visits_kids(j,g,off,suc(i),rest,final,more)
        case Cons(Nothing(),rest),PlanGone(_,_,_,_,_,_,more):return base_visits_kids(j,g,off,suc(i),rest,final,more)
        case Cons(Just(u),rest),PlanLeft(_,no,_,more):return trans(base_visits_kids(j,g,off,suc(i),rest,final,more),sym(kids_alive(j.freed,j.bases,u,rest,no)))
        case Cons(Just(u),rest),PlanFreed(_,yes,_,_,closing,more):
            a=closing_visits(j,u,j.s.w.slots_of(At(u,0)),j.bases(u),closing)
            b=base_visits(j,g,joins(off,u),suc(i),rest,final,more)
            return trans(visit_append_kids(a,b),trans(cong(lambda ks:joined(ks,visit_kids(b)),closing_visits_kids(j,u,j.s.w.slots_of(At(u,0)),j.bases(u),closing)),
                trans(cong(lambda ks:joined(j.bases(u),ks),base_visits_kids(j,g,joins(off,u),suc(i),rest,final,more)),sym(kids_dead(j.freed,j.bases,u,rest,yes)))))


def ready_base_visits(d:Deal,r:Ready[d])->List[Visit]:return base_visits(d.j,d.g,lambda _:False,0,d.items,d.final,r.plan)


def ready_base_visit_kids(d:Deal,r:Ready[d])->Eq[visit_kids(ready_base_visits(d,r)),base_kids(d)]:
    return base_visits_kids(d.j,d.g,lambda _:False,0,d.items,d.final,r.plan)


# Equality of target multiplicity alone is not equality of the physical
# source schedule. Any equality of two owned visit rows also equates the
# actual word addresses; base debit rows are a different constructor.
from pcc.proof.runtime import impossible
from pcc.proof.prelude import Empty


def visit_place(row:Visit)->Ptr:
    match row:
        case Other(place,_):return place
        case PlainOwned(b,o,_):return At(b,o)
        case OwnedDebit(b,o,_):return At(b,o)
        case BaseDebit(_,b,o,_):return At(b,o)


def same_owned_visit_place(b:Nat,o:Nat,c:Nat,p:Nat,v:Nat,same:Eq[OwnedDebit(b,o,v),OwnedDebit(c,p,v)])->Eq[At(b,o),At(c,p)]:
    return cong(visit_place,same)


def owner_is_not_base(b:Nat,o:Nat,v:Nat,u:Nat,same:Eq[OwnedDebit(b,o,v),BaseDebit(u,b,o,v)])->Empty:
    return impossible(same)
