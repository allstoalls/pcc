"""Conservation of each resident identity across a physical backshift."""
from __future__ import annotations
from pcc.proof.managed_pointer_remove_source import logical_word, moved_word, token, multiplicity, final_count, final_words, valid_moves, live_moves
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_rehash import word_here, word_other
from pcc.proof.allocator_reserve import earlier_slot, occupancy_fill_empty
from pcc.proof.allocator_probe_roster import less_apart
from pcc.proof.allocator_probe_roster_source import occupancy
from pcc.proof.allocator_rehash_induction import occupancy_agrees
from pcc.proof.arithmetic import nat_eq_true, band_left, band_right, not_true, monus_back
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Empty, absurd, trans, sym, cong
from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite


def mult_agrees(n: Nat,read: Fn[Nat,Nat],other: Fn[Nat,Nat],target: Nat,
        same: Pi[Nat,lambda q:Eq[read(q),other(q)]]) -> Eq[multiplicity(read,target,n),multiplicity(other,target,n)]:
    match n:
        case 0:
            return Refl()
        case _:
            return rewrite(same(n-1),linear(mult_agrees(n-1,read,other,target,same)))


def mult_outside(read: Fn[Nat,Nat],slot: Nat,value: Nat,target: Nat,n: Nat,
        outside: Eq[n<=slot,True]) -> Eq[multiplicity(lambda q:word(read,slot,value,q),target,n),multiplicity(read,target,n)]:
    match n:
        case 0:
            return Refl()
        case _:
            away=less_apart(n-1,slot,linear(outside))
            return rewrite(word_other(read,slot,value,n-1,away),
                linear(mult_outside(read,slot,value,target,n-1,linear(outside))))


def mult_replace(read: Fn[Nat,Nat],slot: Nat,value: Nat,target: Nat,n: Nat,
        inside: Eq[slot<n,True]) -> Eq[
        multiplicity(lambda q:word(read,slot,value,q),target,n)+token(read(slot),target),
        multiplicity(read,target,n)+token(value,target)]:
    match n:
        case 0:
            bad: Empty=linear(inside)
            return absurd(bad)
        case _:
            match known((n-1)==slot):
                case Inl(same):
                    equal=nat_eq_true(n-1,slot,same)
                    return rewrite(same,rewrite(cong(read,equal),linear(
                        mult_outside(read,slot,value,target,n-1,linear(equal)))))
                case Inr(away):
                    return rewrite(word_other(read,slot,value,n-1,away),linear(
                        mult_replace(read,slot,value,target,n-1,earlier_slot(slot,n-1,inside,away))))


def moved_point(read: Fn[Nat,Nat],hole: Nat,probe: Nat,q: Nat,apart: Eq[probe==hole,False]) -> Eq[
        moved_word(read,hole,probe,q),
        word(lambda i:word(lambda j:logical_word(read,hole,j),hole,read(probe),i),probe,0,q)]:
    match known(q==probe):
        case Inl(same):
            return rewrite(same,Refl())
        case Inr(away):
            match known(q==hole):
                case Inl(at_hole):
                    return rewrite(away,rewrite(at_hole,Refl()))
                case Inr(other):
                    return rewrite(away,rewrite(other,rewrite(other,Refl())))


