"""Stable private rehash prefix and per-insertion reachability."""
from __future__ import annotations
from pcc.proof.allocator_rehash_source import (
    actual_words, actual_count, untouched, word, live, published, origin, origin_value,
)
from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy, clear, occupied
from pcc.proof.allocator_hash_probe import first_hit, first_empty
from pcc.proof.arithmetic import band_left, band_right, nat_eq_refl, nat_eq_true, nat_eq_of_eq, not_true, zero_add
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.lists import kept, length, append
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Nothing, Just, Maybe, And, Both, cong, trans, sym, absurd, Empty
from pcc.proof.runtime import Bool, Fn, Nat, Pi, linear, rewrite
from pcc.proof.allocator_probe_roster import rehash_nonfull_absent_empty
from pcc.proof.allocator_probe_roster_source import power_two, occupancy, roster_from, vacancy_is_empty


def count_exact(rows: list[Nat],keys: Fn[Nat,Nat],total: Nat) -> Eq[
        actual_count(rows,keys,total),total+length(kept(rows,lambda i:live(keys(i))))]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            match known(live(keys(i))):
                case Inl(yes):
                    return rewrite(yes,linear(count_exact(rest,keys,total+1)))
                case Inr(no):
                    return rewrite(no,count_exact(rest,keys,total))


def copied_count(rows: list[Nat],keys: Fn[Nat,Nat]) -> Eq[
        actual_count(rows,keys,0),length(kept(rows,lambda i:live(keys(i))))]:
    return trans(count_exact(rows,keys,0),zero_add(length(kept(rows,lambda i:live(keys(i))))))


def word_here(read: Fn[Nat,Nat],slot: Nat,value: Nat) -> Eq[word(read,slot,value,slot),value]:
    return rewrite(nat_eq_refl(slot),Refl())


def word_other(read: Fn[Nat,Nat],slot: Nat,value: Nat,query: Nat,apart: Eq[query==slot,False]) -> Eq[
        word(read,slot,value,query),read(query)]:
    return rewrite(apart,Refl())


def unchanged(rows: list[Nat],keys: Fn[Nat,Nat],values: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        read: Fn[Nat,Nat],query: Nat,apart: Eq[untouched(rows,keys,destination,query),True]) -> Eq[
        actual_words(rows,keys,values,destination,read,query),read(query)]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(no):
                    reduced: Eq[untouched(rows,keys,destination,query),untouched(rest,keys,destination,query)] = rewrite(no,Refl())
                    return rewrite(no,unchanged(rest,keys,values,destination,read,query,trans(sym(reduced),apart)))
                case Inl(yes):
                    reduced: Eq[untouched(rows,keys,destination,query),not (query==destination(i)) and untouched(rest,keys,destination,query)] = rewrite(yes,Refl())
                    condition = trans(sym(reduced),apart)
                    disjoint = not_true(query==destination(i),band_left(not (query==destination(i)),
                        untouched(rest,keys,destination,query),condition))
                    later = band_right(not (query==destination(i)),untouched(rest,keys,destination,query),condition)
                    return rewrite(yes,trans(unchanged(rest,keys,values,destination,
                        lambda q:word(read,destination(i),values(i),q),query,later),
                        word_other(read,destination(i),values(i),query,disjoint)))


def copied_row(prefix: list[Nat],i: Nat,tail: list[Nat],keys: Fn[Nat,Nat],values: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],read: Fn[Nat,Nat],yes: Eq[live(keys(i)),True],
        apart: Eq[untouched(tail,keys,destination,destination(i)),True]) -> Eq[
        actual_words(append(prefix,[i,*tail]),keys,values,destination,read,destination(i)),values(i)]:
    match prefix:
        case []:
            return rewrite(yes,trans(unchanged(tail,keys,values,destination,
                lambda q:word(read,destination(i),values(i),q),destination(i),apart),
                word_here(read,destination(i),values(i))))
        case [other,*rest]:
            match known(live(keys(other))):
                case Inl(hit):
                    return rewrite(hit,copied_row(rest,i,tail,keys,values,destination,
                        lambda q:word(read,destination(other),values(other),q),yes,apart))
                case Inr(miss):
                    return rewrite(miss,copied_row(rest,i,tail,keys,values,destination,read,yes,apart))


def copied_pair_key(prefix: list[Nat],i: Nat,tail: list[Nat],keys: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],yes: Eq[live(keys(i)),True],
        apart: Eq[untouched(tail,keys,destination,destination(i)),True]) -> Eq[
        actual_words(append(prefix,[i,*tail]),keys,keys,destination,lambda _:0,destination(i)),keys(i)]:
    return copied_row(prefix,i,tail,keys,keys,destination,lambda _:0,yes,apart)


