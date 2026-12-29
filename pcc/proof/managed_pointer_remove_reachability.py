"""Inductive reachability contract for the actual finite managed backshift."""
from __future__ import annotations

from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite
from pcc.proof.prelude import Eq, Refl, Inl, Inr, And, Both, Or, Empty, absurd, trans, sym, cong, monus
from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true, monus_back
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.loops import known
from pcc.proof.allocator_probe_roster import physical_inside, physical_exhaustive, physical_distinct, nonfull_probe_bound, power_positive
from pcc.proof.allocator_probe_roster_source import physical_index, power_two, distance, roster_from, occupancy, zero_slot
from pcc.proof.allocator_rehash import word_other
from pcc.proof.allocator_rehash_source import word
from pcc.proof.managed_pointer_remove_source import scan, scan_moves, final_words, logical_word, move_selected, moved_word, prepend_move
from pcc.proof.managed_pointer_remove_scan import probe_after_hole, prepended_moves, strict_after
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.allocator_hash_probe_source import Hit
from pcc.proof.managed_pointer_remove_path import (
    all_physical_hits_after_selected_move, all_protected_logical_hits_after_selected_move,
    all_protected_logical_hits_after_stay, terminal_clear_preserves_all_hits,
    all_initial_protected_logical_hits, distance_to_self, reverse_distinct,
)


def physical_distance(bits: Nat,origin: Nat,t: Nat,
        o: Eq[origin<power_two(bits),True],inside: Eq[t<power_two(bits),True]) -> Eq[
        distance(power_two(bits),origin,physical_index(bits,origin,t)),t]:
    cap=power_two(bits)
    pos=physical_index(bits,origin,t)
    d=distance(cap,origin,pos)
    match physical_exhaustive(bits,origin,pos,o,physical_inside(bits,origin,t,o,inside)):
        case Both(d_bound,at):
            match known(d<t):
                case Inl(less):
                    apart=physical_distinct(bits,origin,d,t,o,less,inside)
                    return absurd(true_is_false(physical_index(bits,origin,d)==pos,
                        nat_eq_of_eq(physical_index(bits,origin,d),pos,at),apart))
                case Inr(not_less):
                    match known(t<d):
                        case Inl(greater):
                            apart=physical_distinct(bits,origin,t,d,o,greater,d_bound)
                            return absurd(true_is_false(pos==physical_index(bits,origin,d),
                                nat_eq_of_eq(pos,physical_index(bits,origin,d),sym(at)),apart))
                        case Inr(not_greater):
                            return linear(not_less,not_greater)


def managed_reads_agree(rows: list[Nat],first: Fn[Nat,Nat],second: Fn[Nat,Nat],target: Nat,
        same: Pi[Nat,lambda q:Eq[first(q),second(q)]]) -> Eq[
        managed_probe(rows,first,target),managed_probe(rows,second,target)]:
    match rows:
        case []:
            return Refl()
        case [i,*rest]:
            value=same(i)
            zero_link=cong(lambda v:v==0,value)
            match known(second(i)==0):
                case Inl(zero):
                    return rewrite(trans(zero_link,zero),rewrite(zero,Refl()))
                case Inr(nonzero):
                    first_nonzero=trans(zero_link,nonzero)
                    target_link=cong(lambda v:v==target,value)
                    match known(second(i)==target):
                        case Inl(hit):
                            return rewrite(first_nonzero,rewrite(nonzero,rewrite(trans(target_link,hit),rewrite(hit,Refl()))))
                        case Inr(miss):
                            return rewrite(first_nonzero,rewrite(nonzero,rewrite(trans(target_link,miss),
                                rewrite(miss,managed_reads_agree(rest,first,second,target,same)))))


def scanned_word(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        hole_at: Nat,q: Nat) -> Nat:
    return final_words(read,physical_index(bits,origin,hole_at),
        scan_moves(scan(bits,origin,t,n,read,home,hole_at)),q)


def scanned_stop_word(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        hole_at: Nat,q: Nat,live_bound: Eq[0<n,True],
        empty: Eq[read(physical_index(bits,origin,t)),0]) -> Eq[
        scanned_word(bits,origin,t,n,read,home,hole_at,q),
        logical_word(read,physical_index(bits,origin,hole_at),q)]:
    match n:
        case 0:
            bad: Empty=linear(live_bound)
            return absurd(bad)
        case _:
            zero=nat_eq_of_eq(read(physical_index(bits,origin,t)),0,empty)
            return rewrite(zero,Refl())


