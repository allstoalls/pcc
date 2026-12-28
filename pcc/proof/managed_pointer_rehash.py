"""Managed-pointer probe and private rehash compose with the finite roster."""
from __future__ import annotations

from pcc.proof.managed_pointer_rehash_source import managed_probe, managed_words
from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy
from pcc.proof.allocator_probe_roster_source import power_two, roster_from, occupancy, completed, probe_loads, vacancy_is_empty
from pcc.proof.allocator_probe_roster import nonfull_bounded_probe, rehash_nonfull_absent_empty
from pcc.proof.allocator_rehash_source import actual_words, live, word
from pcc.proof.allocator_rehash import no_tombstones
from pcc.proof.allocator_rehash_deterministic import destinations, probe_reads_agree
from pcc.proof.allocator_rehash_from_reachability import copied_row_actual_vacancy
from pcc.proof.allocator_rehash_fold_reachability import copied_prefix_key_hit
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, And, Both, Nothing, trans, sym, cong
from pcc.proof.runtime import Nat, Fn, Pi, rewrite


def probe_agrees(rows: list[Nat],read: Fn[Nat,Nat],target: Nat,
        no_marker: Pi[Nat,lambda q:Eq[read(q)==1,False]]) -> Eq[
        managed_probe(rows,read,target),probe(rows,read,target,Nothing())]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            match known(read(i)==0):
                case Inl(empty):
                    return rewrite(empty,Refl())
                case Inr(nonempty):
                    match known(read(i)==target):
                        case Inl(hit):
                            return rewrite(nonempty,rewrite(hit,Refl()))
                        case Inr(miss):
                            return rewrite(nonempty,rewrite(miss,rewrite(no_marker(i),probe_agrees(rest,read,target,no_marker))))


def managed_nonfull_completes(bits: Nat,home: Nat,read: Fn[Nat,Nat],target: Nat,
        inside: Eq[home<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        no_marker: Pi[Nat,lambda q:Eq[read(q)==1,False]]) -> And[
        Eq[completed(managed_probe(roster_from(bits,home,0,power_two(bits)),read,target)),True],
        Eq[probe_loads(roster_from(bits,home,0,power_two(bits)),read,target)<=power_two(bits),True]]:
    match nonfull_bounded_probe(bits,home,read,target,inside,nonfull):
        case Both(done,bound):
            return Both(trans(cong(completed,probe_agrees(roster_from(bits,home,0,power_two(bits)),read,target,no_marker)),done),bound)


def managed_absent_finds_empty(bits: Nat,home: Nat,read: Fn[Nat,Nat],target: Nat,
        inside: Eq[home<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        absent: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==target,False]]],
        no_marker: Pi[Nat,lambda q:Eq[read(q)==1,False]]) -> Eq[
        vacancy_is_empty(managed_probe(roster_from(bits,home,0,power_two(bits)),read,target),read),True]:
    actual=probe_agrees(roster_from(bits,home,0,power_two(bits)),read,target,no_marker)
    return trans(cong(lambda v:vacancy_is_empty(v,read),actual),rehash_nonfull_absent_empty(bits,home,read,target,inside,nonfull,absent,lambda q:lambda _:no_marker(q)))


def words_agree(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],read: Fn[Nat,Nat],query: Nat,
        no_marker: Pi[Nat,lambda q:Eq[keys(q)==1,False]]) -> Eq[
        managed_words(rows,keys,destination,read,query),actual_words(rows,keys,keys,destination,read,query)]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            match known(keys(i)==0):
                case Inl(empty):
                    return rewrite(empty,words_agree(rest,keys,destination,read,query,no_marker))
                case Inr(nonempty):
                    return rewrite(nonempty,rewrite(no_marker(i),words_agree(rest,keys,destination,
                        lambda q:word(read,destination(i),keys(i),q),query,no_marker)))


