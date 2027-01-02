"""A real class-slot row obtains its base membership from the Ready plan.

The actual typed instance deallocator reloads the byte-16 class after
previous releases. At a physical cut carrying the exact field frame,
the role-2 class target comes from the same ClosingClass witness that
the actual forced-disposal plan uses, not an independently supplied
Member or a guessed live set. The Ready Spares theorem excludes forced
disposal of this base and yields QueueLive for its deferred row.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,suc,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Nothing,And,Both,Inl,Inr,trans,sym,subst,cong
from pcc.proof.memory import Memory,At,Field,Slot,Flags,Link
from pcc.proof.collection import Member,First,Later
from pcc.proof.collector_plan import Job,Plan,PlanEnd,PlanBlank,PlanGone,PlanLeft,PlanFreed,Closing,ClosingNil,ClosingBorrowed,ClosingCut,ClosingBlank,ClosingClass
from pcc.proof.collector_yard import joins
from pcc.proof.collector_dispose import Deal,Ready
from pcc.proof.gc_disposal_pre_release_model import pre_release_model
from pcc.proof.gc_private_tail_hold_transfer import privateized
from pcc.proof.gc_deferred_owner_heap_overlay import QueueLive
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,owner_rows
from pcc.proof.collector_clear import refs_to
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true


def plan_closing(j:Job,g:Fn[Nat,Flags],off:Fn[Nat,Bool],i:Nat,items:List[Maybe[Nat]],final:Fn[Nat,Bool],
        plan:Plan[j,g,off,i,items,final],u:Nat,here:Member[Just(u),items],gone:Eq[j.freed(u),True])->Closing[
            j,u,j.s.w.slots_of(At(u,0)),j.bases(u)]:
    match items,plan,here:
        case Cons(Nothing(),rest),PlanBlank(_,more),Later(tail):
            return plan_closing(j,g,off,suc(i),rest,final,more,u,tail,gone)
        case Cons(Nothing(),rest),PlanGone(_,_,_,_,_,_,more),Later(tail):
            return plan_closing(j,g,off,suc(i),rest,final,more,u,tail,gone)
        case Cons(Just(v),rest),PlanLeft(_,stays,_,more),First():
            clash:Eq[False,True]=trans(sym(stays),gone)
            return impossible(clash)
        case Cons(Just(v),rest),PlanLeft(_,_,_,more),Later(tail):
            return plan_closing(j,g,off,suc(i),rest,final,more,u,tail,gone)
        case Cons(Just(v),rest),PlanFreed(_,_,_,_,closing,more),First():
            return closing
        case Cons(Just(v),rest),PlanFreed(_,_,_,_,_,more),Later(tail):
            return plan_closing(j,g,joins(off,v),suc(i),rest,final,more,u,tail,gone)


def class_base_from_closing(j:Job,u:Nat,v:Nat,slots:List[Slot],kids:List[Nat],
        closing:Closing[j,u,Cons(Field(At(u,16),nonneg(2)),slots),kids],
        word:Eq[j.s.base.heap(u)(16),Link(At(v,0))])->And[Member[v,kids],Eq[j.s.thing(v),True]]:
    match closing:
        case ClosingBorrowed(_,base,_):return impossible(base)
        case ClosingCut(owned,_,_,_,_):return impossible(owned)
        case ClosingBlank(q,_,_,_,_,prior,plain,_):
            match trans(sym(prior),word):
                case Refl():return impossible(plain)
        case ClosingClass(_,_,_,_,_,prior,thing,_,_):
            match trans(sym(prior),word):
                case Refl():return Both(First(),thing)


def observed_class_member(d:Deal,ready:Ready[d],m:Memory,u:Nat,v:Nat,rest:List[Slot],
        row:Member[Just(u),d.items],gone:Eq[d.j.freed(u),True],
        slots:Eq[d.j.s.w.slots_of(At(u,0)),Cons(Field(At(u,16),nonneg(2)),rest)],
        word:Eq[m.heap(u)(16),Link(At(v,0))],frame:Eq[m.heap(u)(16),d.j.s.base.heap(u)(16)])->And[
            Member[v,d.j.bases(u)],Eq[d.j.s.thing(v),True]]:
    closing=plan_closing(d.j,d.g,lambda _:False,0,d.items,d.final,ready.plan,u,row,gone)
    exact=subst(lambda observed:Closing[d.j,u,observed,d.j.bases(u)],slots,closing)
    return class_base_from_closing(d.j,u,v,rest,d.j.bases(u),exact,trans(sym(frame),word))


def base_target_survives(d:Deal,ready:Ready[d],u:Nat,v:Nat,member:Member[v,d.j.bases(u)],
        thing:Eq[d.j.s.thing(v),True],same:Eq[d.live(v),d.j.s.thing(v)])->Eq[privateized(pre_release_model(d)).live(v),True]:
    return rewrite(ready.spares(u)(v)(member),trans(same,thing))


class SourceBaseRows[d:Deal,rows:List[QueueRow]](Data):pass


@dataclass(frozen=True)
class NoBaseRows[d:Deal](SourceBaseRows[d,Nil()]):pass


@dataclass(frozen=True)
class BaseRow[d:Deal,cell:Nat,v:Nat,rest:List[QueueRow]](SourceBaseRows[d,Cons(Row(cell,v),rest)]):
    instance:Nat
    member:Member[v,d.j.bases(instance)]
    thing:Eq[d.j.s.thing(v),True]
    tail:SourceBaseRows[d,rest]


def observed_base_row(d:Deal,ready:Ready[d],m:Memory,u:Nat,v:Nat,rest:List[Slot],cell:Nat,late:List[QueueRow],
        row:Member[Just(u),d.items],gone:Eq[d.j.freed(u),True],
        slots:Eq[d.j.s.w.slots_of(At(u,0)),Cons(Field(At(u,16),nonneg(2)),rest)],
        word:Eq[m.heap(u)(16),Link(At(v,0))],frame:Eq[m.heap(u)(16),d.j.s.base.heap(u)(16)],
        tail:SourceBaseRows[d,late])->SourceBaseRows[d,Cons(Row(cell,v),late)]:
    observed=observed_class_member(d,ready,m,u,v,rest,row,gone,slots,word,frame)
    return BaseRow(u,observed.left,observed.right,tail)


def base_row_live(d:Deal,ready:Ready[d],rows:List[QueueRow],history:SourceBaseRows[d,rows],
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]],q:Nat,present:Eq[1<=refs_to(q,owner_rows(rows)),True])->Eq[
            privateized(pre_release_model(d)).live(q),True]:
    match rows,history:
        case Nil(),NoBaseRows():return impossible(present)
        case Cons(Row(c,v),rest),BaseRow(owner,member,thing,tail):
            match look(q==v):
                case Inl(yes):
                    match nat_eq_true(q,v,yes):
                        case Refl():return base_target_survives(d,ready,owner,v,member,thing,same(v))
                case Inr(other):
                    before:Eq[refs_to(q,owner_rows(Cons(Row(c,v),rest))),refs_to(q,owner_rows(rest))]=rewrite(other,Refl())
                    return base_row_live(d,ready,rest,tail,same,q,trans(sym(cong(lambda n:1<=n,before)),present))


def late_base_rows_live(d:Deal,ready:Ready[d],rows:List[QueueRow],history:SourceBaseRows[d,rows],
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]])->QueueLive(privateized(pre_release_model(d)),owner_rows(rows)):
    return lambda q:lambda present:base_row_live(d,ready,rows,history,same,q,present)
