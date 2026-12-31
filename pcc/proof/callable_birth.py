"""A function object is made with fewer steps, and what its definition fixes is made once.

Running a ``def`` or a lambda makes a pair, of the captured values and the
signature, and the function that owns it. ``py_func_new_signature_slots`` kept
roots and leases of its own for all of them, for collectors that move objects
and for other threads; where neither exists each object has its owner all the
time. ``ends_alike``: a lease, a reference that is given back later, changes no
count in the end, wherever it stands. ``one_owner_each``: after the steps of
``_func_new_signature_alone`` the pair and the function have one reference, and
each captured tuple and signature one more than before. ``never_free``: none of
them is without a reference in between.

The signature of a definition is a constant, and so is the pair of a callable
that captures nothing. ``_static_agg_once`` makes it at the first evaluation.
``the_first_stays``: whoever comes later gets the object of the one whose
exchange came first. ``all_kept``: ``_static_agg_keep`` leaves only immortal
objects in it, the tuples by its mark and the texts, small ints and singletons
from the start. So it owns nothing that the collector could free, and the
collector needs to know nothing of it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


class Step(Data):
    pass


@dataclass(frozen=True)
class Take(Step):
    """One more reference to an object. A new object starts with one."""

    object: Nat


@dataclass(frozen=True)
class Drop(Step):
    object: Nat


def same_one(object: Nat, it: Nat) -> Nat:
    return 1 if object == it else 0


def taken(steps: list[Step], object: Nat) -> Nat:
    match steps:
        case []:
            return 0
        case [Take(it), *rest]:
            return same_one(object, it) + taken(rest, object)
        case [Drop(_), *rest]:
            return taken(rest, object)


def dropped(steps: list[Step], object: Nat) -> Nat:
    match steps:
        case []:
            return 0
        case [Take(_), *rest]:
            return dropped(rest, object)
        case [Drop(it), *rest]:
            return same_one(object, it) + dropped(rest, object)


def taken_both(first: list[Step], second: list[Step], object: Nat) -> Eq[taken(append(first, second), object), taken(first, object) + taken(second, object)]:
    match first:
        case []:
            return linear()
        case [Take(_), *rest]:
            return linear(taken_both(rest, second, object))
        case [Drop(_), *rest]:
            return taken_both(rest, second, object)


def dropped_both(first: list[Step], second: list[Step], object: Nat) -> Eq[dropped(append(first, second), object), dropped(first, object) + dropped(second, object)]:
    match first:
        case []:
            return linear()
        case [Take(_), *rest]:
            return dropped_both(rest, second, object)
        case [Drop(_), *rest]:
            return linear(dropped_both(rest, second, object))


def leased(leasing: Nat, meanwhile: list[Step], later: list[Step]) -> list[Step]:
    """A lease of an object over some steps."""
    return [Take(leasing), *append(meanwhile, [Drop(leasing), *later])]


def ends_alike(leasing: Nat, meanwhile: list[Step], later: list[Step], object: Nat) -> Eq[
    taken(leased(leasing, meanwhile, later), object) + dropped(append(meanwhile, later), object),
    taken(append(meanwhile, later), object) + dropped(leased(leasing, meanwhile, later), object),
]:
    return linear(
        taken_both(meanwhile, [Drop(leasing), *later], object), taken_both(meanwhile, later, object),
        dropped_both(meanwhile, [Drop(leasing), *later], object), dropped_both(meanwhile, later, object))


# -- the birth of a function -------------------------------------------------------

def birth(captures: Nat, signature: Nat, pair: Nat, function: Nat) -> list[Step]:
    """_func_new_signature_alone: the pair takes its two items, the new function the pair, and the maker drops it."""
    return [Take(pair), Take(captures), Take(signature), Take(function), Take(pair), Drop(pair)]


def one_owner_each(captures: Nat, signature: Nat, pair: Nat, function: Nat, object: Nat) -> Eq[
    taken(birth(captures, signature, pair, function), object),
    dropped(birth(captures, signature, pair, function), object)
    + (same_one(object, pair) + same_one(object, captures) + same_one(object, signature) + same_one(object, function)),
]:
    return linear()


def itself(object: Nat) -> Eq[same_one(object, object), 1]:
    return rewrite(nat_eq_refl(object), Refl())


def never_free(captures: Nat, signature: Nat, pair: Nat, function: Nat) -> Eq[
    1 < taken([Take(pair), Take(captures), Take(signature), Take(function), Take(pair)], pair), True,
]:
    """The one reference that is given back is not the last."""
    return linear(itself(pair))


# -- a constant that is made once --------------------------------------------------

def exchanged(cell: Nat, made: Nat) -> Nat:
    """What the cell holds after somebody put ``made`` there if it was empty, and what that one uses."""
    return made if cell == 0 else cell


def after_all(cell: Nat, comers: list[Nat]) -> Nat:
    match comers:
        case []:
            return cell
        case [made, *rest]:
            return after_all(exchanged(cell, made), rest)


def the_first_stays(cell: Nat, comers: list[Nat], full: Eq[cell == 0, False]) -> Eq[after_all(cell, comers), cell]:
    match comers:
        case []:
            return Refl()
        case [_, *rest]:
            return rewrite(full, the_first_stays(cell, rest, full))


class Constant(Data):
    pass


@dataclass(frozen=True)
class End(Constant):
    pass


@dataclass(frozen=True)
class Leaf(Constant):
    """A text, small int or singleton, and the items after it."""

    immortal: Bool
    rest: Constant


@dataclass(frozen=True)
class Tuple(Constant):
    immortal: Bool
    items: Constant
    rest: Constant


def keep(items: Constant) -> Constant:
    """_static_agg_keep for each of the items."""
    match items:
        case End():
            return End()
        case Leaf(immortal, rest):
            return Leaf(immortal, keep(rest))
        case Tuple(_, inside, rest):
            return Tuple(True, keep(inside), keep(rest))


def lasting_leaves(items: Constant) -> Bool:
    match items:
        case End():
            return True
        case Leaf(immortal, rest):
            return immortal and lasting_leaves(rest)
        case Tuple(_, inside, rest):
            return lasting_leaves(inside) and lasting_leaves(rest)


def immortal(items: Constant) -> Bool:
    match items:
        case End():
            return True
        case Leaf(lasts, rest):
            return lasts and immortal(rest)
        case Tuple(lasts, inside, rest):
            return lasts and (immortal(inside) and immortal(rest))


def all_kept(items: Constant) -> Eq[immortal(keep(items)), lasting_leaves(items)]:
    match items:
        case End():
            return Refl()
        case Leaf(lasts, rest):
            return rewrite(all_kept(rest), Refl())
        case Tuple(_, inside, rest):
            return rewrite(all_kept(inside), rewrite(all_kept(rest), Refl()))