def scanned_stay_word(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        hole_at: Nat,q: Nat,live_bound: Eq[0<n,True],
        live: Eq[read(physical_index(bits,origin,t))==0,False],
        stay: Eq[move_selected(power_two(bits),home(read(physical_index(bits,origin,t))),
            physical_index(bits,origin,hole_at),physical_index(bits,origin,t),read(physical_index(bits,origin,t))),False]) -> Eq[
        scanned_word(bits,origin,t,n,read,home,hole_at,q),
        scanned_word(bits,origin,t+1,n-1,read,home,hole_at,q)]:
    match n:
        case 0:
            bad: Empty=linear(live_bound)
            return absurd(bad)
        case _:
            return rewrite(live,rewrite(stay,Refl()))


def scanned_move_word(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        hole_at: Nat,q: Nat,live_bound: Eq[0<n,True],
        live: Eq[read(physical_index(bits,origin,t))==0,False],
        moved: Eq[move_selected(power_two(bits),home(read(physical_index(bits,origin,t))),
            physical_index(bits,origin,hole_at),physical_index(bits,origin,t),read(physical_index(bits,origin,t))),True]) -> Eq[
        scanned_word(bits,origin,t,n,read,home,hole_at,q),
        scanned_word(bits,origin,t+1,n-1,lambda u:word(read,physical_index(bits,origin,hole_at),
            read(physical_index(bits,origin,t)),u),home,t,q)]:
    match n:
        case 0:
            bad: Empty=linear(live_bound)
            return absurd(bad)
        case _:
            probe=physical_index(bits,origin,t)
            hole=physical_index(bits,origin,hole_at)
            filled: Fn[Nat,Nat]=lambda u:word(read,hole,read(probe),u)
            sub=scan(bits,origin,t+1,n-1,filled,home,t)
            return rewrite(live,rewrite(moved,rewrite(prepended_moves(probe,sub),Refl())))


def transport_hit(bits: Nat,first: Fn[Nat,Nat],second: Fn[Nat,Nat],home: Fn[Nat,Nat],index: Nat,
        same: Pi[Nat,lambda q:Eq[first(q),second(q)]],
        hit: Eq[managed_probe(roster_from(bits,home(second(index)),0,power_two(bits)),
            second,second(index)),Hit(index)]) -> Eq[
        managed_probe(roster_from(bits,home(first(index)),0,power_two(bits)),first,first(index)),Hit(index)]:
    cap=power_two(bits)
    value=same(index)
    roster=roster_from(bits,home(second(index)),0,cap)
    reached=trans(managed_reads_agree(roster,first,second,second(index),same),hit)
    return trans(cong(lambda key:managed_probe(roster_from(bits,home(key),0,cap),first,key),value),reached)


def protection_at_offsets(cap: Nat,origin: Nat,index: Nat,scan: Nat,zero: Nat,t: Nat,z: Nat,
        scan_distance: Eq[distance(cap,origin,scan),t],zero_distance: Eq[distance(cap,origin,zero),z],
        protected: Or[Eq[distance(cap,origin,index)<distance(cap,origin,scan),True],
            Eq[distance(cap,origin,zero)<distance(cap,origin,index),True]]) -> Or[
        Eq[distance(cap,origin,index)<t,True],Eq[z<distance(cap,origin,index),True]]:
    match protected:
        case Inl(before):
            return Inl(trans(sym(cong(lambda d:distance(cap,origin,index)<d,scan_distance)),before))
        case Inr(beyond):
            return Inr(trans(sym(cong(lambda d:d<distance(cap,origin,index),zero_distance)),beyond))


def protection_at_next_slot(cap: Nat,origin: Nat,index: Nat,scan: Nat,zero: Nat,t: Nat,z: Nat,
        scan_distance: Eq[distance(cap,origin,scan),t],zero_distance: Eq[distance(cap,origin,zero),z],
        protected: Or[Eq[distance(cap,origin,index)<t+1,True],
            Eq[z<distance(cap,origin,index),True]]) -> Or[
        Eq[distance(cap,origin,index)<distance(cap,origin,scan)+1,True],
        Eq[distance(cap,origin,zero)<distance(cap,origin,index),True]]:
    match protected:
        case Inl(before):
            return Inl(trans(cong(lambda d:distance(cap,origin,index)<d+1,scan_distance),before))
        case Inr(beyond):
            return Inr(trans(cong(lambda d:d<distance(cap,origin,index),zero_distance),beyond))


