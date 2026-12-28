"""Cyclic distance comparison used by the actual managed-index backshift.

The scan moves a key when its probe distance covers the distance from the
hole. A moved key reaches the new slot; a nonselected key is still
reachable with the current logical hole cleared. A move also preserves
other actual hits whose paths end before the new hole, provided that the
overwritten slot is not the resident's slot and the moved key differs.
The first unchanged empty slot also proves that actual settled or
far-side hits avoid a later pre-empty scan slot. Distinct actual hits
justify distinct keys, so protected moves preserve those hits without
assuming a separate key inequality or probe-distance premise.
The complete scan invariant and every resident's final chain still remain.
"""
from __future__ import annotations
from pcc.proof.allocator_probe_roster_source import distance, power_two, physical_index, roster_from
from pcc.proof.allocator_probe_roster import distance_inside, physical_exhaustive, physical_distinct
from pcc.proof.managed_pointer_remove_source import logical_word, move_selected, moved_word
from pcc.proof.managed_pointer_remove_scan import strict_after
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy
from pcc.proof.allocator_bind_probe_result import found, hit_position
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_rehash import word_here, word_other
from pcc.proof.arithmetic import monus_back, nat_eq_of_eq, nat_eq_true, nat_eq_refl
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Or, Inl, Inr, And, Both, Empty, absurd, trans, sym, cong
from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite


def cyclic_triangle(cap: Nat,a: Nat,b: Nat,c: Nat,
        ha: Eq[a<cap,True],hb: Eq[b<cap,True],hc: Eq[c<cap,True]) -> Or[
        Eq[distance(cap,a,b)+distance(cap,b,c),distance(cap,a,c)],
        Eq[distance(cap,a,b)+distance(cap,b,c),cap+distance(cap,a,c)]]:
    match known(b<a):
        case Inl(ba):
            first=monus_back(cap,a,linear(ha))
            match known(c<b):
                case Inl(cb):
                    ca: Eq[c<a,True]=linear(cb,ba)
                    second=monus_back(cap,b,linear(hb))
                    return rewrite(ba,rewrite(cb,rewrite(ca,Inr(linear(first,second)))))
                case Inr(cb):
                    second=monus_back(c,b,linear(cb))
                    match known(c<a):
                        case Inl(ca):
                            return rewrite(ba,rewrite(cb,rewrite(ca,Inl(linear(second)))))
                        case Inr(ca):
                            third=monus_back(c,a,linear(ca))
                            return rewrite(ba,rewrite(cb,rewrite(ca,Inr(linear(first,second,third)))))
        case Inr(ba):
            first=monus_back(b,a,linear(ba))
            match known(c<a):
                case Inl(ca):
                    cb: Eq[c<b,True]=linear(ca,ba)
                    second=monus_back(cap,b,linear(hb))
                    third=monus_back(cap,a,linear(ha))
                    return rewrite(ba,rewrite(cb,rewrite(ca,Inl(linear(first,second,third)))))
                case Inr(ca):
                    third=monus_back(c,a,linear(ca))
                    match known(c<b):
                        case Inl(cb):
                            second=monus_back(cap,b,linear(hb))
                            return rewrite(ba,rewrite(cb,rewrite(ca,Inr(linear(first,second,third)))))
                        case Inr(cb):
                            second=monus_back(c,b,linear(cb))
                            return rewrite(ba,rewrite(cb,rewrite(ca,Inl(linear(first,second,third)))))


def on_search_path(cap: Nat,a: Nat,b: Nat,c: Nat,
        ha: Eq[a<cap,True],hb: Eq[b<cap,True],hc: Eq[c<cap,True]) -> Eq[
        distance(cap,b,c)<=distance(cap,a,c),distance(cap,a,b)<=distance(cap,a,c)]:
    ab=distance(cap,a,b)
    bc=distance(cap,b,c)
    ac=distance(cap,a,c)
    match cyclic_triangle(cap,a,b,c,ha,hb,hc):
        case Inl(same):
            left: Eq[bc<=ac,True]=linear(same)
            right: Eq[ab<=ac,True]=linear(same)
            return trans(left,sym(right))
        case Inr(wrapped):
            ab_in=distance_inside(cap,a,b,ha,hb)
            bc_in=distance_inside(cap,b,c,hb,hc)
            away_left: Eq[bc<=ac,False]=linear(wrapped,ab_in)
            away_right: Eq[ab<=ac,False]=linear(wrapped,bc_in)
            return trans(away_left,sym(away_right))


