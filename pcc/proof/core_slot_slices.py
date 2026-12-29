"""Core slot ordinal slices retain the full stable-layout trace."""
from __future__ import annotations
from pcc.proof.core_slot_slices_source import (
    append_slot, bounded_trace, channel_core_slot, channel_endpoint_slot, dict_slot,
    instance_slot, list_slot, set_slot, trace, tuple_slot, weak_slot,
)
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, impossible, linear, nonneg, rewrite, suc
from pcc.proof.arithmetic import zero_add
from pcc.proof.loops import known
from pcc.proof.division import division, mod_less
from pcc.proof.fixed_owner_slots_source import examined, next_cursor


def combine(left: List[Slot],right: List[Slot]) -> List[Slot]:
    match left:
        case Nil():
            return right
        case Cons(s,rest):
            return Cons(s,combine(rest,right))


def combine_slot(slot: Maybe[Slot],left: List[Slot],right: List[Slot]) -> Eq[
        combine(append_slot(slot,left),right),append_slot(slot,combine(left,right))]:
    match slot:
        case Nothing():
            return Refl()
        case Just(s):
            return Refl()


def partition(inspect: Fn[Nat,Maybe[Slot]],start: Nat,first: Nat,following: Nat) -> Eq[
        trace(inspect,start,first+following),
        combine(trace(inspect,start,first),trace(inspect,start+first,following))]:
    match first:
        case 0:
            return rewrite(zero_add(following),Refl())
        case _:
            tail=partition(inspect,start+1,first-1,following)
            next_pos: Eq[(start+1)+(first-1),start+first]=linear()
            count: Eq[first+following,suc((first-1)+following)]=linear()
            before: Eq[trace(inspect,start,first+following),
                       append_slot(inspect(start),trace(inspect,start+1,(first-1)+following))]=rewrite(count,Refl())
            joined=cong(lambda rest: append_slot(inspect(start),rest),tail)
            at=cong(lambda cursor: trace(inspect,cursor,following),next_pos)
            shifted=cong(lambda end: append_slot(inspect(start),combine(trace(inspect,start+1,first-1),end)),at)
            moved=combine_slot(inspect(start),trace(inspect,start+1,first-1),
                              trace(inspect,start+first,following))
            return trans(before,trans(joined,trans(shifted,sym(moved))))


def list_exact(items: Nat,i: Nat) -> Eq[list_slot(items,True,i),Just(Field(At(items,i*8),nonneg(1)))]:
    return Refl()


def absent_list(items: Nat,i: Nat) -> Eq[list_slot(items,False,i),Nothing[Slot]()]:
    return Refl()


def tuple_exact(owner: Nat,i: Nat) -> Eq[tuple_slot(owner,i),Just(Field(At(owner,24+i*8),nonneg(1)))]:
    return Refl()


def set_skips_absent(entries: Nat,mapped: Bool,present: Fn[Nat,Bool],i: Nat,
        absent: Eq[present(i),False]) -> Eq[set_slot(entries,mapped,present,i),Nothing[Slot]()]:
    match mapped:
        case True:
            return rewrite(absent,Refl())
        case False:
            return Refl()


def instance_class(owner: Nat) -> Eq[instance_slot(owner,0),Just(Field(At(owner,16),nonneg(2)))]:
    return Refl()


def instance_field(owner: Nat,i: Nat) -> Eq[instance_slot(owner,suc(i)),Just(Field(At(owner,24+i*8),nonneg(1)))]:
    return Refl()


def weak_target_not_counted(owner: Nat) -> Eq[weak_slot(owner,0),Just(Field(At(owner,16),nonneg(3)))]:
    return Refl()


def weak_callback_counted(owner: Nat) -> Eq[weak_slot(owner,1),Just(Field(At(owner,24),nonneg(1)))]:
    return Refl()


def bounded_is_examined_trace(inspect: Fn[Nat,Maybe[Slot]],total: Nat,cursor: Nat,budget: Nat) -> Eq[
        bounded_trace(inspect,total,cursor,budget),trace(inspect,cursor,examined(total,cursor,budget))]:
    match budget:
        case 0:
            return Refl()
        case _:
            match known(cursor<total):
                case Inl(inside):
                    tail=bounded_is_examined_trace(inspect,total,cursor+1,budget-1)
                    return rewrite(inside,cong(lambda rest: append_slot(inspect(cursor),rest),tail))
                case Inr(done):
                    return rewrite(done,Refl())


def fully_examined(total: Nat,cursor: Nat,count: Nat,budget: Nat,
        remaining: Eq[cursor+count,total],enough: Eq[count<=budget,True]) -> Eq[
        examined(total,cursor,budget),count]:
    match count:
        case 0:
            match budget:
                case 0:
                    return Refl()
                case _:
                    done: Eq[cursor<total,False]=linear(remaining)
                    return rewrite(done,Refl())
        case _:
            match budget:
                case 0:
                    return impossible(enough)
                case _:
                    inside: Eq[cursor<total,True]=linear(remaining)
                    next_remaining: Eq[(cursor+1)+(count-1),total]=linear(remaining)
                    next_enough: Eq[count-1<=budget-1,True]=linear(enough)
                    return rewrite(inside,cong(lambda n:n+1,fully_examined(total,cursor+1,count-1,budget-1,next_remaining,next_enough)))