def copied_pair_span(prefix: list[Nat],i: Nat,tail: list[Nat],keys: Fn[Nat,Nat],spans: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],yes: Eq[live(keys(i)),True],
        apart: Eq[untouched(tail,keys,destination,destination(i)),True]) -> Eq[
        actual_words(append(prefix,[i,*tail]),keys,spans,destination,lambda _:0,destination(i)),spans(i)]:
    return copied_row(prefix,i,tail,keys,spans,destination,lambda _:0,yes,apart)


def no_tombstones(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],read: Fn[Nat,Nat],
        query: Nat,prior: Eq[read(query)==1,False]) -> Eq[
        actual_words(rows,keys,keys,destination,read,query)==1,False]:
    match rows:
        case []:
            return prior
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(no):
                    return rewrite(no,no_tombstones(rest,keys,destination,read,query,prior))
                case Inl(yes):
                    not_tomb = not_true(keys(i)==1,band_right(not(keys(i)==0),not(keys(i)==1),yes))
                    match known(query==destination(i)):
                        case Inl(hit):
                            next_prior: Eq[word(read,destination(i),keys(i),query)==1,False] = rewrite(hit,not_tomb)
                            return rewrite(yes,no_tombstones(rest,keys,destination,
                                lambda q:word(read,destination(i),keys(i),q),query,next_prior))
                        case Inr(miss):
                            next_prior: Eq[word(read,destination(i),keys(i),query)==1,False] = rewrite(miss,prior)
                            return rewrite(yes,no_tombstones(rest,keys,destination,
                                lambda q:word(read,destination(i),keys(i),q),query,next_prior))


def empty_slot_does_not_overlap(read: Fn[Nat,Nat],slot: Nat,i: Nat,
        empty: Eq[read(slot),0],nonempty: Eq[read(i)==0,False]) -> Eq[i==slot,False]:
    match known(i==slot):
        case Inr(different):
            return different
        case Inl(same):
            equal = cong(read,nat_eq_true(i,slot,same))
            contradiction = true_is_false(read(i)==0,nat_eq_of_eq(read(i),0,trans(equal,empty)),nonempty)
            return absurd(contradiction)


def clear_survives(prefix: list[Nat],read: Fn[Nat,Nat],target: Nat,slot: Nat,value: Nat,
        empty: Eq[read(slot),0],path: Eq[clear(prefix,read,target),True]) -> Eq[
        clear(prefix,lambda q:word(read,slot,value,q),target),True]:
    match prefix:
        case []:
            return Refl()
        case [i,*rest]:
            nonempty = not_true(read(i)==0,band_left(not (read(i)==0),
                not (read(i)==target) and clear(rest,read,target),path))
            later = band_right(not (read(i)==0),not (read(i)==target) and clear(rest,read,target),path)
            not_hit = not_true(read(i)==target,band_left(not (read(i)==target),clear(rest,read,target),later))
            good = band_right(not (read(i)==target),clear(rest,read,target),later)
            apart = empty_slot_does_not_overlap(read,slot,i,empty,nonempty)
            old = word_other(read,slot,value,i,apart)
            return rewrite(old,rewrite(nonempty,rewrite(not_hit,clear_survives(rest,read,target,slot,value,empty,good))))


def occupied_is_clear(prefix: list[Nat],read: Fn[Nat,Nat],target: Nat,
        path: Eq[occupied(prefix,read,target),True]) -> Eq[clear(prefix,read,target),True]:
    match prefix:
        case []:
            return Refl()
        case [i,*rest]:
            nonempty = not_true(read(i)==0,band_left(not (read(i)==0),
                not (read(i)==target) and (not (read(i)==1) and occupied(rest,read,target)),path))
            middle = band_right(not (read(i)==0),
                not (read(i)==target) and (not (read(i)==1) and occupied(rest,read,target)),path)
            not_hit = not_true(read(i)==target,band_left(not (read(i)==target),
                not (read(i)==1) and occupied(rest,read,target),middle))
            last = band_right(not (read(i)==target),not (read(i)==1) and occupied(rest,read,target),middle)
            good = band_right(not (read(i)==1),occupied(rest,read,target),last)
            return rewrite(nonempty,rewrite(not_hit,occupied_is_clear(rest,read,target,good)))


