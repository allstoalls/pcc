"""Local handoff safety for the source-bound graph and tracked-table locks.

Preserves the acquired-prefix invariant under arbitrary success/failure,
and separates a direct grant from the slept-head path by the ready CAS.
Does not rely on fairness to prove mutual exclusion; termination and
linked-successor/allocator lifetime are explicit separate obligations.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.lock_handoff_source import (
    acquire_prefix, release_prefix, shards, grant_ready, sleep_ready,
    grant_succeeds, sleep_succeeds, release_word, ready_owner, ready_asleep,
    ready_head, poll_observed_owner, may_take_word,
    shard_address, table_acquire_depth, table_release_depth, table_level,
)
from pcc.proof.arithmetic import suc_add, nat_eq_refl, nat_eq_true
from pcc.proof.prelude import And, Both, Eq, Refl, cong, trans, sym
from pcc.proof.runtime import Bool, Nat, suc, rewrite, Data, impossible, linear
from pcc.proof.no_park_lexical import all_safe
from pcc.proof.shard_scopes_source import shard_paths


def acquired_prefix(p: Nat,i: Nat) -> Bool:
    return i<p


def prefix_acquire(p: Nat,i: Nat) -> Eq[
        acquire_prefix(acquired_prefix(p,i),i,p),acquired_prefix(suc(p),i)]:
    match p,i:
        case 0,0:
            return Refl()
        case 0,_:
            return Refl()
        case _,0:
            return Refl()
        case _,_:
            return prefix_acquire(p-1,i-1)


def prefix_release(p: Nat,i: Nat) -> Eq[
        release_prefix(acquired_prefix(suc(p),i),i,p),acquired_prefix(p,i)]:
    match p,i:
        case 0,0:
            return Refl()
        case 0,_:
            return Refl()
        case _,0:
            return Refl()
        case _,_:
            return prefix_release(p-1,i-1)


def rollback(remaining: Nat,i: Nat,owned: Bool) -> Bool:
    match remaining:
        case 0:
            return owned
        case _:
            return rollback(remaining-1,i,release_prefix(owned,i,remaining-1))


def rollback_empty(p: Nat,i: Nat) -> Eq[rollback(p,i,acquired_prefix(p,i)),False]:
    match p:
        case 0:
            return Refl()
        case _:
            return trans(cong(lambda b:rollback(p-1,i,b),prefix_release(p-1,i)),
                         rollback_empty(p-1,i))


def fill(remaining: Nat,p: Nat,i: Nat,owned: Bool) -> Bool:
    match remaining:
        case 0:
            return owned
        case _:
            return fill(remaining-1,suc(p),i,acquire_prefix(owned,i,p))


def fill_prefix(n: Nat,p: Nat,i: Nat) -> Eq[
        fill(n,p,i,acquired_prefix(p,i)),acquired_prefix(p+n,i)]:
    match n:
        case 0:
            return Refl()
        case _:
            return trans(cong(lambda b:fill(n-1,suc(p),i,b),prefix_acquire(p,i)),
                         trans(fill_prefix(n-1,suc(p),i),cong(lambda k:i<k,suc_add(p,n-1))))


def outer_owns_all(i: Nat) -> Eq[fill(shards(),0,i,False),i<shards()]:
    return fill_prefix(shards(),0,i)


def failed_attempt_releases_only_prefix(p: Nat,i: Nat) -> Eq[
        rollback(p,i,acquired_prefix(p,i)),False]:
    return rollback_empty(p,i)


def final_unlock_releases_all(i: Nat) -> Eq[
        rollback(shards(),i,fill(shards(),0,i,False)),False]:
    return trans(cong(lambda b:rollback(shards(),i,b),outer_owns_all(i)),
                 rollback_empty(shards(),i))


def grant_wins() -> And[Eq[grant_ready(0),ready_owner()],
        And[Eq[sleep_succeeds(grant_ready(0)),False],
            And[Eq[poll_observed_owner(grant_ready(0)),True],
                Eq[may_take_word(release_word(0)),False]]]]:
    # The direct grant is unique: the follower's sleep CAS cannot win
    # afterwards, and the physical word remains unavailable to bargers.
    return Both(Refl(),Both(Refl(),Both(Refl(),Refl())))


def sleep_wins() -> And[Eq[sleep_ready(0),ready_asleep()],
        And[Eq[grant_succeeds(sleep_ready(0)),False],
            And[Eq[release_word(sleep_ready(0)),0],
                Eq[may_take_word(release_word(sleep_ready(0))),True]]]]:
    # The predecessor cannot grant to an asleep follower. It releases
    # the physical word before waking the queue's next CAS contender.
    return Both(Refl(),Both(Refl(),Both(Refl(),Refl())))


def observed_nonzero_before_sleep(ready: Nat,valid: Eq[ready,ready_owner()]) -> Eq[
        poll_observed_owner(ready),True]:
    return rewrite(valid,Refl())


def head_wakes_without_ownership() -> Eq[ready_head()==ready_owner(),False]:
    return Refl()


# Physical ownership across an arbitrary interleaving of these atomic
# transitions. The single token is either in the critical section or
# reserved for the particular linked successor. The queue's lifetime
# and relation between NEXT and tail are not inferred from this model.
class Word(Data):
    pass


@dataclass(frozen=True)
class Available(Word):
    pass


@dataclass(frozen=True)
class Inside(Word):
    thread: Nat


@dataclass(frozen=True)
class Reserved(Word):
    thread: Nat


def physical(w: Word) -> Nat:
    match w:
        case Available():
            return 0
        case _:
            return 1


def owns(w: Word,t: Nat) -> Bool:
    match w:
        case Inside(u):
            return u==t
        case _:
            return False


def designated(w: Word,t: Nat) -> Bool:
    match w:
        case Reserved(u):
            return u==t
        case _:
            return False


def cas_take(w: Word,t: Nat) -> Word:
    match w:
        case Available():
            return Inside(t)
        case _:
            return w


def release(w: Word,t: Nat) -> Word:
    match w:
        case Inside(u):
            return Available() if u==t else w
        case _:
            return w


def grant(w: Word,t: Nat,next: Nat) -> Word:
    match w:
        case Inside(u):
            return Reserved(next) if u==t else w
        case _:
            return w


def accept(w: Word,t: Nat) -> Word:
    match w:
        case Reserved(u):
            return Inside(t) if u==t else w
        case _:
            return w


def reserved_blocks_cas(t: Nat,other: Nat) -> And[
        Eq[cas_take(Reserved(t),other),Reserved(t)],
        Eq[may_take_word(physical(Reserved(t))),False]]:
    return Both(Refl(),Refl())


def owner_blocks_cas(t: Nat,other: Nat) -> Eq[cas_take(Inside(t),other),Inside(t)]:
    return Refl()


def unique_owner(w: Word,u: Nat,v: Nat,has_u: Eq[owns(w,u),True],
        has_v: Eq[owns(w,v),True]) -> Eq[u,v]:
    match w:
        case Inside(t):
            return trans(sym(nat_eq_true(t,u,has_u)),nat_eq_true(t,v,has_v))
        case _:
            return impossible(has_u)


def no_owner_while_reserved(t: Nat,other: Nat) -> Eq[owns(Reserved(t),other),False]:
    return Refl()


def grant_releases_only_to_successor(t: Nat,next: Nat) -> And[
        Eq[grant(Inside(t),t,next),Reserved(next)],
        Eq[physical(Reserved(next)),1]]:
    return Both(rewrite(nat_eq_refl(t),Refl()),Refl())


def successor_accepts(t: Nat) -> Eq[accept(Reserved(t),t),Inside(t)]:
    return rewrite(nat_eq_refl(t),Refl())


def other_cannot_accept(t: Nat,other: Nat,neq: Eq[t==other,False]) -> Eq[
        accept(Reserved(t),other),Reserved(t)]:
    return rewrite(neq,Refl())


def sleepy_releases(t: Nat) -> Eq[release(Inside(t),t),Available()]:
    return rewrite(nat_eq_refl(t),Refl())


def head_competes_again(t: Nat) -> Eq[cas_take(Available(),t),Inside(t)]:
    return Refl()


def actual_shard_callers_balanced() -> Eq[all_safe(shard_paths()),True]:
    return Refl()


def distinct_shard_addresses(base: Nat,alignment: Nat,a: Nat,b: Nat,
        same: Eq[shard_address(base,alignment,a),shard_address(base,alignment,b)]) -> Eq[a,b]:
    return linear(same)


def outer_table_enters_one_level() -> Eq[table_level(table_acquire_depth(0)),1]:
    return Refl()


def recursive_table_acquire(more: Nat) -> Eq[
        table_level(table_acquire_depth(suc(more))),table_level(suc(more))]:
    return Refl()


def recursive_table_release(more: Nat) -> Eq[
        table_level(table_release_depth(suc(suc(more)))),table_level(suc(suc(more)))]:
    return Refl()


def outer_table_release() -> Eq[table_level(table_release_depth(1)),0]:
    return Refl()
