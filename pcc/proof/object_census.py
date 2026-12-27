"""Bounded prefix and count of the source-bound stable census streams."""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true, nat_eq_refl, zero_add, not_true
from pcc.proof.lists import kept, length, taken, length_taken, append
from pcc.proof.loops import known
from pcc.proof.object_census_source import (
    slab_row, cell_address, state_address, small_match, managed_match, flags_read,
    walk_rows, actual_count, actual_writes, actual_output,
)
from pcc.proof.prelude import And, Both, Empty, absurd, Eq, Refl, Inl, Inr, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear, rewrite, impossible


def count_exact(cells: list[Nat], matches: Fn[Nat,Bool], total: Nat) -> Eq[
        actual_count(cells,matches,total),total+length(kept(cells,matches))]:
    match cells:
        case []:
            return Refl()
        case [obj,*rest]:
            match known(matches(obj)):
                case Inl(hit):
                    return rewrite(hit,linear(count_exact(rest,matches,total+1)))
                case Inr(miss):
                    return rewrite(miss,count_exact(rest,matches,total))


def out_of_room(cap: Nat,total: Nat,no: Eq[total<cap,False]) -> Eq[monus(cap,total),0]:
    match cap,total:
        case (0,0):
            return Refl()
        case (0,_):
            return Refl()
        case (_,0):
            return linear(no)
        case (_,_):
            return out_of_room(cap-1,total-1,no)


def room_step(cap: Nat,total: Nat,yes: Eq[total<cap,True]) -> Eq[
        monus(cap,total),monus(cap,total+1)+1]:
    match cap,total:
        case (0,_):
            return linear(yes)
        case (_,0):
            return Refl()
        case (_,_):
            return room_step(cap-1,total-1,yes)


def prefix_exact(cells: list[Nat], matches: Fn[Nat,Bool], total: Nat, cap: Nat) -> Eq[
        actual_writes(cells,matches,total,cap),taken(kept(cells,matches),monus(cap,total))]:
    match cells:
        case []:
            match monus(cap,total):
                case 0:
                    return Refl()
                case _:
                    return Refl()
        case [obj,*rest]:
            match known(matches(obj)):
                case Inr(miss):
                    return rewrite(miss,prefix_exact(rest,matches,total,cap))
                case Inl(hit):
                    match known(total<cap):
                        case Inl(yes):
                            return rewrite(hit,rewrite(yes,rewrite(room_step(cap,total,yes),
                                cong(lambda xs:[obj,*xs],prefix_exact(rest,matches,total+1,cap)))))
                        case Inr(no):
                            later: Eq[total+1<cap,False] = linear(no)
                            tail_empty: Eq[actual_writes(rest,matches,total+1,cap),[]] = trans(
                                prefix_exact(rest,matches,total+1,cap),
                                cong(lambda n:taken(kept(rest,matches),n),out_of_room(cap,total+1,later)))
                            return rewrite(hit,rewrite(no,rewrite(out_of_room(cap,total,no),tail_empty)))


def small_count_exact(rows: list[Nat], admitted: Fn[Nat,Bool], cells: Fn[Nat,list[Nat]],
        live: Fn[Nat,Nat], flags: Fn[Nat,Bool]) -> Eq[
        actual_count(walk_rows(rows,admitted,cells),lambda o:small_match(live(o),flags(o)),0),
        length(kept(walk_rows(rows,admitted,cells),lambda o:small_match(live(o),flags(o))))]:
    return trans(count_exact(walk_rows(rows,admitted,cells),lambda o:small_match(live(o),flags(o)),0),
        zero_add(length(kept(walk_rows(rows,admitted,cells),lambda o:small_match(live(o),flags(o))))))


def small_prefix_exact(rows: list[Nat], admitted: Fn[Nat,Bool], cells: Fn[Nat,list[Nat]],
        live: Fn[Nat,Nat], flags: Fn[Nat,Bool], cap: Nat) -> Eq[
        actual_writes(walk_rows(rows,admitted,cells),lambda o:small_match(live(o),flags(o)),0,cap),
        taken(kept(walk_rows(rows,admitted,cells),lambda o:small_match(live(o),flags(o))),cap)]:
    return prefix_exact(walk_rows(rows,admitted,cells),lambda o:small_match(live(o),flags(o)),0,cap)


def managed_count_exact(slots: list[Nat], nonnull: Fn[Nat,Bool], flags: Fn[Nat,Bool]) -> Eq[
        actual_count(slots,lambda o:managed_match(nonnull(o),flags(o)),0),
        length(kept(slots,lambda o:managed_match(nonnull(o),flags(o))))]:
    return trans(count_exact(slots,lambda o:managed_match(nonnull(o),flags(o)),0),
        zero_add(length(kept(slots,lambda o:managed_match(nonnull(o),flags(o))))))


def managed_prefix_exact(slots: list[Nat], nonnull: Fn[Nat,Bool], flags: Fn[Nat,Bool],cap: Nat) -> Eq[
        actual_writes(slots,lambda o:managed_match(nonnull(o),flags(o)),0,cap),
        taken(kept(slots,lambda o:managed_match(nonnull(o),flags(o))),cap)]:
    return prefix_exact(slots,lambda o:managed_match(nonnull(o),flags(o)),0,cap)


def empty_or_tombstone(kind: Nat,listed: Nat,key: Nat,base: Nat) -> Eq[
        slab_row(False,kind,listed,key,base),False]:
    return Refl()