def whole_trace(inspect: Fn[Nat,Maybe[Slot]],total: Nat,budget: Nat,
        enough: Eq[total<=budget,True]) -> Eq[
        bounded_trace(inspect,total,0,budget),trace(inspect,0,total)]:
    count=fully_examined(total,0,total,budget,zero_add(total),enough)
    return trans(bounded_is_examined_trace(inspect,total,0,budget),
                 cong(lambda n:trace(inspect,0,n),count))


def dict_value_first(entries: Nat,present: Fn[Nat,Bool],entry: Nat,
        exists: Eq[present(entry),True]) -> Eq[
        dict_slot(entries,True,present,entry*2),
        Just(Field(At(entries,entry*24+16),nonneg(1)))]:
    parts=division(entry*2,2,Refl())
    small=mod_less(entry*2,2,Refl())
    half: Eq[(entry*2)//2,entry]=linear(parts,small)
    even: Eq[(entry*2)%2,0]=linear(parts,small,half)
    return rewrite(half,rewrite(exists,rewrite(even,rewrite(half,Refl()))))


def dict_key_second(entries: Nat,present: Fn[Nat,Bool],entry: Nat,
        exists: Eq[present(entry),True]) -> Eq[
        dict_slot(entries,True,present,entry*2+1),
        Just(Field(At(entries,entry*24+8),nonneg(1)))]:
    parts=division(entry*2+1,2,Refl())
    small=mod_less(entry*2+1,2,Refl())
    half: Eq[(entry*2+1)//2,entry]=linear(parts,small)
    odd: Eq[(entry*2+1)%2,1]=linear(parts,small,half)
    return rewrite(half,rewrite(exists,rewrite(odd,rewrite(half,Refl()))))


def absent_dict_position(entries: Nat,present: Fn[Nat,Bool],i: Nat,
        absent: Eq[present(i//2),False]) -> Eq[
        dict_slot(entries,True,present,i),Nothing[Slot]()]:
    return rewrite(absent,Refl())


def channel_core_exact(owner: Nat,i: Nat) -> Eq[
        channel_core_slot(owner,i),Just(Field(At(owner,128+i*8),nonneg(1)))]:
    return Refl()


def channel_endpoint_exact(owner: Nat) -> Eq[
        channel_endpoint_slot(owner,0),Just(Field(At(owner,24),nonneg(1)))]:
    return Refl()


def examined_budget_bound(total: Nat,cursor: Nat,budget: Nat) -> Eq[
        examined(total,cursor,budget)<=budget,True]:
    match budget:
        case 0:
            return Refl()
        case _:
            match known(cursor<total):
                case Inl(inside):
                    return rewrite(inside,linear(examined_budget_bound(total,cursor+1,budget-1)))
                case Inr(outside):
                    return rewrite(outside,Refl())


def examined_layout_bound(total: Nat,cursor: Nat,budget: Nat,
        admitted: Eq[cursor<=total,True]) -> Eq[
        cursor+examined(total,cursor,budget)<=total,True]:
    match budget:
        case 0:
            return linear(admitted)
        case _:
            match known(cursor<total):
                case Inl(inside):
                    next: Eq[cursor+1<=total,True]=linear(inside)
                    return rewrite(inside,linear(examined_layout_bound(total,cursor+1,budget-1,next)))
                case Inr(outside):
                    return rewrite(outside,linear(admitted))


def budget_fits(total: Nat,cursor: Nat,budget: Nat,
        fits: Eq[cursor+budget<=total,True]) -> Eq[
        examined(total,cursor,budget),budget]:
    match budget:
        case 0:
            return Refl()
        case _:
            inside: Eq[cursor<total,True]=linear(fits)
            next: Eq[(cursor+1)+(budget-1)<=total,True]=linear(fits)
            return rewrite(inside,cong(lambda n:n+1,budget_fits(total,cursor+1,budget-1,next)))


def two_slices_same_whole(inspect: Fn[Nat,Maybe[Slot]],total: Nat,start: Nat,
        first: Nat,following: Nat,layout: Eq[(start+first)+following,total]) -> Eq[
        bounded_trace(inspect,total,start,first+following),
        combine(bounded_trace(inspect,total,start,first),
                bounded_trace(inspect,total,start+first,following))]:
    both_fit: Eq[start+(first+following)<=total,True]=linear(layout)
    first_fits: Eq[start+first<=total,True]=linear(layout)
    last_fits: Eq[(start+first)+following<=total,True]=linear(layout)
    left=trans(bounded_is_examined_trace(inspect,total,start,first+following),
               cong(lambda n:trace(inspect,start,n),budget_fits(total,start,first+following,both_fit)))
    a=trans(bounded_is_examined_trace(inspect,total,start,first),
            cong(lambda n:trace(inspect,start,n),budget_fits(total,start,first,first_fits)))
    b=trans(bounded_is_examined_trace(inspect,total,start+first,following),
            cong(lambda n:trace(inspect,start+first,n),budget_fits(total,start+first,following,last_fits)))
    combined=cong(lambda end: combine(trace(inspect,start,first),end),sym(b))
    to_slices=cong(lambda beginning: combine(beginning,bounded_trace(inspect,total,start+first,following)),sym(a))
    return trans(left,trans(partition(inspect,start,first,following),trans(combined,to_slices)))
