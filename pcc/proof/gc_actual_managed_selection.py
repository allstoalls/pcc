"""Build selected footprints from a single physical ordinary-layout roster.

Each actual candidate row is null, retained, or has an observed managed
layout and a real backing allocation. The source visitor's slot list
agrees with that layout. This roster constructs both the selection and
allocation-footprint witnesses used by retirement, instead of supplying
two independently maintained rosters.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,cong
from pcc.proof.memory import World,At
from pcc.proof.collector_settle import Once
from pcc.proof.gc_list_storage_identity import Backing,list_owner
from pcc.proof.gc_disposal_physical_slot_freshness import owned_addresses,AddressesOnce
from pcc.proof.gc_disposal_global_slot_freshness import addresses_for
from pcc.proof.gc_selected_footprints import Selection,SelectedEnd,SelectedBlank,SelectedLive,SelectedDead,selected_address_freshness
from pcc.proof.gc_managed_layout_footprints import Managed,ManagedBacking,ManagedEnd,ManagedNext,managed_storage,managed_slots,managed_roster,managed_footprints


class ManagedRows[w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]],items:List[Maybe[Nat]],layouts:List[Managed]](Data):pass


@dataclass(frozen=True)
class NoRows[w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]]](
        ManagedRows[w,dead,thing,raw,Nil(),Nil()]):pass


@dataclass(frozen=True)
class NullRow[w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]],rest:List[Maybe[Nat]],layouts:List[Managed]](
        ManagedRows[w,dead,thing,raw,Cons(Nothing(),rest),layouts]):
    more:ManagedRows[w,dead,thing,raw,rest,layouts]


@dataclass(frozen=True)
class KeptRow[w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]],u:Nat,rest:List[Maybe[Nat]],layouts:List[Managed]](
        ManagedRows[w,dead,thing,raw,Cons(Just(u),rest),layouts]):
    kept:Eq[dead(u),False]
    more:ManagedRows[w,dead,thing,raw,rest,layouts]


@dataclass(frozen=True)
class DisposedRow[w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]],u:Nat,rest:List[Maybe[Nat]],layout:Managed,layouts:List[Managed]](
        ManagedRows[w,dead,thing,raw,Cons(Just(u),rest),Cons(layout,layouts)]):
    selected:Eq[dead(u),True]
    owner:Eq[list_owner(managed_storage(layout)),u]
    physical:Eq[managed_slots(layout),w.slots_of(At(u,0))]
    backing:Backing[thing,raw,managed_storage(layout)]
    more:ManagedRows[w,dead,thing,raw,rest,layouts]


def row_backings(w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]],items:List[Maybe[Nat]],layouts:List[Managed],
        rows:ManagedRows[w,dead,thing,raw,items,layouts])->ManagedBacking[thing,raw,layouts]:
    match items,layouts,rows:
        case Nil(),Nil(),NoRows():return ManagedEnd()
        case Cons(Nothing(),rest),_,NullRow(more):return row_backings(w,dead,thing,raw,rest,layouts,more)
        case Cons(Just(_),rest),_,KeptRow(_,more):return row_backings(w,dead,thing,raw,rest,layouts,more)
        case Cons(Just(_),rest),Cons(layout,tail),DisposedRow(_,_,_,backing,more):
            return ManagedNext(backing,row_backings(w,dead,thing,raw,rest,tail,more))


def row_selection(w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]],items:List[Maybe[Nat]],layouts:List[Managed],
        rows:ManagedRows[w,dead,thing,raw,items,layouts])->Selection[w,dead,items,managed_roster(layouts)]:
    match items,layouts,rows:
        case Nil(),Nil(),NoRows():return SelectedEnd()
        case Cons(Nothing(),rest),_,NullRow(more):return SelectedBlank(row_selection(w,dead,thing,raw,rest,layouts,more))
        case Cons(Just(_),rest),_,KeptRow(kept,more):return SelectedLive(kept,row_selection(w,dead,thing,raw,rest,layouts,more))
        case Cons(Just(_),rest),Cons(layout,tail),DisposedRow(selected,owner,physical,_,more):
            return SelectedDead(selected,owner,cong(owned_addresses,physical),row_selection(w,dead,thing,raw,rest,tail,more))


def managed_selected_unique(w:World,dead:Fn[Nat,Bool],thing:Fn[Nat,Bool],raw:Fn[Nat,Maybe[Nat]],items:List[Maybe[Nat]],layouts:List[Managed],
        rows:ManagedRows[w,dead,thing,raw,items,layouts],unique:Once(items))->AddressesOnce(addresses_for(w,dead,items)):
    roster=managed_roster(layouts)
    return selected_address_freshness(w,dead,items,roster,row_selection(w,dead,thing,raw,items,layouts,rows),unique,thing,raw,
        managed_footprints(thing,raw,layouts,row_backings(w,dead,thing,raw,items,layouts,rows)))