def live_move_criterion(cap: Nat,home: Nat,hole: Nat,probe: Nat,key: Nat,
        h: Eq[home<cap,True],b: Eq[hole<cap,True],c: Eq[probe<cap,True],
        live: Eq[key==0,False]) -> Eq[
        move_selected(cap,home,hole,probe,key),distance(cap,home,hole)<=distance(cap,home,probe)]:
    return rewrite(live,on_search_path(cap,home,hole,probe,h,b,c))


def hole_precedes_selected_probe(bits: Nat,home: Nat,hole: Nat,probe: Nat,key: Nat,
        h: Eq[home<power_two(bits),True],b: Eq[hole<power_two(bits),True],
        c: Eq[probe<power_two(bits),True],apart: Eq[hole==probe,False],
        live: Eq[key==0,False],move: Eq[move_selected(power_two(bits),home,hole,probe,key),True]) -> And[
        Eq[distance(power_two(bits),home,hole)<distance(power_two(bits),home,probe),True],
        Eq[physical_index(bits,home,distance(power_two(bits),home,hole)),hole]]:
    cap=power_two(bits)
    le=trans(sym(live_move_criterion(cap,home,hole,probe,key,h,b,c,live)),move)
    match physical_exhaustive(bits,home,hole,h,b):
        case Both(_hole_bound,hole_at):
            match physical_exhaustive(bits,home,probe,h,c):
                case Both(_probe_bound,probe_at):
                    match known(distance(cap,home,hole)<distance(cap,home,probe)):
                        case Inl(before):
                            return Both(before,hole_at)
                        case Inr(not_before):
                            equal: Eq[distance(cap,home,hole),distance(cap,home,probe)]=linear(le,not_before)
                            same=trans(sym(hole_at),trans(cong(lambda d:physical_index(bits,home,d),equal),probe_at))
                            return absurd(true_is_false(hole==probe,nat_eq_of_eq(hole,probe,same),apart))


def live_stay_hole_outside(cap: Nat,home: Nat,hole: Nat,probe: Nat,key: Nat,
        h: Eq[home<cap,True],b: Eq[hole<cap,True],c: Eq[probe<cap,True],
        live: Eq[key==0,False],stay: Eq[move_selected(cap,home,hole,probe,key),False]) -> Eq[
        distance(cap,home,probe)<distance(cap,home,hole),True]:
    outside=trans(sym(live_move_criterion(cap,home,hole,probe,key,h,b,c,live)),stay)
    return linear(outside)


def hit_at_offset(bits: Nat,home: Nat,start: Nat,n: Nat,stop: Nat,
        read: Fn[Nat,Nat],key: Nat,
        begin: Eq[start<=stop,True],bound: Eq[stop<start+n,True],
        live: Eq[key==0,False],at: Eq[read(physical_index(bits,home,stop)),key],
        prefix: Pi[Nat,lambda i:Fn[Eq[i<stop,True],And[
            Eq[read(physical_index(bits,home,i))==0,False],
            Eq[read(physical_index(bits,home,i))==key,False]]]]) -> Eq[
        managed_probe(roster_from(bits,home,start,n),read,key),Hit(physical_index(bits,home,stop))]:
    match n:
        case 0:
            bad: Empty=linear(begin,bound)
            return absurd(bad)
        case _:
            match known(start==stop):
                case Inl(same):
                    equal=nat_eq_true(start,stop,same)
                    value=trans(cong(lambda i:read(physical_index(bits,home,i)),equal),at)
                    nonempty: Eq[read(physical_index(bits,home,start))==0,False]=rewrite(value,live)
                    hit=nat_eq_of_eq(read(physical_index(bits,home,start)),key,value)
                    return rewrite(nonempty,rewrite(hit,cong(lambda i:Hit(physical_index(bits,home,i)),equal)))
                case Inr(apart):
                    less: Eq[start<stop,True]=linear(strict_after(start,stop,begin,apart))
                    match prefix(start)(less):
                        case Both(nonempty,miss):
                            return rewrite(nonempty,rewrite(miss,hit_at_offset(bits,home,start+1,n-1,stop,
                                read,key,linear(less),linear(bound),live,at,prefix)))


