"""A nonfull stable power-of-two hash table reaches an empty slot within capacity."""
from __future__ import annotations

from pcc.proof.allocator_probe_roster_source import (
    power_two, low_bits, next_index, physical_index, position, distance, occupancy, zero_slot,
    roster_from, probe_loads, completed, vacant, vacancy_is_empty,
)
from pcc.proof.arithmetic import monus_back, nat_eq_true, nat_eq_refl, nat_eq_of_eq, zero_add
from pcc.proof.division import division, mod_less
from pcc.proof.loops import known
from pcc.proof.allocator_hash_probe_source import probe, remember, vacancy, Hit, Vacancy
from pcc.proof.prelude import Eq, Refl, Inl, Inr, And, Both, Empty, absurd, Maybe, Just, Nothing, monus, trans, sym, cong
from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite


def power_positive(bits: Nat) -> Eq[0<power_two(bits),True]:
    match bits:
        case 0:
            return Refl()
        case _:
            return linear(power_positive(bits-1))


def half_double(n: Nat) -> And[Eq[(2*n)//2,n],Eq[(2*n)%2,0]]:
    d = division(2*n,2,Refl())
    r = mod_less(2*n,2,Refl())
    match known((2*n)//2<n):
        case Inl(smaller):
            bad: Empty = linear(d,r,smaller)
            return absurd(bad)
        case Inr(not_smaller):
            match known(n<(2*n)//2):
                case Inl(larger):
                    bad: Empty = linear(d,larger)
                    return absurd(bad)
                case Inr(not_larger):
                    return Both(linear(not_smaller,not_larger),linear(d,not_smaller,not_larger))


def low_in_range(bits: Nat,value: Nat,inside: Eq[value<power_two(bits),True]) -> Eq[
        low_bits(bits,value),value]:
    match bits:
        case 0:
            return linear(inside)
        case _:
            d = division(value,2,Refl())
            half: Eq[value//2<power_two(bits-1),True] = linear(d,inside)
            return linear(d,low_in_range(bits-1,value//2,half))


def low_at_capacity(bits: Nat) -> Eq[low_bits(bits,power_two(bits)),0]:
    match bits:
        case 0:
            return Refl()
        case _:
            match half_double(power_two(bits-1)):
                case Both(q,r):
                    return rewrite(q,rewrite(r,rewrite(low_at_capacity(bits-1),Refl())))


def successor_in_range(bits: Nat,index: Nat,inside: Eq[index+1<power_two(bits),True]) -> Eq[
        next_index(bits,index),index+1]:
    return low_in_range(bits,index+1,inside)


def successor_wrap(bits: Nat,index: Nat,last: Eq[index+1,power_two(bits)]) -> Eq[next_index(bits,index),0]:
    return rewrite(last,low_at_capacity(bits))


def position_inside(cap: Nat,home: Nat,t: Nat,h: Eq[home<cap,True],off: Eq[t<cap,True]) -> Eq[
        position(cap,home,t)<cap,True]:
    match known(home+t<cap):
        case Inl(yes):
            return rewrite(yes,yes)
        case Inr(no):
            back = monus_back(home+t,cap,linear(no))
            return rewrite(no,linear(back,h,off))


def next_position(bits: Nat,home: Nat,t: Nat,
        h: Eq[home<power_two(bits),True],step: Eq[t+1<power_two(bits),True]) -> Eq[
        next_index(bits,position(power_two(bits),home,t)),position(power_two(bits),home,t+1)]:
    cap = power_two(bits)
    match known(home+t<cap):
        case Inl(before):
            match known(home+(t+1)<cap):
                case Inl(after):
                    room: Eq[(home+t)+1<cap,True] = linear(after)
                    return rewrite(before,rewrite(after,linear(successor_in_range(bits,home+t,room))))
                case Inr(after):
                    last: Eq[home+t+1,cap] = linear(before,after)
                    end: Eq[monus(home+(t+1),cap),0] = linear(monus_back(home+(t+1),cap,linear(after)),last)
                    return rewrite(before,rewrite(after,trans(successor_wrap(bits,home+t,last),sym(end))))
        case Inr(before):
            after: Eq[home+(t+1)<cap,False] = linear(before)
            here = monus_back(home+t,cap,linear(before))
            there = monus_back(home+(t+1),cap,linear(after))
            room: Eq[monus(home+t,cap)+1<cap,True] = linear(h,step,here)
            return rewrite(before,rewrite(after,trans(successor_in_range(bits,monus(home+t,cap),room),
                linear(here,there))))


def physical_position(bits: Nat,home: Nat,t: Nat,h: Eq[home<power_two(bits),True],
        inside: Eq[t<power_two(bits),True]) -> Eq[
        physical_index(bits,home,t),position(power_two(bits),home,t)]:
    match t:
        case 0:
            return rewrite(h,Refl())
        case _:
            old = physical_position(bits,home,t-1,h,linear(inside))
            return trans(cong(lambda x:next_index(bits,x),old),next_position(bits,home,t-1,h,inside))


def less_apart(a: Nat,b: Nat,less: Eq[a<b,True]) -> Eq[a==b,False]:
    match known(a==b):
        case Inr(no):
            return no
        case Inl(yes):
            equal = nat_eq_true(a,b,yes)
            bad: Empty = linear(less,equal)
            return absurd(bad)


def greater_apart(a: Nat,b: Nat,greater: Eq[b<a,True]) -> Eq[a==b,False]:
    match known(a==b):
        case Inr(no):
            return no
        case Inl(yes):
            equal = nat_eq_true(a,b,yes)
            bad: Empty = linear(greater,equal)
            return absurd(bad)


def positions_distinct(cap: Nat,home: Nat,a: Nat,b: Nat,h: Eq[home<cap,True],
        ordered: Eq[a<b,True],inside: Eq[b<cap,True]) -> Eq[
        position(cap,home,a)==position(cap,home,b),False]:
    match known(home+a<cap):
        case Inl(a_low):
            match known(home+b<cap):
                case Inl(b_low):
                    return rewrite(a_low,rewrite(b_low,less_apart(home+a,home+b,linear(ordered))))
                case Inr(b_high):
                    back_b = monus_back(home+b,cap,linear(b_high))
                    return rewrite(a_low,rewrite(b_high,
                        greater_apart(home+a,monus(home+b,cap),linear(back_b,inside))))
        case Inr(a_high):
            b_high: Eq[home+b<cap,False] = linear(a_high,ordered)
            back_a = monus_back(home+a,cap,linear(a_high))
            back_b = monus_back(home+b,cap,linear(b_high))
            return rewrite(a_high,rewrite(b_high,
                less_apart(monus(home+a,cap),monus(home+b,cap),linear(back_a,back_b,ordered))))


def distance_inside(cap: Nat,home: Nat,slot: Nat,h: Eq[home<cap,True],
        s: Eq[slot<cap,True]) -> Eq[distance(cap,home,slot)<cap,True]:
    match known(slot<home):
        case Inl(low):
            back = monus_back(cap,home,linear(h))
            return rewrite(low,linear(back,low))
        case Inr(high):
            back = monus_back(slot,home,linear(high))
            return rewrite(high,linear(back,s))


def distance_round_trip(cap: Nat,home: Nat,slot: Nat,h: Eq[home<cap,True],
        s: Eq[slot<cap,True]) -> Eq[position(cap,home,distance(cap,home,slot)),slot]:
    match known(slot<home):
        case Inl(low):
            back = monus_back(cap,home,linear(h))
            wraps: Eq[home+(monus(cap,home)+slot)<cap,False] = linear(back)
            back2 = monus_back(home+(monus(cap,home)+slot),cap,linear(wraps))
            return rewrite(low,rewrite(wraps,linear(back,back2)))
        case Inr(high):
            back = monus_back(slot,home,linear(high))
            inside: Eq[home+monus(slot,home)<cap,True] = linear(back,s)
            return rewrite(high,rewrite(inside,linear(back)))


def physical_exhaustive(bits: Nat,home: Nat,slot: Nat,h: Eq[home<power_two(bits),True],
        s: Eq[slot<power_two(bits),True]) -> And[
        Eq[distance(power_two(bits),home,slot)<power_two(bits),True],
        Eq[physical_index(bits,home,distance(power_two(bits),home,slot)),slot]]:
    cap=power_two(bits)
    inside=distance_inside(cap,home,slot,h,s)
    return Both(inside,trans(physical_position(bits,home,distance(cap,home,slot),h,inside),
        distance_round_trip(cap,home,slot,h,s)))


def physical_distinct(bits: Nat,home: Nat,a: Nat,b: Nat,h: Eq[home<power_two(bits),True],
        order: Eq[a<b,True],inside: Eq[b<power_two(bits),True]) -> Eq[
        physical_index(bits,home,a)==physical_index(bits,home,b),False]:
    pa=physical_position(bits,home,a,h,linear(order,inside))
    pb=physical_position(bits,home,b,h,inside)
    return rewrite(pa,rewrite(pb,positions_distinct(power_two(bits),home,a,b,h,order,inside)))


def nonfull_zero(read: Fn[Nat,Nat],n: Nat,nonfull: Eq[occupancy(read,n)<n,True]) -> And[
        Eq[zero_slot(read,n)<n,True],Eq[read(zero_slot(read,n)),0]]:
    match n:
        case 0:
            bad: Empty = linear(nonfull)
            return absurd(bad)
        case _:
            match known(read(n-1)==0):
                case Inl(zero):
                    return rewrite(zero,Both(linear(),nat_eq_true(read(n-1),0,zero)))
                case Inr(used):
                    count: Eq[occupancy(read,n),occupancy(read,n-1)+1] = rewrite(used,Refl())
                    smaller: Eq[occupancy(read,n-1)<n-1,True] = linear(nonfull,count)
                    match nonfull_zero(read,n-1,smaller):
                        case Both(inside,empty):
                            return rewrite(used,Both(linear(inside),empty))


def nonfull_probe_bound(bits: Nat,home: Nat,read: Fn[Nat,Nat],h: Eq[home<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True]) -> And[
        Eq[distance(power_two(bits),home,zero_slot(read,power_two(bits)))<power_two(bits),True],
        Eq[read(physical_index(bits,home,distance(power_two(bits),home,zero_slot(read,power_two(bits))))),0]]:
    cap=power_two(bits)
    match nonfull_zero(read,cap,nonfull):
        case Both(inside,empty):
            match physical_exhaustive(bits,home,zero_slot(read,cap),h,inside):
                case Both(bound,reaches):
                    return Both(bound,trans(cong(read,reaches),empty))


def load_bound(bits: Nat,home: Nat,start: Nat,count: Nat,read: Fn[Nat,Nat],target: Nat) -> Eq[
        probe_loads(roster_from(bits,home,start,count),read,target)<=count,True]:
    match count:
        case 0:
            return Refl()
        case _:
            index=physical_index(bits,home,start)
            match known(read(index)==0 or read(index)==target):
                case Inl(stop):
                    return rewrite(stop,linear())
                case Inr(advance):
                    return rewrite(advance,linear(load_bound(bits,home,start+1,count-1,read,target)))


def found_empty_completes(bits: Nat,home: Nat,start: Nat,count: Nat,offset: Nat,
        read: Fn[Nat,Nat],target: Nat,first: Maybe[Nat],inside: Eq[offset<count,True],
        empty: Eq[read(physical_index(bits,home,start+offset)),0]) -> Eq[
        completed(probe(roster_from(bits,home,start,count),read,target,first)),True]:
    match count,offset:
        case (0,_):
            bad: Empty = linear(inside)
            return absurd(bad)
        case (_,0):
            zero=nat_eq_of_eq(read(physical_index(bits,home,start)),0,empty)
            match first:
                case Nothing():
                    return rewrite(zero,Refl())
                case Just(slot):
                    return rewrite(zero,Refl())
        case (_,_):
            index=physical_index(bits,home,start)
            match known(read(index)==0):
                case Inl(zero):
                    match first:
                        case Nothing():
                            return rewrite(zero,Refl())
                        case Just(slot):
                            return rewrite(zero,Refl())
                case Inr(nonzero):
                    match known(read(index)==target):
                        case Inl(hit):
                            return rewrite(nonzero,rewrite(hit,Refl()))
                        case Inr(miss):
                            same: Eq[(start+1)+(offset-1),start+offset] = linear()
                            later: Eq[read(physical_index(bits,home,(start+1)+(offset-1))),0] = rewrite(same,empty)
                            return rewrite(nonzero,rewrite(miss,found_empty_completes(bits,home,start+1,count-1,
                                offset-1,read,target,remember(read(index),index,first),linear(inside),later)))


def nonfull_bounded_probe(bits: Nat,home: Nat,read: Fn[Nat,Nat],target: Nat,
        h: Eq[home<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True]) -> And[
        Eq[completed(probe(roster_from(bits,home,0,power_two(bits)),read,target,Nothing())),True],
        Eq[probe_loads(roster_from(bits,home,0,power_two(bits)),read,target)<=power_two(bits),True]]:
    cap=power_two(bits)
    offset=distance(cap,home,zero_slot(read,cap))
    match nonfull_probe_bound(bits,home,read,h,nonfull):
        case Both(bound,zero):
            # The natural addition is recursive on its second operand.
            first: Eq[read(physical_index(bits,home,0+offset)),0] = rewrite(zero_add(offset),zero)
            return Both(found_empty_completes(bits,home,0,cap,offset,read,target,Nothing(),bound,first),
                load_bound(bits,home,0,cap,read,target))



def physical_inside(bits: Nat,home: Nat,offset: Nat,h: Eq[home<power_two(bits),True],
        inside: Eq[offset<power_two(bits),True]) -> Eq[physical_index(bits,home,offset)<power_two(bits),True]:
    return rewrite(physical_position(bits,home,offset,h,inside),position_inside(power_two(bits),home,offset,h,inside))


def absent_empty_vacancy(bits: Nat,home: Nat,start: Nat,count: Nat,offset: Nat,read: Fn[Nat,Nat],
        target: Nat,first: Maybe[Nat],h: Eq[home<power_two(bits),True],
        extent: Eq[start+count<=power_two(bits),True],inside: Eq[offset<count,True],
        empty: Eq[read(physical_index(bits,home,start+offset)),0],
        absent: Pi[Nat,lambda i:Fn[Eq[i<power_two(bits),True],Eq[read(i)==target,False]]]) -> Eq[
        vacant(probe(roster_from(bits,home,start,count),read,target,first)),True]:
    match count,offset:
        case (0,_):
            bad: Empty = linear(inside)
            return absurd(bad)
        case (_,0):
            zero=nat_eq_of_eq(read(physical_index(bits,home,start)),0,empty)
            match first:
                case Nothing():
                    return rewrite(zero,Refl())
                case Just(slot):
                    return rewrite(zero,Refl())
        case (_,_):
            index=physical_index(bits,home,start)
            match known(read(index)==0):
                case Inl(zero):
                    match first:
                        case Nothing():
                            return rewrite(zero,Refl())
                        case Just(slot):
                            return rewrite(zero,Refl())
                case Inr(nonzero):
                    bounded=physical_inside(bits,home,start,h,linear(extent))
                    miss=absent(index)(bounded)
                    same: Eq[(start+1)+(offset-1),start+offset] = linear()
                    later: Eq[read(physical_index(bits,home,(start+1)+(offset-1))),0] = rewrite(same,empty)
                    return rewrite(nonzero,rewrite(miss,absent_empty_vacancy(bits,home,start+1,count-1,
                        offset-1,read,target,remember(read(index),index,first),h,linear(extent),linear(inside),later,absent)))


def nonfull_absent_probe(bits: Nat,home: Nat,read: Fn[Nat,Nat],target: Nat,
        h: Eq[home<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        absent: Pi[Nat,lambda i:Fn[Eq[i<power_two(bits),True],Eq[read(i)==target,False]]]) -> And[
        Eq[vacant(probe(roster_from(bits,home,0,power_two(bits)),read,target,Nothing())),True],
        Eq[probe_loads(roster_from(bits,home,0,power_two(bits)),read,target)<=power_two(bits),True]]:
    cap=power_two(bits)
    offset=distance(cap,home,zero_slot(read,cap))
    match nonfull_probe_bound(bits,home,read,h,nonfull):
        case Both(bound,zero):
            first: Eq[read(physical_index(bits,home,0+offset)),0] = rewrite(zero_add(offset),zero)
            return Both(absent_empty_vacancy(bits,home,0,cap,offset,read,target,Nothing(),h,linear(zero_add(cap)),bound,first,absent),
                load_bound(bits,home,0,cap,read,target))

def absent_fresh_empty_slot(bits: Nat,home: Nat,start: Nat,count: Nat,offset: Nat,read: Fn[Nat,Nat],
        target: Nat,h: Eq[home<power_two(bits),True],
        extent: Eq[start+count<=power_two(bits),True],inside: Eq[offset<count,True],
        empty: Eq[read(physical_index(bits,home,start+offset)),0],
        absent: Pi[Nat,lambda i:Fn[Eq[i<power_two(bits),True],Eq[read(i)==target,False]]],
        no_tomb: Pi[Nat,lambda i:Fn[Eq[i<power_two(bits),True],Eq[read(i)==1,False]]]) -> Eq[
        vacancy_is_empty(probe(roster_from(bits,home,start,count),read,target,Nothing()),read),True]:
    match count,offset:
        case (0,_):
            bad: Empty = linear(inside)
            return absurd(bad)
        case (_,0):
            zero=nat_eq_of_eq(read(physical_index(bits,home,start)),0,empty)
            return rewrite(zero,zero)
        case (_,_):
            index=physical_index(bits,home,start)
            match known(read(index)==0):
                case Inl(zero):
                    return rewrite(zero,zero)
                case Inr(nonzero):
                    bounded=physical_inside(bits,home,start,h,linear(extent))
                    miss=absent(index)(bounded)
                    live=no_tomb(index)(bounded)
                    same: Eq[(start+1)+(offset-1),start+offset] = linear()
                    later: Eq[read(physical_index(bits,home,(start+1)+(offset-1))),0] = rewrite(same,empty)
                    return rewrite(nonzero,rewrite(miss,rewrite(live,absent_fresh_empty_slot(bits,home,start+1,count-1,
                        offset-1,read,target,h,linear(extent),linear(inside),later,absent,no_tomb))))


def rehash_nonfull_absent_empty(bits: Nat,home: Nat,read: Fn[Nat,Nat],target: Nat,
        h: Eq[home<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        absent: Pi[Nat,lambda i:Fn[Eq[i<power_two(bits),True],Eq[read(i)==target,False]]],
        no_tomb: Pi[Nat,lambda i:Fn[Eq[i<power_two(bits),True],Eq[read(i)==1,False]]]) -> Eq[
        vacancy_is_empty(probe(roster_from(bits,home,0,power_two(bits)),read,target,Nothing()),read),True]:
    cap=power_two(bits)
    offset=distance(cap,home,zero_slot(read,cap))
    match nonfull_probe_bound(bits,home,read,h,nonfull):
        case Both(bound,zero):
            first: Eq[read(physical_index(bits,home,0+offset)),0] = rewrite(zero_add(offset),zero)
            return absent_fresh_empty_slot(bits,home,0,cap,offset,read,target,h,linear(zero_add(cap)),bound,first,absent,no_tomb)