def scan_stay_keeps_prefix(bits: Nat,origin: Nat,t: Nat,z: Nat,read: Fn[Nat,Nat],k: Nat,
        future: Pi[Nat,lambda u:Fn[Eq[t<=u,True],Fn[Eq[u<z,True],Eq[read(physical_index(bits,origin,u))==0,False]]]],
        after: Eq[t+1<=k,True],before: Eq[k<z,True]) -> Eq[read(physical_index(bits,origin,k))==0,False]:
    return future(k)(linear(after))(before)


def scan_move_keeps_prefix(bits: Nat,origin: Nat,t: Nat,z: Nat,hole_at: Nat,read: Fn[Nat,Nat],k: Nat,
        o: Eq[origin<power_two(bits),True],ordered: Eq[hole_at<t,True],z_bound: Eq[z<power_two(bits),True],
        future: Pi[Nat,lambda u:Fn[Eq[t<=u,True],Fn[Eq[u<z,True],Eq[read(physical_index(bits,origin,u))==0,False]]]],
        after: Eq[t+1<=k,True],before: Eq[k<z,True]) -> Eq[
        word(read,physical_index(bits,origin,hole_at),read(physical_index(bits,origin,t)),physical_index(bits,origin,k))==0,False]:
    hole=physical_index(bits,origin,hole_at)
    probe=physical_index(bits,origin,t)
    apart=probe_after_hole(bits,origin,hole_at,k,o,linear(ordered,after),linear(before,z_bound))
    same=word_other(read,hole,read(probe),physical_index(bits,origin,k),apart)
    return rewrite(same,future(k)(linear(after))(before))


