"""The thread record list follows registration, departure and stop authority.

The current-thread record is inserted under the world lock after one
new live count is accounted, and removed under the same lock before its
live count is decremented. A fresh admission is barred during a stop;
a departure must run and cannot be the stopped-world owner. The world
protocol's existing Fair invariant rules out other running threads
once the owner has finished its stop wait.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,linear,suc,rewrite
from pcc.proof.prelude import List,Cons,Nil,Eq,Refl,And,Both,Inl,Inr,cong,sym,trans,absurd,monus
from pcc.proof.collector_refinement import look,branch,otherwise,true_is_false
from pcc.proof.collection import or_left,or_right
from pcc.proof.collector_verdict import or_other
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.world_stop import World,Fair,acts,waits,alive,registered,join,part,Away


def may_admit_new(w:World)->Bool:
    return not w.stop


def may_drop_record(w:World,t:Nat)->Bool:
    return acts(w.status(t)) and not(w.stop and t==w.owner)


def no_new_admission_stopped(w:World,stopped:Eq[w.stop,True])->Eq[may_admit_new(w),False]:
    return rewrite(stopped,Refl())


def and_false(l:Bool)->Eq[l and False,False]:
    match l:
        case True:return Refl()
        case False:return Refl()


def no_departure_stopped(w:World,fair:Fair[w],stopped:Eq[w.stop,True],
        owner_has_returned:Eq[waits(w.status(w.owner)),False],t:Nat)->Eq[may_drop_record(w,t),False]:
    match look(t==w.owner):
        case Inl(same):
            return rewrite(stopped,rewrite(same,and_false(acts(w.status(t)))))
        case Inr(other):
            alone=fair.alone(stopped)(owner_has_returned)(t)(other)
            return rewrite(alone,Refl())


def count(rows:List[Nat])->Nat:
    match rows:
        case Nil():return 0
        case Cons(_,rest):return suc(count(rest))


def member(rows:List[Nat],q:Nat)->Bool:
    match rows:
        case Nil():return False
        case Cons(head,rest):return q==head or member(rest,q)


def drop(rows:List[Nat],q:Nat)->List[Nat]:
    match rows:
        case Nil():return Nil()
        case Cons(head,rest):
            return rest if q==head else Cons(head,drop(rest,q))


def unique(rows:List[Nat])->Type:
    match rows:
        case Nil():return Eq[True,True]
        case Cons(head,rest):return And[Eq[member(rest,head),False],unique(rest)]


def remove_one(rows:List[Nat],q:Nat,found:Eq[member(rows,q),True])->Eq[
        count(rows),suc(count(drop(rows,q)))]:
    match rows:
        case Nil():return absurd(true_is_false(False,found,Refl()))
        case Cons(head,rest):
            match look(q==head):
                case Inl(same):
                    return rewrite(same,Refl())
                case Inr(other):
                    more=or_other(q==head,member(rest,q),found,other)
                    return rewrite(other,cong(lambda n:suc(n),remove_one(rest,q,more)))


def join_count(w:World,rows:List[Nat],exact:Eq[count(rows),w.live])->Eq[
        count(Cons(w.next,rows)),join(w).live]:
    return cong(lambda n:suc(n),exact)


def part_count(w:World,rows:List[Nat],t:Nat,exact:Eq[count(rows),w.live],found:Eq[member(rows,t),True])->Eq[
        count(drop(rows,t)),part(w,t).live]:
    return sym(cong(lambda n:monus(n,1),trans(sym(exact),remove_one(rows,t,found))))


def join_members(w:World,rows:List[Nat],q:Nat,exact:Eq[member(rows,q),0<registered(w)(q)])->Eq[
        member(Cons(w.next,rows),q),0<registered(join(w))(q)]:
    match look(q==w.next):
        case Inl(same):return rewrite(same,Refl())
        case Inr(other):return rewrite(other,exact)


def fresh_id_absent(w:World,rows:List[Nat],fair:Fair[w],
        exact:Eq[member(rows,w.next),0<registered(w)(w.next)])->Eq[member(rows,w.next),False]:
    fresh=fair.fresh(w.next)(linear())
    return trans(exact,cong(lambda st:0<alive(st),fresh))


def join_unique(w:World,rows:List[Nat],fair:Fair[w],once:unique(rows),
        exact:Eq[member(rows,w.next),0<registered(w)(w.next)])->unique(Cons(w.next,rows)):
    return Both(fresh_id_absent(w,rows,fair,exact),once)


def drop_other(rows:List[Nat],t:Nat,q:Nat,no:Eq[q==t,False])->Eq[
        member(drop(rows,t),q),member(rows,q)]:
    match rows:
        case Nil():return Refl()
        case Cons(head,rest):
            match look(t==head):
                case Inl(same):
                    head_no=trans(cong(lambda x:q==x,sym(nat_eq_true(t,head,same))),no)
                    return rewrite(same,rewrite(head_no,Refl()))
                case Inr(other):
                    return rewrite(other,cong(lambda b:q==head or b,drop_other(rest,t,q,no)))


def drop_removed(rows:List[Nat],t:Nat,once:unique(rows))->Eq[member(drop(rows,t),t),False]:
    match rows:
        case Nil():return Refl()
        case Cons(head,rest):
            match look(t==head):
                case Inl(same):
                    absence=trans(cong(lambda x:member(rest,x),nat_eq_true(t,head,same)),once.left)
                    return rewrite(same,absence)
                case Inr(other):
                    same_list:Eq[drop(rows,t),Cons(head,drop(rest,t))]=otherwise(other,Refl())
                    return trans(cong(lambda xs:member(xs,t),same_list),
                        trans(cong(lambda b:t==head or b,drop_removed(rest,t,once.right)),
                            cong(lambda b:b or False,other)))


def reverse_unequal(t:Nat,h:Nat,no:Eq[t==h,False])->Eq[h==t,False]:
    match look(h==t):
        case Inl(yes):
            return absurd(true_is_false(t==h,trans(cong(lambda x:x==h,sym(nat_eq_true(h,t,yes))),nat_eq_refl(h)),no))
        case Inr(other):return other


def drop_unique(rows:List[Nat],t:Nat,once:unique(rows))->unique(drop(rows,t)):
    match rows:
        case Nil():return Refl()
        case Cons(head,rest):
            match look(t==head):
                case Inl(same):return rewrite(same,once.right)
                case Inr(other):
                    return rewrite(other,Both(trans(drop_other(rest,t,head,reverse_unequal(t,head,other)),once.left),
                        drop_unique(rest,t,once.right)))


def part_members(w:World,rows:List[Nat],t:Nat,q:Nat,once:unique(rows),
        exact:Eq[member(rows,q),0<registered(w)(q)])->Eq[
        member(drop(rows,t),q),0<registered(part(w,t))(q)]:
    match look(q==t):
        case Inl(same):
            absent=trans(cong(lambda x:member(drop(rows,t),x),nat_eq_true(q,t,same)),drop_removed(rows,t,once))
            return rewrite(same,absent)
        case Inr(other):return rewrite(other,trans(drop_other(rows,t,q,other),exact))


from dataclasses import dataclass
from pcc.proof.runtime import Data


class Roster[w:World](Data):pass
@dataclass(frozen=True)
class ExactRecords[w:World](Roster[w]):
    ids:List[Nat]
    live:Eq[count(ids),w.live]
    members:Pi[Nat,lambda q:Eq[member(ids,q),0<registered(w)(q)]]
    once:unique(ids)


def initial_roster(w:World,empty_count:Eq[w.live,0],no_thread:Pi[Nat,lambda q:Eq[w.status(q),Away()]])->Roster[w]:
    return ExactRecords(Nil(),sym(empty_count),
        lambda q:sym(cong(lambda s:0<alive(s),no_thread(q))),Refl())


def joined_roster(w:World,fair:Fair[w],prior:Roster[w])->Roster[join(w)]:
    return ExactRecords(Cons(w.next,prior.ids),join_count(w,prior.ids,prior.live),
        lambda q:join_members(w,prior.ids,q,prior.members(q)),
        join_unique(w,prior.ids,fair,prior.once,prior.members(w.next)))


def departed_roster(w:World,t:Nat,prior:Roster[w],live:Eq[0<registered(w)(t),True])->Roster[part(w,t)]:
    found=trans(prior.members(t),live)
    return ExactRecords(drop(prior.ids,t),part_count(w,prior.ids,t,prior.live,found),
        lambda q:part_members(w,prior.ids,t,q,prior.once,prior.members(q)),
        drop_unique(prior.ids,t,prior.once))


from pcc.proof.world_stop import fork


def unchanged_roster(w:World,v:World,prior:Roster[w],same_live:Eq[w.live,v.live],
        same_members:Pi[Nat,lambda q:Eq[0<registered(w)(q),0<registered(v)(q)]] )->Roster[v]:
    return ExactRecords(prior.ids,trans(prior.live,same_live),
        lambda q:trans(prior.members(q),same_members(q)),prior.once)


def fork_member(w:World,q:Nat)->Eq[member(Cons(w.owner,Nil()),q),0<registered(fork(w))(q)]:
    match look(q==w.owner):
        case Inl(same):return rewrite(same,Refl())
        case Inr(no):return rewrite(no,Refl())


def child_roster(w:World)->Roster[fork(w)]:
    return ExactRecords(Cons(w.owner,Nil()),Refl(),lambda q:fork_member(w,q),Both(Refl(),Refl()))
