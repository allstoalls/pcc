"""The actual Ready ownership budget includes the unspent external owners.

The existing clear/free budget accounts for remaining owned and base
edges and the separate collector hold. Keep the ordinary-owner term
rather than weakening the inequality. Already-queued early owners and
dropped holds belong to that term; the stopped clear/free debits must
never consume them. This reserve is transported across the exact source
debit inventory, before privateizing the collector hold.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,linear,rewrite,impossible,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Maybe,Inl,Inr,trans,sym,cong,monus,subst
from pcc.proof.collection import Edge,Exact,inside,into,outside,split_into
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collector_clear import refs_to,drop,kids_of,live_counts,spends,spends_live,spends_dead,dead_counts
from pcc.proof.collector_budget import one_hold,rest_pays
from pcc.proof.collector_dispose import Deal,Ready,doomed,chosen,before,exact_of,once_less,twice_less
from pcc.proof.collector_settle import Split,cleared_graph,freed_graph,inside_fewer,left_with
from pcc.proof.collector_verdict import graph,listed
from pcc.proof.collector_yard import every
from pcc.proof.collector_batch import at
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl


def reserved_adds_up(c:Nat,o:Nat,h:Bool,n:Nat,a:Nat,r1:Nat,r2:Nat,x:Nat,i:Nat,
        exact:Eq[c,counted(o,n,h)],first:Eq[n,a+r1],second:Eq[a,x+i],same:Eq[i,r2])->Eq[
            ((o+one_hold(h))+r2)+r1<=c,True]:
    match h:
        case True:return linear(exact,first,second,same)
        case False:return linear(exact,first,second,same)


def everything_reserved(owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],dead:Fn[Nat,Bool],freed:Fn[Nat,Bool],refs:Fn[Nat,List[Nat]],
        owned:Fn[Nat,List[Nat]],bases:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],others:List[Edge],
        exact:Exact(graph(refs,items,others),owners,counts,lambda v:listed(v,items)),split:Split(refs,owned,bases),
        less:Pi[Nat,lambda u:Fn[Eq[freed(u),True],Eq[dead(u),True]]],
        chosen:Pi[Nat,lambda u:Fn[Eq[dead(u),True],Eq[listed(u,items),True]]],
        none:Pi[Nat,lambda v:Eq[inside(lambda u:listed(u,items),others,v),0]],v:Nat)->Eq[
            ((owners(v)+one_hold(listed(v,items)))+refs_to(v,kids_of(freed,bases,items)))+refs_to(v,kids_of(dead,owned,items))<=counts(v),True]:
    return reserved_adds_up(counts(v),owners(v),listed(v,items),into(graph(refs,items,others),v),
        into(graph(lambda u:left_with(dead,bases,refs,u),items,others),v),refs_to(v,kids_of(dead,owned,items)),
        refs_to(v,kids_of(freed,bases,items)),outside(freed,graph(lambda u:left_with(dead,bases,refs,u),items,others),v),
        inside(freed,graph(lambda u:left_with(dead,bases,refs,u),items,others),v),exact(v),
        cleared_graph(dead,refs,owned,bases,items,others,split,v),
        split_into(freed,graph(lambda u:left_with(dead,bases,refs,u),items,others),v),
        freed_graph(dead,freed,refs,bases,items,others,less,v,inside_fewer(freed,lambda u:listed(u,items),others,v,
            lambda u:lambda gone:chosen(u)(less(u)(gone)),none(v))))


def reserve(d:Deal,v:Nat)->Nat:
    return d.owners(v)+one_hold(listed(v,d.items))


def owned_kids(d:Deal)->List[Nat]:
    return kids_of(lambda v:doomed(d,v),d.owned,d.items)


def base_kids(d:Deal)->List[Nat]:
    return kids_of(d.j.freed,d.j.bases,d.items)


def clear_reserve(d:Deal,v:Nat)->Nat:
    return reserve(d,v)+refs_to(v,base_kids(d))


def ReservePays(skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],kids:List[Nat])->Type:
    return Pi[Nat,lambda v:Fn[Eq[skip(v),False],Eq[reserved(v)+refs_to(v,kids)<=f(v),True]]]


def ready_clear_reserved(d:Deal,r:Ready[d])->ReservePays(d.j.freed,lambda v:clear_reserve(d,v),d.counts,owned_kids(d)):
    return lambda v:lambda _:everything_reserved(d.owners,d.counts,lambda q:doomed(d,q),d.j.freed,d.refs,d.owned,d.j.bases,
        d.items,d.others,exact_of(before(d),r.good),r.split,r.less,lambda q:lambda yes:chosen(d,q,yes),r.none,v)


def ready_base_reserved_at(d:Deal,r:Ready[d],q:Nat)->Eq[reserve(d,q)+refs_to(q,base_kids(d))<=once_less(d)(q),True]:
    budget=everything_reserved(d.owners,d.counts,lambda v:doomed(d,v),d.j.freed,d.refs,d.owned,d.j.bases,
        d.items,d.others,exact_of(before(d),r.good),r.split,r.less,lambda v:lambda yes:chosen(d,v,yes),r.none,q)
    match look(d.j.freed(q)):
        case Inl(gone):
            count=dead_counts(d.j.freed,d.counts,owned_kids(d),q,gone)
            return trans(cong(lambda n:reserve(d,q)+refs_to(q,base_kids(d))<=n,count),linear(budget))
        case Inr(stays):
            count=live_counts(d.j.freed,d.counts,owned_kids(d),q,stays)
            return trans(cong(lambda n:reserve(d,q)+refs_to(q,base_kids(d))<=n,count),
                rest_pays(d.counts(q),refs_to(q,owned_kids(d)),clear_reserve(d,q),budget))


def ready_base_reserved(d:Deal,r:Ready[d])->ReservePays(every,lambda v:reserve(d,v),once_less(d),base_kids(d)):
    return lambda q:lambda _:ready_base_reserved_at(d,r,q)


def head_paid(skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),live:Eq[skip(v),False])->Eq[reserved(v)+refs_to(v,kids)+1<=f(v),True]:
    head_count:Eq[refs_to(v,Cons(v,kids)),suc(refs_to(v,kids))]=rewrite(nat_eq_refl(v),Refl())
    actual=trans(sym(cong(lambda n:reserved(v)+n<=f(v),head_count)),pays(v)(live))
    return linear(actual)


def reserved_head(skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),live:Eq[skip(v),False])->Eq[reserved(v)+1<=f(v),True]:
    return linear(head_paid(skip,reserved,f,v,kids,pays,live))


def reserve_enough(f:Fn[Nat,Nat],reserved:Fn[Nat,Nat],q:Nat,kids:List[Nat])->Type:
    return Eq[reserved(q)+refs_to(q,kids)<=f(q),True]


def reserve_next_at(skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),q:Nat,live:Eq[skip(q),False])->Eq[
            reserved(q)+refs_to(q,kids)<=spends(skip,f,v)(q),True]:
    match look(q==v):
        case Inl(same):
            match nat_eq_true(q,v,same):
                case Refl():
                    prior=head_paid(skip,reserved,f,v,kids,pays,live)
                    paid=rest_pays(f(v),1,reserved(v)+refs_to(v,kids),prior)
                    updated:Eq[reserved(v)+refs_to(v,kids)<=at(v,monus(f(v),1),f)(v),True]=rewrite(nat_eq_refl(v),paid)
                    return subst(lambda counts:reserve_enough(counts,reserved,v,kids),sym(spends_live(skip,f,v,live)),updated)
        case Inr(other):
            head_count:Eq[refs_to(q,Cons(v,kids)),refs_to(q,kids)]=rewrite(other,Refl())
            paid=trans(sym(cong(lambda n:reserved(q)+n<=f(q),head_count)),pays(q)(live))
            match look(skip(v)):
                case Inl(done):
                    return subst(lambda counts:reserve_enough(counts,reserved,q,kids),sym(spends_dead(skip,f,v,done)),paid)
                case Inr(takes):
                    updated:Eq[reserved(q)+refs_to(q,kids)<=at(v,monus(f(v),1),f)(q),True]=rewrite(other,paid)
                    return subst(lambda counts:reserve_enough(counts,reserved,q,kids),sym(spends_live(skip,f,v,takes)),updated)


def reserve_next(skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)))->ReservePays(skip,reserved,spends(skip,f,v),kids):
    return lambda q:lambda live:reserve_next_at(skip,reserved,f,v,kids,pays,q,live)


def reserve_last_is_ordinary(skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],v:Nat,kids:List[Nat],queued_count:Nat,
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),live:Eq[skip(v),False],last:Eq[f(v)+queued_count,1])->And[
            Eq[reserved(v),0],And[Eq[f(v),1],Eq[queued_count,0]]]:
    paid=reserved_head(skip,reserved,f,v,kids,pays,live)
    return Both(linear(paid,last),Both(linear(paid,last),linear(paid,last)))


# The actual stopped header observation, rather than an independent
# assertion of the logical count, determines whether the one paid debit
# may enter the FIFO without consuming any outstanding private credit.
from pcc.proof.runtime import nonneg
from pcc.proof.memory import Memory,Count
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,owner_rows


def count_word_one(n:Nat,observed:Eq[Count(nonneg(n)),Count(nonneg(1))])->Eq[n,1]:
    match observed:
        case Refl():return Refl()


def reserved_last_from_word(m:Memory,skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],late:List[QueueRow],v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),live:Eq[skip(v),False],
        words:Eq[m.heap(v)(0),Count(nonneg(f(v)+refs_to(v,owner_rows(late))))],
        last:Eq[m.heap(v)(0),Count(nonneg(1))])->And[
            Eq[reserved(v),0],And[Eq[f(v),1],Eq[refs_to(v,owner_rows(late)),0]]]:
    observed=count_word_one(f(v)+refs_to(v,owner_rows(late)),trans(sym(words),last))
    return reserve_last_is_ordinary(skip,reserved,f,v,kids,refs_to(v,owner_rows(late)),pays,live,observed)


def no_early_or_dropped_at_last(m:Memory,skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],late:List[QueueRow],
        early:List[QueueRow],dropped:List[Nat],ordinary:Fn[Nat,Nat],v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),live:Eq[skip(v),False],
        ledger:Eq[reserved(v),refs_to(v,owner_rows(early))+refs_to(v,dropped)+ordinary(v)],
        words:Eq[m.heap(v)(0),Count(nonneg(f(v)+refs_to(v,owner_rows(late))))],
        last:Eq[m.heap(v)(0),Count(nonneg(1))])->And[
            Eq[refs_to(v,owner_rows(early)),0],And[Eq[refs_to(v,dropped),0],Eq[refs_to(v,owner_rows(late)),0]]]:
    observed=reserved_last_from_word(m,skip,reserved,f,late,v,kids,pays,live,words,last)
    return Both(linear(observed.left,ledger),Both(linear(observed.left,ledger),observed.right.right))


def ready_base_reserve_ledger(d:Deal,early:List[QueueRow],dropped:List[Nat],ordinary:Fn[Nat,Nat],v:Nat,
        owners:Eq[d.owners(v),refs_to(v,owner_rows(early))+refs_to(v,dropped)+ordinary(v)])->Eq[
            reserve(d,v),refs_to(v,owner_rows(early))+refs_to(v,dropped)+(ordinary(v)+one_hold(listed(v,d.items)))]: 
    return linear(owners)


def ready_clear_reserve_ledger(d:Deal,early:List[QueueRow],dropped:List[Nat],ordinary:Fn[Nat,Nat],v:Nat,
        owners:Eq[d.owners(v),refs_to(v,owner_rows(early))+refs_to(v,dropped)+ordinary(v)])->Eq[
            clear_reserve(d,v),refs_to(v,owner_rows(early))+refs_to(v,dropped)+(ordinary(v)+one_hold(listed(v,d.items))+refs_to(v,base_kids(d)))]: 
    return linear(owners)


def old_budget_does_not_reserve_the_ordinary_owner()->And[
        Eq[(one_hold(False)+0)+1<=1,True],Eq[((1+one_hold(False))+0)+1<=1,False]]:
    # One abstract edge debit alone appears payable with count one under
    # the old weakened bound, even when another ordinary owner is
    # supposed to be reserved. The exact Ready graph excludes that state.
    return Both(Refl(),Refl())


def reserve_after_inventory(skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],kids:List[Nat],
        pays:ReservePays(skip,reserved,f,kids),q:Nat,live:Eq[skip(q),False])->Eq[
            reserved(q)<=drop(skip,f,kids)(q),True]:
    match kids:
        case Nil():return linear(pays(q)(live))
        case Cons(v,rest):
            return reserve_after_inventory(skip,reserved,spends(skip,f,v),rest,reserve_next(skip,reserved,f,v,rest,pays),q,live)


def ready_reserve_after_clear(d:Deal,r:Ready[d],q:Nat,live:Eq[d.j.freed(q),False])->Eq[
        clear_reserve(d,q)<=once_less(d)(q),True]:
    return reserve_after_inventory(d.j.freed,lambda v:clear_reserve(d,v),d.counts,owned_kids(d),
        ready_clear_reserved(d,r),q,live)


def ready_reserve_after_free(d:Deal,r:Ready[d],q:Nat)->Eq[reserve(d,q)<=twice_less(d)(q),True]:
    return reserve_after_inventory(every,lambda v:reserve(d,v),once_less(d),base_kids(d),ready_base_reserved(d,r),q,Refl())