def moved_keeps_identity(read: Fn[Nat,Nat],hole: Nat,probe: Nat,target: Nat,n: Nat,
        hole_in: Eq[hole<n,True],probe_in: Eq[probe<n,True],
        apart: Eq[probe==hole,False],nonzero: Eq[0==target,False]) -> Eq[
        multiplicity(lambda q:moved_word(read,hole,probe,q),target,n),
        multiplicity(lambda q:logical_word(read,hole,q),target,n)]:
    logical: Fn[Nat,Nat]=lambda q:logical_word(read,hole,q)
    filled: Fn[Nat,Nat]=lambda q:word(logical,hole,read(probe),q)
    final: Fn[Nat,Nat]=lambda q:word(filled,probe,0,q)
    zero=word_here(read,hole,0)
    fill=mult_replace(logical,hole,read(probe),target,n,hole_in)
    clear=mult_replace(filled,probe,0,target,n,probe_in)
    at_probe=trans(word_other(logical,hole,read(probe),probe,apart),word_other(read,hole,0,probe,apart))
    zero_token: Eq[token(0,target),0] = rewrite(nonzero,Refl())
    before_fill=cong(lambda v:multiplicity(filled,target,n)+token(v,target),zero)
    fill_zero=trans(sym(before_fill),fill)
    first: Eq[multiplicity(filled,target,n),multiplicity(logical,target,n)+token(read(probe),target)] = linear(fill_zero,zero_token)
    before_clear=cong(lambda v:multiplicity(final,target,n)+token(v,target),at_probe)
    clear_zero=trans(sym(before_clear),clear)
    second: Eq[multiplicity(final,target,n)+token(read(probe),target),multiplicity(filled,target,n)] = linear(clear_zero,zero_token)
    exact=mult_agrees(n,lambda q:moved_word(read,hole,probe,q),final,target,
        lambda q:moved_point(read,hole,probe,q,apart))
    return trans(exact,linear(first,second))


def initial_removes_one(read: Fn[Nat,Nat],hole: Nat,target: Nat,n: Nat,
        inside: Eq[hole<n,True],nonzero: Eq[0==target,False]) -> Eq[
        multiplicity(lambda q:logical_word(read,hole,q),target,n)+token(read(hole),target),
        multiplicity(read,target,n)]:
    zero_token: Eq[token(0,target),0] = rewrite(nonzero,Refl())
    return linear(mult_replace(read,hole,0,target,n,inside),zero_token)



def all_moves_keep_identity(read: Fn[Nat,Nat],hole: Nat,moves: list[Nat],target: Nat,n: Nat,
        hole_in: Eq[hole<n,True],valid: Eq[valid_moves(hole,moves,n),True],
        nonzero: Eq[0==target,False]) -> Eq[
        multiplicity(lambda q:final_words(read,hole,moves,q),target,n),
        multiplicity(lambda q:logical_word(read,hole,q),target,n)]:
    match moves:
        case []:
            return Refl()
        case [probe,*rest]:
            bounds=band_left(probe<n,not (probe==hole) and valid_moves(probe,rest,n),valid)
            remainder=band_right(probe<n,not (probe==hole) and valid_moves(probe,rest,n),valid)
            apart=not_true(probe==hole,band_left(not (probe==hole),valid_moves(probe,rest,n),remainder))
            later=band_right(not (probe==hole),valid_moves(probe,rest,n),remainder)
            return trans(all_moves_keep_identity(lambda q:word(read,hole,read(probe),q),
                probe,rest,target,n,bounds,later,nonzero),
                moved_keeps_identity(read,hole,probe,target,n,hole_in,bounds,apart,nonzero))


def completed_removal_identity(read: Fn[Nat,Nat],hole: Nat,moves: list[Nat],target: Nat,n: Nat,
        hole_in: Eq[hole<n,True],valid: Eq[valid_moves(hole,moves,n),True],nonzero: Eq[0==target,False]) -> Eq[
        multiplicity(lambda q:final_words(read,hole,moves,q),target,n)+token(read(hole),target),
        multiplicity(read,target,n)]:
    keep=all_moves_keep_identity(read,hole,moves,target,n,hole_in,valid,nonzero)
    return trans(cong(lambda v:v+token(read(hole),target),keep),
        initial_removes_one(read,hole,target,n,hole_in,nonzero))


def undo_zero(read: Fn[Nat,Nat],slot: Nat,q: Nat) -> Eq[
        word(lambda i:word(read,slot,0,i),slot,read(slot),q),read(q)]:
    match known(q==slot):
        case Inl(same):
            return rewrite(same,sym(cong(read,nat_eq_true(q,slot,same))))
        case Inr(away):
            return rewrite(away,rewrite(away,Refl()))


def occupancy_clear(read: Fn[Nat,Nat],slot: Nat,n: Nat,
        inside: Eq[slot<n,True],nonzero: Eq[read(slot)==0,False]) -> Eq[
        occupancy(lambda q:word(read,slot,0,q),n)+1,occupancy(read,n)]:
    cleared: Fn[Nat,Nat]=lambda q:word(read,slot,0,q)
    refill: Fn[Nat,Nat]=lambda q:word(cleared,slot,read(slot),q)
    adds=occupancy_fill_empty(cleared,slot,read(slot),n,inside,word_here(read,slot,0),nonzero)
    returns=occupancy_agrees(n,refill,read,lambda q:undo_zero(read,slot,q))
    return trans(sym(adds),returns)


