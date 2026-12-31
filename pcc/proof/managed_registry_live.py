"""Turn the real exact managed-table lookup into a LiveReads witness.

Each resident registry word must designate a valid physical allocation
or static/caller-owned image at this stable cut. This module eliminates
the lookup-to-key step; establishing that residency invariant across all
production publishers, owners and retirement paths is separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool, Fn, Pi, nonneg, rewrite, impossible
from pcc.proof.prelude import Eq, Refl, Inl, Inr, cong, sym, trans
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.allocator_bind_probe_result import found
from pcc.proof.allocator_hash_probe_source import Vacancy
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_provenance_source import Provenance
from pcc.proof.managed_provenance import bit
from pcc.proof.managed_provenance_indexes import bit_nonzero, nonzero

def empty_probe(index: Nat,rest: list[Nat],read: Fn[Nat,Nat],key: Nat,
        empty: Eq[read(index)==0,True]) -> Eq[managed_probe([index,*rest],read,key),Vacancy(index)]:
    return rewrite(empty,Refl())

def later_probe(index: Nat,rest: list[Nat],read: Fn[Nat,Nat],key: Nat,
        nonempty: Eq[read(index)==0,False],other: Eq[read(index)==key,False]) -> Eq[
        managed_probe([index,*rest],read,key),managed_probe(rest,read,key)]:
    return rewrite(nonempty,rewrite(other,Refl()))

def found_resident_is_live(rows: list[Nat],read: Fn[Nat,Nat],key: Nat,live: Fn[Nat,Bool],
        residents: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[live(read(q)),True]]],
        positive: Eq[found(managed_probe(rows,read,key)),True]) -> Eq[live(key),True]:
    match rows:
        case []: return impossible(positive)
        case [index,*rest]:
            match look(read(index)==0):
                case Inl(empty):
                    contradiction: Eq[False,True]=trans(sym(cong(found,empty_probe(index,rest,read,key,empty))),positive)
                    return impossible(contradiction)
                case Inr(nonempty):
                    match look(read(index)==key):
                        case Inl(same):
                            return trans(sym(cong(live,nat_eq_true(read(index),key,same))),
                                residents(index)(nonempty))
                        case Inr(other):
                            return found_resident_is_live(rest,read,key,live,residents,
                                trans(sym(cong(found,later_probe(index,rest,read,key,nonempty,other))),positive))

def exact_managed_live_read(s: Provenance,rows: list[Nat],read: Fn[Nat,Nat],key: Nat,live: Fn[Nat,Bool],
        residents: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[live(read(q)),True]]],
        source: Eq[s.managed_contains,bit(found(managed_probe(rows,read,key)))],
        hit: Eq[not(s.managed_contains==nonneg(0)),True]) -> Eq[live(key),True]:
    return found_resident_is_live(rows,read,key,live,residents,
        trans(sym(bit_nonzero(found(managed_probe(rows,read,key)))),trans(sym(cong(nonzero,source)),hit)))
