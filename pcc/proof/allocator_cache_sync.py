"""Local atomic word invariant, composed with the actual radix cache cut."""
from __future__ import annotations
from pcc.proof.allocator_cache_sync_source import retire_slot, unlocked_fill
from pcc.proof.allocator_radix_cache import raw_never_hits, raw_probe_walks, cache_offset, in_slab_index
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, sym
from pcc.proof.runtime import Bool, Nat, rewrite

def retire_exact(raw: Nat) -> Eq[retire_slot(raw,raw),0]:
    return rewrite(nat_eq_refl(raw),Refl())

def retire_keeps_collision(current: Nat,raw: Nat,
        distinct: Eq[current==raw,False]) -> Eq[retire_slot(current,raw),current]:
    return rewrite(distinct,Refl())

def enabled_object_fill(current: Nat,obj: Nat,
        live: Eq[obj!=0,True]) -> Eq[unlocked_fill(current,obj,1,True),obj]:
    return rewrite(live,Refl())

def raw_fill_forbidden(current: Nat,raw: Nat,enabled: Bool) -> Eq[
        unlocked_fill(current,raw,2,enabled),current]:
    match known(raw!=0):
        case Inl(live):
            return rewrite(live,Refl())
        case Inr(empty):
            return rewrite(empty,Refl())

def retire_after_object_fill(raw: Nat,current: Nat,obj: Nat,
        live: Eq[obj!=0,True],distinct: Eq[obj==raw,False]) -> Eq[
        retire_slot(unlocked_fill(current,obj,1,True),raw),obj]:
    return rewrite(enabled_object_fill(current,obj,live),
                   retire_keeps_collision(obj,raw,distinct))

def object_fill_after_retire(raw: Nat,current: Nat,obj: Nat,
        live: Eq[obj!=0,True]) -> Eq[
        unlocked_fill(retire_slot(current,raw),obj,1,True),obj]:
    return enabled_object_fill(retire_slot(current,raw),obj,live)

def delayed_raw_observation_cannot_restore(raw: Nat,enabled: Bool) -> Eq[
        unlocked_fill(retire_slot(raw,raw),raw,2,enabled),0]:
    return rewrite(retire_exact(raw),raw_fill_forbidden(0,raw,enabled))


def retire_visits_observed_slot(base: Nat,key: Nat,
        lower: Eq[base<=key,True],inside: Eq[key-base<16,True]) -> Eq[
        cache_offset(base+(key-base)),cache_offset(key)]:
    return rewrite(in_slab_index(key,base,lower),Refl())