def complete_scan_all_hits(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        hole_at: Nat,z: Nat,o: Eq[origin<power_two(bits),True],ordered: Eq[hole_at<t,True],
        bound: Eq[t+n<=power_two(bits),True],ahead: Eq[t<=z,True],available: Eq[z<t+n,True],
        empty: Eq[read(physical_index(bits,origin,z)),0],
        future: Pi[Nat,lambda k:Fn[Eq[t<=k,True],Fn[Eq[k<z,True],Eq[read(physical_index(bits,origin,k))==0,False]]]],
        homes: Pi[Nat,lambda key:Eq[home(key)<power_two(bits),True]],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],
            Fn[Eq[q==physical_index(bits,origin,hole_at),False],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]]],
        logical_hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],
            Fn[Eq[q==physical_index(bits,origin,hole_at),False],Fn[Eq[read(q)==0,False],
            Fn[Or[Eq[distance(power_two(bits),origin,q)<t,True],Eq[z<distance(power_two(bits),origin,q),True]],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),
                lambda u:logical_word(read,physical_index(bits,origin,hole_at),u),read(q)),Hit(q)]]]]]],
        index: Nat,i: Eq[index<power_two(bits),True],
        final_live: Eq[scanned_word(bits,origin,t,n,read,home,hole_at,index)==0,False]) -> Eq[
        managed_probe(roster_from(bits,home(scanned_word(bits,origin,t,n,read,home,hole_at,index)),0,power_two(bits)),
            lambda q:scanned_word(bits,origin,t,n,read,home,hole_at,q),
            scanned_word(bits,origin,t,n,read,home,hole_at,index)),Hit(index)]:
    # Induct on the actual scan's finite fuel, preserving physical hits for
    # all except its one logical hole and logical hits on the processed
    # prefix and far side of the unchanged first empty slot.
    match n:
        case 0:
            bad: Empty=linear(ahead,available)
            return absurd(bad)
        case _:
            cap=power_two(bits)
            hole=physical_index(bits,origin,hole_at)
            probe=physical_index(bits,origin,t)
            zero=physical_index(bits,origin,z)
            key=read(probe)
            valid_t: Eq[t<cap,True]=linear(ahead,available,bound)
            valid_z: Eq[z<cap,True]=linear(available,bound)
            b=physical_inside(bits,origin,hole_at,o,linear(ordered,valid_t))
            s=physical_inside(bits,origin,t,o,valid_t)
            zero_in=physical_inside(bits,origin,z,o,valid_z)
            dt=physical_distance(bits,origin,t,o,valid_t)
            dz=physical_distance(bits,origin,z,o,valid_z)
            fuel: Eq[0<n,True]=linear(ahead,available)
            actual_final: Fn[Nat,Nat]=lambda q:scanned_word(bits,origin,t,n,read,home,hole_at,q)
            match known(key==0):
                case Inl(stop):
                    match known(t==z):
                        case Inr(not_at_zero):
                            later=strict_after(t,z,ahead,not_at_zero)
                            return absurd(true_is_false(key==0,stop,future(t)(linear())(linear(later))))
                        case Inl(at_zero):
                            offset_equal=nat_eq_true(t,z,at_zero)
                            zero_as_t=trans(dz,sym(offset_equal))
                            same: Pi[Nat,lambda q:Eq[actual_final(q),logical_word(read,hole,q)]]=lambda q:scanned_stop_word(
                                bits,origin,t,n,read,home,hole_at,q,fuel,nat_eq_true(key,0,stop))
                            live: Eq[logical_word(read,hole,index)==0,False]=rewrite(sym(same(index)),final_live)
                            reached=terminal_clear_preserves_all_hits(bits,origin,hole,zero,read,home,o,zero_in,empty,
                                lambda q:lambda qi:lambda away:lambda qlive:lambda protected:
                                    logical_hits(q)(qi)(away)(qlive)(protection_at_offsets(cap,origin,q,zero,zero,t,z,
                                        zero_as_t,dz,protected)),index,i,live)
                            return transport_hit(bits,actual_final,lambda q:logical_word(read,hole,q),home,index,same,reached)
                case Inr(key_live):
                    match known(t==z):
                        case Inl(at_zero):
                            eq=nat_eq_true(t,z,at_zero)
                            contradiction=trans(cong(lambda k:read(physical_index(bits,origin,k)),eq),empty)
                            return absurd(true_is_false(key==0,nat_eq_of_eq(key,0,contradiction),key_live))
                        case Inr(not_at_zero):
                            later=strict_after(t,z,ahead,not_at_zero)
                            next_bound: Eq[t+1+(n-1)<=cap,True]=linear(bound)
                            next_available: Eq[z<t+1+(n-1),True]=linear(available)
                            scan_apart=probe_after_hole(bits,origin,hole_at,t,o,ordered,valid_t)
                            hole_apart=reverse_distinct(probe,hole,scan_apart)
                            scan_before: Eq[t<z,True]=linear(later)
                            scan_before_zero: Eq[distance(cap,origin,probe)<distance(cap,origin,zero),True]=trans(cong(lambda d:d<distance(cap,origin,zero),dt),
                                trans(cong(lambda d:t<d,dz),scan_before))
                            match known(move_selected(cap,home(key),hole,probe,key)):
                                case Inr(stay):
                                    next_final: Fn[Nat,Nat]=lambda q:scanned_word(bits,origin,t+1,n-1,read,home,hole_at,q)
                                    same_stay: Pi[Nat,lambda q:Eq[actual_final(q),next_final(q)]]=lambda q:scanned_stay_word(
                                        bits,origin,t,n,read,home,hole_at,q,fuel,key_live,stay)
                                    next_live: Eq[next_final(index)==0,False]=rewrite(sym(same_stay(index)),final_live)
                                    reached_stay=complete_scan_all_hits(bits,origin,t+1,n-1,read,home,hole_at,z,o,
                                        linear(ordered),next_bound,later,next_available,empty,
                                        lambda k:lambda after:lambda before:scan_stay_keeps_prefix(bits,origin,t,z,read,k,future,after,before),
                                        homes,hits,
                                        lambda q:lambda qi:lambda away:lambda qlive:lambda protected:
                                            all_protected_logical_hits_after_stay(bits,origin,hole,probe,zero,read,home,o,b,s,
                                                key_live,scan_apart,stay,homes,hits,
                                                lambda j:lambda ji:lambda ja:lambda jlive:lambda prior:
                                                    logical_hits(j)(ji)(ja)(jlive)(protection_at_offsets(cap,origin,j,probe,zero,t,z,dt,dz,prior)),
                                                q,qi,away,qlive,protection_at_next_slot(cap,origin,q,probe,zero,t,z,dt,dz,protected)),
                                        index,i,next_live)
                                    return transport_hit(bits,actual_final,next_final,home,index,same_stay,reached_stay)
                                case Inl(moved):
                                    filled: Fn[Nat,Nat]=lambda q:word(read,hole,key,q)
                                    zero_apart=probe_after_hole(bits,origin,hole_at,z,o,linear(ordered,ahead),valid_z)
                                    next_empty=trans(word_other(read,hole,key,zero,zero_apart),empty)
                                    new_final: Fn[Nat,Nat]=lambda q:scanned_word(bits,origin,t+1,n-1,filled,home,t,q)
                                    same_move: Pi[Nat,lambda q:Eq[actual_final(q),new_final(q)]]=lambda q:scanned_move_word(
                                        bits,origin,t,n,read,home,hole_at,q,fuel,key_live,moved)
                                    new_live: Eq[new_final(index)==0,False]=rewrite(sym(same_move(index)),final_live)
                                    reached_move=complete_scan_all_hits(bits,origin,t+1,n-1,filled,home,t,z,o,
                                        linear(),next_bound,later,next_available,next_empty,
                                        lambda k:lambda after:lambda before:scan_move_keeps_prefix(bits,origin,t,z,hole_at,read,k,
                                            o,ordered,valid_z,future,after,before),
                                        homes,
                                        lambda q:lambda qi:lambda away:lambda qlive:
                                            all_physical_hits_after_selected_move(bits,hole,probe,read,home,b,s,hole_apart,
                                                scan_apart,key_live,moved,homes,hits,q,qi,away,qlive),
                                        lambda q:lambda qi:lambda away:lambda qlive:lambda protected:
                                            all_protected_logical_hits_after_selected_move(bits,origin,hole,probe,zero,read,home,
                                                o,b,s,zero_in,hole_apart,scan_apart,scan_before_zero,empty,key_live,moved,homes,hits,
                                                q,qi,away,qlive,protection_at_next_slot(cap,origin,q,probe,zero,t,z,dt,dz,protected)),
                                        index,i,new_live)
                                    return transport_hit(bits,actual_final,new_final,home,index,same_move,reached_move)


