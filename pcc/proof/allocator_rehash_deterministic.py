"""Deterministic physical destination schedule for the private grow loop.

The source-bound loop visits old rows in increasing physical order. Each
live row's destination is the masked probe over the already-copied keys.
No separately supplied placement function is needed for this model.
"""
from __future__ import annotations

from pcc.proof.allocator_rehash_source import actual_words, actual_count, live, word
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.allocator_rehash import append_words, append_live_word
from pcc.proof.allocator_rehash_induction import physical_prefix_count, vacancy_index
from pcc.proof.allocator_probe_roster_source import power_two, occupancy, roster_from
from pcc.proof.allocator_hash_probe_source import probe, Probe, remember
from pcc.proof.allocator_probe_roster import less_apart
from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true, nat_eq_of_eq
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Nothing, Maybe, absurd, trans, sym, cong
from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite


def destinations(n: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],query: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            if query==n-1:
                if live(keys(n-1)):
                    return vacancy_index(probe(roster_from(bits,home(n-1),0,power_two(bits)),
                        lambda q:actual_words(physical_rows(n-1),keys,keys,
                            lambda j:destinations(n-1,keys,bits,home,j),lambda _:0,q),
                        keys(n-1),Nothing()))
                return 0
            return destinations(n-1,keys,bits,home,query)


def destinations_stable(n: Nat,prefix: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        query: Nat,extent: Eq[prefix<=n,True],inside: Eq[query<prefix,True]) -> Eq[
        destinations(n,keys,bits,home,query),destinations(prefix,keys,bits,home,query)]:
    match known(n==prefix):
        case Inl(same):
            return rewrite(nat_eq_true(n,prefix,same),Refl())
        case Inr(other):
            match n:
                case 0:
                    return absurd(true_is_false(n==prefix,nat_eq_of_eq(n,prefix,linear(extent)),other))
                case _:
                    # If n != prefix and prefix <= n, prefix <= n-1.
                    match known(prefix<=n-1):
                        case Inr(no):
                            return absurd(true_is_false(n==prefix,nat_eq_of_eq(n,prefix,linear(extent,no)),other))
                        case Inl(bound):
                            away=less_apart(query,n-1,linear(inside,bound))
                            return rewrite(away,destinations_stable(n-1,prefix,keys,bits,home,query,bound,inside))


def physical_words_agree(n: Nat,keys: Fn[Nat,Nat],values: Fn[Nat,Nat],
        first: Fn[Nat,Nat],second: Fn[Nat,Nat],query: Nat,
        same: Pi[Nat,lambda j:Fn[Eq[j<n,True],Eq[first(j),second(j)]]]) -> Eq[
        actual_words(physical_rows(n),keys,values,first,lambda _:0,query),
        actual_words(physical_rows(n),keys,values,second,lambda _:0,query)]:
    match n:
        case 0:
            return Refl()
        case _:
            i=n-1
            rows=physical_rows(i)
            earlier: Pi[Nat,lambda j:Fn[Eq[j<i,True],Eq[first(j),second(j)]]] = lambda j:lambda bound:same(j)(linear(bound))
            match known(live(keys(i))):
                case Inr(skip):
                    left: Eq[actual_words(physical_rows(n),keys,values,first,lambda _:0,query),
                        actual_words(rows,keys,values,first,lambda _:0,query)] = trans(
                            append_words(rows,[i],keys,values,first,lambda _:0,query),rewrite(skip,Refl()))
                    right: Eq[actual_words(physical_rows(n),keys,values,second,lambda _:0,query),
                        actual_words(rows,keys,values,second,lambda _:0,query)] = trans(
                            append_words(rows,[i],keys,values,second,lambda _:0,query),rewrite(skip,Refl()))
                    return trans(left,trans(physical_words_agree(i,keys,values,first,second,query,earlier),sym(right)))
                case Inl(copy):
                    left=append_live_word(rows,i,keys,values,first,query,copy)
                    right=append_live_word(rows,i,keys,values,second,query,copy)
                    slot=same(i)(linear())
                    left_read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,values,first,lambda _:0,q)
                    right_read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,values,second,lambda _:0,q)
                    update=cong(lambda s:word(left_read,s,values(i),query),slot)
                    match known(query==second(i)):
                        case Inl(hit):
                            agreement: Eq[word(left_read,second(i),values(i),query),
                                word(right_read,second(i),values(i),query)] = rewrite(hit,Refl())
                            return trans(left,trans(update,trans(agreement,sym(right))))
                        case Inr(miss):
                            agreement: Eq[word(left_read,second(i),values(i),query),
                                word(right_read,second(i),values(i),query)] = rewrite(miss,
                                    physical_words_agree(i,keys,values,first,second,query,earlier))
                            return trans(left,trans(update,trans(agreement,sym(right))))


