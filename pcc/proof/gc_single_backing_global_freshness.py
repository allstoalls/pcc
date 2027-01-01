"""Global owned-address uniqueness for normalized single-backing footprints.

This composes local distinct offsets with unique physical ownership of
the containing allocation. It applies to inline owner blocks and raw
backing blocks; it never assumes distinct child pointer values.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,Type
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,And,Both,Inl,Inr,absurd,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_refl,both
from pcc.proof.collector_refinement import look,or_right,both_false,true_is_false
from pcc.proof.collector_clear import head_false,rest_false
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,present,AddressesOnce,head_present
from pcc.proof.gc_disposal_global_slot_freshness import join_words,present_join
from pcc.proof.gc_list_storage_identity import Storage,list_owner,block_of,Backing,backing_disjoint,nat_eq_refl_after


def join_unique(a:List[WordAddress],b:List[WordAddress],left:AddressesOnce(a),right:AddressesOnce(b),
        apart:Pi[Nat,lambda c:Pi[Nat,lambda p:Fn[Eq[present(c,p,a),True],Eq[present(c,p,b),False]]]])->AddressesOnce(join_words(a,b)):
    match a:
        case Nil():return right
        case Cons(Word(c,p),rest):
            match left:
                case Both(no,more):
                    missing=apart(c)(p)(head_present(c,p,rest))
                    return Both(trans(present_join(c,p,rest,b),both_false(present(c,p,rest),present(c,p,b),no,missing)),
                        join_unique(rest,b,more,right,lambda x:lambda y:lambda there:
                            apart(x)(y)(or_right(x==c and y==p,present(x,y,rest),there))))


class Footprint(Data):pass


@dataclass(frozen=True)
class Words(Footprint):
    storage:Storage
    rows:List[WordAddress]


def owner_in(owner:Nat,roster:List[Footprint])->Bool:
    match roster:
        case Nil():return False
        case Cons(Words(storage,_),rest):
            return owner==list_owner(storage) or owner_in(owner,rest)


def OwnersOnce(roster:List[Footprint])->Type:
    match roster:
        case Nil():return Eq[True,True]
        case Cons(Words(storage,_),rest):
            return And[Eq[owner_in(list_owner(storage),rest),False],OwnersOnce(rest)]


def words_of(roster:List[Footprint])->List[WordAddress]:
    match roster:
        case Nil():return Nil()
        case Cons(Words(_,rows),rest):return join_words(rows,words_of(rest))


def Within(storage:Storage,rows:List[WordAddress])->Type:
    return Pi[Nat,lambda c:Pi[Nat,lambda p:Fn[Eq[present(c,p,rows),True],Eq[c,block_of(storage)]]]]


class Footprints[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],roster:List[Footprint]](Data):pass


@dataclass(frozen=True)
class FootEnd[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]]](Footprints[thing,raw_owner,Nil()]):pass


@dataclass(frozen=True)
class FootCons[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],storage:Storage,rows:List[WordAddress],rest:List[Footprint]](
        Footprints[thing,raw_owner,Cons(Words(storage,rows),rest)]):
    backing:Backing[thing,raw_owner,storage]
    local:AddressesOnce(rows)
    within:Within(storage,rows)
    more:Footprints[thing,raw_owner,rest]


def rest_disjoint(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],storage:Storage,backing:Backing[thing,raw_owner,storage],
        roster:List[Footprint],others:Footprints[thing,raw_owner,roster],absent:Eq[owner_in(list_owner(storage),roster),False],
        c:Nat,p:Nat,block:Eq[c,block_of(storage)])->Eq[present(c,p,words_of(roster)),False]:
    match roster,others:
        case Nil(),FootEnd():return Refl()
        case Cons(Words(s,rows),rest),FootCons(other,_,within,more):
            owner_apart=head_false(list_owner(storage)==list_owner(s),owner_in(list_owner(storage),rest),absent)
            separate=backing_disjoint(thing,raw_owner,storage,s,backing,other,owner_apart)
            match look(present(c,p,rows)):
                case Inl(there):
                    equal=trans(sym(block),within(c)(p)(there))
                    return absurd(true_is_false(block_of(storage)==block_of(s),
                        nat_eq_refl_after(block_of(storage),block_of(s),equal),separate))
                case Inr(no):
                    return trans(present_join(c,p,rows,words_of(rest)),
                        both_false(present(c,p,rows),present(c,p,words_of(rest)),no,
                            rest_disjoint(thing,raw_owner,storage,backing,rest,more,
                                rest_false(list_owner(storage)==list_owner(s),owner_in(list_owner(storage),rest),absent),c,p,block)))


def all_footprints_unique(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],roster:List[Footprint],
        owners:OwnersOnce(roster),footprints:Footprints[thing,raw_owner,roster])->AddressesOnce(words_of(roster)):
    match roster,footprints:
        case Nil(),FootEnd():return Refl()
        case Cons(Words(s,rows),rest),FootCons(backing,local,within,more):
            match owners:
                case Both(absent,tail):
                    return join_unique(rows,words_of(rest),local,all_footprints_unique(thing,raw_owner,rest,tail,more),
                        lambda c:lambda p:lambda here:rest_disjoint(thing,raw_owner,s,backing,rest,more,absent,c,p,within(c)(p)(here)))