def first_zero_offset(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat]) -> Nat:
    match n:
        case 0:
            return t
        case _:
            if read(physical_index(bits,origin,t))==0:
                return t
            return first_zero_offset(bits,origin,t+1,n-1,read)


def extend_first_zero_prefix(bits: Nat,origin: Nat,t: Nat,k: Nat,z: Nat,read: Fn[Nat,Nat],
        live: Eq[read(physical_index(bits,origin,t))==0,False],
        prefix: Pi[Nat,lambda u:Fn[Eq[t+1<=u,True],Fn[Eq[u<z,True],Eq[read(physical_index(bits,origin,u))==0,False]]]],
        after: Eq[t<=k,True],before: Eq[k<z,True]) -> Eq[read(physical_index(bits,origin,k))==0,False]:
    match known(t==k):
        case Inl(same):
            return rewrite(sym(nat_eq_true(t,k,same)),live)
        case Inr(apart):
            return prefix(k)(strict_after(t,k,after,apart))(before)


def first_zero_prefix(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],z: Nat,
        ahead: Eq[t<=z,True],available: Eq[z<t+n,True],
        empty: Eq[read(physical_index(bits,origin,z)),0]) -> And[
        Eq[t<=first_zero_offset(bits,origin,t,n,read),True],
        And[Eq[first_zero_offset(bits,origin,t,n,read)<=z,True],
        And[Eq[read(physical_index(bits,origin,first_zero_offset(bits,origin,t,n,read))),0],
        Pi[Nat,lambda k:Fn[Eq[t<=k,True],Fn[Eq[k<first_zero_offset(bits,origin,t,n,read),True],
            Eq[read(physical_index(bits,origin,k))==0,False]]]]]]]:
    match n:
        case 0:
            bad: Empty=linear(ahead,available)
            return absurd(bad)
        case _:
            key=read(physical_index(bits,origin,t))
            match known(key==0):
                case Inl(stop):
                    return rewrite(stop,Both(linear(),Both(ahead,Both(nat_eq_true(key,0,stop),
                        lambda k:lambda after:lambda before:absurd(linear(after,before))))))
                case Inr(live):
                    match known(t==z):
                        case Inl(at_zero):
                            same=nat_eq_true(t,z,at_zero)
                            contradiction=trans(cong(lambda q:read(physical_index(bits,origin,q)),same),empty)
                            return absurd(true_is_false(key==0,nat_eq_of_eq(key,0,contradiction),live))
                        case Inr(apart):
                            later=strict_after(t,z,ahead,apart)
                            next_available: Eq[z<t+1+(n-1),True]=linear(available)
                            match first_zero_prefix(bits,origin,t+1,n-1,read,z,later,next_available,empty):
                                case Both(next_after,Both(next_before,Both(next_empty,prefix))):
                                    return rewrite(live,Both(linear(next_after),Both(next_before,Both(next_empty,
                                        lambda k:lambda after:lambda before:extend_first_zero_prefix(
                                            bits,origin,t,k,first_zero_offset(bits,origin,t+1,n-1,read),
                                            read,live,prefix,after,before)))))


