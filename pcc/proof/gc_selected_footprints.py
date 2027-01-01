"""Derive global physical slot uniqueness from a selected allocation roster.

The actual candidate array has unique object identities. A matching
roster gives one normalized owned-address footprint per dead object and
skips null/live rows. Its local geometry and allocation witnesses imply
the global physical clear-address uniqueness needed by retirement.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,Both,Inl,Inr,absurd,cong,sym,trans,subst
from pcc.proof.memory import World,At
from pcc.proof.collector_refinement import look,bor_left,or_right,true_is_false
from pcc.proof.collector_verdict import listed,or_other
from pcc.proof.collector_settle import Once
from pcc.proof.gc_list_storage_identity import Storage,list_owner
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,owned_addresses,AddressesOnce
from pcc.proof.gc_disposal_global_slot_freshness import addresses_for,join_words
from pcc.proof.gc_single_backing_global_freshness import Footprint,Words,Footprints,OwnersOnce,owner_in,words_of,all_footprints_unique


class Selection[w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint]](Data):pass


@dataclass(frozen=True)
class SelectedEnd[w:World,dead:Fn[Nat,Bool]](Selection[w,dead,Nil(),Nil()]):pass


@dataclass(frozen=True)
class SelectedBlank[w:World,dead:Fn[Nat,Bool],rest:List[Maybe[Nat]],roster:List[Footprint]](
        Selection[w,dead,Cons(Nothing(),rest),roster]):
    more:Selection[w,dead,rest,roster]


@dataclass(frozen=True)
class SelectedLive[w:World,dead:Fn[Nat,Bool],u:Nat,rest:List[Maybe[Nat]],roster:List[Footprint]](
        Selection[w,dead,Cons(Just(u),rest),roster]):
    keep:Eq[dead(u),False]
    more:Selection[w,dead,rest,roster]


@dataclass(frozen=True)
class SelectedDead[w:World,dead:Fn[Nat,Bool],u:Nat,rest:List[Maybe[Nat]],s:Storage,rows:List[WordAddress],roster:List[Footprint]](
        Selection[w,dead,Cons(Just(u),rest),Cons(Words(s,rows),roster)]):
    remove:Eq[dead(u),True]
    owner:Eq[list_owner(s),u]
    physical:Eq[rows,owned_addresses(w.slots_of(At(u,0)))]
    more:Selection[w,dead,rest,roster]


def selected_listed(w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint],
        selection:Selection[w,dead,items,roster],v:Nat,member:Eq[owner_in(v,roster),True])->Eq[listed(v,items),True]:
    match items,roster,selection:
        case Nil(),Nil(),SelectedEnd():return absurd(true_is_false(False,member,Refl()))
        case Cons(Nothing(),rest),_,SelectedBlank(more):return selected_listed(w,dead,rest,roster,more,v,member)
        case Cons(Just(u),rest),_,SelectedLive(_,more):
            return or_right(v==u,listed(v,rest),selected_listed(w,dead,rest,roster,more,v,member))
        case Cons(Just(u),rest),Cons(Words(s,rows),tail),SelectedDead(_,owner,_,more):
            match look(v==list_owner(s)):
                case Inl(yes):return bor_left(v==u,listed(v,rest),trans(cong(lambda x:v==x,sym(owner)),yes))
                case Inr(no):
                    return or_right(v==u,listed(v,rest),selected_listed(w,dead,rest,tail,more,v,
                        or_other(v==list_owner(s),owner_in(v,tail),member,no)))


def selected_owners_once(w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint],
        selection:Selection[w,dead,items,roster],once:Once(items))->OwnersOnce(roster):
    match items,roster,selection:
        case Nil(),Nil(),SelectedEnd():return Refl()
        case Cons(Nothing(),rest),_,SelectedBlank(more):return selected_owners_once(w,dead,rest,roster,more,once)
        case Cons(Just(u),rest),_,SelectedLive(_,more):return selected_owners_once(w,dead,rest,roster,more,once.right)
        case Cons(Just(u),rest),Cons(Words(s,rows),tail),SelectedDead(_,owner,_,more):
            match look(owner_in(list_owner(s),tail)):
                case Inl(yes):
                    prior=selected_listed(w,dead,rest,tail,more,list_owner(s),yes)
                    aligned=trans(cong(lambda x:listed(x,rest),sym(owner)),prior)
                    return absurd(true_is_false(listed(u,rest),aligned,once.left))
                case Inr(no):return Both(no,selected_owners_once(w,dead,rest,tail,more,once.right))


def selected_words(w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint],
        selection:Selection[w,dead,items,roster])->Eq[words_of(roster),addresses_for(w,dead,items)]:
    match items,roster,selection:
        case Nil(),Nil(),SelectedEnd():return Refl()
        case Cons(Nothing(),rest),_,SelectedBlank(more):return selected_words(w,dead,rest,roster,more)
        case Cons(Just(u),rest),_,SelectedLive(keep,more):
            return rewrite(keep,selected_words(w,dead,rest,roster,more))
        case Cons(Just(u),rest),Cons(Words(s,rows),tail),SelectedDead(remove,_,physical,more):
            return rewrite(remove,trans(cong(lambda xs:join_words(xs,words_of(tail)),physical),
                cong(lambda xs:join_words(owned_addresses(w.slots_of(At(u,0))),xs),selected_words(w,dead,rest,tail,more))))


def selected_address_freshness(w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint],
        selection:Selection[w,dead,items,roster],once:Once(items),thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],
        footprints:Footprints[thing,raw_owner,roster])->AddressesOnce(addresses_for(w,dead,items)):
    return subst(lambda xs:AddressesOnce(xs),selected_words(w,dead,items,roster,selection),
        all_footprints_unique(thing,raw_owner,roster,selected_owners_once(w,dead,items,roster,selection,once),footprints))