def moved_prefix_cell(bits: Nat,home: Nat,hole: Nat,probe: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],
        hole_at: Eq[physical_index(bits,home,distance(power_two(bits),home,hole)),hole],
        probe_at: Eq[physical_index(bits,home,distance(power_two(bits),home,probe)),probe],
        before: Eq[distance(power_two(bits),home,hole)<distance(power_two(bits),home,probe),True],
        hole_bound: Eq[distance(power_two(bits),home,hole)<power_two(bits),True],
        probe_bound: Eq[distance(power_two(bits),home,probe)<power_two(bits),True],
        i: Nat,prior: Eq[i<distance(power_two(bits),home,hole),True],
        prefix: Pi[Nat,lambda j:Fn[Eq[j<distance(power_two(bits),home,probe),True],And[
            Eq[read(physical_index(bits,home,j))==0,False],
            Eq[read(physical_index(bits,home,j))==read(probe),False]]]]) -> And[
        Eq[moved_word(read,hole,probe,physical_index(bits,home,i))==0,False],
        Eq[moved_word(read,hole,probe,physical_index(bits,home,i))==read(probe),False]]:
    cap=power_two(bits)
    dh=distance(cap,home,hole)
    dp=distance(cap,home,probe)
    key=read(probe)
    ahead: Eq[i<dp,True]=linear(prior,before)
    q=physical_index(bits,home,i)
    away_h=trans(sym(cong(lambda s:q==s,hole_at)),
        physical_distinct(bits,home,i,dh,h,prior,hole_bound))
    away_p=trans(sym(cong(lambda s:q==s,probe_at)),
        physical_distinct(bits,home,i,dp,h,ahead,probe_bound))
    same=trans(word_other(lambda j:word(read,hole,key,j),probe,0,q,away_p),
        word_other(read,hole,key,q,away_h))
    match prefix(i)(ahead):
        case Both(nonempty,miss):
            return Both(rewrite(same,nonempty),rewrite(same,miss))


def moved_key_reached(bits: Nat,home: Nat,hole: Nat,probe: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],b: Eq[hole<power_two(bits),True],
        c: Eq[probe<power_two(bits),True],apart: Eq[hole==probe,False],
        live: Eq[read(probe)==0,False],
        move: Eq[move_selected(power_two(bits),home,hole,probe,read(probe)),True],
        prefix: Pi[Nat,lambda i:Fn[Eq[i<distance(power_two(bits),home,probe),True],And[
            Eq[read(physical_index(bits,home,i))==0,False],
            Eq[read(physical_index(bits,home,i))==read(probe),False]]]]) -> Eq[
        managed_probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:moved_word(read,hole,probe,q),read(probe)),Hit(hole)]:
    cap=power_two(bits)
    dh=distance(cap,home,hole)
    dp=distance(cap,home,probe)
    key=read(probe)
    post: Fn[Nat,Nat]=lambda q:moved_word(read,hole,probe,q)
    match hole_precedes_selected_probe(bits,home,hole,probe,key,h,b,c,apart,live,move):
        case Both(before,hole_at):
            match physical_exhaustive(bits,home,probe,h,c):
                case Both(probe_bound,probe_at):
                    hole_bound: Eq[dh<cap,True]=linear(before,probe_bound)
                    at_hole=trans(word_other(lambda q:word(read,hole,key,q),probe,0,hole,apart),
                        word_here(read,hole,key))
                    at=trans(cong(post,hole_at),at_hole)
                    reached=hit_at_offset(bits,home,0,cap,dh,post,key,linear(),linear(hole_bound),live,at,
                        lambda i:lambda prior:moved_prefix_cell(bits,home,hole,probe,read,h,
                            hole_at,probe_at,before,hole_bound,probe_bound,i,prior,prefix))
                    return trans(reached,cong(Hit,hole_at))


