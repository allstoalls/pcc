"""Every old live row remains reachable through the complete private grow fold.

Compose the exact physical copy step with induction over all old rows,
including tombstone/empty skips. This is old-live-row to new-slot
reachability, with the inverse invariant for every live new slot. The
new table remains private; concurrent publication is a separate obligation.
"""
from __future__ import annotations

from pcc.proof.allocator_rehash_from_reachability import copied_first_or_later_key_hit, copied_row_preserves_reachability
from pcc.proof.allocator_rehash_deterministic import destinations, probe_reads_agree
from pcc.proof.allocator_rehash import append_words, append_live_word, word_here, word_other
from pcc.proof.allocator_rehash_source import actual_words, live, word
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.allocator_hash_probe_source import Hit, probe
from pcc.proof.allocator_probe_roster_source import roster_from, power_two
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.loops import known
from pcc.proof.collector_refinement import distinct, true_is_false
from pcc.proof.prelude import Eq, Refl, Both, Nothing, Inl, Inr, Empty, absurd, trans, sym, cong
from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite


def before_last(j: Nat,i: Nat,bound: Eq[j<i+1,True],apart: Eq[j==i,False]) -> Eq[j<i,True]:
    match known(j<i):
        case Inl(yes):
            return yes
        case Inr(no):
            same: Eq[j,i] = linear(bound,no)
            return absurd(distinct(j,i,apart,same))


def copied_prefix_key_hit(n: Nat,limit: Nat,j: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],extent: Eq[n<=limit,True],bound: Eq[j<n,True],
        capacity: Eq[limit<=power_two(bits),True],copy: Eq[live(keys(j)),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Eq[home(i)<power_two(bits),True]]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]]) -> Eq[
        probe(roster_from(bits,home(j),0,power_two(bits)),
            lambda q:actual_words(physical_rows(n),keys,keys,
                lambda i:destinations(limit,keys,bits,home,i),lambda _:0,q),keys(j),Nothing()),
            Hit(destinations(limit,keys,bits,home,j))]:
    match n:
        case 0:
            impossible: Empty = linear(bound)
            return absurd(impossible)
        case _:
            i=n-1
            match known(j==i):
                case Inl(same):
                    eq=nat_eq_true(j,i,same)
                    live_row: Eq[live(keys(i)),True] = rewrite(sym(eq),copy)
                    hit=copied_first_or_later_key_hit(limit,i,keys,bits,home,old_roster,linear(extent),
                        capacity,live_row,homes,reachable)
                    return rewrite(eq,hit)
                case Inr(earlier):
                    prior=copied_prefix_key_hit(i,limit,j,keys,bits,home,old_roster,linear(extent),
                        before_last(j,i,bound,earlier),capacity,copy,homes,reachable)
                    destination: Fn[Nat,Nat] = lambda k:destinations(limit,keys,bits,home,k)
                    old: Fn[Nat,Nat] = lambda q:actual_words(physical_rows(i),keys,keys,destination,lambda _:0,q)
                    new: Fn[Nat,Nat] = lambda q:actual_words(physical_rows(n),keys,keys,destination,lambda _:0,q)
                    roster=roster_from(bits,home(j),0,power_two(bits))
                    match known(live(keys(i))):
                        case Inl(copied):
                            match copied_row_preserves_reachability(limit,i,keys,bits,home,old_roster,
                                linear(extent),capacity,copied,homes,reachable,roster,keys(j),destination(j),prior):
                                case Both(_,survives):
                                    return survives
                        case Inr(skipped):
                            same_words: Pi[Nat,lambda q:Eq[new(q),old(q)]] = lambda q:trans(
                                append_words(physical_rows(i),[i],keys,keys,destination,lambda _:0,q),rewrite(skipped,Refl()))
                            return trans(probe_reads_agree(roster,new,old,keys(j),Nothing(),same_words),prior)



def all_copied_slots_reachable(n: Nat,limit: Nat,query: Nat,keys: Fn[Nat,Nat],bits: Nat,
        new_home: Fn[Nat,Nat],old_roster: Fn[Nat,list[Nat]],extent: Eq[n<=limit,True],
        capacity: Eq[limit<=power_two(bits),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Eq[new_home(keys(i))<power_two(bits),True]]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]],
        resident: Eq[live(actual_words(physical_rows(n),keys,keys,
            lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i),lambda _:0,query)),True]) -> Eq[
        probe(roster_from(bits,new_home(actual_words(physical_rows(n),keys,keys,
            lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i),lambda _:0,query)),0,power_two(bits)),
            lambda q:actual_words(physical_rows(n),keys,keys,lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i),lambda _:0,q),
            actual_words(physical_rows(n),keys,keys,lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i),lambda _:0,query),
            Nothing()),Hit(query)]:
    match n:
        case 0:
            return absurd(true_is_false(False,resident,Refl()))
        case _:
            i=n-1
            home: Fn[Nat,Nat] = lambda j:new_home(keys(j))
            destination: Fn[Nat,Nat] = lambda j:destinations(limit,keys,bits,home,j)
            old: Fn[Nat,Nat] = lambda q:actual_words(physical_rows(i),keys,keys,destination,lambda _:0,q)
            new: Fn[Nat,Nat] = lambda q:actual_words(physical_rows(n),keys,keys,destination,lambda _:0,q)
            match known(live(keys(i))):
                case Inr(skipped):
                    same: Pi[Nat,lambda q:Eq[new(q),old(q)]] = lambda q:trans(
                        append_words(physical_rows(i),[i],keys,keys,destination,lambda _:0,q),rewrite(skipped,Refl()))
                    old_live: Eq[live(old(query)),True] = rewrite(sym(same(query)),resident)
                    previous=all_copied_slots_reachable(i,limit,query,keys,bits,new_home,old_roster,
                        linear(extent),capacity,homes,reachable,old_live)
                    hit=trans(probe_reads_agree(roster_from(bits,new_home(old(query)),0,power_two(bits)),
                        new,old,old(query),Nothing(),same),previous)
                    return rewrite(same(query),hit)
                case Inl(copy):
                    after=append_live_word(physical_rows(i),i,keys,keys,destination,query,copy)
                    match known(query==destination(i)):
                        case Inl(equal):
                            at=nat_eq_true(query,destination(i),equal)
                            value: Eq[new(query),keys(i)] = trans(after,rewrite(at,word_here(old,destination(i),keys(i))))
                            found=copied_first_or_later_key_hit(limit,i,keys,bits,home,old_roster,
                                linear(extent),capacity,copy,homes,reachable)
                            return rewrite(value,trans(found,cong(Hit,sym(at))))
                        case Inr(away):
                            unchanged: Eq[new(query),old(query)] = trans(after,word_other(old,destination(i),keys(i),query,away))
                            old_live: Eq[live(old(query)),True] = rewrite(sym(unchanged),resident)
                            previous=all_copied_slots_reachable(i,limit,query,keys,bits,new_home,old_roster,
                                linear(extent),capacity,homes,reachable,old_live)
                            match copied_row_preserves_reachability(limit,i,keys,bits,home,old_roster,
                                linear(extent),capacity,copy,homes,reachable,
                                roster_from(bits,new_home(old(query)),0,power_two(bits)),old(query),query,previous):
                                case Both(_,survives):
                                    return rewrite(unchanged,survives)
