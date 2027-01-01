"""Counted-owner credits removed by a private release roster.

The current owner budget covers each saved reference. Dropping the
roster produces an admitted heap Run and the same per-object count as the
source decrement loop. These are the uninterrupted accounting steps;
any callback-driven disposal and mutator interleaving must be composed
using their source history.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,cong,trans,sym,monus,subst
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.collector_batch import at
from pcc.proof.collector_yard import every
from pcc.proof.collector_clear import drop,refs_to,Pays,pays_next,can_pay,live_counts,spent,same_at
from pcc.proof.collector_settle import turn_around
from pcc.proof.heap_safety import Heap,Sound,Run,Then,Stop,Release,perform,lowered,run_good


def lower_word(f:Fn[Nat,Nat],u:Nat,q:Nat)->Eq[lowered(f,u)(q),at(u,monus(f(u),1),f)(q)]:
    match look(q==u):
        case Inl(same):
            match nat_eq_true(q,u,same):
                case Refl():return rewrite(nat_eq_refl(u),Refl())
        case Inr(other):return rewrite(trans(turn_around(u,q),other),rewrite(other,Refl()))


def drop_owners(h:Heap,rows:List[Nat])->Heap:
    match rows:
        case Nil():return h
        case Cons(u,rest):return drop_owners(perform(h,Release(u)),rest)


def owner_budget_next(h:Heap,u:Nat,rest:List[Nat],pays:Pays(lambda v:every(v),h.owners,Cons(u,rest)))->Pays(
        lambda v:every(v),perform(h,Release(u)).owners,rest):
    old=pays_next(lambda v:every(v),h.owners,u,rest,pays)
    return lambda q:lambda live:trans(cong(lambda n:refs_to(q,rest)<=n,lower_word(h.owners,u,q)),old(q)(live))


def drop_owner_run(h:Heap,rows:List[Nat],pays:Pays(lambda v:every(v),h.owners,rows))->Run[h,drop_owners(h,rows)]:
    match rows:
        case Nil():return Stop()
        case Cons(u,rest):
            return Then(Release(u),linear(can_pay(lambda v:every(v),h.owners,u,rest,pays,Refl())),
                drop_owner_run(perform(h,Release(u)),rest,owner_budget_next(h,u,rest,pays)))


def drop_owner_count(h:Heap,rows:List[Nat],q:Nat)->Eq[drop_owners(h,rows).counts(q),monus(h.counts(q),refs_to(q,rows))]:
    match rows:
        case Nil():return Refl()
        case Cons(u,rest):
            next=perform(h,Release(u))
            return trans(drop_owner_count(next,rest,q),trans(
                cong(lambda n:monus(n,refs_to(q,rest)),lower_word(h.counts,u,q)),
                spent(q==u,refs_to(q,rest),h.counts(q),h.counts(u),lambda same:same_at(h.counts,u,q,same))))


def drop_owner_matches_source(h:Heap,rows:List[Nat],q:Nat)->Eq[drop_owners(h,rows).counts(q),drop(lambda v:every(v),h.counts,rows)(q)]:
    return trans(drop_owner_count(h,rows,q),sym(live_counts(lambda v:every(v),h.counts,rows,q,Refl())))


def drop_owner_sound(h:Heap,rows:List[Nat],pays:Pays(lambda v:every(v),h.owners,rows),good:Sound[h])->Sound[drop_owners(h,rows)]:
    return run_good(h,drop_owners(h,rows),drop_owner_run(h,rows,pays),good)
