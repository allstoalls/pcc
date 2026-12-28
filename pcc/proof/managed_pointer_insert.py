"""Revalidate the final selected vacant slot and preserve resident identities."""
from __future__ import annotations
from pcc.proof.managed_pointer_insert_source import Admission, Rejected, Existing, InsertAt, InvalidProbe, admission, final_word, final_count
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_rehash import probe_agrees
from pcc.proof.allocator_hash_probe_source import Probe, Hit, Vacancy, probe
from pcc.proof.allocator_probe_roster_source import power_two, occupancy, roster_from, vacancy_is_empty
from pcc.proof.allocator_probe_roster import rehash_nonfull_absent_empty
from pcc.proof.allocator_rehash import word_here, word_other
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_rehash_from_reachability import fresh_word_hit, fresh_word_keeps_hit
from pcc.proof.allocator_reserve import occupancy_fill_empty
from pcc.proof.allocator_rehash_induction import fresh_probe_inside, result_inside
from pcc.proof.allocator_bind_unique import vacancy_absent
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, And, Both, Nothing, trans, sym, cong
from pcc.proof.runtime import Nat, Bool, Fn, Pi, linear, rewrite


def duplicate_does_not_insert(slot: Nat,grow: Bool,grown: Bool,after: Probe,read: Fn[Nat,Nat],key: Nat,q: Nat,count: Nat) -> And[
        Eq[final_word(read,admission(True,True,Hit(slot),grow,grown,after),key,q),read(q)],
        Eq[final_count(count,admission(True,True,Hit(slot),grow,grown,after)),count]]:
    return Both(Refl(),Refl())


def failed_growth_does_not_insert(slot: Nat,after: Probe,read: Fn[Nat,Nat],key: Nat,q: Nat,count: Nat) -> And[
        Eq[final_word(read,admission(True,True,Vacancy(slot),True,False,after),key,q),read(q)],
        Eq[final_count(count,admission(True,True,Vacancy(slot),True,False,after)),count]]:
    return Both(Refl(),Refl())


def successful_growth_reselects(old_slot: Nat,new_slot: Nat) -> Eq[
        admission(True,True,Vacancy(old_slot),True,True,Vacancy(new_slot)),InsertAt(new_slot)]:
    return Refl()


def inserted_no_marker(read: Fn[Nat,Nat],slot: Nat,key: Nat,q: Nat,
        clean: Pi[Nat,lambda i:Eq[read(i)==1,False]],valid: Eq[key==1,False]) -> Eq[
        final_word(read,InsertAt(slot),key,q)==1,False]:
    match known(q==slot):
        case Inl(same):
            return rewrite(same,valid)
        case Inr(away):
            return rewrite(away,clean(q))


def actual_insert_empty(bits: Nat,home: Nat,read: Fn[Nat,Nat],key: Nat,slot: Nat,
        inside: Eq[home<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        absent: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==key,False]]],
        clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],
        chosen: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,key),Vacancy(slot)]) -> Eq[read(slot)==0,True]:
    roster=roster_from(bits,home,0,power_two(bits))
    vacant=trans(sym(probe_agrees(roster,read,key,clean)),chosen)
    return trans(sym(cong(lambda r:vacancy_is_empty(r,read),vacant)),
        rehash_nonfull_absent_empty(bits,home,read,key,inside,nonfull,absent,lambda q:lambda _:clean(q)))


def actual_insert_hit(roster: list[Nat],read: Fn[Nat,Nat],slot: Nat,key: Nat,
        clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],nonnull: Eq[key==0,False],valid: Eq[key==1,False],
        empty: Eq[read(slot),0],chosen: Eq[managed_probe(roster,read,key),Vacancy(slot)]) -> Eq[
        managed_probe(roster,lambda q:final_word(read,InsertAt(slot),key,q),key),Hit(slot)]:
    post: Fn[Nat,Nat] = lambda q:final_word(read,InsertAt(slot),key,q)
    post_clean: Pi[Nat,lambda q:Eq[post(q)==1,False]] = lambda q:inserted_no_marker(read,slot,key,q,clean,valid)
    before=trans(sym(probe_agrees(roster,read,key,clean)),chosen)
    return trans(probe_agrees(roster,post,key,post_clean),fresh_word_hit(roster,read,slot,key,clean,nonnull,empty,before))


def actual_insert_preserves_old_hit(roster: list[Nat],read: Fn[Nat,Nat],slot: Nat,key: Nat,target: Nat,index: Nat,
        clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],valid: Eq[key==1,False],empty: Eq[read(slot),0],
        prior: Eq[managed_probe(roster,read,target),Hit(index)]) -> Eq[
        managed_probe(roster,lambda q:final_word(read,InsertAt(slot),key,q),target),Hit(index)]:
    post: Fn[Nat,Nat] = lambda q:final_word(read,InsertAt(slot),key,q)
    post_clean: Pi[Nat,lambda q:Eq[post(q)==1,False]] = lambda q:inserted_no_marker(read,slot,key,q,clean,valid)
    before=trans(sym(probe_agrees(roster,read,target,clean)),prior)
    return trans(probe_agrees(roster,post,target,post_clean),fresh_word_keeps_hit(roster,read,slot,key,target,index,clean,empty,before))


def actual_insert_occupancy(read: Fn[Nat,Nat],slot: Nat,key: Nat,cap: Nat,count: Nat,
        inside: Eq[slot<cap,True],empty: Eq[read(slot),0],nonnull: Eq[key==0,False],
        correct: Eq[occupancy(read,cap),count]) -> Eq[
        occupancy(lambda q:final_word(read,InsertAt(slot),key,q),cap),final_count(count,InsertAt(slot))]:
    return trans(occupancy_fill_empty(read,slot,key,cap,inside,empty,nonnull),cong(lambda n:n+1,correct))


def actual_insert_from_reachable(bits: Nat,home: Nat,read: Fn[Nat,Nat],key: Nat,slot: Nat,count: Nat,
        home_inside: Eq[home<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        count_correct: Eq[occupancy(read,power_two(bits)),count],nonnull: Eq[key==0,False],valid: Eq[key==1,False],
        clean: Pi[Nat,lambda q:Eq[read(q)==1,False]],
        chosen: Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,key),Vacancy(slot)],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q),key],
            Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,key),Hit(q)]]]) -> And[
        Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:final_word(read,InsertAt(slot),key,q),key),Hit(slot)],
        Eq[occupancy(lambda q:final_word(read,InsertAt(slot),key,q),power_two(bits)),final_count(count,InsertAt(slot))]]:
    roster=roster_from(bits,home,0,power_two(bits))
    allocator_probe=probe_agrees(roster,read,key,clean)
    picked=trans(sym(allocator_probe),chosen)
    absent: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==key,False]]] = lambda q:lambda b:vacancy_absent(
        read,roster,key,slot,q,picked,lambda same:trans(sym(allocator_probe),reachable(q)(b)(same)))
    empty_bool=actual_insert_empty(bits,home,read,key,slot,home_inside,nonfull,absent,clean,chosen)
    empty=nat_eq_true(read(slot),0,empty_bool)
    inside: Eq[slot<power_two(bits),True] = trans(sym(cong(lambda r:result_inside(r,power_two(bits)),picked)),
        fresh_probe_inside(bits,home,0,power_two(bits),read,key,home_inside,linear(),lambda q:lambda _:clean(q)))
    return Both(actual_insert_hit(roster,read,slot,key,clean,nonnull,valid,empty,chosen),
        actual_insert_occupancy(read,slot,key,power_two(bits),count,inside,empty,nonnull,count_correct))
