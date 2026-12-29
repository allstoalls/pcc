"""Compose the source-bound backshift with the resident registry contract.

For an exclusively owned nonfull table with canonical initial hits, removal
preserves every other live identity at a uniquely reachable final slot and
removes the selected identity entirely. Capacity, canonical masked homes and
stable ownership remain premises. This is not a concurrent publication proof.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite
from pcc.proof.prelude import Eq, Refl, And, Both, Inl, Inr, Empty, absurd, trans, sym, cong, monus
from pcc.proof.arithmetic import nat_eq_true, nat_eq_of_eq, nat_eq_refl
from pcc.proof.collector_refinement import true_is_false, distinct, differ
from pcc.proof.loops import known
from pcc.proof.allocator_probe_roster_source import power_two, roster_from, occupancy
from pcc.proof.allocator_bind_probe_result import hit_position
from pcc.proof.allocator_reserve import earlier_slot
from pcc.proof.allocator_probe_roster import less_apart
from pcc.proof.allocator_hash_probe_source import Hit
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_remove_source import multiplicity, token
from pcc.proof.managed_pointer_remove_scan import actual_nonfull_removal_identity
from pcc.proof.managed_pointer_remove_reachability import scanned_word, actual_nonfull_removal_all_hits
from pcc.proof.managed_pointer_remove_path import reverse_distinct


def managed_same_hit_impossible(bits: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],i: Nat,j: Nat,
        apart: Eq[i==j,False],
        left: Eq[managed_probe(roster_from(bits,home(read(i)),0,power_two(bits)),read,read(i)),Hit(i)],
        right: Eq[managed_probe(roster_from(bits,home(read(j)),0,power_two(bits)),read,read(j)),Hit(j)],
        same: Eq[read(i),read(j)]) -> Empty:
    aligned: Eq[managed_probe(roster_from(bits,home(read(i)),0,power_two(bits)),read,read(i)),Hit(j)]=rewrite(same,right)
    return distinct(i,j,apart,cong(hit_position,trans(sym(left),aligned)))


def managed_hits_distinct(bits: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],i: Nat,j: Nat,
        apart: Eq[i==j,False],
        left: Eq[managed_probe(roster_from(bits,home(read(i)),0,power_two(bits)),read,read(i)),Hit(i)],
        right: Eq[managed_probe(roster_from(bits,home(read(j)),0,power_two(bits)),read,read(j)),Hit(j)]) -> Eq[
        read(i)==read(j),False]:
    return differ(read(i),read(j),lambda equal:managed_same_hit_impossible(bits,read,home,i,j,apart,left,right,equal))


def multiplicity_absent(n: Nat,read: Fn[Nat,Nat],key: Nat,
        absent: Pi[Nat,lambda q:Fn[Eq[q<n,True],Eq[read(q)==key,False]]]) -> Eq[multiplicity(read,key,n),0]:
    match n:
        case 0:
            return Refl()
        case _:
            rest=multiplicity_absent(n-1,read,key,lambda q:lambda bound:absent(q)(linear(bound)))
            return rewrite(absent(n-1)(linear()),rewrite(rest,Refl()))


def multiplicity_present(n: Nat,read: Fn[Nat,Nat],key: Nat,index: Nat,
        inside: Eq[index<n,True],same: Eq[read(index),key]) -> Eq[0<multiplicity(read,key,n),True]:
    match n:
        case 0:
            impossible: Empty=linear(inside)
            return absurd(impossible)
        case _:
            match known(index==n-1):
                case Inl(last):
                    at=nat_eq_true(index,n-1,last)
                    key_at_last=trans(cong(read,sym(at)),same)
                    hit=nat_eq_of_eq(read(n-1),key,key_at_last)
                    return rewrite(hit,linear())
                case Inr(not_last):
                    earlier=earlier_slot(index,n-1,inside,reverse_distinct(index,n-1,not_last))
                    prior=multiplicity_present(n-1,read,key,index,earlier,same)
                    return linear(prior)


def multiplicity_unique(n: Nat,read: Fn[Nat,Nat],key: Nat,
        unique: Pi[Nat,lambda i:Fn[Eq[i<n,True],Pi[Nat,lambda j:Fn[Eq[j<n,True],
            Fn[Eq[i==j,False],Fn[Eq[read(i),key],Eq[read(j)==key,False]]]]]]]) -> Eq[
        multiplicity(read,key,n)<=1,True]:
    match n:
        case 0:
            return Refl()
        case _:
            match known(read(n-1)==key):
                case Inl(hit):
                    absent=multiplicity_absent(n-1,read,key,lambda q:lambda bound:
                        unique(n-1)(linear())(q)(linear(bound))(reverse_distinct(q,n-1,less_apart(q,n-1,bound)))(
                            nat_eq_true(read(n-1),key,hit)))
                    return rewrite(hit,rewrite(absent,Refl()))
                case Inr(other):
                    prior=multiplicity_unique(n-1,read,key,lambda i:lambda ib:lambda j:lambda jb:lambda apart:lambda same:
                        unique(i)(linear(ib))(j)(linear(jb))(apart)(same))
                    return rewrite(other,linear(prior))


def last_matching_slot(n: Nat,read: Fn[Nat,Nat],key: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            if read(n-1)==key:
                return n-1
            return last_matching_slot(n-1,read,key)


def positive_multiplicity_has_slot(n: Nat,read: Fn[Nat,Nat],key: Nat,
        positive: Eq[0<multiplicity(read,key,n),True]) -> And[
        Eq[last_matching_slot(n,read,key)<n,True],Eq[read(last_matching_slot(n,read,key)),key]]:
    match n:
        case 0:
            bad: Empty=linear(positive)
            return absurd(bad)
        case _:
            match known(read(n-1)==key):
                case Inl(hit):
                    return rewrite(hit,Both(linear(),nat_eq_true(read(n-1),key,hit)))
                case Inr(other):
                    same_count: Eq[multiplicity(read,key,n),multiplicity(read,key,n-1)]=rewrite(other,linear())
                    smaller=trans(sym(cong(lambda count:0<count,same_count)),positive)
                    match positive_multiplicity_has_slot(n-1,read,key,smaller):
                        case Both(inside,same):
                            return rewrite(other,Both(linear(inside),same))


def removed_words(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],q: Nat) -> Nat:
    return scanned_word(bits,origin,1,monus(power_two(bits),1),read,home,0,q)


def old_unique_for_key(bits: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],key: Nat,
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        key_live: Eq[key==0,False],i: Nat,ib: Eq[i<power_two(bits),True],j: Nat,jb: Eq[j<power_two(bits),True],
        apart: Eq[i==j,False],same_i: Eq[read(i),key]) -> Eq[read(j)==key,False]:
    live_i: Eq[read(i)==0,False]=rewrite(same_i,key_live)
    return differ(read(j),key,lambda same_j: true_is_false(read(i)==read(j),
        nat_eq_of_eq(read(i),read(j),trans(same_i,sym(same_j))),
        managed_hits_distinct(bits,read,home,i,j,apart,hits(i)(ib)(live_i),
            hits(j)(jb)(rewrite(same_j,key_live)))))


def selected_identity_absent(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        o: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        origin_live: Eq[read(origin)==0,False],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        index: Nat,inside: Eq[index<power_two(bits),True]) -> Eq[
        removed_words(bits,origin,read,home,index)==read(origin),False]:
    cap=power_two(bits)
    key=read(origin)
    final: Fn[Nat,Nat]=lambda q:removed_words(bits,origin,read,home,q)
    upper=multiplicity_unique(cap,read,key,lambda i:lambda ib:lambda j:lambda jb:lambda apart:lambda same:
        old_unique_for_key(bits,read,home,key,hits,origin_live,i,ib,j,jb,apart,same))
    match actual_nonfull_removal_identity(bits,origin,read,home,key,o,nonfull,origin_live,
            reverse_distinct(key,0,origin_live)):
        case Both(_,kept):
            one: Eq[token(key,key),1]=rewrite(nat_eq_refl(key),Refl())
            empty: Eq[multiplicity(final,key,cap),0]=linear(kept,one,upper)
            return differ(final(index),key,lambda same:
                true_is_false(0<multiplicity(final,key,cap),multiplicity_present(cap,final,key,index,inside,same),
                    rewrite(empty,Refl())))


def survivor_lookup(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        o: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        origin_live: Eq[read(origin)==0,False],
        homes: Pi[Nat,lambda key:Eq[home(key)<power_two(bits),True]],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        index: Nat,inside: Eq[index<power_two(bits),True],apart: Eq[index==origin,False],live: Eq[read(index)==0,False]) -> And[
        Eq[last_matching_slot(power_two(bits),lambda q:removed_words(bits,origin,read,home,q),read(index))<power_two(bits),True],
        Eq[managed_probe(roster_from(bits,home(read(index)),0,power_two(bits)),
            lambda q:removed_words(bits,origin,read,home,q),read(index)),
            Hit(last_matching_slot(power_two(bits),lambda q:removed_words(bits,origin,read,home,q),read(index)))]]:
    cap=power_two(bits)
    key=read(index)
    final: Fn[Nat,Nat]=lambda q:removed_words(bits,origin,read,home,q)
    different=managed_hits_distinct(bits,read,home,origin,index,reverse_distinct(index,origin,apart),
        hits(origin)(o)(origin_live),hits(index)(inside)(live))
    present=multiplicity_present(cap,read,key,index,inside,Refl())
    match actual_nonfull_removal_identity(bits,origin,read,home,key,o,nonfull,origin_live,reverse_distinct(key,0,live)):
        case Both(_,kept):
            zero: Eq[token(read(origin),key),0]=rewrite(different,Refl())
            retained: Eq[0<multiplicity(final,key,cap),True]=linear(kept,zero,present)
            destination=last_matching_slot(cap,final,key)
            match positive_multiplicity_has_slot(cap,final,key,retained):
                case Both(dst,value):
                    final_live: Eq[final(destination)==0,False]=rewrite(value,live)
                    result=actual_nonfull_removal_all_hits(bits,origin,read,home,o,nonfull,origin_live,
                        homes,lambda q:lambda qi:lambda away:lambda qlive:hits(q)(qi)(qlive),
                        destination,dst,final_live)
                    return Both(dst,trans(cong(lambda k:managed_probe(roster_from(bits,home(k),0,cap),final,k),sym(value)),result))


def no_new_identity(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        o: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        origin_live: Eq[read(origin)==0,False],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        index: Nat,inside: Eq[index<power_two(bits),True],
        live: Eq[removed_words(bits,origin,read,home,index)==0,False]) -> And[
        Eq[last_matching_slot(power_two(bits),read,removed_words(bits,origin,read,home,index))<power_two(bits),True],
        Eq[managed_probe(roster_from(bits,home(removed_words(bits,origin,read,home,index)),0,power_two(bits)),
            read,removed_words(bits,origin,read,home,index)),Hit(last_matching_slot(power_two(bits),read,
                removed_words(bits,origin,read,home,index)))]]:
    cap=power_two(bits)
    final: Fn[Nat,Nat]=lambda q:removed_words(bits,origin,read,home,q)
    key=final(index)
    present=multiplicity_present(cap,final,key,index,inside,Refl())
    match actual_nonfull_removal_identity(bits,origin,read,home,key,o,nonfull,origin_live,reverse_distinct(key,0,live)):
        case Both(_,kept):
            old_present: Eq[0<multiplicity(read,key,cap),True]=linear(kept,present)
            old_index=last_matching_slot(cap,read,key)
            match positive_multiplicity_has_slot(cap,read,key,old_present):
                case Both(old_inside,value):
                    old_live: Eq[read(old_index)==0,False]=rewrite(value,live)
                    found=hits(old_index)(old_inside)(old_live)
                    return Both(old_inside,trans(cong(lambda k:managed_probe(roster_from(bits,home(k),0,cap),read,k),sym(value)),found))


def final_keys_distinct(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        o: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        origin_live: Eq[read(origin)==0,False],
        homes: Pi[Nat,lambda key:Eq[home(key)<power_two(bits),True]],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        i: Nat,ib: Eq[i<power_two(bits),True],ilive: Eq[removed_words(bits,origin,read,home,i)==0,False],
        j: Nat,jb: Eq[j<power_two(bits),True],jlive: Eq[removed_words(bits,origin,read,home,j)==0,False],
        apart: Eq[i==j,False]) -> Eq[removed_words(bits,origin,read,home,i)==removed_words(bits,origin,read,home,j),False]:
    final: Fn[Nat,Nat]=lambda q:removed_words(bits,origin,read,home,q)
    return managed_hits_distinct(bits,final,home,i,j,apart,
        actual_nonfull_removal_all_hits(bits,origin,read,home,o,nonfull,origin_live,homes,
            lambda q:lambda qi:lambda away:lambda qlive:hits(q)(qi)(qlive),i,ib,ilive),
        actual_nonfull_removal_all_hits(bits,origin,read,home,o,nonfull,origin_live,homes,
            lambda q:lambda qi:lambda away:lambda qlive:hits(q)(qi)(qlive),j,jb,jlive))
