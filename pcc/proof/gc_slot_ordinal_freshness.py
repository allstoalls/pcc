"""Derive owned-address uniqueness from the source ordinal traversal.

A source iterator reports at most one slot per ordinal. If two different
ordinals in the actual range cannot name the same owned address, its
physical trace has no repeated owned address. Omitted, base and
borrowed positions do not require address uniqueness.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,Data,suc,nonneg,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,Both,Inl,Inr,Empty,absurd,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_true,band_left,band_right
from pcc.proof.memory import At,Field,Slot
from pcc.proof.collector_refinement import look,otherwise,branch,true_is_false
from pcc.proof.core_slot_slices_source import trace
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,present,AddressesOnce


def owned_at(slot:Maybe[Slot])->Maybe[WordAddress]:
    match slot:
        case Nothing():return Nothing()
        case Just(Field(At(b,o),role)):
            return Just(Word(b,o)) if role==nonneg(1) else Nothing()
        case _:return Nothing()


class AddressView[slot:Maybe[WordAddress]](Data):pass

@dataclass(frozen=True)
class NoAddress[slot:Maybe[WordAddress]](AddressView[slot]):
    absent:Eq[slot,Nothing[WordAddress]()]

@dataclass(frozen=True)
class HasAddress[slot:Maybe[WordAddress]](AddressView[slot]):
    b:Nat
    o:Nat
    present:Eq[slot,Just(Word(b,o))]


def view_address(slot:Maybe[WordAddress])->AddressView[slot]:
    match slot:
        case Nothing():return NoAddress(Refl())
        case Just(Word(b,o)):return HasAddress(b,o,Refl())


def append_owned(slot:Maybe[WordAddress],tail:List[WordAddress])->List[WordAddress]:
    match slot:
        case Nothing():return tail
        case Just(w):return Cons(w,tail)


def address_trace(inspect:Fn[Nat,Maybe[Slot]],start:Nat,count:Nat)->List[WordAddress]:
    match count:
        case 0:return Nil()
        case _:return append_owned(owned_at(inspect(start)),address_trace(inspect,suc(start),count-1))


def trace_addresses(inspect:Fn[Nat,Maybe[Slot]],start:Nat,count:Nat)->Eq[
        owned_addresses(trace(inspect,start,count)),address_trace(inspect,start,count)]:
    match count:
        case 0:return Refl()
        case _:
            tail=trace_addresses(inspect,suc(start),count-1)
            match inspect(start):
                case Nothing():return tail
                case Just(Field(At(b,o),role)):
                    match look(role==nonneg(1)):
                        case Inl(yes):return rewrite(yes,cong(lambda xs:Cons(Word(b,o),xs),tail))
                        case Inr(no):return rewrite(no,tail)
                case Just(Field(_,role)):
                    match look(role==nonneg(1)):
                        case Inl(yes):return rewrite(yes,tail)
                        case Inr(no):return rewrite(no,tail)


def NoAlias(inspect:Fn[Nat,Maybe[Slot]],limit:Nat)->Type:
    return Pi[Nat,lambda i:Pi[Nat,lambda j:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
        Eq[i<j,True],Eq[j<limit,True],Eq[owned_at(inspect(i)),Just(Word(b,o))],
        Eq[owned_at(inspect(j)),Just(Word(b,o))],Empty]]]]]


def absent_later(inspect:Fn[Nat,Maybe[Slot]],limit:Nat,i:Nat,b:Nat,o:Nat,
        here:Eq[owned_at(inspect(i)),Just(Word(b,o))],start:Nat,count:Nat,
        later:Eq[i<start,True],fits:Eq[start+count<=limit,True],injective:NoAlias(inspect,limit))->Eq[
            present(b,o,address_trace(inspect,start,count)),False]:
    match count:
        case 0:return Refl()
        case _:
            tail=absent_later(inspect,limit,i,b,o,here,suc(start),count-1,linear(later),linear(fits),injective)
            match view_address(owned_at(inspect(start))):
                case NoAddress(no):return rewrite(no,tail)
                case HasAddress(c,p,now):
                    match look(b==c and o==p):
                        case Inl(same):
                            match nat_eq_true(b,c,band_left(b==c,o==p,same)),nat_eq_true(o,p,band_right(b==c,o==p,same)):
                                case Refl(),Refl():
                                    return absurd(injective(i)(start)(b)(o)(later)(linear(fits))(here)(now))
                        case Inr(other):return rewrite(now,rewrite(other,tail))


def unique_address_trace(inspect:Fn[Nat,Maybe[Slot]],limit:Nat,start:Nat,count:Nat,
        fits:Eq[start+count<=limit,True],injective:NoAlias(inspect,limit))->AddressesOnce(address_trace(inspect,start,count)):
    match count:
        case 0:return Refl()
        case _:
            tail=unique_address_trace(inspect,limit,suc(start),count-1,linear(fits),injective)
            match view_address(owned_at(inspect(start))):
                case NoAddress(no):return rewrite(no,tail)
                case HasAddress(b,o,here):
                    return rewrite(here,Both(absent_later(inspect,limit,start,b,o,here,suc(start),count-1,linear(),linear(fits),injective),tail))


def distinct_actual_trace(inspect:Fn[Nat,Maybe[Slot]],limit:Nat,start:Nat,count:Nat,
        fits:Eq[start+count<=limit,True],injective:NoAlias(inspect,limit))->AddressesOnce(owned_addresses(trace(inspect,start,count))):
    return rewrite(trace_addresses(inspect,start,count),unique_address_trace(inspect,limit,start,count,fits,injective))
