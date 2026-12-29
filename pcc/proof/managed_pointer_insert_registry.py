"""Registry-wide identity after the actual stable-table insertion cut.

Under the same exclusive, nonfull, canonical-hit premises as insertion,
all live post-insert resident identities have their canonical lookup slot.
The final vacancy is derived from the production probe, not supplied as a
separate empty-slot premise. Growth publication and concurrency are separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Fn, Pi, rewrite
from pcc.proof.prelude import Eq, Refl, Inl, Inr, trans, sym, cong
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.loops import known
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy
from pcc.proof.allocator_probe_roster_source import power_two, roster_from, occupancy
from pcc.proof.allocator_bind_unique import vacancy_absent
from pcc.proof.allocator_rehash import word_here, word_other
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_rehash import probe_agrees
from pcc.proof.managed_pointer_insert_source import InsertAt, final_word
from pcc.proof.managed_pointer_insert import actual_insert_empty, actual_insert_hit, actual_insert_preserves_old_hit
from pcc.proof.managed_pointer_remove_registry import managed_hits_distinct


def inserted_registry_empty(bits: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],key: Nat,slot: Nat,
        homes: Pi[Nat,lambda k:Eq[home(k)<power_two(bits),True]],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        nonnull: Eq[key==0,False], clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],
        chosen: Eq[managed_probe(roster_from(bits,home(key),0,power_two(bits)),read,key),Vacancy(slot)],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]]) -> Eq[read(slot),0]:
    roster=roster_from(bits,home(key),0,power_two(bits))
    picked=trans(sym(probe_agrees(roster,read,key,clean)),chosen)
    absent: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==key,False]]] = lambda q:lambda b:vacancy_absent(
        read,roster,key,slot,q,picked,lambda same:trans(sym(probe_agrees(roster,read,key,clean)),
            trans(sym(cong(lambda k:managed_probe(roster_from(bits,home(k),0,power_two(bits)),read,k),same)),
                hits(q)(b)(rewrite(same,nonnull)))))
    return nat_eq_true(read(slot),0,actual_insert_empty(bits,home(key),read,key,slot,homes(key),nonfull,absent,clean,chosen))


def inserted_registry_hits(bits: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],key: Nat,slot: Nat,
        homes: Pi[Nat,lambda k:Eq[home(k)<power_two(bits),True]],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        nonnull: Eq[key==0,False],valid: Eq[key==1,False],clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],
        chosen: Eq[managed_probe(roster_from(bits,home(key),0,power_two(bits)),read,key),Vacancy(slot)],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        index: Nat,inside: Eq[index<power_two(bits),True],live: Eq[final_word(read,InsertAt(slot),key,index)==0,False]) -> Eq[
        managed_probe(roster_from(bits,home(final_word(read,InsertAt(slot),key,index)),0,power_two(bits)),
            lambda q:final_word(read,InsertAt(slot),key,q),final_word(read,InsertAt(slot),key,index)),Hit(index)]:
    cap=power_two(bits)
    final: Fn[Nat,Nat]=lambda q:final_word(read,InsertAt(slot),key,q)
    empty=inserted_registry_empty(bits,read,home,key,slot,homes,nonfull,nonnull,clean,chosen,hits)
    match known(index==slot):
        case Inl(same):
            eq=nat_eq_true(index,slot,same)
            at=trans(cong(final,eq),word_here(read,slot,key))
            found=actual_insert_hit(roster_from(bits,home(key),0,cap),read,slot,key,clean,nonnull,valid,empty,chosen)
            return trans(cong(lambda k:managed_probe(roster_from(bits,home(k),0,cap),final,k),at),
                trans(found,cong(Hit,sym(eq))))
        case Inr(apart):
            at=word_other(read,slot,key,index,apart)
            old_live: Eq[read(index)==0,False]=trans(sym(cong(lambda k:k==0,at)),live)
            found=actual_insert_preserves_old_hit(roster_from(bits,home(read(index)),0,cap),read,slot,key,read(index),index,
                clean,valid,empty,hits(index)(inside)(old_live))
            return trans(cong(lambda k:managed_probe(roster_from(bits,home(k),0,cap),final,k),at),found)


def inserted_registry_unique(bits: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],key: Nat,slot: Nat,
        homes: Pi[Nat,lambda k:Eq[home(k)<power_two(bits),True]],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        nonnull: Eq[key==0,False],valid: Eq[key==1,False],clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],
        chosen: Eq[managed_probe(roster_from(bits,home(key),0,power_two(bits)),read,key),Vacancy(slot)],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        i: Nat,ib: Eq[i<power_two(bits),True],j: Nat,jb: Eq[j<power_two(bits),True],apart: Eq[i==j,False],
        ilive: Eq[final_word(read,InsertAt(slot),key,i)==0,False],
        jlive: Eq[final_word(read,InsertAt(slot),key,j)==0,False]) -> Eq[
        final_word(read,InsertAt(slot),key,i)==final_word(read,InsertAt(slot),key,j),False]:
    final: Fn[Nat,Nat]=lambda q:final_word(read,InsertAt(slot),key,q)
    return managed_hits_distinct(bits,final,home,i,j,apart,
        inserted_registry_hits(bits,read,home,key,slot,homes,nonfull,nonnull,valid,clean,chosen,hits,i,ib,ilive),
        inserted_registry_hits(bits,read,home,key,slot,homes,nonfull,nonnull,valid,clean,chosen,hits,j,jb,jlive))