def new_key_reachable(prefix: list[Nat],slot: Nat,tail: list[Nat],read: Fn[Nat,Nat],key: Nat,
        path: Eq[occupied(prefix,read,key),True],empty: Eq[read(slot),0],
        nonempty: Eq[key==0,False]) -> Eq[
        probe(append(prefix,[slot,*tail]),lambda q:word(read,slot,key,q),key,Nothing()),Hit(slot)]:
    stable = clear_survives(prefix,read,key,slot,key,empty,occupied_is_clear(prefix,read,key,path))
    return first_hit(prefix,slot,tail,lambda q:word(read,slot,key,q),key,Nothing(),stable,nonempty,
        word_here(read,slot,key))


def old_key_reachable(prefix: list[Nat],i: Nat,tail: list[Nat],read: Fn[Nat,Nat],target: Nat,
        slot: Nat,value: Nat,path: Eq[clear(prefix,read,target),True],
        hit: Eq[read(i),target],nonempty: Eq[target==0,False],empty: Eq[read(slot),0]) -> Eq[
        probe(append(prefix,[i,*tail]),lambda q:word(read,slot,value,q),target,Nothing()),Hit(i)]:
    old_nonempty: Eq[read(i)==0,False] = rewrite(hit,nonempty)
    apart = empty_slot_does_not_overlap(read,slot,i,empty,old_nonempty)
    old = word_other(read,slot,value,i,apart)
    return first_hit(prefix,i,tail,lambda q:word(read,slot,value,q),target,Nothing(),
        clear_survives(prefix,read,target,slot,value,empty,path),nonempty,trans(old,hit))


def null_allocation_no_publish(old: Nat,new: Nat) -> Eq[published(False,old,new),old]:
    return Refl()


def exact_origin(rows: list[Nat],keys: Fn[Nat,Nat],values: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        read: Fn[Nat,Nat],query: Nat,initial: Nat,prior: Maybe[Nat],
        observed: Eq[read(query),origin_value(prior,values,initial)]) -> Eq[
        actual_words(rows,keys,values,destination,read,query),
        origin_value(origin(rows,keys,destination,query,prior),values,initial)]:
    match rows:
        case []:
            return observed
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(no):
                    return rewrite(no,exact_origin(rest,keys,values,destination,read,query,initial,prior,observed))
                case Inl(yes):
                    match known(query==destination(i)):
                        case Inl(hit):
                            now: Eq[word(read,destination(i),values(i),query),origin_value(Just(i),values,initial)] = rewrite(hit,Refl())
                            return rewrite(yes,rewrite(hit,exact_origin(rest,keys,values,destination,
                                lambda q:word(read,destination(i),values(i),q),query,initial,Just(i),now)))
                        case Inr(miss):
                            now: Eq[word(read,destination(i),values(i),query),origin_value(prior,values,initial)] = rewrite(miss,observed)
                            return rewrite(yes,rewrite(miss,exact_origin(rest,keys,values,destination,
                                lambda q:word(read,destination(i),values(i),q),query,initial,prior,now)))


def exact_pair_origin(rows: list[Nat],keys: Fn[Nat,Nat],spans: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],query: Nat) -> And[
        Eq[actual_words(rows,keys,keys,destination,lambda _:0,query),
           origin_value(origin(rows,keys,destination,query,Nothing()),keys,0)],
        Eq[actual_words(rows,keys,spans,destination,lambda _:0,query),
           origin_value(origin(rows,keys,destination,query,Nothing()),spans,0)]]:
    return Both(exact_origin(rows,keys,keys,destination,lambda _:0,query,0,Nothing(),Refl()),
                exact_origin(rows,keys,spans,destination,lambda _:0,query,0,Nothing(),Refl()))


def vacancy_then_reachable(prefix: list[Nat],slot: Nat,tail: list[Nat],read: Fn[Nat,Nat],key: Nat,
        path: Eq[occupied(prefix,read,key),True],empty: Eq[read(slot),0],
        nonempty: Eq[key==0,False]) -> And[
        Eq[probe(append(prefix,[slot,*tail]),read,key,Nothing()),Vacancy(slot)],
        Eq[probe(append(prefix,[slot,*tail]),lambda q:word(read,slot,key,q),key,Nothing()),Hit(slot)]]:
    return Both(first_empty(prefix,slot,tail,read,key,path,empty),
                new_key_reachable(prefix,slot,tail,read,key,path,empty,nonempty))


