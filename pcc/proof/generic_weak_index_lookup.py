"""Compose generic companion-word moves with the established finite key scan."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,And,Both,absurd,trans,sym,cong,monus
from pcc.proof.loops import known
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.allocator_bind_probe_result import found,hit_position
from pcc.proof.allocator_hash_probe_source import Hit,Vacancy
from pcc.proof.allocator_probe_roster_source import power_two,physical_index,roster_from,occupancy
from pcc.proof.managed_pointer_remove_source import scan,scan_moves
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_remove_registry import removed_words,last_matching_slot,survivor_lookup
from pcc.proof.generic_weak_index import final_association
from pcc.proof.generic_weak_index_source import generic_values

def managed_hit_word(roster:list[Nat],read:Fn[Nat,Nat],target:Nat,index:Nat,
        hit:Eq[managed_probe(roster,read,target),Hit(index)])->Eq[read(index),target]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(found,hit),Refl()))
        case [i,*rest]:
            match known(read(i)==0):
                case Inl(empty):
                    reduced:Eq[managed_probe(roster,read,target),Vacancy(i)]=rewrite(empty,Refl())
                    return absurd(true_is_false(False,cong(found,trans(sym(reduced),hit)),Refl()))
                case Inr(nonempty):
                    match known(read(i)==target):
                        case Inl(same):
                            reduced:Eq[managed_probe(roster,read,target),Hit(i)]=rewrite(nonempty,rewrite(same,Refl()))
                            place=cong(hit_position,trans(sym(reduced),hit))
                            return trans(sym(cong(read,place)),nat_eq_true(read(i),target,same))
                        case Inr(other):
                            reduced:Eq[managed_probe(roster,read,target),managed_probe(rest,read,target)]=rewrite(nonempty,rewrite(other,Refl()))
                            return managed_hit_word(rest,read,target,index,trans(sym(reduced),hit))

def generic_final_association(bits:Nat,origin:Nat,keys:Fn[Nat,Nat],values:Fn[Nat,Nat],home:Fn[Nat,Nat],
        lookup:Fn[Nat,Nat],association:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],zero:Eq[lookup(0),0],
        q:Nat)->Eq[generic_values(bits,origin,keys,values,home,q),lookup(removed_words(bits,origin,keys,home,q))]:
    return final_association(keys,values,lookup,association,zero,physical_index(bits,origin,0),
        scan_moves(scan(bits,origin,1,monus(power_two(bits),1),keys,home,0)),q)

def survivor_pair_lookup(bits:Nat,origin:Nat,keys:Fn[Nat,Nat],values:Fn[Nat,Nat],home:Fn[Nat,Nat],
        lookup:Fn[Nat,Nat],association:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],zero:Eq[lookup(0),0],
        o:Eq[origin<power_two(bits),True],nonfull:Eq[occupancy(keys,power_two(bits))<power_two(bits),True],
        origin_live:Eq[keys(origin)==0,False],
        homes:Pi[Nat,lambda key:Eq[home(key)<power_two(bits),True]],
        hits:Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[keys(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(keys(q)),0,power_two(bits)),keys,keys(q)),Hit(q)]]]],
        index:Nat,inside:Eq[index<power_two(bits),True],apart:Eq[index==origin,False],live:Eq[keys(index)==0,False])->And[
        Eq[managed_probe(roster_from(bits,home(keys(index)),0,power_two(bits)),
            lambda q:removed_words(bits,origin,keys,home,q),keys(index)),
            Hit(last_matching_slot(power_two(bits),lambda q:removed_words(bits,origin,keys,home,q),keys(index)))],
        Eq[generic_values(bits,origin,keys,values,home,
            last_matching_slot(power_two(bits),lambda q:removed_words(bits,origin,keys,home,q),keys(index))),values(index)]]:
    final:Fn[Nat,Nat]=lambda q:removed_words(bits,origin,keys,home,q)
    destination=last_matching_slot(power_two(bits),final,keys(index))
    match survivor_lookup(bits,origin,keys,home,o,nonfull,origin_live,homes,hits,index,inside,apart,live):
        case Both(_,hit):
            key=managed_hit_word(roster_from(bits,home(keys(index)),0,power_two(bits)),final,keys(index),destination,hit)
            pair=generic_final_association(bits,origin,keys,values,home,lookup,association,zero,destination)
            return Both(hit,trans(pair,trans(cong(lookup,key),sym(association(index)))))

from pcc.proof.generic_weak_index import companion_fold_association
from pcc.proof.generic_weak_index_source import companion_rehash
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.allocator_rehash_deterministic import destinations
from pcc.proof.managed_pointer_rehash_registry import rehashed_words

def rehash_pair_association(limit:Nat,keys:Fn[Nat,Nat],values:Fn[Nat,Nat],bits:Nat,home:Fn[Nat,Nat],
        lookup:Fn[Nat,Nat],association:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],zero:Eq[lookup(0),0],
        q:Nat)->Eq[companion_rehash(physical_rows(limit),keys,values,
            lambda i:destinations(limit,keys,bits,lambda j:home(keys(j)),i),lambda _:0,q),
            lookup(rehashed_words(limit,keys,bits,home,q))]:
    return companion_fold_association(physical_rows(limit),keys,values,
        lambda i:destinations(limit,keys,bits,lambda j:home(keys(j)),i),
        lambda _:0,lambda _:0,lookup,association,lambda _:sym(zero),q)