def prefix_from_actual_hit(bits: Nat,home: Nat,start: Nat,n: Nat,stop: Nat,i: Nat,
        read: Fn[Nat,Nat],key: Nat,h: Eq[home<power_two(bits),True],
        begin: Eq[start<=i,True],prior: Eq[i<stop,True],bound: Eq[stop<start+n,True],
        inside: Eq[stop<power_two(bits),True],
        hit: Eq[managed_probe(roster_from(bits,home,start,n),read,key),Hit(physical_index(bits,home,stop))]) -> And[
        Eq[read(physical_index(bits,home,i))==0,False],
        Eq[read(physical_index(bits,home,i))==key,False]]:
    match n:
        case 0:
            bad: Empty=linear(begin,prior,bound)
            return absurd(bad)
        case _:
            q=physical_index(bits,home,start)
            dest=physical_index(bits,home,stop)
            match known(read(q)==0):
                case Inl(empty):
                    result: Eq[managed_probe(roster_from(bits,home,start,n),read,key),Vacancy(q)]=rewrite(empty,Refl())
                    return absurd(true_is_false(False,cong(found,trans(sym(result),hit)),Refl()))
                case Inr(nonempty):
                    match known(read(q)==key):
                        case Inl(match_key):
                            result: Eq[managed_probe(roster_from(bits,home,start,n),read,key),Hit(q)]=rewrite(nonempty,rewrite(match_key,Refl()))
                            same=cong(hit_position,trans(sym(result),hit))
                            apart=physical_distinct(bits,home,start,stop,h,linear(begin,prior),inside)
                            return absurd(true_is_false(q==dest,nat_eq_of_eq(q,dest,same),apart))
                        case Inr(miss):
                            match known(start==i):
                                case Inl(same_i):
                                    equal=nat_eq_true(start,i,same_i)
                                    return rewrite(sym(equal),Both(nonempty,miss))
                                case Inr(away):
                                    step: Eq[managed_probe(roster_from(bits,home,start,n),read,key),
                                        managed_probe(roster_from(bits,home,start+1,n-1),read,key)]=rewrite(nonempty,rewrite(miss,Refl()))
                                    return prefix_from_actual_hit(bits,home,start+1,n-1,stop,i,read,key,h,
                                        strict_after(start,i,begin,away),prior,linear(bound),inside,trans(sym(step),hit))


def actual_move_keeps_key_reachable(bits: Nat,home: Nat,hole: Nat,probe: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],b: Eq[hole<power_two(bits),True],
        c: Eq[probe<power_two(bits),True],apart: Eq[hole==probe,False],
        live: Eq[read(probe)==0,False],
        move: Eq[move_selected(power_two(bits),home,hole,probe,read(probe)),True],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(probe)),Hit(probe)]) -> Eq[
        managed_probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:moved_word(read,hole,probe,q),read(probe)),Hit(hole)]:
    cap=power_two(bits)
    dp=distance(cap,home,probe)
    match physical_exhaustive(bits,home,probe,h,c):
        case Both(bound,at):
            exact=trans(hit,sym(cong(Hit,at)))
            return moved_key_reached(bits,home,hole,probe,read,h,b,c,apart,live,move,
                lambda i:lambda earlier:prefix_from_actual_hit(bits,home,0,cap,dp,i,read,read(probe),
                    h,linear(),earlier,linear(bound),bound,exact))


def cleared_prefix_cell(bits: Nat,home: Nat,hole: Nat,read: Fn[Nat,Nat],key: Nat,
        h: Eq[home<power_two(bits),True],
        hole_at: Eq[physical_index(bits,home,distance(power_two(bits),home,hole)),hole],
        hole_bound: Eq[distance(power_two(bits),home,hole)<power_two(bits),True],
        i: Nat,earlier: Eq[i<distance(power_two(bits),home,hole),True],
        old: And[Eq[read(physical_index(bits,home,i))==0,False],
            Eq[read(physical_index(bits,home,i))==key,False]]) -> And[
        Eq[logical_word(read,hole,physical_index(bits,home,i))==0,False],
        Eq[logical_word(read,hole,physical_index(bits,home,i))==key,False]]:
    q=physical_index(bits,home,i)
    away=trans(sym(cong(lambda s:q==s,hole_at)),
        physical_distinct(bits,home,i,distance(power_two(bits),home,hole),h,earlier,hole_bound))
    unchanged=word_other(read,hole,0,q,away)
    match old:
        case Both(nonempty,miss):
            return Both(rewrite(unchanged,nonempty),rewrite(unchanged,miss))


