"""Selected GC objects may have multiple distinct owned backing allocations.

The candidate array supplies object order; each unmarked object's actual
visitor supplies a group of footprints whose concatenated owned slot
words agree with the visitor. Global uniqueness follows from the distinct
physical allocation roster, not from having exactly one block per object.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,cong,trans,subst,sym
from pcc.proof.memory import World,At
from pcc.proof.runtime import rewrite
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,owned_addresses,AddressesOnce
from pcc.proof.gc_disposal_global_slot_freshness import join_words,addresses_for
from pcc.proof.gc_single_backing_global_freshness import Footprint,Words,Footprints,words_of
from pcc.proof.gc_multi_backing_global_freshness import BlocksOnce,multi_backing_unique


def word_assoc(a:List[WordAddress],b:List[WordAddress],c:List[WordAddress])->Eq[
        join_words(join_words(a,b),c),join_words(a,join_words(b,c))]:
    match a:
        case Nil():return Refl()
        case Cons(x,rest):return cong(lambda tail:Cons(x,tail),word_assoc(rest,b,c))


def append_parts(a:List[Footprint],b:List[Footprint])->List[Footprint]:
    match a:
        case Nil():return b
        case Cons(x,rest):return Cons(x,append_parts(rest,b))


def append_words(a:List[Footprint],b:List[Footprint])->Eq[
        words_of(append_parts(a,b)),join_words(words_of(a),words_of(b))]:
    match a:
        case Nil():return Refl()
        case Cons(Words(_,rows),rest):return trans(
            cong(lambda result:join_words(rows,result),append_words(rest,b)),
            sym(word_assoc(rows,words_of(rest),words_of(b))))


class MultiSelection[w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint]](Data):pass


@dataclass(frozen=True)
class EmptyRows[w:World,dead:Fn[Nat,Bool]](MultiSelection[w,dead,Nil(),Nil()]):pass


@dataclass(frozen=True)
class NullRow[w:World,dead:Fn[Nat,Bool],rest:List[Maybe[Nat]],roster:List[Footprint]](
        MultiSelection[w,dead,Cons(Nothing(),rest),roster]):
    more:MultiSelection[w,dead,rest,roster]


@dataclass(frozen=True)
class LiveRow[w:World,dead:Fn[Nat,Bool],u:Nat,rest:List[Maybe[Nat]],roster:List[Footprint]](
        MultiSelection[w,dead,Cons(Just(u),rest),roster]):
    kept:Eq[dead(u),False]
    more:MultiSelection[w,dead,rest,roster]


@dataclass(frozen=True)
class DeadRow[w:World,dead:Fn[Nat,Bool],u:Nat,rest:List[Maybe[Nat]],roster:List[Footprint]](
        MultiSelection[w,dead,Cons(Just(u),rest),roster]):
    removed:Eq[dead(u),True]
    group:List[Footprint]
    tail:List[Footprint]
    split:Eq[roster,append_parts(group,tail)]
    physical:Eq[words_of(group),owned_addresses(w.slots_of(At(u,0)))]
    more:MultiSelection[w,dead,rest,tail]


def selected_multi_words(w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint],
        selected:MultiSelection[w,dead,items,roster])->Eq[words_of(roster),addresses_for(w,dead,items)]:
    match items,selected:
        case Nil(),EmptyRows():return Refl()
        case Cons(Nothing(),rest),NullRow(more):return selected_multi_words(w,dead,rest,roster,more)
        case Cons(Just(u),rest),LiveRow(kept,more):return rewrite(kept,selected_multi_words(w,dead,rest,roster,more))
        case Cons(Just(u),rest),DeadRow(removed,group,tail,split,physical,more):
            return rewrite(removed,trans(cong(words_of,split),trans(append_words(group,tail),trans(
                cong(lambda left:join_words(left,words_of(tail)),physical),
                cong(lambda right:join_words(owned_addresses(w.slots_of(At(u,0))),right),selected_multi_words(w,dead,rest,tail,more))))))


def selected_multi_unique(w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]],roster:List[Footprint],
        selected:MultiSelection[w,dead,items,roster],thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],
        unique:BlocksOnce(roster),footprints:Footprints[thing,raw_owner,roster])->AddressesOnce(addresses_for(w,dead,items)):
    return subst(lambda words:AddressesOnce(words),selected_multi_words(w,dead,items,roster,selected),
        multi_backing_unique(thing,raw_owner,roster,unique,footprints))
