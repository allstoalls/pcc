"""Derive a completed finite move trace from the real nonfull scan."""
from __future__ import annotations
from pcc.proof.managed_pointer_remove_source import (
    Scan, ReachedEmpty, ScanExhausted, scan, scan_completed, scan_moves,
    prepend_move, move_selected, valid_moves, live_moves, final_words, final_count,
    multiplicity, token,
)
from pcc.proof.managed_pointer_remove import completed_removal_identity, completed_removal_count
from pcc.proof.allocator_probe_roster_source import power_two, physical_index, occupancy, zero_slot, distance
from pcc.proof.allocator_probe_roster import (
    physical_inside, physical_distinct, nonfull_probe_bound, physical_exhaustive,
    nonfull_zero, power_positive,
)
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_rehash import word_other
from pcc.proof.arithmetic import nat_eq_true, nat_eq_of_eq, not_true, monus_back
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Empty, absurd, And, Both, trans, sym, cong, monus
from pcc.proof.runtime import Nat, Fn, Bool, linear, rewrite


def prepended_done(probe: Nat,result: Scan) -> Eq[scan_completed(prepend_move(probe,result)),scan_completed(result)]:
    match result:
        case ReachedEmpty(_):
            return Refl()
        case ScanExhausted(_):
            return Refl()


def prepended_moves(probe: Nat,result: Scan) -> Eq[scan_moves(prepend_move(probe,result)),[probe,*scan_moves(result)]]:
    match result:
        case ReachedEmpty(_):
            return Refl()
        case ScanExhausted(_):
            return Refl()


def probe_after_hole(bits: Nat,origin: Nat,hole_at: Nat,t: Nat,
        h: Eq[origin<power_two(bits),True],ordered: Eq[hole_at<t,True],inside: Eq[t<power_two(bits),True]) -> Eq[
        physical_index(bits,origin,t)==physical_index(bits,origin,hole_at),False]:
    match known(physical_index(bits,origin,t)==physical_index(bits,origin,hole_at)):
        case Inr(no):
            return no
        case Inl(yes):
            eq=nat_eq_true(physical_index(bits,origin,t),physical_index(bits,origin,hole_at),yes)
            reverse=nat_eq_of_eq(physical_index(bits,origin,hole_at),physical_index(bits,origin,t),sym(eq))
            return absurd(true_is_false(physical_index(bits,origin,hole_at)==physical_index(bits,origin,t),
                reverse,physical_distinct(bits,origin,hole_at,t,h,ordered,inside)))


def strict_after(t: Nat,z: Nat,le: Eq[t<=z,True],apart: Eq[t==z,False]) -> Eq[t+1<=z,True]:
    match known(t<z):
        case Inl(less):
            return linear(less)
        case Inr(not_less):
            equal: Eq[t,z]=linear(le,not_less)
            return absurd(true_is_false(t==z,nat_eq_of_eq(t,z,equal),apart))


def scan_trace_admitted(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],hole_at: Nat,
        h: Eq[origin<power_two(bits),True],ordered: Eq[hole_at<t,True],
        bound: Eq[t+n<=power_two(bits),True]) -> And[
        Eq[valid_moves(physical_index(bits,origin,hole_at),scan_moves(scan(bits,origin,t,n,read,home,hole_at)),
            power_two(bits)),True],
        Eq[live_moves(read,physical_index(bits,origin,hole_at),scan_moves(scan(bits,origin,t,n,read,home,hole_at))),True]]:
    match n:
        case 0:
            return Both(Refl(),Refl())
        case _:
            cap=power_two(bits)
            probe=physical_index(bits,origin,t)
            hole=physical_index(bits,origin,hole_at)
            key=read(probe)
            rest_bound: Eq[t+1+(n-1)<=cap,True]=linear(bound)
            match known(key==0):
                case Inl(stop):
                    return rewrite(stop,Both(Refl(),Refl()))
                case Inr(live):
                    match known(move_selected(cap,home(key),hole,probe,key)):
                        case Inr(stay):
                            return rewrite(live,rewrite(stay,scan_trace_admitted(bits,origin,t+1,n-1,
                                read,home,hole_at,h,linear(ordered),rest_bound)))
                        case Inl(move):
                            current: Eq[t<cap,True]=linear(bound)
                            probe_in=physical_inside(bits,origin,t,h,current)
                            apart=probe_after_hole(bits,origin,hole_at,t,h,ordered,current)
                            physical: Fn[Nat,Nat]=lambda q:word(read,hole,key,q)
                            sub=scan(bits,origin,t+1,n-1,physical,home,t)
                            match scan_trace_admitted(bits,origin,t+1,n-1,physical,home,t,h,linear(),rest_bound):
                                case Both(v,l):
                                    return rewrite(live,rewrite(move,rewrite(prepended_moves(probe,sub),
                                        Both(rewrite(probe_in,rewrite(apart,v)),rewrite(live,l)))))