def clear_after_hit(bits: Nat,home: Nat,hole: Nat,probe: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],b: Eq[hole<power_two(bits),True],
        c: Eq[probe<power_two(bits),True],live: Eq[read(probe)==0,False],
        before: Eq[distance(power_two(bits),home,probe)<distance(power_two(bits),home,hole),True],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(probe)),Hit(probe)]) -> Eq[
        managed_probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:logical_word(read,hole,q),read(probe)),Hit(probe)]:
    cap=power_two(bits)
    dp=distance(cap,home,probe)
    dh=distance(cap,home,hole)
    key=read(probe)
    post: Fn[Nat,Nat]=lambda q:logical_word(read,hole,q)
    match physical_exhaustive(bits,home,probe,h,c):
        case Both(probe_bound,probe_at):
            match physical_exhaustive(bits,home,hole,h,b):
                case Both(hole_bound,hole_at):
                    apart=trans(sym(cong(lambda s:physical_index(bits,home,dp)==s,hole_at)),
                        physical_distinct(bits,home,dp,dh,h,before,hole_bound))
                    at=trans(word_other(read,hole,0,physical_index(bits,home,dp),apart),cong(read,probe_at))
                    exact=trans(hit,sym(cong(Hit,probe_at)))
                    reached=hit_at_offset(bits,home,0,cap,dp,post,key,linear(),linear(probe_bound),live,at,
                        lambda i:lambda earlier:cleared_prefix_cell(bits,home,hole,read,key,h,hole_at,hole_bound,
                            i,linear(earlier,before),prefix_from_actual_hit(bits,home,0,cap,dp,i,read,key,h,
                                linear(),earlier,linear(probe_bound),probe_bound,exact)))
                    return trans(reached,cong(Hit,probe_at))

def actual_stay_keeps_key_reachable(bits: Nat,home: Nat,hole: Nat,probe: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],b: Eq[hole<power_two(bits),True],
        c: Eq[probe<power_two(bits),True],live: Eq[read(probe)==0,False],
        stay: Eq[move_selected(power_two(bits),home,hole,probe,read(probe)),False],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(probe)),Hit(probe)]) -> Eq[
        managed_probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:logical_word(read,hole,q),read(probe)),Hit(probe)]:
    return clear_after_hit(bits,home,hole,probe,read,h,b,c,live,
        live_stay_hole_outside(power_two(bits),home,hole,probe,read(probe),h,b,c,live,stay),hit)


def overwrite_prefix_cell(read: Fn[Nat,Nat],slot: Nat,value: Nat,target: Nat,q: Nat,
        nonzero: Eq[value==0,False],different: Eq[value==target,False],
        old: And[Eq[read(q)==0,False],Eq[read(q)==target,False]]) -> And[
        Eq[word(read,slot,value,q)==0,False],Eq[word(read,slot,value,q)==target,False]]:
    match known(q==slot):
        case Inl(same):
            return rewrite(same,Both(nonzero,different))
        case Inr(away):
            return rewrite(away,old)


def overwrite_keeps_other_hit(bits: Nat,home: Nat,slot: Nat,index: Nat,read: Fn[Nat,Nat],value: Nat,
        h: Eq[home<power_two(bits),True],idx: Eq[index<power_two(bits),True],
        live: Eq[read(index)==0,False],nonzero: Eq[value==0,False],
        different: Eq[value==read(index),False],apart: Eq[index==slot,False],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(index)),Hit(index)]) -> Eq[
        managed_probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:word(read,slot,value,q),read(index)),Hit(index)]:
    cap=power_two(bits)
    d=distance(cap,home,index)
    key=read(index)
    post: Fn[Nat,Nat]=lambda q:word(read,slot,value,q)
    match physical_exhaustive(bits,home,index,h,idx):
        case Both(bound,at):
            value_at=trans(cong(post,at),word_other(read,slot,value,index,apart))
            exact=trans(hit,sym(cong(Hit,at)))
            reached=hit_at_offset(bits,home,0,cap,d,post,key,linear(),linear(bound),live,value_at,
                lambda i:lambda earlier:overwrite_prefix_cell(read,slot,value,key,physical_index(bits,home,i),
                    nonzero,different,prefix_from_actual_hit(bits,home,0,cap,d,i,read,key,h,linear(),earlier,
                        linear(bound),bound,exact)))
            return trans(reached,cong(Hit,at))


