"""Derive clear-slot freshness from unique physical owned-word addresses.

No cleared-address order is postulated separately here. The actual
Reads roster removes borrowed and base roles, and its role-one
addresses are folded into the clear set. A uniqueness witness and
initial absence imply each address is new when visited.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,Type,nonneg,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Inl,Inr,absurd,cong,sym,trans,subst
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl,band_left,band_right,both
from pcc.proof.integer import int_eq_true
from pcc.proof.memory import Ptr,At,Slot,Field
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_refinement import Reads,NoSlots,Weak,Plain,Strong,look,branch,otherwise,or_right,bor_left,both_false,true_is_false
from pcc.proof.collector_clear import plus
from pcc.proof.gc_disposal_clear_inventory import FreshCover,FreshEnd,FreshOther,FreshOwned


class WordAddress(Data):
    pass


@dataclass(frozen=True)
class Word(WordAddress):
    b:Nat
    o:Nat


def add_word(p:Ptr,rest:List[WordAddress])->List[WordAddress]:
    match p:
        case At(b,o):return Cons(Word(b,o),rest)
        case _:return rest


def owned_addresses(slots:List[Slot])->List[WordAddress]:
    match slots:
        case Nil():return Nil()
        case Cons(Field(p,role),rest):
            return add_word(p,owned_addresses(rest)) if role==nonneg(1) else owned_addresses(rest)


def present(b:Nat,o:Nat,rows:List[WordAddress])->Bool:
    match rows:
        case Nil():return False
        case Cons(Word(c,p),rest):
            return (b==c and o==p) or present(b,o,rest)


def AddressesOnce(rows:List[WordAddress])->Type:
    match rows:
        case Nil():return Eq[True,True]
        case Cons(Word(b,o),rest):return And[Eq[present(b,o,rest),False],AddressesOnce(rest)]


def finish_words(done:Fn[Nat,Nat,Bool],rows:List[WordAddress])->Fn[Nat,Nat,Bool]:
    match rows:
        case Nil():return done
        case Cons(Word(b,o),rest):return finish_words(plus(done,b,o),rest)


def owned_role(role:Int)->Bool:
    return role==nonneg(1)


def weak_not_owned(role:Int,weak:Eq[role==nonneg(3),True])->Eq[role==nonneg(1),False]:
    return trans(cong(owned_role,int_eq_true(role,nonneg(3),weak)),Refl())


def head_present(b:Nat,o:Nat,rest:List[WordAddress])->Eq[present(b,o,Cons(Word(b,o),rest)),True]:
    return bor_left(b==b and o==o,present(b,o,rest),both(nat_eq_refl(b),nat_eq_refl(o)))


def distinct_tail(b:Nat,o:Nat,c:Nat,p:Nat,rest:List[WordAddress],
        absent:Eq[present(b,o,rest),False],there:Eq[present(c,p,rest),True])->Eq[c==b and p==o,False]:
    match look(c==b and p==o):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(c,b,band_left(c==b,p==o,yes)),nat_eq_true(p,o,band_right(c==b,p==o,yes)):
                case Refl(),Refl():
                    return absurd(true_is_false(present(b,o,rest),there,absent))


def tail_not_done(done:Fn[Nat,Nat,Bool],b:Nat,o:Nat,rest:List[WordAddress],
        absent:Eq[present(b,o,rest),False],
        fresh:Pi[Nat,lambda c:Pi[Nat,lambda p:Fn[Eq[present(c,p,Cons(Word(b,o),rest)),True],Eq[done(c)(p),False]]]],
        c:Nat,p:Nat,there:Eq[present(c,p,rest),True])->Eq[plus(done,b,o)(c)(p),False]:
    return both_false(done(c)(p),c==b and p==o,
        fresh(c)(p)(or_right(c==b and p==o,present(c,p,rest),there)),distinct_tail(b,o,c,p,rest,absent,there))


def cover_from_unique(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],refs:List[Nat],
        reads:Reads[s.k,s.base,slots,refs],unique:AddressesOnce(owned_addresses(slots)),
        fresh:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[present(b,o,owned_addresses(slots)),True],Eq[done(b)(o),False]]]],
        spot:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[present(b,o,owned_addresses(slots)),True],Eq[s.spot(b)(o),True]]]])->FreshCover[
            s,done,slots,finish_words(done,owned_addresses(slots))]:
    match slots,reads:
        case Nil(),NoSlots():return FreshEnd()
        case Cons(Field(p,role),rest),Weak(weak,more):
            no=weak_not_owned(role,weak)
            same:Eq[owned_addresses(slots),owned_addresses(rest)]=otherwise(no,Refl())
            tail_unique= subst(lambda rows:AddressesOnce(rows),same,unique)
            return rewrite(no,FreshOther(no,cover_from_unique(s,done,rest,refs,more,tail_unique,
                lambda b:lambda o:lambda yes:fresh(b)(o)(trans(cong(lambda xs:present(b,o,xs),same),yes)),
                lambda b:lambda o:lambda yes:spot(b)(o)(trans(cong(lambda xs:present(b,o,xs),same),yes)))))
        case Cons(Field(At(b,o),role),rest),Plain(_,_,_,_,_,more):
            match look(role==nonneg(1)):
                case Inr(no):
                    same:Eq[owned_addresses(slots),owned_addresses(rest)]=otherwise(no,Refl())
                    tail_unique=subst(lambda rows:AddressesOnce(rows),same,unique)
                    return rewrite(no,FreshOther(no,cover_from_unique(s,done,rest,refs,more,tail_unique,
                        lambda c:lambda p:lambda yes:fresh(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),yes)),
                        lambda c:lambda p:lambda yes:spot(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),yes)))))
                case Inl(yes):
                    same:Eq[owned_addresses(slots),Cons(Word(b,o),owned_addresses(rest))]=branch(yes,Refl())
                    match subst(lambda rows:AddressesOnce(rows),same,unique):
                        case Both(absent,tail_unique):
                            here=trans(cong(lambda xs:present(b,o,xs),same),head_present(b,o,owned_addresses(rest)))
                            return rewrite(yes,FreshOwned(yes,spot(b)(o)(here),fresh(b)(o)(here),
                                cover_from_unique(s,plus(done,b,o),rest,refs,more,tail_unique,
                                    lambda c:lambda p:lambda there:tail_not_done(done,b,o,owned_addresses(rest),absent,
                                        lambda x:lambda y:lambda e:fresh(x)(y)(trans(cong(lambda xs:present(x,y,xs),same),e)),c,p,there),
                                    lambda c:lambda p:lambda there:spot(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),
                                        or_right(c==b and p==o,present(c,p,owned_addresses(rest)),there))))))
        case Cons(Field(At(b,o),role),rest),Strong(_,_,_,more):
            match refs:
                case Cons(child,kids):
                    match look(role==nonneg(1)):
                        case Inr(no):
                            same:Eq[owned_addresses(slots),owned_addresses(rest)]=otherwise(no,Refl())
                            tail_unique=subst(lambda rows:AddressesOnce(rows),same,unique)
                            return rewrite(no,FreshOther(no,cover_from_unique(s,done,rest,kids,more,tail_unique,
                                lambda c:lambda p:lambda yes:fresh(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),yes)),
                                lambda c:lambda p:lambda yes:spot(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),yes)))))
                        case Inl(yes):
                            same:Eq[owned_addresses(slots),Cons(Word(b,o),owned_addresses(rest))]=branch(yes,Refl())
                            match subst(lambda rows:AddressesOnce(rows),same,unique):
                                case Both(absent,tail_unique):
                                    here=trans(cong(lambda xs:present(b,o,xs),same),head_present(b,o,owned_addresses(rest)))
                                    return rewrite(yes,FreshOwned(yes,spot(b)(o)(here),fresh(b)(o)(here),
                                        cover_from_unique(s,plus(done,b,o),rest,kids,more,tail_unique,
                                            lambda c:lambda p:lambda there:tail_not_done(done,b,o,owned_addresses(rest),absent,
                                                lambda x:lambda y:lambda e:fresh(x)(y)(trans(cong(lambda xs:present(x,y,xs),same),e)),c,p,there),
                                            lambda c:lambda p:lambda there:spot(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),
                                                or_right(c==b and p==o,present(c,p,owned_addresses(rest)),there))))))
