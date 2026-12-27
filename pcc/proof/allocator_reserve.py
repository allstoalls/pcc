"""Capacity and occupancy envelope for the actual locked reserve(16) path."""
from __future__ import annotations

from pcc.proof.allocator_reserve_source import reserve_loop, reserve_half, scale, grow_loop, advance, physical_rows
from pcc.proof.allocator_probe_roster import half_double, less_apart, nonfull_bounded_probe
from pcc.proof.allocator_probe_roster_source import occupancy, power_two, roster_from, completed, probe_loads
from pcc.proof.allocator_hash_probe_source import probe
from pcc.proof.allocator_rehash_source import word, actual_count, live
from pcc.proof.allocator_rehash import word_other, copied_count
from pcc.proof.arithmetic import nat_eq_true, nat_eq_of_eq
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.lists import length, kept, kept_append, length_append
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, And, Both, Empty, absurd, trans, sym, cong, Nothing, Or
from pcc.proof.runtime import Nat, Bool, Fn, linear, rewrite


def twice_half(n: Nat) -> Eq[(2*n)//2,n]:
    match half_double(n):
        case Both(half,_):
            return half


def reserve_one_round(count: Nat,half: Nat,low: Eq[count<=half,True],
        room: Eq[16<=half,True]) -> Eq[reserve_loop(count,half),2*reserve_half(count,half)]:
    start = twice_half(half)
    second: Eq[((2*half)*2)//2,2*half] = linear(twice_half(2*half))
    match known(half<count+16):
        case Inr(no):
            first: Eq[(2*half)//2<count+16,False] = rewrite(start,no)
            return rewrite(first,rewrite(no,Refl()))
        case Inl(yes):
            first: Eq[(2*half)//2<count+16,True] = rewrite(start,yes)
            enough: Eq[2*half<count+16,False] = linear(low,room)
            done: Eq[((2*half)*2)//2<count+16,False] = rewrite(second,enough)
            return rewrite(first,rewrite(done,rewrite(yes,linear())))


def reservation_room(count: Nat,half: Nat,low: Eq[count<=half,True],
        room: Eq[16<=half,True]) -> Eq[count+16<=reserve_half(count,half),True]:
    match known(half<count+16):
        case Inl(grow):
            return rewrite(grow,linear(low,room))
        case Inr(stay):
            return rewrite(stay,linear(stay))


def selected_bounds(count: Nat,half: Nat) -> And[
        Eq[half<=reserve_half(count,half),True],
        Eq[reserve_half(count,half)<=2*half,True]]:
    match known(half<count+16):
        case Inl(grow):
            return rewrite(grow,Both(linear(),linear()))
        case Inr(stay):
            return rewrite(stay,Both(linear(),linear()))


def grow_scale_lower(base: Nat,steps: Nat) -> Eq[base<=scale(base,steps),True]:
    match steps:
        case 0:
            return linear()
        case _:
            return linear(grow_scale_lower(2*base,steps-1))


def grow_exact(base: Nat,steps: Nat,positive: Eq[0<base,True]) -> Eq[
        grow_loop(base,steps),scale(base,steps)]:
    match steps:
        case 0:
            not_more: Eq[base<base,False] = linear()
            return rewrite(not_more,Refl())
        case _:
            more: Eq[base<scale(2*base,steps-1),True] = linear(grow_scale_lower(2*base,steps-1),positive)
            return rewrite(more,grow_exact(2*base,steps-1,linear(positive)))


def scale_double(base: Nat,steps: Nat) -> Eq[scale(2*base,steps),2*scale(base,steps)]:
    match steps:
        case 0:
            return Refl()
        case _:
            return scale_double(2*base,steps-1)


def advance_bound(count: Nat,fresh: list[Bool]) -> Eq[advance(count,fresh)<=count+length(fresh),True]:
    match fresh:
        case []:
            return linear()
        case [head,*rest]:
            match head:
                case True:
                    return linear(advance_bound(count+1,rest))
                case False:
                    return linear(advance_bound(count,rest))


def batch_nonfull(count: Nat,half: Nat,start: Nat,fresh: list[Bool],
        prior: Eq[start<=count,True],low: Eq[count<=half,True],room: Eq[16<=half,True],
        prefix: Eq[length(fresh)<=16,True]) -> And[
        Eq[advance(start,fresh)<=reserve_half(count,half),True],
        Eq[advance(start,fresh)<reserve_loop(count,half),True]]:
    fits: Eq[advance(start,fresh)<=reserve_half(count,half),True] = linear(
        advance_bound(start,fresh),prior,prefix,reservation_room(count,half,low,room))
    match selected_bounds(count,half):
        case Both(lower,_):
            return Both(fits,rewrite(reserve_one_round(count,half,low,room),linear(fits,lower,room)))


def allocation_arithmetic(count: Nat,half: Nat,low: Eq[count<=half,True],
        room: Eq[16<=half,True],bound: Eq[half<=72057594037927936,True]) -> And[
        Eq[count+16<9223372036854775808,True],
        Eq[64+reserve_loop(count,half)*16+65535<9223372036854775808,True]]:
    match selected_bounds(count,half):
        case Both(_,upper):
            return Both(linear(low,bound),rewrite(reserve_one_round(count,half,low,room),linear(upper,bound)))


# Link the projected counter to the actual key array. The published counter
# is assumed equal to the initial physical occupancy; these lemmas preserve
# that equality across a single successful bind. Span publication and
# source-bound counter writes are covered by allocator_hash_probe.


def occupancy_outside(read: Fn[Nat,Nat],slot: Nat,value: Nat,n: Nat,
        outside: Eq[n<=slot,True]) -> Eq[occupancy(lambda i:word(read,slot,value,i),n),occupancy(read,n)]:
    match n:
        case 0:
            return Refl()
        case _:
            away = less_apart(n-1,slot,linear(outside))
            read_same = word_other(read,slot,value,n-1,away)
            prior = occupancy_outside(read,slot,value,n-1,linear(outside))
            match known(read(n-1)==0):
                case Inl(zero):
                    return rewrite(read_same,rewrite(zero,prior))
                case Inr(occupied):
                    return rewrite(read_same,rewrite(occupied,linear(prior)))


def earlier_slot(slot: Nat,n: Nat,inside: Eq[slot<n+1,True],
        away: Eq[n==slot,False]) -> Eq[slot<n,True]:
    match known(slot<n):
        case Inl(yes):
            return yes
        case Inr(no):
            equal: Eq[n,slot] = linear(inside,no)
            return absurd(true_is_false(n==slot,nat_eq_of_eq(n,slot,equal),away))


def occupancy_fill_empty(read: Fn[Nat,Nat],slot: Nat,value: Nat,n: Nat,
        inside: Eq[slot<n,True],empty: Eq[read(slot),0],nonzero: Eq[value==0,False]) -> Eq[
        occupancy(lambda i:word(read,slot,value,i),n),occupancy(read,n)+1]:
    match n:
        case 0:
            bad: Empty = linear(inside)
            return absurd(bad)
        case _:
            match known((n-1)==slot):
                case Inl(same):
                    equal = nat_eq_true(n-1,slot,same)
                    old = trans(cong(read,equal),empty)
                    prior = occupancy_outside(read,slot,value,n-1,linear(equal))
                    return rewrite(same,rewrite(nonzero,rewrite(old,rewrite(prior,Refl()))))
                case Inr(away):
                    read_same = word_other(read,slot,value,n-1,away)
                    earlier = earlier_slot(slot,n-1,inside,away)
                    prior = occupancy_fill_empty(read,slot,value,n-1,earlier,empty,nonzero)
                    match known(read(n-1)==0):
                        case Inl(zero):
                            return rewrite(read_same,rewrite(zero,prior))
                        case Inr(occupied):
                            return rewrite(read_same,rewrite(occupied,linear(prior)))


def occupancy_reuse(read: Fn[Nat,Nat],slot: Nat,value: Nat,n: Nat,
        inside: Eq[slot<n,True],old_nonzero: Eq[read(slot)==0,False],nonzero: Eq[value==0,False]) -> Eq[
        occupancy(lambda i:word(read,slot,value,i),n),occupancy(read,n)]:
    match n:
        case 0:
            bad: Empty = linear(inside)
            return absurd(bad)
        case _:
            match known((n-1)==slot):
                case Inl(same):
                    equal = nat_eq_true(n-1,slot,same)
                    old = trans(cong(lambda k:read(k)==0,equal),old_nonzero)
                    prior = occupancy_outside(read,slot,value,n-1,linear(equal))
                    return rewrite(same,rewrite(nonzero,rewrite(old,rewrite(prior,Refl()))))
                case Inr(away):
                    read_same = word_other(read,slot,value,n-1,away)
                    earlier = earlier_slot(slot,n-1,inside,away)
                    prior = occupancy_reuse(read,slot,value,n-1,earlier,old_nonzero,nonzero)
                    match known(read(n-1)==0):
                        case Inl(zero):
                            return rewrite(read_same,rewrite(zero,prior))
                        case Inr(occupied):
                            return rewrite(read_same,rewrite(occupied,linear(prior)))




def selected_scale(count: Nat,k: Nat,low: Eq[count<=scale(128,k),True],
        room: Eq[16<=scale(128,k),True]) -> Or[
        Eq[reserve_loop(count,scale(128,k)),scale(256,k)],
        Eq[reserve_loop(count,scale(128,k)),scale(256,k+1)]]:
    half = scale(128,k)
    exact = reserve_one_round(count,half,low,room)
    original = scale_double(128,k)
    match known(half<count+16):
        case Inr(stay):
            chosen: Eq[reserve_half(count,scale(128,k)),scale(128,k)] = rewrite(stay,Refl())
            return Inl(linear(exact,chosen,original))
        case Inl(grow):
            doubled = scale_double(256,k)
            chosen: Eq[reserve_half(count,scale(128,k)),2*scale(128,k)] = rewrite(grow,Refl())
            return Inr(linear(exact,chosen,original,doubled))


def reserved_prefix_probe(count: Nat,half: Nat,start: Nat,fresh: list[Bool],
        bits: Nat,home: Nat,read: Fn[Nat,Nat],target: Nat,
        prior: Eq[start<=count,True],low: Eq[count<=half,True],room: Eq[16<=half,True],
        prefix: Eq[length(fresh)<=16,True],
        cap: Eq[reserve_loop(count,half),power_two(bits)],
        actual: Eq[occupancy(read,power_two(bits)),advance(start,fresh)],
        home_inside: Eq[home<power_two(bits),True]) -> And[
        Eq[completed(probe(roster_from(bits,home,0,power_two(bits)),read,target,Nothing())),True],
        Eq[probe_loads(roster_from(bits,home,0,power_two(bits)),read,target)<=power_two(bits),True]]:
    match batch_nonfull(count,half,start,fresh,prior,low,room,prefix):
        case Both(_,nonfull):
            return nonfull_bounded_probe(bits,home,read,target,home_inside,linear(cap,actual,nonfull))




def physical_live_bound(read: Fn[Nat,Nat],n: Nat) -> Eq[
        length(kept(physical_rows(n),lambda i:live(read(i))))<=occupancy(read,n),True]:
    match n:
        case 0:
            return Refl()
        case _:
            pred: Fn[Nat,Bool] = lambda i:live(read(i))
            split=kept_append(physical_rows(n-1),[n-1],pred)
            lengths=length_append(kept(physical_rows(n-1),pred),kept([n-1],pred))
            total: Eq[length(kept(physical_rows(n),pred)),
                length(kept(physical_rows(n-1),pred))+length(kept([n-1],pred))] = trans(
                    cong(lambda xs:length(xs),split),lengths)
            prior=physical_live_bound(read,n-1)
            match known(read(n-1)==0):
                case Inl(zero):
                    tail: Eq[length(kept([n-1],pred)),0] = rewrite(zero,Refl())
                    return rewrite(zero,linear(total,prior,tail))
                case Inr(nonzero):
                    match known(live(read(n-1))):
                        case Inl(yes):
                            tail: Eq[length(kept([n-1],pred)),1] = rewrite(yes,Refl())
                            return rewrite(nonzero,linear(total,prior,tail))
                        case Inr(no):
                            tail: Eq[length(kept([n-1],pred)),0] = rewrite(no,Refl())
                            return rewrite(nonzero,linear(total,prior,tail))


def actual_rehash_count_bound(read: Fn[Nat,Nat],n: Nat) -> Eq[
        actual_count(physical_rows(n),read,0)<=occupancy(read,n),True]:
    return rewrite(copied_count(physical_rows(n),read),physical_live_bound(read,n))


def scale_power(k: Nat) -> Eq[scale(1,k),power_two(k)]:
    match k:
        case 0:
            return Refl()
        case _:
            return trans(scale_double(1,k-1),cong(lambda n:2*n,scale_power(k-1)))


def capacity_power(k: Nat) -> Eq[scale(256,k),power_two(k+8)]:
    return scale_power(k+8)


def selected_power(count: Nat,k: Nat,low: Eq[count<=scale(128,k),True]) -> Or[
        Eq[reserve_loop(count,scale(128,k)),power_two(k+8)],
        Eq[reserve_loop(count,scale(128,k)),power_two(k+1+8)]]:
    room: Eq[16<=scale(128,k),True] = linear(grow_scale_lower(128,k))
    match selected_scale(count,k,low,room):
        case Inl(stay):
            return Inl(trans(stay,capacity_power(k)))
        case Inr(grow):
            return Inr(trans(grow,capacity_power(k+1)))