def nonzero_survives(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        read: Fn[Nat,Nat],query: Nat,prior: Eq[read(query)==0,False]) -> Eq[
        actual_words(rows,keys,keys,destination,read,query)==0,False]:
    """Every private rehash write is a live key, never an empty marker."""
    match rows:
        case []:
            return prior
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(skip):
                    return rewrite(skip,nonzero_survives(rest,keys,destination,read,query,prior))
                case Inl(copy):
                    positive = not_true(keys(i)==0,band_left(not(keys(i)==0),not(keys(i)==1),copy))
                    match known(query==destination(i)):
                        case Inl(hit):
                            now: Eq[word(read,destination(i),keys(i),query)==0,False] = rewrite(hit,positive)
                            return rewrite(copy,nonzero_survives(rest,keys,destination,
                                lambda q:word(read,destination(i),keys(i),q),query,now))
                        case Inr(miss):
                            now: Eq[word(read,destination(i),keys(i),query)==0,False] = rewrite(miss,prior)
                            return rewrite(copy,nonzero_survives(rest,keys,destination,
                                lambda q:word(read,destination(i),keys(i),q),query,now))


def empty_destination_untouched(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        read: Fn[Nat,Nat],query: Nat,
        empty: Eq[actual_words(rows,keys,keys,destination,read,query),0]) -> Eq[
        untouched(rows,keys,destination,query),True]:
    """A vacant destination cannot overlap any earlier copied live row."""
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(skip):
                    reduced: Eq[actual_words(rows,keys,keys,destination,read,query),
                        actual_words(rest,keys,keys,destination,read,query)] = rewrite(skip,Refl())
                    return rewrite(skip,empty_destination_untouched(rest,keys,destination,read,query,
                        trans(sym(reduced),empty)))
                case Inl(copy):
                    new_read: Fn[Nat,Nat] = lambda q:word(read,destination(i),keys(i),q)
                    reduced: Eq[actual_words(rows,keys,keys,destination,read,query),
                        actual_words(rest,keys,keys,destination,new_read,query)] = rewrite(copy,Refl())
                    suffix_empty = trans(sym(reduced),empty)
                    match known(query==destination(i)):
                        case Inl(hit):
                            positive = not_true(keys(i)==0,band_left(not(keys(i)==0),not(keys(i)==1),copy))
                            now: Eq[new_read(query)==0,False] = rewrite(hit,positive)
                            conflict = nonzero_survives(rest,keys,destination,new_read,query,now)
                            return absurd(true_is_false(actual_words(rest,keys,keys,destination,new_read,query)==0,
                                nat_eq_of_eq(actual_words(rest,keys,keys,destination,new_read,query),0,suffix_empty),conflict))
                        case Inr(miss):
                            return rewrite(copy,rewrite(miss,
                                empty_destination_untouched(rest,keys,destination,new_read,query,suffix_empty)))


def prior_keys_differ(rows: list[Nat],keys: Fn[Nat,Nat],target: Nat) -> Bool:
    match rows:
        case []:
            return True
        case [i,*rest]:
            if live(keys(i)):
                return not(keys(i)==target) and prior_keys_differ(rest,keys,target)
            return prior_keys_differ(rest,keys,target)


def absent_key_survives(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        read: Fn[Nat,Nat],query: Nat,target: Nat,prior: Eq[read(query)==target,False],
        different: Eq[prior_keys_differ(rows,keys,target),True]) -> Eq[
        actual_words(rows,keys,keys,destination,read,query)==target,False]:
    """No fresh-table key can equal an uncopied, distinct old live key."""
    match rows:
        case []:
            return prior
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(skip):
                    reduced: Eq[prior_keys_differ(rows,keys,target),prior_keys_differ(rest,keys,target)] = rewrite(skip,Refl())
                    return rewrite(skip,absent_key_survives(rest,keys,destination,read,query,target,
                        prior,trans(sym(reduced),different)))
                case Inl(copy):
                    reduced: Eq[prior_keys_differ(rows,keys,target),
                        not(keys(i)==target) and prior_keys_differ(rest,keys,target)] = rewrite(copy,Refl())
                    both = trans(sym(reduced),different)
                    distinct = not_true(keys(i)==target,band_left(not(keys(i)==target),
                        prior_keys_differ(rest,keys,target),both))
                    later = band_right(not(keys(i)==target),prior_keys_differ(rest,keys,target),both)
                    new_read: Fn[Nat,Nat] = lambda q:word(read,destination(i),keys(i),q)
                    match known(query==destination(i)):
                        case Inl(hit):
                            now: Eq[new_read(query)==target,False] = rewrite(hit,distinct)
                            return rewrite(copy,absent_key_survives(rest,keys,destination,new_read,query,target,now,later))
                        case Inr(miss):
                            now: Eq[new_read(query)==target,False] = rewrite(miss,prior)
                            return rewrite(copy,absent_key_survives(rest,keys,destination,new_read,query,target,now,later))


