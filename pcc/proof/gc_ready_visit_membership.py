"""Actual Ready visit rows carry their physical slot membership.

The checked Ready Cuts/Lists and Plan/Closing inventories enumerate the
actual layout visit schedule. A physical counted row cannot pick a
different logical owner just because an external backing block was
visited. Derive the exact Field membership and original physical word
from the same dependent traversal witnesses and source-owner groups.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,suc,nonneg,impossible
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Nothing,And,Both,Inl,Inr,Or,subst,sym
from pcc.proof.memory import At,Ptr,Slot,Field,Flags,Link
from pcc.proof.collection import Member,First,Later
from pcc.proof.integer import int_eq_true
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_clear import Cuts,CutEnd,CutOther,CutPlain,CutChild,plus,Lists,ListsEnd,ListsNothing,ListsAlive,ListsDead
from pcc.proof.collector_plan import Job,Closing,ClosingNil,ClosingBorrowed,ClosingCut,ClosingBlank,ClosingClass,Plan,PlanEnd,PlanBlank,PlanGone,PlanLeft,PlanFreed
from pcc.proof.collector_yard import joins
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_dispose import Deal,Ready,nothing
from pcc.proof.gc_ready_stopped_visit_inventory import Visit,Other,PlainOwned,OwnedDebit,BaseDebit,append_visits,cut_visits,closing_visits,base_visits,ready_base_visits
from pcc.proof.gc_ready_stopped_owner_groups import VisitGroup,OwnedGroup,owner_groups,ready_owner_groups


def visit_field(row:Visit)->Slot:
    match row:
        case Other(place,role):return Field(place,role)
        case PlainOwned(b,o,_):return Field(At(b,o),nonneg(1))
        case OwnedDebit(b,o,_):return Field(At(b,o),nonneg(1))
        case BaseDebit(_,b,o,_):return Field(At(b,o),nonneg(2))


def cut_visit_member(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],kids:List[Nat],end:Fn[Nat,Nat,Bool],cut:Cuts[s,done,slots,kids,end],
        row:Visit,here:Member[row,cut_visits(s,done,slots,kids,end,cut)])->Member[visit_field(row),slots]:
    match slots,kids,cut,here:
        case Nil(),Nil(),CutEnd(),_:return impossible(here)
        case Cons(Field(place,role),rest),_,CutOther(_,more),First():return First()
        case Cons(Field(place,role),rest),_,CutOther(_,more),Later(tail):return Later(cut_visit_member(s,done,rest,kids,end,more,row,tail))
        case Cons(Field(At(b,o),role),rest),_,CutPlain(_,owned,_,_,_,_,more),First():
            match int_eq_true(role,nonneg(1),owned):
                case Refl():return First()
        case Cons(Field(At(b,o),role),rest),_,CutPlain(_,_,_,_,_,_,more),Later(tail):
            return Later(cut_visit_member(s,plus(done,b,o),rest,kids,end,more,row,tail))
        case Cons(Field(At(b,o),role),rest),Cons(v,ks),CutChild(owned,_,_,_,_,more),First():
            match int_eq_true(role,nonneg(1),owned):
                case Refl():return First()
        case Cons(Field(At(b,o),role),rest),Cons(v,ks),CutChild(_,_,_,_,_,more),Later(tail):
            return Later(cut_visit_member(s,plus(done,b,o),rest,ks,end,more,row,tail))


def cut_visit_child_word(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],kids:List[Nat],end:Fn[Nat,Nat,Bool],cut:Cuts[s,done,slots,kids,end],
        b:Nat,o:Nat,v:Nat,here:Member[OwnedDebit(b,o,v),cut_visits(s,done,slots,kids,end,cut)])->Eq[s.base.heap(b)(o),Link(At(v,0))]:
    match slots,kids,cut,here:
        case Nil(),Nil(),CutEnd(),_:return impossible(here)
        case Cons(_,rest),_,CutOther(_,more),Later(tail):return cut_visit_child_word(s,done,rest,kids,end,more,b,o,v,tail)
        case Cons(Field(At(q,p),_),rest),_,CutPlain(_,_,_,_,_,_,more),Later(tail):return cut_visit_child_word(s,plus(done,q,p),rest,kids,end,more,b,o,v,tail)
        case Cons(Field(At(q,p),_),rest),Cons(child,ks),CutChild(_,_,_,word,_,more),First():return word
        case Cons(Field(At(q,p),_),rest),Cons(child,ks),CutChild(_,_,_,_,_,more),Later(tail):return cut_visit_child_word(s,plus(done,q,p),rest,ks,end,more,b,o,v,tail)


def cut_visit_plain_word(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],kids:List[Nat],end:Fn[Nat,Nat,Bool],cut:Cuts[s,done,slots,kids,end],
        b:Nat,o:Nat,q:Ptr,here:Member[PlainOwned(b,o,q),cut_visits(s,done,slots,kids,end,cut)])->Eq[s.base.heap(b)(o),Link(q)]:
    match slots,kids,cut,here:
        case Nil(),Nil(),CutEnd(),_:return impossible(here)
        case Cons(_,rest),_,CutOther(_,more),Later(tail):return cut_visit_plain_word(s,done,rest,kids,end,more,b,o,q,tail)
        case Cons(Field(At(x,p),_),rest),_,CutPlain(value,_,_,_,word,_,more),First():return word
        case Cons(Field(At(x,p),_),rest),_,CutPlain(_,_,_,_,_,_,more),Later(tail):return cut_visit_plain_word(s,plus(done,x,p),rest,kids,end,more,b,o,q,tail)
        case Cons(Field(At(x,p),_),rest),Cons(_,ks),CutChild(_,_,_,_,_,more),Later(tail):return cut_visit_plain_word(s,plus(done,x,p),rest,ks,end,more,b,o,q,tail)


def group_fields(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end],u:Nat,visits:List[Visit],group:Member[OwnedGroup(u,visits),owner_groups(s,refs,dead,done,items,end,rows)],
        row:Visit,here:Member[row,visits])->Member[visit_field(row),s.w.slots_of(At(u,0))]:
    match items,rows,group:
        case Nil(),ListsEnd(),_:return impossible(group)
        case Cons(Nothing(),rest),ListsNothing(more),_:return group_fields(s,refs,dead,done,rest,end,more,u,visits,group,row,here)
        case Cons(Just(owner),rest),ListsAlive(_,more),_:return group_fields(s,refs,dead,done,rest,end,more,u,visits,group,row,here)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),First():return cut_visit_member(s,done,s.w.slots_of(At(owner,0)),refs(owner),middle,cuts,row,here)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),Later(tail):return group_fields(s,refs,dead,middle,rest,end,more,u,visits,tail,row,here)


def group_child_word(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end],u:Nat,visits:List[Visit],group:Member[OwnedGroup(u,visits),owner_groups(s,refs,dead,done,items,end,rows)],
        b:Nat,o:Nat,v:Nat,here:Member[OwnedDebit(b,o,v),visits])->Eq[s.base.heap(b)(o),Link(At(v,0))]:
    match items,rows,group:
        case Nil(),ListsEnd(),_:return impossible(group)
        case Cons(Nothing(),rest),ListsNothing(more),_:return group_child_word(s,refs,dead,done,rest,end,more,u,visits,group,b,o,v,here)
        case Cons(Just(owner),rest),ListsAlive(_,more),_:return group_child_word(s,refs,dead,done,rest,end,more,u,visits,group,b,o,v,here)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),First():return cut_visit_child_word(s,done,s.w.slots_of(At(owner,0)),refs(owner),middle,cuts,b,o,v,here)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),Later(tail):return group_child_word(s,refs,dead,middle,rest,end,more,u,visits,tail,b,o,v,here)


def actual_ready_owned_visit(d:Deal,r:Ready[d],u:Nat,visits:List[Visit],group:Member[OwnedGroup(u,visits),ready_owner_groups(d,r)],
        b:Nat,o:Nat,v:Nat,here:Member[OwnedDebit(b,o,v),visits])->And[Member[Field(At(b,o),nonneg(1)),d.j.s.w.slots_of(At(u,0))],Eq[d.j.s.base.heap(b)(o),Link(At(v,0))]]:
    return Both(group_fields(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists,u,visits,group,OwnedDebit(b,o,v),here),
        group_child_word(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists,u,visits,group,b,o,v,here))


def visit_join_side(a:List[Visit],b:List[Visit],row:Visit,here:Member[row,append_visits(a,b)])->Or[Member[row,a],Member[row,b]]:
    match a,here:
        case Nil(),_:return Inr(here)
        case Cons(x,rest),First():return Inl(First())
        case Cons(x,rest),Later(tail):
            match visit_join_side(rest,b,row,tail):
                case Inl(there):return Inl(Later(there))
                case Inr(there):return Inr(there)


def closing_base_slot(j:Job,u:Nat,slots:List[Slot],kids:List[Nat],closing:Closing[j,u,slots,kids],
        source:Nat,b:Nat,o:Nat,v:Nat,here:Member[BaseDebit(source,b,o,v),closing_visits(j,u,slots,kids,closing)])->And[
            Eq[source,u],And[Member[Field(At(b,o),nonneg(2)),slots],Eq[j.s.base.heap(b)(o),Link(At(v,0))]]]:
    match slots,kids,closing,here:
        case Nil(),Nil(),ClosingNil(),_:return impossible(here)
        case Cons(_,rest),_,ClosingBorrowed(_,_,more),_:
            exact=closing_base_slot(j,u,rest,kids,more,source,b,o,v,here)
            return Both(exact.left,Both(Later(exact.right.left),exact.right.right))
        case Cons(_,rest),_,ClosingCut(_,_,_,_,more),_:
            exact=closing_base_slot(j,u,rest,kids,more,source,b,o,v,here)
            return Both(exact.left,Both(Later(exact.right.left),exact.right.right))
        case Cons(_,rest),_,ClosingBlank(_,_,_,_,_,_,_,more),_:
            exact=closing_base_slot(j,u,rest,kids,more,source,b,o,v,here)
            return Both(exact.left,Both(Later(exact.right.left),exact.right.right))
        case Cons(Field(At(q,p),role),rest),Cons(child,ks),ClosingClass(_,base,_,_,_,word,_,_,more),First():
            match int_eq_true(role,nonneg(2),base):
                case Refl():return Both(Refl(),Both(First(),word))
        case Cons(Field(At(q,p),role),rest),Cons(child,ks),ClosingClass(_,_,_,_,_,_,_,_,more),Later(tail):
            exact=closing_base_slot(j,u,rest,ks,more,source,b,o,v,tail)
            return Both(exact.left,Both(Later(exact.right.left),exact.right.right))


def base_plan_member(j:Job,g:Fn[Nat,Flags],off:Fn[Nat,Bool],i:Nat,items:List[Maybe[Nat]],final:Fn[Nat,Bool],plan:Plan[j,g,off,i,items,final],
        u:Nat,b:Nat,o:Nat,v:Nat,here:Member[BaseDebit(u,b,o,v),base_visits(j,g,off,i,items,final,plan)])->And[
            Member[Just(u),items],And[Eq[j.freed(u),True],And[Member[Field(At(b,o),nonneg(2)),j.s.w.slots_of(At(u,0))],
                Eq[j.s.base.heap(b)(o),Link(At(v,0))]]]]:
    match items,plan,here:
        case Nil(),PlanEnd(),_:return impossible(here)
        case Cons(Nothing(),rest),PlanBlank(_,more),_:
            exact=base_plan_member(j,g,off,suc(i),rest,final,more,u,b,o,v,here)
            return Both(Later(exact.left),exact.right)
        case Cons(Nothing(),rest),PlanGone(_,_,_,_,_,_,more),_:
            exact=base_plan_member(j,g,off,suc(i),rest,final,more,u,b,o,v,here)
            return Both(Later(exact.left),exact.right)
        case Cons(Just(owner),rest),PlanLeft(_,_,_,more),_:
            exact=base_plan_member(j,g,off,suc(i),rest,final,more,u,b,o,v,here)
            return Both(Later(exact.left),exact.right)
        case Cons(Just(owner),rest),PlanFreed(_,gone,_,_,closing,more),_:
            a=closing_visits(j,owner,j.s.w.slots_of(At(owner,0)),j.bases(owner),closing)
            tail=base_visits(j,g,joins(off,owner),suc(i),rest,final,more)
            match visit_join_side(a,tail,BaseDebit(u,b,o,v),here):
                case Inl(first):
                    exact=closing_base_slot(j,owner,j.s.w.slots_of(At(owner,0)),j.bases(owner),closing,u,b,o,v,first)
                    match exact.left:
                        case Refl():return Both(First(),Both(gone,exact.right))
                case Inr(later):
                    exact=base_plan_member(j,g,joins(off,owner),suc(i),rest,final,more,u,b,o,v,later)
                    return Both(Later(exact.left),exact.right)


def actual_ready_base_visit(d:Deal,r:Ready[d],u:Nat,b:Nat,o:Nat,v:Nat,here:Member[BaseDebit(u,b,o,v),ready_base_visits(d,r)])->And[
        Member[Just(u),d.items],And[Eq[d.j.freed(u),True],And[Member[Field(At(b,o),nonneg(2)),d.j.s.w.slots_of(At(u,0))],
            Eq[d.j.s.base.heap(b)(o),Link(At(v,0))]]]]:
    return base_plan_member(d.j,d.g,lambda _:False,0,d.items,d.final,r.plan,u,b,o,v,here)


def group_plain_word(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end],u:Nat,visits:List[Visit],group:Member[OwnedGroup(u,visits),owner_groups(s,refs,dead,done,items,end,rows)],
        b:Nat,o:Nat,q:Ptr,here:Member[PlainOwned(b,o,q),visits])->Eq[s.base.heap(b)(o),Link(q)]:
    match items,rows,group:
        case Nil(),ListsEnd(),_:return impossible(group)
        case Cons(Nothing(),rest),ListsNothing(more),_:return group_plain_word(s,refs,dead,done,rest,end,more,u,visits,group,b,o,q,here)
        case Cons(Just(owner),rest),ListsAlive(_,more),_:return group_plain_word(s,refs,dead,done,rest,end,more,u,visits,group,b,o,q,here)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),First():return cut_visit_plain_word(s,done,s.w.slots_of(At(owner,0)),refs(owner),middle,cuts,b,o,q,here)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),Later(tail):return group_plain_word(s,refs,dead,middle,rest,end,more,u,visits,tail,b,o,q,here)


def actual_ready_plain_visit(d:Deal,r:Ready[d],u:Nat,visits:List[Visit],group:Member[OwnedGroup(u,visits),ready_owner_groups(d,r)],
        b:Nat,o:Nat,q:Ptr,here:Member[PlainOwned(b,o,q),visits])->And[
            Member[Field(At(b,o),nonneg(1)),d.j.s.w.slots_of(At(u,0))],Eq[d.j.s.base.heap(b)(o),Link(q)]]:
    return Both(group_fields(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists,u,visits,group,PlainOwned(b,o,q),here),
        group_plain_word(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists,u,visits,group,b,o,q,here))


def group_owner(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end],u:Nat,visits:List[Visit],group:Member[OwnedGroup(u,visits),owner_groups(s,refs,dead,done,items,end,rows)])->And[
            Member[Just(u),items],Eq[dead(u),True]]:
    match items,rows,group:
        case Nil(),ListsEnd(),_:return impossible(group)
        case Cons(Nothing(),rest),ListsNothing(more),_:
            exact=group_owner(s,refs,dead,done,rest,end,more,u,visits,group)
            return Both(Later(exact.left),exact.right)
        case Cons(Just(owner),rest),ListsAlive(_,more),_:
            exact=group_owner(s,refs,dead,done,rest,end,more,u,visits,group)
            return Both(Later(exact.left),exact.right)
        case Cons(Just(owner),rest),ListsDead(yes,middle,cuts,more),First():return Both(First(),yes)
        case Cons(Just(owner),rest),ListsDead(_,middle,cuts,more),Later(tail):
            exact=group_owner(s,refs,dead,middle,rest,end,more,u,visits,tail)
            return Both(Later(exact.left),exact.right)


from pcc.proof.collector_dispose import doomed,judged,first_listed,later_listed
from pcc.proof.collector_verdict import listed
from pcc.proof.prelude import trans


def listed_from_member(u:Nat,items:List[Maybe[Nat]],here:Member[Just(u),items])->Eq[listed(u,items),True]:
    match items,here:
        case Cons(Nothing(),rest),Later(tail):return listed_from_member(u,rest,tail)
        case Cons(Just(owner),rest),First():return first_listed(u,rest)
        case Cons(Just(owner),rest),Later(tail):return later_listed(u,owner,rest,listed_from_member(u,rest,tail))


def actual_ready_group_owner(d:Deal,r:Ready[d],u:Nat,visits:List[Visit],group:Member[OwnedGroup(u,visits),ready_owner_groups(d,r)])->And[
        Member[Just(u),d.items],Eq[doomed(d,u),True]]:
    exact=group_owner(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists,u,visits,group)
    return Both(exact.left,trans(sym(judged(d,u,listed_from_member(u,d.items,exact.left))),exact.right))