def initial_protected_hit(bits: Nat,origin: Nat,z: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        o: Eq[origin<power_two(bits),True],zpos: Eq[1<=z,True],zbound: Eq[z<power_two(bits),True],
        empty: Eq[read(physical_index(bits,origin,z)),0],
        homes: Pi[Nat,lambda key:Eq[home(key)<power_two(bits),True]],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],
            Fn[Eq[q==origin,False],Fn[Eq[read(q)==0,False],
                Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]]],
        q: Nat,qi: Eq[q<power_two(bits),True],away: Eq[q==origin,False],live: Eq[read(q)==0,False],
        protected: Or[Eq[distance(power_two(bits),origin,q)<1,True],Eq[z<distance(power_two(bits),origin,q),True]]) -> Eq[
        managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),
            lambda u:logical_word(read,origin,u),read(q)),Hit(q)]:
    cap=power_two(bits)
    zero=physical_index(bits,origin,z)
    dz=physical_distance(bits,origin,z,o,zbound)
    positive: Eq[0<z,True]=linear(zpos)
    zero_positive=trans(cong(lambda d:0<d,dz),positive)
    match protected:
        case Inl(settled):
            return all_initial_protected_logical_hits(bits,origin,zero,read,home,o,
                physical_inside(bits,origin,z,o,zbound),zero_positive,empty,homes,hits,q,qi,away,live,Inl(settled))
        case Inr(beyond):
            anchored=trans(cong(lambda d:d<distance(cap,origin,q),dz),beyond)
            return all_initial_protected_logical_hits(bits,origin,zero,read,home,o,
                physical_inside(bits,origin,z,o,zbound),zero_positive,empty,homes,hits,q,qi,away,live,Inr(anchored))


def actual_nonfull_removal_all_hits(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        o: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        origin_live: Eq[read(origin)==0,False],
        homes: Pi[Nat,lambda key:Eq[home(key)<power_two(bits),True]],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],
            Fn[Eq[q==origin,False],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]]],
        index: Nat,i: Eq[index<power_two(bits),True],
        final_live: Eq[scanned_word(bits,origin,1,monus(power_two(bits),1),read,home,0,index)==0,False]) -> Eq[
        managed_probe(roster_from(bits,home(scanned_word(bits,origin,1,monus(power_two(bits),1),read,home,0,index)),0,power_two(bits)),
            lambda q:scanned_word(bits,origin,1,monus(power_two(bits),1),read,home,0,q),
            scanned_word(bits,origin,1,monus(power_two(bits),1),read,home,0,index)),Hit(index)]:
    cap=power_two(bits)
    n=monus(cap,1)
    z=distance(cap,origin,zero_slot(read,cap))
    size=monus_back(cap,1,linear(power_positive(bits)))
    match nonfull_probe_bound(bits,origin,read,o,nonfull):
        case Both(inside,empty):
            match known(0==z):
                case Inl(same):
                    equal=nat_eq_true(0,z,same)
                    zero=trans(cong(lambda q:read(physical_index(bits,origin,q)),equal),empty)
                    return absurd(true_is_false(read(origin)==0,nat_eq_of_eq(read(origin),0,zero),origin_live))
                case Inr(apart):
                    one=strict_after(0,z,linear(),apart)
                    available: Eq[z<1+n,True]=linear(inside,size)
                    first=first_zero_offset(bits,origin,1,n,read)
                    match first_zero_prefix(bits,origin,1,n,read,z,one,available,empty):
                        case Both(first_pos,Both(first_le,Both(first_empty,prefix))):
                            first_bound: Eq[first<cap,True]=linear(first_le,inside)
                            return complete_scan_all_hits(bits,origin,1,n,read,home,0,first,o,linear(),
                                linear(size),first_pos,linear(first_bound,size),first_empty,prefix,homes,hits,
                                lambda q:lambda qi:lambda away:lambda live:lambda protected:
                                    initial_protected_hit(bits,origin,first,read,home,o,first_pos,first_bound,first_empty,
                                        homes,hits,q,qi,away,live,protected),index,i,final_live)
