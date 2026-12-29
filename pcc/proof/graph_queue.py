"""Queue identity invariants for actual graph wait tail exchange and detach."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true, nat_eq_of_eq
from pcc.proof.collection import or_right, or_cases, look
from pcc.proof.collector_refinement import true_is_false, differ, both_false
from pcc.proof.collector_clear import head_false, rest_false
from pcc.proof.graph_queue_source import exchange, last, next_word, predecessor, dequeued, tail_cas_may_detach
from pcc.proof.lists import append
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Just, Maybe, Nothing, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Nat, Bool, Data, rewrite


def has(nodes: list[Nat],node: Nat) -> Bool:
    match nodes:
        case []:
            return False
        case [head,*rest]:
            return head==node or has(rest,node)


class Unique[nodes: list[Nat]](Data):
    pass


@dataclass(frozen=True)
class NoNodes(Unique[[]]):
    pass


@dataclass(frozen=True)
class MoreNodes[head: Nat,rest: list[Nat]](Unique[[head,*rest]]):
    absent: Eq[has(rest,head),False]
    more: Unique[rest]


def last_member(head: Nat,rest: list[Nat]) -> Eq[has([head,*rest],last(head,rest)),True]:
    match rest:
        case []:
            return rewrite(nat_eq_refl(head),Refl())
        case [next,*more]:
            return or_right(head==last(next,more),has([next,*more],last(next,more)),last_member(next,more))


def get_tail_after_exchange(head: Nat,rest: list[Nat],new: Nat) -> Eq[
        last(head,append(rest,[new])),new]:
    match rest:
        case []:
            return Refl()
        case [next,*more]:
            return get_tail_after_exchange(next,more,new)


def final_exchange_tail(nodes: list[Nat],new: Nat) -> Eq[predecessor(exchange(nodes,new)),Just(new)]:
    match nodes:
        case []:
            return Refl()
        case [head,*rest]:
            return cong(lambda n:Just(n),get_tail_after_exchange(head,rest,new))


def detach_single(head: Nat) -> Eq[tail_cas_may_detach(head,[]),True]:
    return nat_eq_refl(head)


def detach_cannot_pass_new_tail(head: Nat,next: Nat,rest: list[Nat],
        distinct: Unique[[head,next,*rest]]) -> Eq[tail_cas_may_detach(head,[next,*rest]),False]:
    match distinct:
        case MoreNodes(absent,_):
            return differ(last(next,rest),head,lambda same:true_is_false(has([next,*rest],head),
                trans(sym(cong(lambda x:has([next,*rest],x),same)),last_member(next,rest)),absent))


def after_detach_no_stale_head(head: Nat,rest: list[Nat],distinct: Unique[[head,*rest]]) -> Eq[
        has(dequeued(head,rest),head),False]:
    match distinct:
        case MoreNodes(absent,_):
            return absent


def after_detach_unique(head: Nat,rest: list[Nat],distinct: Unique[[head,*rest]]) -> Unique[dequeued(head,rest)]:
    match distinct:
        case MoreNodes(_,more):
            return more


def singleton_exchange_after_detach(head: Nat,new: Nat) -> Eq[predecessor(dequeued(head,[])),Nothing()]:
    # Successful tail-to-null CAS occurs before this new exchange. It receives
    # null and never names the detached owner's storage.
    return Refl()


def link_survives_later_exchange(head: Nat,next: Nat,rest: list[Nat],new: Nat) -> Eq[
        next_word(append([next,*rest],[new]),True),Just(next)]:
    return Refl()


def pending_link_cannot_detach(head: Nat,next: Nat,rest: list[Nat],
        distinct: Unique[[head,next,*rest]]) -> And[
        Eq[next_word([next,*rest],False),Nothing()],
        Eq[tail_cas_may_detach(head,[next,*rest]),False]]:
    return Both(Refl(),detach_cannot_pass_new_tail(head,next,rest,distinct))

def neq_swapped(a: Nat,b: Nat,no: Eq[a==b,False]) -> Eq[b==a,False]:
    return differ(b,a,lambda same:true_is_false(a==b,
        nat_eq_of_eq(a,b,sym(same)),no))


def absent_after_append(nodes: list[Nat],new: Nat,q: Nat,
        absent: Eq[has(nodes,q),False],not_new: Eq[new==q,False]) -> Eq[
        has(exchange(nodes,new),q),False]:
    match nodes:
        case []:
            return rewrite(not_new,Refl())
        case [head,*rest]:
            return both_false(head==q,has(exchange(rest,new),q),
                head_false(head==q,has(rest,q),absent),
                absent_after_append(rest,new,q,rest_false(head==q,has(rest,q),absent),not_new))


def fresh_exchange_preserves_unique(nodes: list[Nat],new: Nat,distinct: Unique[nodes],
        fresh: Eq[has(nodes,new),False]) -> Unique[exchange(nodes,new)]:
    match nodes,distinct:
        case ([],NoNodes()):
            return MoreNodes(Refl(),NoNodes())
        case ([head,*rest],MoreNodes(absent,more)):
            return MoreNodes(
                absent_after_append(rest,new,head,absent,
                    neq_swapped(head,new,head_false(head==new,has(rest,new),fresh))),
                fresh_exchange_preserves_unique(rest,new,more,rest_false(head==new,has(rest,new),fresh)))


def context_publish_fresh_key(keys: list[Nat],key: Nat,distinct: Unique[keys],
        absent_in_cas_snapshot: Eq[has(keys,key),False]) -> Unique[[key,*keys]]:
    # Source scans the immutable prefix and publishes on the same head CAS.
    # A concurrent successful prepend forces the loser to scan again.
    return MoreNodes(absent_in_cas_snapshot,distinct)


def detached_remains_absent_after_exchange(head: Nat,rest: list[Nat],new: Nat,
        distinct: Unique[[head,*rest]],not_reused: Eq[new==head,False]) -> Eq[
        has(exchange(dequeued(head,rest),new),head),False]:
    return absent_after_append(rest,new,head,after_detach_no_stale_head(head,rest,distinct),not_reused)