def managed_private_probe(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],roster: list[Nat],target: Nat,
        no_marker: Pi[Nat,lambda q:Eq[keys(q)==1,False]]) -> Eq[
        managed_probe(roster,lambda q:managed_words(rows,keys,destination,lambda _:0,q),target),
        probe(roster,lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),target,Nothing())]:
    old: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    new: Fn[Nat,Nat] = lambda q:managed_words(rows,keys,destination,lambda _:0,q)
    equal: Pi[Nat,lambda q:Eq[new(q),old(q)]] = lambda q:words_agree(rows,keys,destination,lambda _:0,q,no_marker)
    clean: Pi[Nat,lambda q:Eq[new(q)==1,False]] = lambda q:trans(cong(lambda v:v==1,equal(q)),no_tombstones(rows,keys,destination,lambda _:0,q,Refl()))
    return trans(probe_agrees(roster,new,target,clean),probe_reads_agree(roster,new,old,target,Nothing(),equal))


def managed_copy_slot(limit: Nat,i: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],old_roster: Fn[Nat,list[Nat]],
        bound: Eq[i<limit,True],capacity: Eq[limit<=power_two(bits),True],copy: Eq[live(keys(i)),True],
        homes: Pi[Nat,lambda j:Fn[Eq[j<limit,True],Eq[home(j)<power_two(bits),True]]],
        no_marker: Pi[Nat,lambda q:Eq[keys(q)==1,False]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[managed_probe(old_roster(keys(q)),keys,keys(q)),Hit(q)]]]) -> And[
        Eq[managed_probe(roster_from(bits,home(i),0,power_two(bits)),
            lambda q:managed_words(physical_rows(i),keys,lambda j:destinations(limit,keys,bits,home,j),lambda _:0,q),keys(i)),
            Vacancy(destinations(limit,keys,bits,home,i))],
        And[Eq[destinations(limit,keys,bits,home,i)<power_two(bits),True],
            Eq[managed_words(physical_rows(i),keys,lambda j:destinations(limit,keys,bits,home,j),lambda _:0,
                destinations(limit,keys,bits,home,i)),0]]]:
    old_hit: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
        Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]] = lambda q:lambda b:lambda l:trans(
            sym(probe_agrees(old_roster(keys(q)),keys,keys(q),no_marker)),reachable(q)(b)(l))
    destination: Fn[Nat,Nat] = lambda j:destinations(limit,keys,bits,home,j)
    match copied_row_actual_vacancy(limit,i,keys,bits,home,old_roster,bound,capacity,copy,homes,old_hit):
        case Both(vacancy,Both(inside,empty)):
            return Both(trans(managed_private_probe(physical_rows(i),keys,destination,
                roster_from(bits,home(i),0,power_two(bits)),keys(i),no_marker),vacancy),
                Both(inside,trans(words_agree(physical_rows(i),keys,destination,lambda _:0,destination(i),no_marker),empty)))


def managed_copied_prefix_hit(n: Nat,limit: Nat,j: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],extent: Eq[n<=limit,True],bound: Eq[j<n,True],
        capacity: Eq[limit<=power_two(bits),True],copy: Eq[live(keys(j)),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Eq[home(i)<power_two(bits),True]]],
        no_marker: Pi[Nat,lambda q:Eq[keys(q)==1,False]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[managed_probe(old_roster(keys(q)),keys,keys(q)),Hit(q)]]]) -> Eq[
        managed_probe(roster_from(bits,home(j),0,power_two(bits)),
            lambda q:managed_words(physical_rows(n),keys,lambda i:destinations(limit,keys,bits,home,i),lambda _:0,q),keys(j)),
        Hit(destinations(limit,keys,bits,home,j))]:
    old_hit: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
        Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]] = lambda q:lambda b:lambda l:trans(
            sym(probe_agrees(old_roster(keys(q)),keys,keys(q),no_marker)),reachable(q)(b)(l))
    return trans(managed_private_probe(physical_rows(n),keys,lambda i:destinations(limit,keys,bits,home,i),
        roster_from(bits,home(j),0,power_two(bits)),keys(j),no_marker),
        copied_prefix_key_hit(n,limit,j,keys,bits,home,old_roster,extent,bound,capacity,copy,homes,old_hit))