def probe_reads_agree(rows: list[Nat],first: Fn[Nat,Nat],second: Fn[Nat,Nat],target: Nat,
        remembered: Maybe[Nat],same: Pi[Nat,lambda q:Eq[first(q),second(q)]]) -> Eq[
        probe(rows,first,target,remembered),probe(rows,second,target,remembered)]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            value=same(i)
            zero_link=cong(lambda v:v==0,value)
            target_link=cong(lambda v:v==target,value)
            match known(second(i)==0):
                case Inl(zero):
                    return rewrite(trans(zero_link,zero),rewrite(zero,Refl()))
                case Inr(nonzero):
                    first_nonzero=trans(zero_link,nonzero)
                    match known(second(i)==target):
                        case Inl(hit):
                            return rewrite(first_nonzero,rewrite(nonzero,rewrite(trans(target_link,hit),rewrite(hit,Refl()))))
                        case Inr(miss):
                            first_miss=trans(target_link,miss)
                            old=cong(lambda v:remember(v,i,remembered),value)
                            step=cong(lambda saved:probe(rest,first,target,saved),old)
                            suffix=probe_reads_agree(rest,first,second,target,remember(second(i),i,remembered),same)
                            return rewrite(first_nonzero,rewrite(nonzero,rewrite(first_miss,rewrite(miss,trans(step,suffix)))))


def deterministic_selected(n: Nat,i: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        inside: Eq[i<n,True],copy: Eq[live(keys(i)),True]) -> Eq[
        vacancy_index(probe(roster_from(bits,home(i),0,power_two(bits)),
            lambda q:actual_words(physical_rows(i),keys,keys,
                lambda j:destinations(n,keys,bits,home,j),lambda _:0,q),keys(i),Nothing())),
        destinations(n,keys,bits,home,i)]:
    first: Fn[Nat,Nat] = lambda j:destinations(n,keys,bits,home,j)
    second: Fn[Nat,Nat] = lambda j:destinations(i,keys,bits,home,j)
    read: Fn[Nat,Nat] = lambda q:actual_words(physical_rows(i),keys,keys,first,lambda _:0,q)
    prior: Fn[Nat,Nat] = lambda q:actual_words(physical_rows(i),keys,keys,second,lambda _:0,q)
    stable: Pi[Nat,lambda j:Fn[Eq[j<i,True],Eq[first(j),second(j)]]] = lambda j:lambda bound:destinations_stable(
        n,i,keys,bits,home,j,linear(inside),bound)
    read_same: Pi[Nat,lambda q:Eq[read(q),prior(q)]] = lambda q:physical_words_agree(i,keys,keys,first,second,q,stable)
    selected=cong(vacancy_index,probe_reads_agree(roster_from(bits,home(i),0,power_two(bits)),
        read,prior,keys(i),Nothing(),read_same))
    own: Eq[destinations(i+1,keys,bits,home,i),
        vacancy_index(probe(roster_from(bits,home(i),0,power_two(bits)),prior,keys(i),Nothing()))] = rewrite(nat_eq_refl(i),rewrite(copy,Refl()))
    later=destinations_stable(n,i+1,keys,bits,home,i,linear(inside),linear())
    return trans(selected,trans(sym(own),sym(later)))


def deterministic_occupancy(n: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        capacity: Eq[n<=power_two(bits),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<n,True],Eq[home(i)<power_two(bits),True]]],
        distinct: Pi[Nat,lambda i:Fn[Eq[i<n,True],Fn[Eq[live(keys(i)),True],
            Pi[Nat,lambda j:Fn[Eq[j<i,True],Fn[Eq[live(keys(j)),True],Eq[keys(j)==keys(i),False]]]]]]]) -> Eq[
        occupancy(lambda q:actual_words(physical_rows(n),keys,keys,
            lambda i:destinations(n,keys,bits,home,i),lambda _:0,q),power_two(bits)),
        actual_count(physical_rows(n),keys,0)]:
    """The full physical fold derives occupancy with no placement premise."""
    return physical_prefix_count(n,n,keys,lambda i:destinations(n,keys,bits,home,i),bits,home,
        linear(),capacity,homes,distinct,lambda i:lambda bound:lambda copy:deterministic_selected(
            n,i,keys,bits,home,bound,copy))