def move_conserves_occupancy(read: Fn[Nat,Nat],hole: Nat,probe: Nat,n: Nat,
        hole_in: Eq[hole<n,True],probe_in: Eq[probe<n,True],
        apart: Eq[probe==hole,False],live: Eq[read(probe)==0,False]) -> Eq[
        occupancy(lambda q:moved_word(read,hole,probe,q),n),
        occupancy(lambda q:logical_word(read,hole,q),n)]:
    logical: Fn[Nat,Nat]=lambda q:logical_word(read,hole,q)
    filled: Fn[Nat,Nat]=lambda q:word(logical,hole,read(probe),q)
    final: Fn[Nat,Nat]=lambda q:word(filled,probe,0,q)
    fill=occupancy_fill_empty(logical,hole,read(probe),n,hole_in,word_here(read,hole,0),live)
    at_probe=trans(word_other(logical,hole,read(probe),probe,apart),word_other(read,hole,0,probe,apart))
    clear=occupancy_clear(filled,probe,n,probe_in,trans(cong(lambda v:v==0,at_probe),live))
    exact=occupancy_agrees(n,lambda q:moved_word(read,hole,probe,q),final,
        lambda q:moved_point(read,hole,probe,q,apart))
    return trans(exact,linear(fill,clear))


def count_decrement_matches(clear_count: Nat,count: Nat,
        correct: Eq[clear_count+1,count]) -> Eq[clear_count,final_count(count)]:
    positive: Eq[1<=count,True]=linear(correct)
    return linear(correct,monus_back(count,1,positive))


def all_moves_keep_occupancy(read: Fn[Nat,Nat],hole: Nat,moves: list[Nat],n: Nat,
        hole_in: Eq[hole<n,True],valid: Eq[valid_moves(hole,moves,n),True],
        live: Eq[live_moves(read,hole,moves),True]) -> Eq[
        occupancy(lambda q:final_words(read,hole,moves,q),n),
        occupancy(lambda q:logical_word(read,hole,q),n)]:
    match moves:
        case []:
            return Refl()
        case [probe,*rest]:
            physical: Fn[Nat,Nat]=lambda q:word(read,hole,read(probe),q)
            bounds=band_left(probe<n,not (probe==hole) and valid_moves(probe,rest,n),valid)
            remainder=band_right(probe<n,not (probe==hole) and valid_moves(probe,rest,n),valid)
            apart=not_true(probe==hole,band_left(not (probe==hole),valid_moves(probe,rest,n),remainder))
            later=band_right(not (probe==hole),valid_moves(probe,rest,n),remainder)
            nonzero=not_true(read(probe)==0,band_left(not (read(probe)==0),live_moves(physical,probe,rest),live))
            later_live=band_right(not (read(probe)==0),live_moves(physical,probe,rest),live)
            return trans(all_moves_keep_occupancy(physical,probe,rest,n,bounds,later,later_live),
                move_conserves_occupancy(read,hole,probe,n,hole_in,bounds,apart,nonzero))


def completed_removal_count(read: Fn[Nat,Nat],hole: Nat,moves: list[Nat],n: Nat,count: Nat,
        hole_in: Eq[hole<n,True],valid: Eq[valid_moves(hole,moves,n),True],
        live: Eq[live_moves(read,hole,moves),True],hit: Eq[read(hole)==0,False],
        correct: Eq[occupancy(read,n),count]) -> Eq[
        occupancy(lambda q:final_words(read,hole,moves,q),n),final_count(count)]:
    keep=all_moves_keep_occupancy(read,hole,moves,n,hole_in,valid,live)
    cut=occupancy_clear(read,hole,n,hole_in,hit)
    total=trans(cong(lambda v:v+1,keep),trans(cut,correct))
    return count_decrement_matches(occupancy(lambda q:final_words(read,hole,moves,q),n),count,total)
