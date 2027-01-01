"""The linked empty node is never a partial mapped root at a stable cut."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,linear,rewrite
from pcc.proof.prelude import And,Both,Eq,Refl
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.continuation_root_cache_source import (
    Row,dormant,fill_slots,prepare_cached,reuse_cached,retire_cached,clear_map,clear_slots,
    ready,visible,
)


def slot_fill_unpublished(cap:Nat)->Eq[visible(fill_slots(dormant(cap))),False]:
    return Refl()


def count_fill_unpublished(cap:Nat,n:Nat)->Eq[visible(prepare_cached(cap,n)),False]:
    return Refl()


def successful_reuse(cap:Nat,n:Nat,positive:Eq[0<n,True],fits:Eq[n<=cap,True])->And[
        Eq[visible(reuse_cached(cap,n)),True],Eq[ready(reuse_cached(cap,n),n),True]]:
    return Both(Refl(),rewrite(positive,rewrite(fits,rewrite(nat_eq_refl(n),Refl()))))


def withdrawal_hides_map(r:Row)->Eq[visible(clear_map(r)),False]:
    return Refl()


def withdrawal_slot_clear_still_hidden(r:Row)->Eq[visible(clear_slots(clear_map(r))),False]:
    return Refl()


def withdrawal_returns_dormant(r:Row)->Eq[retire_cached(r),dormant(r.capacity)]:
    return Refl()


def reuse_preserves_capacity(cap:Nat,n:Nat)->Eq[reuse_cached(cap,n).capacity,cap]:
    return Refl()
