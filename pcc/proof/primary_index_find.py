"""Exact physical tracked-index query through the side or hash path.

A source query after admitted allocator/shard resolution reads the
actual acquire side word or the finite physical hash roster. The
source hash-path result equals the canonical probe, and a nonfull
table rules out exhausted. The same proof bounds the source key reads
by capacity, not by a guessed O(1) worst-case for the fallback.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,Out,Done,Unfinished,cell
from pcc.proof.collector_refinement import reads_ptr,reads_count,look
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.runtime import nonneg,rewrite
from pcc.proof.allocator_hash_probe_source import Probe,Hit,Vacancy,Exhausted
from pcc.proof.allocator_probe_roster_source import power_two,roster_from,occupancy,completed,probe_loads
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_rehash import managed_nonfull_completes
from pcc.proof.primary_index_find_source import hash_scan,primary_find


def key_ptr(n:Nat)->Ptr:
    return Null() if n==0 else At(n,0)


def answer(m:Memory,result:Probe,values:Fn[Nat,Ptr])->Out[Ptr]:
    match result:
        case Hit(i):return Done(m,values(i))
        case Vacancy(_):return Done(m,Null())
        case Exhausted():return Unfinished()


def actual_scan(m:Memory,slots:Nat,roster:list[Nat],target:Nat,read:Fn[Nat,Nat],values:Fn[Nat,Ptr],
        keys:Pi[Nat,lambda i:Eq[cell(m,At(slots,0),i*16),Link(key_ptr(read(i)))]],
        payload:Pi[Nat,lambda i:Fn[Eq[read(i)==target,True],Eq[cell(m,At(slots,0),i*16+8),Link(values(i))]]])->Eq[
            hash_scan(m,At(slots,0),At(target,0),roster),answer(m,managed_probe(roster,read,target),values)]:
    match roster:
        case []:return Refl()
        case [i,*rest]:
            loaded=reads_ptr(m,At(slots,0),i*16,key_ptr(read(i)),keys(i))
            match look(read(i)==0):
                case Inl(empty):return rewrite(loaded,rewrite(empty,Refl()))
                case Inr(occupied):
                    match look(read(i)==target):
                        case Inl(found):
                            return rewrite(loaded,rewrite(occupied,rewrite(found,reads_ptr(m,At(slots,0),i*16+8,values(i),payload(i)(found)))))
                        case Inr(other):
                            return rewrite(loaded,rewrite(occupied,rewrite(other,actual_scan(m,slots,rest,target,read,values,keys,payload))))


def primary_side(m:Memory,target:Nat,b:Nat,o:Nat,slots_cell:Ptr,cap_cell:Ptr,bits:Nat,home:Nat,node:Ptr,
        word:Eq[m.heap(b)(o),Link(node)])->Eq[
            primary_find(m,At(target,0),At(b,o),slots_cell,cap_cell,bits,home),Done(m,node)]:
    return reads_ptr(m,At(b,o),0,node,word)


def primary_hash(m:Memory,target:Nat,slots:Nat,slots_cell:Ptr,cap_cell:Ptr,bits:Nat,home:Nat,
        read:Fn[Nat,Nat],values:Fn[Nat,Ptr],
        slot_word:Eq[cell(m,slots_cell,0),Link(At(slots,0))],
        cap_word:Eq[cell(m,cap_cell,0),Count(nonneg(power_two(bits)))],
        keys:Pi[Nat,lambda i:Eq[cell(m,At(slots,0),i*16),Link(key_ptr(read(i)))]],
        payload:Pi[Nat,lambda i:Fn[Eq[read(i)==target,True],Eq[cell(m,At(slots,0),i*16+8),Link(values(i))]]],
        inside:Eq[home<power_two(bits),True],nonfull:Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        no_marker:Pi[Nat,lambda q:Eq[read(q)==1,False]])->And[
            Eq[primary_find(m,At(target,0),Null(),slots_cell,cap_cell,bits,home),
                answer(m,managed_probe(roster_from(bits,home,0,power_two(bits)),read,target),values)],
            And[Eq[completed(managed_probe(roster_from(bits,home,0,power_two(bits)),read,target)),True],
                Eq[probe_loads(roster_from(bits,home,0,power_two(bits)),read,target)<=power_two(bits),True]]]:
    ran=actual_scan(m,slots,roster_from(bits,home,0,power_two(bits)),target,read,values,keys,payload)
    actual:Eq[primary_find(m,At(target,0),Null(),slots_cell,cap_cell,bits,home),
        answer(m,managed_probe(roster_from(bits,home,0,power_two(bits)),read,target),values)]=rewrite(
            reads_ptr(m,slots_cell,0,At(slots,0),slot_word),
            rewrite(reads_count(m,cap_cell,0,nonneg(power_two(bits)),cap_word),rewrite(nat_eq_refl(power_two(bits)),ran)))
    return Both(actual,managed_nonfull_completes(bits,home,read,target,inside,nonfull,no_marker))