def actual_move_keeps_other_hit(bits: Nat,home: Nat,hole: Nat,probe: Nat,index: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],idx: Eq[index<power_two(bits),True],
        p: Eq[probe<power_two(bits),True],live: Eq[read(index)==0,False],
        moved_live: Eq[read(probe)==0,False],different: Eq[read(probe)==read(index),False],
        apart: Eq[index==hole,False],
        before: Eq[distance(power_two(bits),home,index)<distance(power_two(bits),home,probe),True],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(index)),Hit(index)]) -> Eq[
        managed_probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:moved_word(read,hole,probe,q),read(index)),Hit(index)]:
    cap=power_two(bits)
    roster=roster_from(bits,home,0,cap)
    filled: Fn[Nat,Nat]=lambda q:word(read,hole,read(probe),q)
    same=word_other(read,hole,read(probe),index,apart)
    filled_live: Eq[filled(index)==0,False]=rewrite(same,live)
    prior=overwrite_keeps_other_hit(bits,home,hole,index,read,read(probe),h,idx,
        live,moved_live,different,apart,hit)
    exact: Eq[managed_probe(roster,filled,filled(index)),Hit(index)]=rewrite(same,prior)
    reached=clear_after_hit(bits,home,probe,index,filled,h,p,idx,filled_live,before,exact)
    return trans(sym(cong(lambda key:managed_probe(roster,lambda q:moved_word(read,hole,probe,q),key),same)),reached)

def actual_hit_before_empty(bits: Nat,home: Nat,index: Nat,zero: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],idx: Eq[index<power_two(bits),True],
        z: Eq[zero<power_two(bits),True],live: Eq[read(index)==0,False],empty: Eq[read(zero),0],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(index)),Hit(index)]) -> Eq[
        distance(power_two(bits),home,index)<distance(power_two(bits),home,zero),True]:
    cap=power_two(bits)
    di=distance(cap,home,index)
    dz=distance(cap,home,zero)
    match physical_exhaustive(bits,home,index,h,idx):
        case Both(ib,ia):
            match physical_exhaustive(bits,home,zero,h,z):
                case Both(zb,za):
                    match known(di<dz):
                        case Inl(before):
                            return before
                        case Inr(not_before):
                            match known(dz<di):
                                case Inl(earlier):
                                    exact=trans(hit,sym(cong(Hit,ia)))
                                    match prefix_from_actual_hit(bits,home,0,cap,di,dz,read,read(index),
                                        h,linear(),earlier,linear(ib),ib,exact):
                                        case Both(nonempty,_):
                                            value=trans(cong(read,za),empty)
                                            return absurd(true_is_false(read(physical_index(bits,home,dz))==0,
                                                nat_eq_of_eq(read(physical_index(bits,home,dz)),0,value),nonempty))
                                case Inr(not_earlier):
                                    same: Eq[di,dz]=linear(not_before,not_earlier)
                                    slot=trans(sym(ia),trans(cong(lambda d:physical_index(bits,home,d),same),za))
                                    value=trans(cong(read,slot),empty)
                                    return absurd(true_is_false(read(index)==0,nat_eq_of_eq(read(index),0,value),live))


def forward_distance_sum(cap: Nat,origin: Nat,a: Nat,b: Nat,
        o: Eq[origin<cap,True],ha: Eq[a<cap,True],hb: Eq[b<cap,True],
        before: Eq[distance(cap,origin,a)<distance(cap,origin,b),True]) -> Eq[
        distance(cap,origin,a)+distance(cap,a,b),distance(cap,origin,b)]:
    match cyclic_triangle(cap,origin,a,b,o,ha,hb):
        case Inl(same):
            return same
        case Inr(wrapped):
            bad: Empty=linear(wrapped,before,distance_inside(cap,a,b,ha,hb))
            return absurd(bad)


def wrapped_distance_sum(cap: Nat,origin: Nat,a: Nat,b: Nat,
        o: Eq[origin<cap,True],ha: Eq[a<cap,True],hb: Eq[b<cap,True],
        after: Eq[distance(cap,origin,b)<distance(cap,origin,a),True]) -> Eq[
        distance(cap,origin,a)+distance(cap,a,b),cap+distance(cap,origin,b)]:
    match cyclic_triangle(cap,origin,a,b,o,ha,hb):
        case Inl(same):
            bad: Empty=linear(same,after)
            return absurd(bad)
        case Inr(wrapped):
            return wrapped