def zeroed_prefix_absent(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],query: Nat,
        target: Nat,nonzero: Eq[0==target,False],different: Eq[prior_keys_differ(rows,keys,target),True]) -> Eq[
        actual_words(rows,keys,keys,destination,lambda _:0,query)==target,False]:
    return absent_key_survives(rows,keys,destination,lambda _:0,query,target,nonzero,different)


def prefix_probe_finds_unused_slot(rows: list[Nat],keys: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],bits: Nat,home: Nat,target: Nat,
        home_inside: Eq[home<power_two(bits),True],
        nonfull: Eq[occupancy(lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),
            power_two(bits))<power_two(bits),True],
        distinct: Eq[prior_keys_differ(rows,keys,target),True],
        nonzero: Eq[0==target,False]) -> Eq[
        vacancy_is_empty(probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),target,Nothing()),
            lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)),True]:
    """Combine the physical cyclic probe with absence and no tombstones."""
    read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    absent: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==target,False]]] = lambda q:lambda bound:zeroed_prefix_absent(
        rows,keys,destination,q,target,nonzero,distinct)
    no_tomb: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==1,False]]] = lambda q:lambda bound:no_tombstones(
        rows,keys,destination,lambda _:0,q,Refl())
    return rehash_nonfull_absent_empty(bits,home,read,target,home_inside,nonfull,absent,no_tomb)


def prefix_probe_destination_disjoint(rows: list[Nat],keys: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],bits: Nat,home: Nat,target: Nat,slot: Nat,
        home_inside: Eq[home<power_two(bits),True],
        nonfull: Eq[occupancy(lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),
            power_two(bits))<power_two(bits),True],
        distinct: Eq[prior_keys_differ(rows,keys,target),True],
        nonzero: Eq[0==target,False],
        selected: Eq[probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),target,Nothing()),Vacancy(slot)]) -> Eq[
        untouched(rows,keys,destination,slot),True]:
    read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    vacant = prefix_probe_finds_unused_slot(rows,keys,destination,bits,home,target,
        home_inside,nonfull,distinct,nonzero)
    same = cong(lambda result:vacancy_is_empty(result,read),selected)
    is_empty: Eq[read(slot)==0,True] = trans(sym(same),vacant)
    return empty_destination_untouched(rows,keys,destination,lambda _:0,slot,
        nat_eq_true(read(slot),0,is_empty))


def append_words(rows: list[Nat],tail: list[Nat],keys: Fn[Nat,Nat],values: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],read: Fn[Nat,Nat],query: Nat) -> Eq[
        actual_words(append(rows,tail),keys,values,destination,read,query),
        actual_words(tail,keys,values,destination,
            lambda q:actual_words(rows,keys,values,destination,read,q),query)]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(skip):
                    return rewrite(skip,append_words(rest,tail,keys,values,destination,read,query))
                case Inl(copy):
                    return rewrite(copy,append_words(rest,tail,keys,values,destination,
                        lambda q:word(read,destination(i),values(i),q),query))


def append_live_word(rows: list[Nat],i: Nat,keys: Fn[Nat,Nat],values: Fn[Nat,Nat],
        destination: Fn[Nat,Nat],query: Nat,copy: Eq[live(keys(i)),True]) -> Eq[
        actual_words(append(rows,[i]),keys,values,destination,lambda _:0,query),
        word(lambda q:actual_words(rows,keys,values,destination,lambda _:0,q),
            destination(i),values(i),query)]:
    first = append_words(rows,[i],keys,values,destination,lambda _:0,query)
    return trans(first,rewrite(copy,Refl()))


def append_count(rows: list[Nat],tail: list[Nat],keys: Fn[Nat,Nat],total: Nat) -> Eq[
        actual_count(append(rows,tail),keys,total),
        actual_count(tail,keys,actual_count(rows,keys,total))]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(skip):
                    return rewrite(skip,append_count(rest,tail,keys,total))
                case Inl(copy):
                    return rewrite(copy,append_count(rest,tail,keys,total+1))


def append_live_count(rows: list[Nat],i: Nat,keys: Fn[Nat,Nat],
        copy: Eq[live(keys(i)),True]) -> Eq[
        actual_count(append(rows,[i]),keys,0),actual_count(rows,keys,0)+1]:
    return trans(append_count(rows,[i],keys,0),rewrite(copy,Refl()))
