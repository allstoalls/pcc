"""Publication cut of the managed-pointer registry and positive-only reader.

The exact source guard binds writer ordering, atomic release/acquire and
retire-not-free dispatch. Memory ordering, valid lifetimes and the actual
stopped-world reclamation barrier remain explicit trusted obligations.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool, Fn, Pi, rewrite
from pcc.proof.prelude import Eq, Refl, Both, And, Inl, Inr, Nothing, trans, sym, absurd
from pcc.proof.loops import known
from pcc.proof.allocator_hash_probe_source import Probe, Hit, Vacancy, Exhausted
from pcc.proof.allocator_bind_probe_result import found, hit_position
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.allocator_retire_probe_result import hit_word
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_rehash import probe_agrees
from pcc.proof.managed_pointer_publication_source import Snapshot, Missing, Pair, prepared, acquire, retirement, kept_block, seen, positive_probe


def acquire_before_release(old: Snapshot,slots: Nat,cap: Nat,allocated: Bool) -> Eq[
        acquire(old,slots,cap,allocated,False),old]:
    return Refl()


def acquire_after_release(old: Snapshot,slots: Nat,cap: Nat,allocated: Bool) -> Eq[
        acquire(old,slots,cap,allocated,True),prepared(slots,cap,allocated)]:
    return Refl()


def published_pair_complete(old: Snapshot,slots: Nat,cap: Nat,
        nonnull: Eq[slots==0,False],nonzero: Eq[cap==0,False]) -> Eq[
        acquire(old,slots,cap,True,True),Pair(slots,cap)]:
    return rewrite(nonnull,rewrite(nonzero,Refl()))


def allocation_failure_unknown(old: Snapshot,slots: Nat,cap: Nat,
        rows: list[Nat],read: Fn[Nat,Nat],key: Nat,valid: Bool) -> Eq[
        seen(acquire(old,slots,cap,False,True),rows,read,key,valid),False]:
    match known(slots==0):
        case Inl(empty):
            match valid:
                case True:
                    return rewrite(empty,Refl())
                case False:
                    return Refl()
        case Inr(nonempty):
            match known(cap==0):
                case Inl(empty_cap):
                    match valid:
                        case True:
                            return rewrite(nonempty,rewrite(empty_cap,Refl()))
                        case False:
                            return Refl()
                case Inr(nonempty_cap):
                    match valid:
                        case True:
                            return rewrite(nonempty,rewrite(nonempty_cap,Refl()))
                        case False:
                            return Refl()


def retirement_keeps_identity(block: Nat,allocated: Bool) -> Eq[kept_block(retirement(block,allocated)),block]:
    match block:
        case 0:
            return Refl()
        case _:
            match allocated:
                case True:
                    return Refl()
                case False:
                    return Refl()


def replaced_blocks_not_freed(record: Nat,table: Nat,record_node: Bool,table_node: Bool) -> And[
        Eq[kept_block(retirement(record,record_node)),record],Eq[kept_block(retirement(table,table_node)),table]]:
    return Both(retirement_keeps_identity(record,record_node),retirement_keeps_identity(table,table_node))


def published_positive_witness(slots: Nat,cap: Nat,rows: list[Nat],read: Fn[Nat,Nat],key: Nat,index: Nat,
        clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],
        hit: Eq[managed_probe(rows,read,key),Hit(index)]) -> And[
        Eq[seen(Pair(slots,cap),rows,read,key,True),True],Eq[read(index),key]]:
    actual=trans(sym(probe_agrees(rows,read,key,clean)),hit)
    return Both(rewrite(hit,Refl()),hit_word(rows,read,key,index,Nothing(),actual))


def positive_probe_is_hit(result: Probe,positive: Eq[found(result),True]) -> Eq[result,Hit(hit_position(result))]:
    match result:
        case Hit(_):
            return Refl()
        case Vacancy(_):
            return absurd(true_is_false(False,positive,Refl()))
        case Exhausted():
            return absurd(true_is_false(False,positive,Refl()))


def positive_probe_agrees(result: Probe) -> Eq[positive_probe(result),found(result)]:
    match result:
        case Hit(_):
            return Refl()
        case Vacancy(_):
            return Refl()
        case Exhausted():
            return Refl()


def observed_positive_has_word(slots: Nat,cap: Nat,rows: list[Nat],read: Fn[Nat,Nat],key: Nat,
        clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],
        positive: Eq[seen(Pair(slots,cap),rows,read,key,True),True]) -> Eq[
        read(hit_position(managed_probe(rows,read,key))),key]:
    same: Eq[seen(Pair(slots,cap),rows,read,key,True),found(managed_probe(rows,read,key))]=positive_probe_agrees(managed_probe(rows,read,key))
    hit=positive_probe_is_hit(managed_probe(rows,read,key),trans(sym(same),positive))
    return hit_word(rows,read,key,hit_position(managed_probe(rows,read,key)),Nothing(),
        trans(sym(probe_agrees(rows,read,key,clean)),hit))