def settled_probe_precedes_scan(cap: Nat,home: Nat,origin: Nat,index: Nat,scan: Nat,zero: Nat,
        h: Eq[home<cap,True],o: Eq[origin<cap,True],i: Eq[index<cap,True],
        s: Eq[scan<cap,True],z: Eq[zero<cap,True],
        settled: Eq[distance(cap,origin,index)<distance(cap,origin,scan),True],
        scan_before_zero: Eq[distance(cap,origin,scan)<distance(cap,origin,zero),True],
        avoids_empty: Eq[distance(cap,home,index)<distance(cap,home,zero),True]) -> Eq[
        distance(cap,home,index)<distance(cap,home,scan),True]:
    scan_wrap=wrapped_distance_sum(cap,origin,scan,index,o,s,i,settled)
    zero_wrap=wrapped_distance_sum(cap,origin,zero,index,o,z,i,linear(settled,scan_before_zero))
    closer: Eq[distance(cap,zero,index)<distance(cap,scan,index),True]=linear(scan_wrap,zero_wrap,scan_before_zero)
    zero_out: Eq[distance(cap,home,zero)<=distance(cap,home,index),False]=linear(avoids_empty)
    zero_back=trans(on_search_path(cap,home,zero,index,h,z,i),zero_out)
    scan_back: Eq[distance(cap,scan,index)<=distance(cap,home,index),False]=linear(zero_back,closer)
    scan_out=trans(sym(on_search_path(cap,home,scan,index,h,s,i)),scan_back)
    return linear(scan_out)


def settled_actual_hit_before_scan(bits: Nat,home: Nat,origin: Nat,index: Nat,scan: Nat,zero: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],o: Eq[origin<power_two(bits),True],
        i: Eq[index<power_two(bits),True],s: Eq[scan<power_two(bits),True],z: Eq[zero<power_two(bits),True],
        settled: Eq[distance(power_two(bits),origin,index)<distance(power_two(bits),origin,scan),True],
        scan_before_zero: Eq[distance(power_two(bits),origin,scan)<distance(power_two(bits),origin,zero),True],
        live: Eq[read(index)==0,False],empty: Eq[read(zero),0],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(index)),Hit(index)]) -> Eq[
        distance(power_two(bits),home,index)<distance(power_two(bits),home,scan),True]:
    return settled_probe_precedes_scan(power_two(bits),home,origin,index,scan,zero,h,o,i,s,z,settled,
        scan_before_zero,actual_hit_before_empty(bits,home,index,zero,read,h,i,z,live,empty,hit))


def beyond_empty_actual_hit_before_scan(bits: Nat,home: Nat,origin: Nat,index: Nat,scan: Nat,zero: Nat,read: Fn[Nat,Nat],
        h: Eq[home<power_two(bits),True],o: Eq[origin<power_two(bits),True],
        i: Eq[index<power_two(bits),True],s: Eq[scan<power_two(bits),True],z: Eq[zero<power_two(bits),True],
        scan_before_zero: Eq[distance(power_two(bits),origin,scan)<distance(power_two(bits),origin,zero),True],
        beyond: Eq[distance(power_two(bits),origin,zero)<distance(power_two(bits),origin,index),True],
        live: Eq[read(index)==0,False],empty: Eq[read(zero),0],
        hit: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,read(index)),Hit(index)]) -> Eq[
        distance(power_two(bits),home,index)<distance(power_two(bits),home,scan),True]:
    cap=power_two(bits)
    scan_sum=forward_distance_sum(cap,origin,scan,index,o,s,i,linear(scan_before_zero,beyond))
    zero_sum=forward_distance_sum(cap,origin,zero,index,o,z,i,beyond)
    closer: Eq[distance(cap,zero,index)<distance(cap,scan,index),True]=linear(scan_sum,zero_sum,scan_before_zero)
    avoids_empty=actual_hit_before_empty(bits,home,index,zero,read,h,i,z,live,empty,hit)
    zero_out: Eq[distance(cap,home,zero)<=distance(cap,home,index),False]=linear(avoids_empty)
    zero_back=trans(on_search_path(cap,home,zero,index,h,z,i),zero_out)
    scan_back: Eq[distance(cap,scan,index)<=distance(cap,home,index),False]=linear(zero_back,closer)
    return linear(trans(sym(on_search_path(cap,home,scan,index,h,s,i)),scan_back))

