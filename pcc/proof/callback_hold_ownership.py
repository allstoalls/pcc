"""Every original acquired hold is consumed or released once.

This theorem covers the production callback fix. In particular an
untracked/retracked identity which fails the current ownership guard
does not disappear with its former node. It is in the dropped-hold
release suffix and cannot be retired by this batch. Counts, unique
original hold acquisition, actual current lookup and private storage
are explicit runtime premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, nat_eq_true, not_true, zero_add
from pcc.proof.callback_hold_ownership_source import (
    Captured, Consumed, Dropped, EmptyRecord, NoHold, Outcome, Record, Survivor,
    callback_object, candidate, classify, outcomes, valid,
)
from pcc.proof.collection import tally
from pcc.proof.collector_clear import refs_to
from pcc.proof.collector_finish import size_of
from pcc.proof.collector_refinement import look
from pcc.proof.collector_verdict import tally_add
from pcc.proof.prelude import And, Both, Cons, Eq, Inl, Inr, Just, List, Nil, Nothing, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Nat, linear, rewrite, suc


def checked_current(obj: Nat,saved: Nat,current: Nat,owner: Nat,held: Bool,retire: Bool,
        yes: Eq[valid(Captured(obj,saved,current,owner,held,retire)),True]) -> And[
        Eq[current==0,False],And[Eq[current,saved],And[Eq[owner,obj],Eq[held,True]]]]:
    first=band_left(not (current==0),current==saved and (owner==obj and held),yes)
    tail=band_right(not (current==0),current==saved and (owner==obj and held),yes)
    same=band_left(current==saved,owner==obj and held,tail)
    own=band_right(current==saved,owner==obj and held,tail)
    return Both(not_true(current==0,first),Both(nat_eq_true(current,saved,same),
        Both(nat_eq_true(owner,obj,band_left(owner==obj,held,own)),band_right(owner==obj,held,own))))


def unvalidated_retains_original(obj: Nat,saved: Nat,current: Nat,owner: Nat,held: Bool,retire: Bool,
        no: Eq[valid(Captured(obj,saved,current,owner,held,retire)),False]) -> And[
        Eq[candidate(Captured(obj,saved,current,owner,held,retire)),Nothing()],
        And[Eq[callback_object(Captured(obj,saved,current,owner,held,retire)),Just(obj)],
            Eq[classify(Captured(obj,saved,current,owner,held,retire)),Dropped(obj)]]]:
    return Both(rewrite(no,Refl()),Both(Refl(),rewrite(no,Refl())))


def owners(records: List[Record]) -> List[Nat]:
    match records:
        case Nil():
            return Nil()
        case Cons(EmptyRecord(),rest):
            return owners(rest)
        case Cons(Captured(obj,_,_,_,_,_),rest):
            return Cons(obj,owners(rest))


def identities(rows: List[Outcome]) -> List[Nat]:
    match rows:
        case Nil():
            return Nil()
        case Cons(NoHold(),rest):
            return identities(rest)
        case Cons(Consumed(obj),rest):
            return Cons(obj,identities(rest))
        case Cons(Survivor(obj),rest):
            return Cons(obj,identities(rest))
        case Cons(Dropped(obj),rest):
            return Cons(obj,identities(rest))


def survivors(rows: List[Outcome]) -> List[Nat]:
    match rows:
        case Nil():
            return Nil()
        case Cons(Survivor(obj),rest):
            return Cons(obj,survivors(rest))
        case Cons(_,rest):
            return survivors(rest)


def dropped(rows: List[Outcome]) -> List[Nat]:
    match rows:
        case Nil():
            return Nil()
        case Cons(Dropped(obj),rest):
            return Cons(obj,dropped(rest))
        case Cons(_,rest):
            return dropped(rest)


def consumed(rows: List[Outcome]) -> List[Nat]:
    match rows:
        case Nil():
            return Nil()
        case Cons(Consumed(obj),rest):
            return Cons(obj,consumed(rest))
        case Cons(_,rest):
            return consumed(rest)


def append(xs: List[Nat],ys: List[Nat]) -> List[Nat]:
    match xs:
        case Nil():
            return ys
        case Cons(x,rest):
            return Cons(x,append(rest,ys))


def releases(rows: List[Outcome]) -> List[Nat]:
    return append(survivors(rows),dropped(rows))


def preserved_identities(records: List[Record]) -> Eq[identities(outcomes(records)),owners(records)]:
    match records:
        case Nil():
            return Refl()
        case Cons(EmptyRecord(),rest):
            return preserved_identities(rest)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inr(no):
                    return rewrite(no,cong(lambda xs:Cons(obj,xs),preserved_identities(rest)))
                case Inl(yes):
                    match retire:
                        case True:
                            return rewrite(yes,cong(lambda xs:Cons(obj,xs),preserved_identities(rest)))
                        case False:
                            return rewrite(yes,cong(lambda xs:Cons(obj,xs),preserved_identities(rest)))


def refs_append(q: Nat,xs: List[Nat],ys: List[Nat]) -> Eq[
        refs_to(q,append(xs,ys)),refs_to(q,xs)+refs_to(q,ys)]:
    match xs:
        case Nil():
            return sym(zero_add(refs_to(q,ys)))
        case Cons(u,rest):
            return trans(cong(lambda n:tally(q==u,n),refs_append(q,rest,ys)),
                tally_add(q==u,refs_to(q,rest),refs_to(q,ys)))


def count_partition(rows: List[Outcome],q: Nat) -> Eq[
        refs_to(q,identities(rows)),
        refs_to(q,survivors(rows))+refs_to(q,dropped(rows))+refs_to(q,consumed(rows))]:
    match rows:
        case Nil():
            return Refl()
        case Cons(NoHold(),rest):
            return count_partition(rest,q)
        case Cons(Survivor(u),rest):
            match look(q==u):
                case Inl(yes):
                    return rewrite(yes,linear(count_partition(rest,q)))
                case Inr(no):
                    return rewrite(no,count_partition(rest,q))
        case Cons(Dropped(u),rest):
            match look(q==u):
                case Inl(yes):
                    return rewrite(yes,linear(count_partition(rest,q)))
                case Inr(no):
                    return rewrite(no,count_partition(rest,q))
        case Cons(Consumed(u),rest):
            match look(q==u):
                case Inl(yes):
                    return rewrite(yes,linear(count_partition(rest,q)))
                case Inr(no):
                    return rewrite(no,count_partition(rest,q))


def all_holds_accounted(records: List[Record],q: Nat) -> Eq[
        refs_to(q,owners(records)),
        refs_to(q,releases(outcomes(records)))+refs_to(q,consumed(outcomes(records)))]:
    return trans(cong(lambda xs:refs_to(q,xs),sym(preserved_identities(records))),trans(
        count_partition(outcomes(records),q),
        cong(lambda n:n+refs_to(q,consumed(outcomes(records))),
            sym(refs_append(q,survivors(outcomes(records)),dropped(outcomes(records)))))))


def size_append(xs: List[Nat],ys: List[Nat]) -> Eq[size_of(append(xs,ys)),size_of(xs)+size_of(ys)]:
    match xs:
        case Nil():
            return sym(zero_add(size_of(ys)))
        case Cons(u,rest):
            return linear(size_append(rest,ys))


def size_partition(rows: List[Outcome]) -> Eq[size_of(identities(rows)),
        size_of(survivors(rows))+size_of(dropped(rows))+size_of(consumed(rows))]:
    match rows:
        case Nil():
            return Refl()
        case Cons(NoHold(),rest):
            return size_partition(rest)
        case Cons(Survivor(u),rest):
            return linear(size_partition(rest))
        case Cons(Dropped(u),rest):
            return linear(size_partition(rest))
        case Cons(Consumed(u),rest):
            return linear(size_partition(rest))


def release_capacity(records: List[Record]) -> Eq[size_of(releases(outcomes(records)))<=size_of(owners(records)),True]:
    return linear(size_append(survivors(outcomes(records)),dropped(outcomes(records))),
        size_partition(outcomes(records)),cong(lambda xs:size_of(xs),preserved_identities(records)))


def record_count(records: List[Record]) -> Nat:
    match records:
        case Nil():
            return 0
        case Cons(_,rest):
            return suc(record_count(rest))


def captured_capacity(records: List[Record]) -> Eq[size_of(owners(records))<=record_count(records),True]:
    match records:
        case Nil():
            return Refl()
        case Cons(EmptyRecord(),rest):
            return linear(captured_capacity(rest))
        case Cons(Captured(_,_,_,_,_,_),rest):
            return linear(captured_capacity(rest))


def actual_release_capacity(records: List[Record]) -> Eq[size_of(releases(outcomes(records)))<=record_count(records),True]:
    return linear(release_capacity(records),captured_capacity(records))