def canonical_key(key: Nat,base: Nat,listed: Nat,
        accepted: Eq[slab_row(True,1,listed,key,base),True]) -> Eq[base//4096,key]:
    match known(listed!=4):
        case Inl(good):
            gate: Eq[slab_row(True,1,listed,key,base),base//4096==key] = rewrite(good,Refl())
            return nat_eq_true(base//4096,key,trans(sym(gate),accepted))
        case Inr(bad):
            refused: Eq[slab_row(True,1,listed,key,base),False] = rewrite(bad,Refl())
            contradiction: Eq[False,True] = trans(sym(refused),accepted)
            return impossible(contradiction)


def canonical_unique(key1: Nat,key2: Nat,base: Nat,list1: Nat,list2: Nat,
        a: Eq[slab_row(True,1,list1,key1,base),True],
        b: Eq[slab_row(True,1,list2,key2,base),True]) -> Eq[key1,key2]:
    return trans(sym(canonical_key(key1,base,list1,a)),canonical_key(key2,base,list2,b))


def discarded_row(key: Nat,base: Nat) -> Eq[slab_row(True,1,4,key,base),False]:
    return Refl()


def raw_row(key: Nat,base: Nat) -> Eq[slab_row(True,0,0,key,base),False]:
    return Refl()


def compact_state_offset(obj: Nat) -> Eq[state_address(obj,32),monus(obj,8)]:
    return Refl()


def legacy_state_offset(obj: Nat) -> Eq[state_address(obj,48),monus(obj,48)]:
    return Refl()


def no_dead_flags(state: Nat,dead: Eq[flags_read(state),False]) -> Eq[
        small_match(state,True),False]:
    return rewrite(dead,Refl())


def no_null_flags(flags: Bool) -> Eq[managed_match(False,flags),False]:
    return Refl()


def no_dead_match(state: Nat,flags: Bool,dead: Eq[flags_read(state),False]) -> Eq[
        small_match(state,flags),False]:
    return rewrite(dead,Refl())


def apart_less(a: Nat,b: Nat,less: Eq[a<b,True]) -> Eq[a==b,False]:
    match known(a==b):
        case Inr(no):
            return no
        case Inl(yes):
            same = nat_eq_true(a,b,yes)
            contradiction: Empty = linear(less,same)
            return absurd(contradiction)


def apart_greater(a: Nat,b: Nat,greater: Eq[b<a,True]) -> Eq[a==b,False]:
    match known(a==b):
        case Inr(no):
            return no
        case Inl(yes):
            same = nat_eq_true(a,b,yes)
            contradiction: Empty = linear(greater,same)
            return absurd(contradiction)


def untouched_beyond(cells: list[Nat],matches: Fn[Nat,Bool],total: Nat,cap: Nat,
        query: Nat,prior: Nat,outside: Eq[cap<=query,True]) -> Eq[
        actual_output(cells,matches,total,cap,query,prior),prior]:
    match cells:
        case []:
            return Refl()
        case [obj,*rest]:
            match known(matches(obj)):
                case Inr(miss):
                    return rewrite(miss,untouched_beyond(rest,matches,total,cap,query,prior,outside))
                case Inl(hit):
                    match known(total<cap):
                        case Inr(full):
                            return rewrite(hit,rewrite(full,untouched_beyond(rest,matches,total+1,cap,query,prior,outside)))
                        case Inl(room):
                            apart: Eq[query==total,False] = apart_greater(query,total,linear(room,outside))
                            return rewrite(hit,rewrite(room,rewrite(apart,
                                untouched_beyond(rest,matches,total+1,cap,query,prior,outside))))


def untouched_before(cells: list[Nat],matches: Fn[Nat,Bool],total: Nat,cap: Nat,
        query: Nat,prior: Nat,before: Eq[query<total,True]) -> Eq[
        actual_output(cells,matches,total,cap,query,prior),prior]:
    match cells:
        case []:
            return Refl()
        case [obj,*rest]:
            match known(matches(obj)):
                case Inr(miss):
                    return rewrite(miss,untouched_before(rest,matches,total,cap,query,prior,before))
                case Inl(hit):
                    match known(total<cap):
                        case Inr(full):
                            return rewrite(hit,rewrite(full,untouched_before(rest,matches,total+1,cap,query,prior,linear(before))))
                        case Inl(room):
                            apart: Eq[query==total,False] = apart_less(query,total,before)
                            return rewrite(hit,rewrite(room,rewrite(apart,
                                untouched_before(rest,matches,total+1,cap,query,prior,linear(before)))))


def first_match_written(obj: Nat,rest: list[Nat],matches: Fn[Nat,Bool],total: Nat,cap: Nat,
        prior: Nat,hit: Eq[matches(obj),True],room: Eq[total<cap,True]) -> Eq[
        actual_output([obj,*rest],matches,total,cap,total,prior),obj]:
    return rewrite(hit,rewrite(room,rewrite(nat_eq_refl(total),
        untouched_before(rest,matches,total+1,cap,total,obj,linear()))))


def exact_capacity_bound(cells: list[Nat],matches: Fn[Nat,Bool],cap: Nat) -> Eq[
        length(actual_writes(cells,matches,0,cap))<=cap,True]:
    match length_taken(kept(cells,matches),cap):
        case Both(bound,_):
            return trans(cong(lambda xs:length(xs)<=cap,prefix_exact(cells,matches,0,cap)),bound)


def take_whole(xs: list[Nat]) -> Eq[taken(xs,length(xs)),xs]:
    match xs:
        case []:
            return Refl()
        case [x,*rest]:
            return cong(lambda ys:[x,*ys],take_whole(rest))


def full_count_fill(cells: list[Nat],matches: Fn[Nat,Bool]) -> Eq[
        actual_writes(cells,matches,0,actual_count(cells,matches,0)),kept(cells,matches)]:
    count = trans(count_exact(cells,matches,0),zero_add(length(kept(cells,matches))))
    return rewrite(count,trans(prefix_exact(cells,matches,0,length(kept(cells,matches))),
                               take_whole(kept(cells,matches))))