def scan_stops_at_or_before_empty(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],hole_at: Nat,z: Nat,
        h: Eq[origin<power_two(bits),True],ordered: Eq[hole_at<t,True],
        bound: Eq[t+n<=power_two(bits),True],ahead: Eq[t<=z,True],available: Eq[z<t+n,True],
        empty: Eq[read(physical_index(bits,origin,z)),0]) -> Eq[
        scan_completed(scan(bits,origin,t,n,read,home,hole_at)),True]:
    match n:
        case 0:
            bad: Empty=linear(ahead,available)
            return absurd(bad)
        case _:
            cap=power_two(bits)
            probe=physical_index(bits,origin,t)
            hole=physical_index(bits,origin,hole_at)
            key=read(probe)
            match known(key==0):
                case Inl(stop):
                    return rewrite(stop,Refl())
                case Inr(live):
                    match known(t==z):
                        case Inl(same):
                            equal=nat_eq_true(t,z,same)
                            zero=trans(cong(lambda i:read(physical_index(bits,origin,i)),equal),empty)
                            return absurd(true_is_false(key==0,nat_eq_of_eq(key,0,zero),live))
                        case Inr(distinct):
                            later=strict_after(t,z,ahead,distinct)
                            next_bound: Eq[t+1+(n-1)<=cap,True]=linear(bound)
                            next_available: Eq[z<t+1+(n-1),True]=linear(available)
                            match known(move_selected(cap,home(key),hole,probe,key)):
                                case Inr(stay):
                                    return rewrite(live,rewrite(stay,scan_stops_at_or_before_empty(bits,origin,t+1,n-1,
                                        read,home,hole_at,z,h,linear(ordered),next_bound,later,next_available,empty)))
                                case Inl(move):
                                    physical: Fn[Nat,Nat]=lambda q:word(read,hole,key,q)
                                    apart=probe_after_hole(bits,origin,hole_at,z,h,linear(ordered,ahead),linear(available,bound))
                                    preserved=trans(word_other(read,hole,key,physical_index(bits,origin,z),apart),empty)
                                    sub=scan(bits,origin,t+1,n-1,physical,home,t)
                                    return rewrite(live,rewrite(move,trans(prepended_done(probe,sub),
                                        scan_stops_at_or_before_empty(bits,origin,t+1,n-1,physical,home,t,z,h,linear(),
                                            next_bound,later,next_available,preserved))))


def initial_scan_completes(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        h: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        hit: Eq[read(origin)==0,False]) -> Eq[
        scan_completed(scan(bits,origin,1,monus(power_two(bits),1),read,home,0)),True]:
    cap=power_two(bits)
    z=distance(cap,origin,zero_slot(read,cap))
    match nonfull_probe_bound(bits,origin,read,h,nonfull):
        case Both(inside,empty):
            match known(0==z):
                case Inl(same):
                    equal=nat_eq_true(0,z,same)
                    zero=trans(cong(lambda i:read(physical_index(bits,origin,i)),equal),empty)
                    return absurd(true_is_false(read(origin)==0,nat_eq_of_eq(read(origin),0,zero),hit))
                case Inr(apart):
                    one=strict_after(0,z,linear(),apart)
                    size=monus_back(cap,1,linear(power_positive(bits)))
                    return scan_stops_at_or_before_empty(bits,origin,1,monus(cap,1),read,home,0,z,h,linear(),
                        linear(size),one,linear(inside,size),empty)


def initial_trace_admitted(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        h: Eq[origin<power_two(bits),True]) -> And[
        Eq[valid_moves(origin,scan_moves(scan(bits,origin,1,monus(power_two(bits),1),read,home,0)),
            power_two(bits)),True],
        Eq[live_moves(read,origin,scan_moves(scan(bits,origin,1,monus(power_two(bits),1),read,home,0))),True]]:
    cap=power_two(bits)
    size=monus_back(cap,1,linear(power_positive(bits)))
    return scan_trace_admitted(bits,origin,1,monus(cap,1),read,home,0,h,linear(),linear(size))


def actual_nonfull_removal_count(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],count: Nat,
        h: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        hit: Eq[read(origin)==0,False],correct: Eq[occupancy(read,power_two(bits)),count]) -> And[
        Eq[scan_completed(scan(bits,origin,1,monus(power_two(bits),1),read,home,0)),True],
        Eq[occupancy(lambda q:final_words(read,origin,
            scan_moves(scan(bits,origin,1,monus(power_two(bits),1),read,home,0)),q),power_two(bits)),final_count(count)]]:
    cap=power_two(bits)
    moves=scan_moves(scan(bits,origin,1,monus(cap,1),read,home,0))
    match initial_trace_admitted(bits,origin,read,home,h):
        case Both(valid,live):
            return Both(initial_scan_completes(bits,origin,read,home,h,nonfull,hit),
                completed_removal_count(read,origin,moves,cap,count,h,valid,live,hit,correct))


def actual_nonfull_removal_identity(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],target: Nat,
        h: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        hit: Eq[read(origin)==0,False],nonzero: Eq[0==target,False]) -> And[
        Eq[scan_completed(scan(bits,origin,1,monus(power_two(bits),1),read,home,0)),True],
        Eq[multiplicity(lambda q:final_words(read,origin,
            scan_moves(scan(bits,origin,1,monus(power_two(bits),1),read,home,0)),q),target,power_two(bits))+
            token(read(origin),target),multiplicity(read,target,power_two(bits))]]:
    cap=power_two(bits)
    moves=scan_moves(scan(bits,origin,1,monus(cap,1),read,home,0))
    match initial_trace_admitted(bits,origin,read,home,h):
        case Both(valid,_):
            return Both(initial_scan_completes(bits,origin,read,home,h,nonfull,hit),
                completed_removal_identity(read,origin,moves,target,cap,h,valid,nonzero))