def actual_distinct_hits_different(bits: Nat,index: Nat,scan: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        apart: Eq[scan==index,False],
        resident: Eq[managed_probe(roster_from(bits,home(read(index)),0,power_two(bits)),read,read(index)),Hit(index)],
        selected: Eq[managed_probe(roster_from(bits,home(read(scan)),0,power_two(bits)),read,read(scan)),Hit(scan)]) -> Eq[
        read(scan)==read(index),False]:
    match known(read(scan)==read(index)):
        case Inr(different):
            return different
        case Inl(same):
            eq=nat_eq_true(read(scan),read(index),same)
            old=cong(lambda key:managed_probe(roster_from(bits,home(key),0,power_two(bits)),read,key),eq)
            same_index=cong(hit_position,trans(sym(selected),trans(old,resident)))
            return absurd(true_is_false(scan==index,nat_eq_of_eq(scan,index,same_index),apart))


def actual_other_move_from_order(bits: Nat,hole: Nat,scan: Nat,index: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        h: Eq[home(read(index))<power_two(bits),True],idx: Eq[index<power_two(bits),True],
        p: Eq[scan<power_two(bits),True],live: Eq[read(index)==0,False],moved_live: Eq[read(scan)==0,False],
        apart_hole: Eq[index==hole,False],
        before: Eq[distance(power_two(bits),home(read(index)),index)<distance(power_two(bits),home(read(index)),scan),True],
        resident: Eq[managed_probe(roster_from(bits,home(read(index)),0,power_two(bits)),read,read(index)),Hit(index)],
        selected: Eq[managed_probe(roster_from(bits,home(read(scan)),0,power_two(bits)),read,read(scan)),Hit(scan)]) -> Eq[
        managed_probe(roster_from(bits,home(read(index)),0,power_two(bits)),
            lambda q:moved_word(read,hole,scan,q),read(index)),Hit(index)]:
    cap=power_two(bits)
    match known(scan==index):
        case Inl(same):
            eq=nat_eq_true(scan,index,same)
            equal=cong(lambda q:distance(cap,home(read(index)),q),eq)
            bad: Empty=linear(before,equal)
            return absurd(bad)
        case Inr(apart_scan):
            return actual_move_keeps_other_hit(bits,home(read(index)),hole,scan,index,read,h,idx,p,live,moved_live,
                actual_distinct_hits_different(bits,index,scan,read,home,apart_scan,resident,selected),apart_hole,before,resident)


def protected_actual_move(bits: Nat,origin: Nat,hole: Nat,scan: Nat,zero: Nat,index: Nat,
        read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        h: Eq[home(read(index))<power_two(bits),True],o: Eq[origin<power_two(bits),True],
        i: Eq[index<power_two(bits),True],s: Eq[scan<power_two(bits),True],z: Eq[zero<power_two(bits),True],
        scan_before_zero: Eq[distance(power_two(bits),origin,scan)<distance(power_two(bits),origin,zero),True],
        protected: Or[Eq[distance(power_two(bits),origin,index)<distance(power_two(bits),origin,scan),True],
            Eq[distance(power_two(bits),origin,zero)<distance(power_two(bits),origin,index),True]],
        live: Eq[read(index)==0,False],moved_live: Eq[read(scan)==0,False],
        empty: Eq[read(zero),0],apart_hole: Eq[index==hole,False],
        resident: Eq[managed_probe(roster_from(bits,home(read(index)),0,power_two(bits)),read,read(index)),Hit(index)],
        selected: Eq[managed_probe(roster_from(bits,home(read(scan)),0,power_two(bits)),read,read(scan)),Hit(scan)]) -> Eq[
        managed_probe(roster_from(bits,home(read(index)),0,power_two(bits)),
            lambda q:moved_word(read,hole,scan,q),read(index)),Hit(index)]:
    match protected:
        case Inl(settled):
            before=settled_actual_hit_before_scan(bits,home(read(index)),origin,index,scan,zero,read,h,o,i,s,z,
                settled,scan_before_zero,live,empty,resident)
            return actual_other_move_from_order(bits,hole,scan,index,read,home,h,i,s,live,moved_live,apart_hole,
                before,resident,selected)
        case Inr(beyond):
            before=beyond_empty_actual_hit_before_scan(bits,home(read(index)),origin,index,scan,zero,read,h,o,i,s,z,
                scan_before_zero,beyond,live,empty,resident)
            return actual_other_move_from_order(bits,hole,scan,index,read,home,h,i,s,live,moved_live,apart_hole,
                before,resident,selected)
