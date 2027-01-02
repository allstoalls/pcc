"""A load may be replaced by the value that the plan says its slot holds.

Promotion to registers (``pcc/ir/optimization/mem2reg.py``) takes away the
slots of a function, the stores into them and the loads from them. Each name
that a load gave is replaced by another name or a constant, and where ways
join, a new name stands for the value that the slot has on the way taken.

A program is given by its positions. Each has an instruction and leads to
others. The instructions behind a jump that take the values of the old joins,
and now of the new ones, have a position of their own for each way. Apart from
the slots an instruction is opaque: it reads the values of names and gives
values to others, which depend in any way on all that was read so far, memory
and output included.

``same_reads``: along every way through the program the instructions read the
same values from names with the replaced loads as they did with the slots.
``same_way``: so the program takes the same way.

``Plan`` is what the optimizer decided. ``Fits`` has the premises: what
``slot_plan.py`` shows of each plan that the optimizer's own check accepts
(``begins``, ``flows``, ``joined``, ``brought``, ``loads``), and what an input
in SSA form is: a name has one place that writes it, the joins of one block
counting as one, and no way reaches a read without passing that place.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, bor_left, bor_right, both, nat_eq_of_eq, nat_eq_refl, nat_eq_true, not_true
from pcc.proof.collection import clash, or_cases, or_left, or_right
from pcc.proof.lists import append
from pcc.proof.loops import known
from pcc.proof.prelude import And, Empty, Eq, Inl, Inr, Or, Refl, absurd, cong, cong2, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, rewrite


class Held(Data):
    """The name whose value a slot holds, or a new name takes, if anything asks for it."""


@dataclass(frozen=True)
class Nothing(Held):
    pass


@dataclass(frozen=True)
class Has(Held):
    name: Nat


class Item(Data):
    """An instruction. A constant is a name that nothing writes."""


@dataclass(frozen=True)
class Step(Item):
    """Any instruction but those on a slot, or the joins behind a jump."""
    reads: list[Nat]
    given: Fn[Nat, Bool]


@dataclass(frozen=True)
class Store(Item):
    slot: Nat
    value: Nat


@dataclass(frozen=True)
class Load(Item):
    slot: Nat
    name: Nat


class Program[Q: Type](Data):
    """Positions are of any type ``Q``; slots and names are numbers."""


@dataclass(frozen=True)
class Code[Q: Type](Program[Q]):
    item: Fn[Q, Item]
    leads: Fn[Q, Q, Bool]
    starts: Fn[Q, Bool]
    new: Fn[Nat, Bool]
    undefined: Nat


class Plan[Q: Type](Data):
    """What the optimizer puts in place of the slots."""


@dataclass(frozen=True)
class Planned[Q: Type](Plan[Q]):
    """At a position: whether the program may come there, what a slot holds, and for the joins there
    the new name of a slot and what that name takes."""
    reached: Fn[Q, Bool]
    at: Fn[Q, Nat, Held]
    phi: Fn[Q, Nat, Held]
    comes: Fn[Q, Nat, Held]
    final: Fn[Nat, Nat]


# -- what a position does to names and slots ----------------------------------------

def some(held: Held) -> Bool:
    match held:
        case Nothing():
            return False
        case Has(_):
            return True


def wrote(item: Item, comes: Fn[Nat, Held], name: Nat) -> Bool:
    match item:
        case Step(_, given):
            return some(comes(name)) or given(name)
        case Store(_, _):
            return False
        case Load(_, loaded):
            return loaded == name


def writes[Q: Type](c: Program[Q], p: Plan[Q], n: Q, name: Nat) -> Bool:
    return wrote(c.item(n), p.comes(n), name)


def among(name: Nat, names: list[Nat]) -> Bool:
    match names:
        case []:
            return False
        case [other, *rest]:
            return other == name or among(name, rest)


def reads(item: Item, name: Nat) -> Bool:
    match item:
        case Step(names, _):
            return among(name, names)
        case Store(_, value):
            return value == name
        case Load(_, _):
            return False


def steps(item: Item) -> Bool:
    match item:
        case Step(_, _):
            return True
        case Store(_, _):
            return False
        case Load(_, _):
            return False


def over(phi: Held, before: Held) -> Held:
    match phi:
        case Nothing():
            return before
        case Has(name):
            return Has(name)


def left(item: Item, phi: Fn[Nat, Held], before: Held, slot: Nat) -> Held:
    """What a slot holds behind an instruction."""
    match item:
        case Step(_, _):
            return over(phi(slot), before)
        case Store(stored, value):
            return Has(value) if stored == slot else before
        case Load(_, _):
            return before


# -- ways through the program -------------------------------------------------------

def walk[Q: Type](c: Program[Q], n: Q, past: list[Q]) -> Bool:
    """Whether the program comes to ``n`` by the positions of ``past``, the last one first."""
    match past:
        case []:
            return c.starts(n)
        case [m, *rest]:
            return c.leads(m)(n) and walk(c, m, rest)


def passed[Q: Type](c: Program[Q], p: Plan[Q], name: Nat, past: list[Q]) -> Bool:
    """Whether a position of ``past`` writes the name."""
    match past:
        case []:
            return False
        case [m, *rest]:
            return writes(c, p, m, name) or passed(c, p, name, rest)


def Never[Q: Type](c: Program[Q], p: Plan[Q], name: Nat) -> Type:
    return Pi[Q, lambda n: Eq[writes(c, p, n, name), False]]


def Known[Q: Type](c: Program[Q], p: Plan[Q], name: Nat, past: list[Q]) -> Type:
    return Or[Eq[passed(c, p, name, past), True], Never(c, p, name)]


# -- the premises ------------------------------------------------------------------

class Takes[Q: Implicit[Type], c: Program[Q], p: Plan[Q], n: Q, slot: Nat, loaded: Nat](Data):
    """The name of a load goes the way of the one that its slot holds."""


@dataclass(frozen=True)
class TakesIt[Q: Type, c: Program[Q], p: Plan[Q], n: Q, slot: Nat, loaded: Nat](Takes[c, p, n, slot, loaded]):
    name: Nat
    holds: Eq[p.at(n)(slot), Has(name)]
    same: Eq[p.final(loaded), p.final(name)]


class Joins[Q: Implicit[Type], c: Program[Q], p: Plan[Q], n: Q, name: Nat](Data):
    """A new name belongs to a slot."""


@dataclass(frozen=True)
class JoinsIt[Q: Type, c: Program[Q], p: Plan[Q], n: Q, name: Nat](Joins[c, p, n, name]):
    slot: Nat
    here: Eq[p.phi(n)(slot), Has(name)]


class Fits[Q: Implicit[Type], c: Program[Q], p: Plan[Q]](Data):
    """The plan fits the program, and the program is in SSA form."""


@dataclass(frozen=True)
class FitsIt[Q: Type, c: Program[Q], p: Plan[Q]](Fits[c, p]):
    first_reached: Pi[Q, lambda n: Fn[Eq[c.starts(n), True], Eq[p.reached(n), True]]]
    next_reached: Pi[Q, lambda n: Pi[Q, lambda m: Fn[Eq[p.reached(n), True], Eq[c.leads(n)(m), True], Eq[p.reached(m), True]]]]
    begins: Pi[Q, lambda n: Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[Eq[c.starts(n), True], Eq[p.at(n)(s), Has(v)], Eq[v, c.undefined]]]]]
    flows: Pi[Q, lambda n: Pi[Q, lambda m: Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[
        Eq[p.reached(n), True], Eq[c.leads(n)(m), True], Eq[p.at(m)(s), Has(v)], Eq[left(c.item(n), p.phi(n), p.at(n)(s), s), Has(v)]]]]]]
    joined: Pi[Q, lambda n: Pi[Nat, lambda s: Pi[Nat, lambda y: Fn[
        Eq[p.reached(n), True], Eq[p.phi(n)(s), Has(y)], And[Eq[p.comes(n)(y), p.at(n)(s)], Eq[some(p.at(n)(s)), True]]]]]]
    brought: Pi[Q, lambda n: Pi[Nat, lambda y: Fn[Eq[some(p.comes(n)(y)), True], Joins[c, p, n, y]]]]
    loads: Pi[Q, lambda n: Pi[Nat, lambda s: Pi[Nat, lambda y: Fn[
        Eq[p.reached(n), True], Eq[c.item(n), Load(s, y)], Takes[c, p, n, s, y]]]]]
    stays: Pi[Q, lambda n: Pi[Nat, lambda y: Fn[Eq[steps(c.item(n)), True], Eq[writes(c, p, n, y), True], Eq[p.final(y), y]]]]
    constant: Pi[Nat, lambda y: Fn[Never(c, p, y), Eq[p.final(y), y]]]
    nowhere: Never(c, p, c.undefined)
    dominated: Pi[Q, lambda n: Pi[list[Q], lambda past: Pi[Nat, lambda y: Fn[
        Eq[walk(c, n, past), True], Eq[reads(c.item(n), y), True], Known(c, p, y, past)]]]]
    single: Pi[Q, lambda n: Pi[Q, lambda m: Pi[Q, lambda k: Pi[Nat, lambda y: Fn[
        Eq[writes(c, p, n, y), True], Eq[writes(c, p, m, y), True], Eq[c.leads(n)(k), True], Eq[c.leads(m)(k), True]]]]]]
    own: Pi[Q, lambda n: Pi[Q, lambda m: Pi[Nat, lambda s: Pi[Nat, lambda y: Fn[
        Eq[p.phi(m)(s), Has(y)], Eq[writes(c, p, n, y), True], Eq[p.phi(n)(s), Has(y)]]]]]]
    fresh_names: Pi[Q, lambda n: Pi[Nat, lambda y: Fn[Eq[some(p.comes(n)(y)), True], Eq[c.new(y), True]]]]
    old_names: Pi[Q, lambda n: Pi[Nat, lambda y: Fn[Eq[reads(c.item(n), y), True], Eq[c.new(y), False]]]]


# -- what was written on the way -----------------------------------------------------

def same_name(a: Nat, b: Nat, e: Eq[Has(a), Has(b)]) -> Eq[a, b]:
    match e:
        case Refl():
            return Refl()


def not_nothing(a: Nat, e: Eq[Nothing(), Has(a)]) -> Empty:
    return impossible(e)


def rest_of[Q: Type](c: Program[Q], n: Q, m: Q, rest: list[Q], ok: Eq[walk(c, n, [m, *rest]), True]) -> Eq[walk(c, m, rest), True]:
    return band_right(c.leads(m)(n), walk(c, m, rest), ok)


def leads_of[Q: Type](c: Program[Q], n: Q, m: Q, rest: list[Q], ok: Eq[walk(c, n, [m, *rest]), True]) -> Eq[c.leads(m)(n), True]:
    return band_left(c.leads(m)(n), walk(c, m, rest), ok)


def further[Q: Type](c: Program[Q], p: Plan[Q], m: Q, rest: list[Q], name: Nat, k: Known(c, p, name, rest)) -> Known(c, p, name, [m, *rest]):
    match k:
        case Inl(yes):
            return Inl(or_right(writes(c, p, m, name), passed(c, p, name, rest), yes))
        case Inr(never):
            return Inr(never)


def reached_at[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, past: list[Q], ok: Eq[walk(c, n, past), True]) -> Eq[p.reached(n), True]:
    match past:
        case []:
            return w.first_reached(n)(ok)
        case [m, *rest]:
            return w.next_reached(m)(n)(reached_at(c, p, w, m, rest, rest_of(c, n, m, rest, ok)))(leads_of(c, n, m, rest, ok))


def joined_writes[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, s: Nat, v: Nat, names: list[Nat], given: Fn[Nat, Bool],
                  come: Eq[p.reached(m), True], here: Eq[c.item(m), Step(names, given)], joins: Eq[p.phi(m)(s), Has(v)]) -> Eq[writes(c, p, m, v), True]:
    takes = w.joined(m)(s)(v)(come)(joins)
    return rewrite(here, or_left(some(p.comes(m)(v)), given(v), rewrite(takes.left, takes.right)))


def stored[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, past: list[Q], s: Nat, v: Nat, ok: Eq[walk(c, n, past), True],
           held: Eq[p.at(n)(s), Has(v)]) -> Known(c, p, v, past):
    """A name that a slot holds was written on every way, or is a constant."""
    match past:
        case []:
            return Inr(subst(lambda y: Never(c, p, y), sym(w.begins(n)(s)(v)(ok)(held)), w.nowhere))
        case [m, *rest]:
            return stored_step(c, p, w, m, rest, s, v, rest_of(c, n, m, rest, ok), c.item(m), Refl(),
                               w.flows(m)(n)(s)(v)(reached_at(c, p, w, m, rest, rest_of(c, n, m, rest, ok)))(leads_of(c, n, m, rest, ok))(held))


def stored_step[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, rest: list[Q], s: Nat, v: Nat, ok: Eq[walk(c, m, rest), True],
                item: Item, here: Eq[c.item(m), item], held: Eq[left(item, p.phi(m), p.at(m)(s), s), Has(v)]) -> Known(c, p, v, [m, *rest]):
    match item:
        case Load(_, _):
            return further(c, p, m, rest, v, stored(c, p, w, m, rest, s, v, ok, held))
        case Store(t, u):
            match known(t == s):
                case Inr(other):
                    before: Eq[p.at(m)(s), Has(v)] = subst(lambda b: Eq[Has(u) if b else p.at(m)(s), Has(v)], other, held)
                    return further(c, p, m, rest, v, stored(c, p, w, m, rest, s, v, ok, before))
                case Inl(this):
                    now: Eq[Has(u), Has(v)] = subst(lambda b: Eq[Has(u) if b else p.at(m)(s), Has(v)], this, held)
                    read: Eq[reads(c.item(m), v), True] = rewrite(here, nat_eq_of_eq(u, v, same_name(u, v, now)))
                    return further(c, p, m, rest, v, w.dominated(m)(rest)(v)(ok)(read))
        case Step(names, given):
            return stored_join(c, p, w, m, rest, s, v, ok, names, given, here, p.phi(m)(s), Refl(), held)


def stored_join[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, rest: list[Q], s: Nat, v: Nat, ok: Eq[walk(c, m, rest), True],
                names: list[Nat], given: Fn[Nat, Bool], here: Eq[c.item(m), Step(names, given)], phi: Held,
                same: Eq[p.phi(m)(s), phi], held: Eq[over(phi, p.at(m)(s)), Has(v)]) -> Known(c, p, v, [m, *rest]):
    match phi:
        case Nothing():
            return further(c, p, m, rest, v, stored(c, p, w, m, rest, s, v, ok, held))
        case Has(name):
            joins: Eq[p.phi(m)(s), Has(v)] = trans(same, held)
            come = reached_at(c, p, w, m, rest, ok)
            return Inl(or_left(writes(c, p, m, v), passed(c, p, v, rest), joined_writes(c, p, w, m, s, v, names, given, come, here, joins)))


class First[Q: Implicit[Type], c: Program[Q], p: Plan[Q], name: Nat](Data):
    """A way to a place that writes the name, and none that wrote it before."""


@dataclass(frozen=True)
class Found[Q: Type, c: Program[Q], p: Plan[Q], name: Nat](First[c, p, name]):
    n: Q
    past: list[Q]
    ok: Eq[walk(c, n, past), True]
    here: Eq[writes(c, p, n, name), True]
    none: Eq[passed(c, p, name, past), False]


def last_wrote[Q: Type](c: Program[Q], p: Plan[Q], m: Q, rest: list[Q], name: Nat, before: Eq[passed(c, p, name, [m, *rest]), True],
               none: Eq[passed(c, p, name, rest), False]) -> Eq[writes(c, p, m, name), True]:
    match or_cases(writes(c, p, m, name), passed(c, p, name, rest), before):
        case Inl(yes):
            return yes
        case Inr(more):
            return absurd(clash(passed(c, p, name, rest), more, none))


def sooner[Q: Type](c: Program[Q], p: Plan[Q], n: Q, past: list[Q], name: Nat, ok: Eq[walk(c, n, past), True],
           before: Eq[passed(c, p, name, past), True]) -> First[c, p, name]:
    match past:
        case []:
            return impossible(before)
        case [m, *rest]:
            on = rest_of(c, n, m, rest, ok)
            match known(passed(c, p, name, rest)):
                case Inl(more):
                    return sooner(c, p, m, rest, name, on, more)
                case Inr(none):
                    return Found(m, rest, on, last_wrote(c, p, m, rest, name, before, none), none)


def first[Q: Type](c: Program[Q], p: Plan[Q], n: Q, past: list[Q], name: Nat, ok: Eq[walk(c, n, past), True],
          here: Eq[writes(c, p, n, name), True]) -> First[c, p, name]:
    match known(passed(c, p, name, past)):
        case Inr(none):
            return Found(n, past, ok, here, none)
        case Inl(before):
            return sooner(c, p, n, past, name, ok, before)


class FoundLoad[Q: Implicit[Type], c: Program[Q], p: Plan[Q], m: Q, name: Nat](Data):
    """The load that gave a name, and the name that its slot held."""


@dataclass(frozen=True)
class LoadAt[Q: Type, c: Program[Q], p: Plan[Q], m: Q, name: Nat](FoundLoad[c, p, m, name]):
    slot: Nat
    held: Nat
    holds: Eq[p.at(m)(slot), Has(held)]
    same: Eq[p.final(name), p.final(held)]


def loaded_is[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, come: Eq[p.reached(m), True], item: Item, here: Eq[c.item(m), item], name: Nat,
              wrote_it: Eq[wrote(item, p.comes(m), name), True]) -> Or[Eq[p.final(name), name], FoundLoad[c, p, m, name]]:
    """A name that stands for another one was given by a load."""
    match item:
        case Step(names, given):
            return Inl(w.stays(m)(name)(rewrite(here, Refl()))(rewrite(here, wrote_it)))
        case Store(_, _):
            return impossible(wrote_it)
        case Load(s, y):
            this: Eq[c.item(m), Load(s, name)] = subst(lambda k: Eq[c.item(m), Load(s, k)], nat_eq_true(y, name, wrote_it), here)
            takes = w.loads(m)(s)(name)(come)(this)
            return Inr(LoadAt(s, takes.name, takes.holds, takes.same))


def before[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, past: list[Q], y: Nat, ok: Eq[walk(c, n, past), True],
           yes: Eq[passed(c, p, y, past), True]) -> Known(c, p, p.final(y), past):
    """What a name stands for was written before the name was."""
    match past:
        case []:
            return impossible(yes)
        case [m, *rest]:
            on = rest_of(c, n, m, rest, ok)
            match known(passed(c, p, y, rest)):
                case Inl(more):
                    return further(c, p, m, rest, p.final(y), before(c, p, w, m, rest, y, on, more))
                case Inr(none):
                    here = last_wrote(c, p, m, rest, y, yes, none)
                    match loaded_is(c, p, w, m, reached_at(c, p, w, m, rest, on), c.item(m), Refl(), y, here):
                        case Inl(itself):
                            return Inl(subst(lambda k: Eq[passed(c, p, k, [m, *rest]), True], sym(itself), yes))
                        case Inr(LoadAt(s, v, holds, same)):
                            match stored(c, p, w, m, rest, s, v, on, holds):
                                case Inl(had):
                                    return further(c, p, m, rest, p.final(y), subst(
                                        lambda k: Known(c, p, k, rest), sym(same), before(c, p, w, m, rest, v, on, had)))
                                case Inr(never):
                                    return Inr(subst(lambda k: Never(c, p, k), sym(trans(same, w.constant(v)(never))), never))


# -- the value of a replaced name is still there where it is read --------------------

def fresh[Q: Type](c: Program[Q], p: Plan[Q], y: Nat, past: list[Q]) -> Bool:
    """Whether nothing wrote what ``y`` stands for since ``y`` was written."""
    match past:
        case []:
            return p.final(y) == y
        case [m, *rest]:
            return writes(c, p, m, y) or ((p.final(y) == y or not writes(c, p, m, p.final(y))) and fresh(c, p, y, rest))


def itself_fresh[Q: Type](c: Program[Q], p: Plan[Q], y: Nat, past: list[Q], itself: Eq[p.final(y) == y, True]) -> Eq[fresh(c, p, y, past), True]:
    match past:
        case []:
            return itself
        case [m, *rest]:
            return or_right(writes(c, p, m, y), (p.final(y) == y or not writes(c, p, m, p.final(y))) and fresh(c, p, y, rest),
                            rewrite(itself, itself_fresh(c, p, y, rest, itself)))


def Needed[Q: Type](c: Program[Q], p: Plan[Q], n: Q, y: Nat) -> Type:
    """Every way to ``n`` passed a place that writes the name."""
    return Pi[list[Q], lambda past: Fn[Eq[walk(c, n, past), True], Eq[passed(c, p, y, past), True]]]


def needed_before[Q: Type](c: Program[Q], p: Plan[Q], n: Q, m: Q, y: Nat, leads: Eq[c.leads(m)(n), True], not_here: Eq[writes(c, p, m, y), False],
                  need: Needed(c, p, n, y), past: list[Q], ok: Eq[walk(c, m, past), True]) -> Eq[passed(c, p, y, past), True]:
    on: Eq[walk(c, n, [m, *past]), True] = both(leads, ok)
    match or_cases(writes(c, p, m, y), passed(c, p, y, past), need([m, *past])(on)):
        case Inl(yes):
            return absurd(clash(writes(c, p, m, y), yes, not_here))
        case Inr(more):
            return more


def two_names_at[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], k: Q, y: Nat, other: Eq[p.final(y) == y, False], item: Item,
                 at: Eq[c.item(k), item], here: Eq[wrote(item, p.comes(k), y), True],
                 final_too: Eq[wrote(item, p.comes(k), p.final(y)), True]) -> Empty:
    match item:
        case Step(_, _):
            itself = w.stays(k)(y)(rewrite(at, Refl()))(rewrite(at, here))
            return clash(p.final(y) == y, nat_eq_of_eq(p.final(y), y, itself), other)
        case Store(_, _):
            return impossible(here)
        case Load(_, name):
            same = trans(sym(nat_eq_true(name, p.final(y), final_too)), nat_eq_true(name, y, here))
            return clash(p.final(y) == y, nat_eq_of_eq(p.final(y), y, same), other)


def two_names[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], k: Q, y: Nat, other: Eq[p.final(y) == y, False],
              here: Eq[writes(c, p, k, y), True], final_too: Eq[writes(c, p, k, p.final(y)), True]) -> Empty:
    """A place that writes a replaced name is a load, which writes no second one."""
    return two_names_at(c, p, w, k, y, other, c.item(k), Refl(), here, final_too)


def not_over[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, m: Q, rest: list[Q], y: Nat, other: Eq[p.final(y) == y, False],
             leads: Eq[c.leads(m)(n), True], ok: Eq[walk(c, m, rest), True], need: Needed(c, p, n, y),
             wrote_it: Eq[writes(c, p, m, p.final(y)), True]) -> Empty:
    """The place ahead of ``n`` does not write what ``y`` stands for: a way would come there without ``y``."""
    match first(c, p, m, rest, p.final(y), ok, wrote_it):
        case Found(k, past, on, here, none):
            leads_too = w.single(m)(k)(n)(p.final(y))(wrote_it)(here)(leads)
            way: Eq[walk(c, n, [k, *past]), True] = both(leads_too, on)
            match or_cases(writes(c, p, k, y), passed(c, p, y, past), need([k, *past])(way)):
                case Inl(both_names):
                    return two_names(c, p, w, k, y, other, both_names, here)
                case Inr(had):
                    match before(c, p, w, k, past, y, on, had):
                        case Inl(yes):
                            return clash(passed(c, p, p.final(y), past), yes, none)
                        case Inr(never):
                            return clash(writes(c, p, k, p.final(y)), here, never(k))


def is_fresh[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, past: list[Q], y: Nat, other: Eq[p.final(y) == y, False],
             ok: Eq[walk(c, n, past), True], need: Needed(c, p, n, y)) -> Eq[fresh(c, p, y, past), True]:
    match past:
        case []:
            none: Eq[False, True] = need([])(ok)
            return impossible(none)
        case [m, *rest]:
            leads = leads_of(c, n, m, rest, ok)
            on = rest_of(c, n, m, rest, ok)
            match known(writes(c, p, m, y)):
                case Inl(here):
                    return or_left(writes(c, p, m, y), (p.final(y) == y or not writes(c, p, m, p.final(y))) and fresh(c, p, y, rest), here)
                case Inr(not_here):
                    match known(writes(c, p, m, p.final(y))):
                        case Inl(over_it):
                            return absurd(not_over(c, p, w, n, m, rest, y, other, leads, on, need, over_it))
                        case Inr(free):
                            return rewrite(not_here, rewrite(other, rewrite(free, is_fresh(
                                c, p, w, m, rest, y, other, on, lambda way: lambda there: needed_before(
                                    c, p, n, m, y, leads, not_here, need, way, there)))))


def not_constant[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], y: Nat, way: list[Q], other: Eq[p.final(y) == y, False],
                 k: Known(c, p, y, way)) -> Eq[passed(c, p, y, way), True]:
    match k:
        case Inl(yes):
            return yes
        case Inr(never):
            return absurd(clash(p.final(y) == y, nat_eq_of_eq(p.final(y), y, w.constant(y)(never)), other))


def known_fresh[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, past: list[Q], y: Nat, ok: Eq[walk(c, n, past), True],
                every: Pi[list[Q], lambda way: Fn[Eq[walk(c, n, way), True], Known(c, p, y, way)]]) -> Eq[fresh(c, p, y, past), True]:
    match known(p.final(y) == y):
        case Inl(itself):
            return itself_fresh(c, p, y, past, itself)
        case Inr(other):
            return is_fresh(c, p, w, n, past, y, other, ok, lambda way: lambda there: not_constant(c, p, w, y, way, other, every(way)(there)))


# -- the two programs run --------------------------------------------------------------

class Slots(Data):
    """A program with slots in between: its names, its slots, and every value that it read so far, the last one first."""


@dataclass(frozen=True)
class WithSlots(Slots):
    env: Fn[Nat, Nat]
    mem: Fn[Nat, Nat]
    seen: list[Nat]


class Registers(Data):
    """The program without them."""


@dataclass(frozen=True)
class Without(Registers):
    env: Fn[Nat, Nat]
    seen: list[Nat]


def values(env: Fn[Nat, Nat], names: list[Nat]) -> list[Nat]:
    match names:
        case []:
            return []
        case [name, *rest]:
            return [env(name), *values(env, rest)]


def renamed(held: Held, value: Fn[Nat, Nat], otherwise: Nat) -> Nat:
    match held:
        case Nothing():
            return otherwise
        case Has(name):
            return value(name)


def told(given: Fn[Nat, Bool], tells: Fn[list[Nat], Nat, Nat], seen: list[Nat], env: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    """What an instruction gives depends on all that was read."""
    return lambda y: tells(seen)(y) if given(y) else env(y)


def with_slots(item: Item, tells: Fn[list[Nat], Nat, Nat], now: Slots) -> Slots:
    match item:
        case Step(names, given):
            return WithSlots(told(given, tells, append(values(now.env, names), now.seen), now.env), now.mem,
                             append(values(now.env, names), now.seen))
        case Store(slot, value):
            return WithSlots(now.env, lambda s: now.env(value) if slot == s else now.mem(s), now.seen)
        case Load(slot, name):
            return WithSlots(lambda y: now.mem(slot) if name == y else now.env(y), now.mem, now.seen)


def replaced[Q: Type](p: Plan[Q], env: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    return lambda y: env(p.final(y))


def joining[Q: Type](p: Plan[Q], m: Q, given: Fn[Nat, Bool], tells: Fn[list[Nat], Nat, Nat], seen: list[Nat], env: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    return lambda y: renamed(p.comes(m)(y), replaced(p, env), told(given, tells, seen, env)(y))


def without_slots[Q: Type](p: Plan[Q], m: Q, item: Item, tells: Fn[list[Nat], Nat, Nat], now: Registers) -> Registers:
    """The stores and loads are gone, and every other instruction reads what the plan puts there."""
    match item:
        case Step(names, given):
            return Without(joining(p, m, given, tells, append(values(replaced(p, now.env), names), now.seen), now.env),
                           append(values(replaced(p, now.env), names), now.seen))
        case Store(_, _):
            return now
        case Load(_, _):
            return now


def before_it[Q: Type](c: Program[Q], tells: Fn[list[Nat], Nat, Nat], env: Fn[Nat, Nat], done: list[Q]) -> Slots:
    """The program with slots after the positions of ``done``. A slot that nothing was stored to reads as the undefined value."""
    match done:
        case []:
            return WithSlots(env, lambda s: env(c.undefined), [])
        case [n, *past]:
            return with_slots(c.item(n), tells, before_it(c, tells, env, past))


def after_it[Q: Type](c: Program[Q], p: Plan[Q], tells: Fn[list[Nat], Nat, Nat], env: Fn[Nat, Nat], done: list[Q]) -> Registers:
    match done:
        case []:
            return Without(env, [])
        case [n, *past]:
            return without_slots(p, n, c.item(n), tells, after_it(c, p, tells, env, past))


# -- what holds between them --------------------------------------------------------

class Agree[Q: Implicit[Type], c: Program[Q], p: Plan[Q], n: Q, past: list[Q], old: Slots, new: Registers](Data):
    """The two programs ahead of position ``n``."""


@dataclass(frozen=True)
class Agreed[Q: Type, c: Program[Q], p: Plan[Q], n: Q, past: list[Q], old: Slots, new: Registers](Agree[c, p, n, past, old, new]):
    slots: Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[Eq[p.at(n)(s), Has(v)], Eq[old.mem(s), new.env(p.final(v))]]]]
    names: Pi[Nat, lambda y: Fn[Eq[c.new(y), False], Eq[fresh(c, p, y, past), True], Eq[new.env(p.final(y)), old.env(y)]]]
    seen: Eq[old.seen, new.seen]


def reads_same[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, past: list[Q], old: Slots, new: Registers, y: Nat,
               ok: Eq[walk(c, n, past), True], now: Agree[c, p, n, past, old, new], read: Eq[reads(c.item(n), y), True]) -> Eq[
        new.env(p.final(y)), old.env(y)]:
    """A name that the instruction at ``n`` reads."""
    still = known_fresh(c, p, w, n, past, y, ok, lambda way: lambda there: w.dominated(n)(way)(y)(there)(read))
    return now.names(y)(w.old_names(n)(y)(read))(still)


def fresh_rest[Q: Type](c: Program[Q], p: Plan[Q], m: Q, rest: list[Q], y: Nat, not_here: Eq[writes(c, p, m, y), False],
               still: Eq[fresh(c, p, y, [m, *rest]), True]) -> Eq[(p.final(y) == y or not writes(c, p, m, p.final(y))) and fresh(c, p, y, rest), True]:
    match or_cases(writes(c, p, m, y), (p.final(y) == y or not writes(c, p, m, p.final(y))) and fresh(c, p, y, rest), still):
        case Inl(yes):
            return absurd(clash(writes(c, p, m, y), yes, not_here))
        case Inr(more):
            return more


def still_fresh[Q: Type](c: Program[Q], p: Plan[Q], m: Q, rest: list[Q], y: Nat, not_here: Eq[writes(c, p, m, y), False],
                still: Eq[fresh(c, p, y, [m, *rest]), True]) -> Eq[fresh(c, p, y, rest), True]:
    return band_right(p.final(y) == y or not writes(c, p, m, p.final(y)), fresh(c, p, y, rest), fresh_rest(c, p, m, rest, y, not_here, still))


def store_slot[Q: Type](c: Program[Q], p: Plan[Q], m: Q, rest: list[Q], old: Slots, new: Registers, t: Nat, u: Nat, s: Nat, v: Nat,
               now: Agree[c, p, m, rest, old, new], read: Eq[new.env(p.final(u)), old.env(u)],
               held: Eq[Has(u) if t == s else p.at(m)(s), Has(v)]) -> Eq[old.env(u) if t == s else old.mem(s), new.env(p.final(v))]:
    match known(t == s):
        case Inl(this):
            same: Eq[Has(u), Has(v)] = subst(lambda b: Eq[Has(u) if b else p.at(m)(s), Has(v)], this, held)
            return rewrite(this, subst(lambda k: Eq[old.env(u), new.env(p.final(k))], same_name(u, v, same), sym(read)))
        case Inr(other):
            before_held: Eq[p.at(m)(s), Has(v)] = subst(lambda b: Eq[Has(u) if b else p.at(m)(s), Has(v)], other, held)
            return rewrite(other, now.slots(s)(v)(before_held))


def after_store[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], n: Q, m: Q, rest: list[Q], old: Slots, new: Registers,
                t: Nat, u: Nat, here: Eq[c.item(m), Store(t, u)], ok: Eq[walk(c, m, rest), True], leads: Eq[c.leads(m)(n), True],
                now: Agree[c, p, m, rest, old, new]) -> Agree[
        c, p, n, [m, *rest], with_slots(Store(t, u), tells, old), without_slots(p, m, Store(t, u), tells, new)]:
    read: Eq[reads(c.item(m), u), True] = rewrite(here, nat_eq_refl(u))
    come = reached_at(c, p, w, m, rest, ok)
    return Agreed(
        lambda s: lambda v: lambda held: store_slot(
            c, p, m, rest, old, new, t, u, s, v, now, reads_same(c, p, w, m, rest, old, new, u, ok, now, read),
            subst(lambda item: Eq[left(item, p.phi(m), p.at(m)(s), s), Has(v)], here, w.flows(m)(n)(s)(v)(come)(leads)(held))),
        lambda y: lambda old_name: lambda still: now.names(y)(old_name)(
            still_fresh(c, p, m, rest, y, rewrite(here, Refl()), still)),
        now.seen)


def load_name[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, come: Eq[p.reached(m), True], rest: list[Q], old: Slots, new: Registers, t: Nat, r: Nat,
              here: Eq[c.item(m), Load(t, r)], now: Agree[c, p, m, rest, old, new], y: Nat, old_name: Eq[c.new(y), False],
              still: Eq[fresh(c, p, y, [m, *rest]), True]) -> Eq[new.env(p.final(y)), old.mem(t) if r == y else old.env(y)]:
    match known(r == y):
        case Inl(this):
            takes = w.loads(m)(t)(r)(come)(here)
            got = sym(now.slots(t)(takes.name)(takes.holds))
            same: Eq[p.final(y), p.final(takes.name)] = subst(lambda k: Eq[p.final(k), p.final(takes.name)], nat_eq_true(r, y, this), takes.same)
            return rewrite(this, subst(lambda k: Eq[new.env(k), old.mem(t)], sym(same), got))
        case Inr(other):
            not_here: Eq[writes(c, p, m, y), False] = rewrite(here, other)
            return rewrite(other, now.names(y)(old_name)(still_fresh(c, p, m, rest, y, not_here, still)))


def after_load[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], n: Q, m: Q, come: Eq[p.reached(m), True], rest: list[Q], old: Slots, new: Registers,
               t: Nat, r: Nat, here: Eq[c.item(m), Load(t, r)], leads: Eq[c.leads(m)(n), True],
               now: Agree[c, p, m, rest, old, new]) -> Agree[
        c, p, n, [m, *rest], with_slots(Load(t, r), tells, old), without_slots(p, m, Load(t, r), tells, new)]:
    return Agreed(
        lambda s: lambda v: lambda held: now.slots(s)(v)(
            subst(lambda item: Eq[left(item, p.phi(m), p.at(m)(s), s), Has(v)], here, w.flows(m)(n)(s)(v)(come)(leads)(held))),
        lambda y: lambda old_name: lambda still: load_name(c, p, w, m, come, rest, old, new, t, r, here, now, y, old_name, still),
        now.seen)


def same_values(env: Fn[Nat, Nat], other: Fn[Nat, Nat], names: list[Nat],
                each: Pi[Nat, lambda y: Fn[Eq[among(y, names), True], Eq[env(y), other(y)]]]) -> Eq[values(env, names), values(other, names)]:
    match names:
        case []:
            return Refl()
        case [name, *rest]:
            here = each(name)(or_left(name == name, among(name, rest), nat_eq_refl(name)))
            more = same_values(env, other, rest, lambda y: lambda there: each(y)(or_right(name == y, among(y, rest), there)))
            return cong2(lambda head: lambda tail: [head, *tail], here, more)


def none_comes(held: Held, none: Eq[some(held), False]) -> Eq[held, Nothing()]:
    match held:
        case Nothing():
            return Refl()
        case Has(_):
            return impossible(none)


def untouched[Q: Type](c: Program[Q], p: Plan[Q], m: Q, names: list[Nat], given: Fn[Nat, Bool], tells: Fn[list[Nat], Nat, Nat], seen: list[Nat],
              env: Fn[Nat, Nat], z: Nat, here: Eq[c.item(m), Step(names, given)], not_here: Eq[writes(c, p, m, z), False]) -> Eq[
        joining(p, m, given, tells, seen, env)(z), env(z)]:
    """A name that the instruction does not write keeps its value."""
    both_not: Eq[some(p.comes(m)(z)) or given(z), False] = subst(lambda item: Eq[wrote(item, p.comes(m), z), False], here, not_here)
    not_given = bor_right(some(p.comes(m)(z)), given(z), both_not)
    return subst(lambda held: Eq[renamed(held, replaced(p, env), told(given, tells, seen, env)(z)), env(z)],
                 sym(none_comes(p.comes(m)(z), bor_left(some(p.comes(m)(z)), given(z), both_not))), rewrite(not_given, Refl()))


def not_known[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], k: Q, past: list[Q], v: Nat, here: Eq[writes(c, p, k, v), True],
              none: Eq[passed(c, p, v, past), False], had: Known(c, p, v, past)) -> Empty:
    match had:
        case Inl(yes):
            return clash(passed(c, p, v, past), yes, none)
        case Inr(never):
            return clash(writes(c, p, k, v), here, never(k))


def lost_join[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, k: Q, past: list[Q], s: Nat, v: Nat, on: Eq[walk(c, k, past), True],
              here: Eq[writes(c, p, k, v), True], there: Eq[writes(c, p, m, v), True], none: Eq[passed(c, p, v, past), False],
              no_join: Eq[p.phi(m)(s), Nothing()],
              phi: Held, same: Eq[p.phi(k)(s), phi], held: Eq[over(phi, p.at(k)(s)), Has(v)]) -> Empty:
    match phi:
        case Nothing():
            return not_known(c, p, w, k, past, v, here, none, stored(c, p, w, k, past, s, v, on, held))
        case Has(name):
            return not_nothing(v, trans(sym(no_join), w.own(m)(k)(s)(v)(trans(same, held))(there)))


def lost_at[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, k: Q, past: list[Q], s: Nat, v: Nat, on: Eq[walk(c, k, past), True],
            item: Item, at: Eq[c.item(k), item], here: Eq[wrote(item, p.comes(k), v), True], there: Eq[writes(c, p, m, v), True], none: Eq[passed(c, p, v, past), False],
            no_join: Eq[p.phi(m)(s), Nothing()], held: Eq[left(item, p.phi(k), p.at(k)(s), s), Has(v)]) -> Empty:
    match item:
        case Step(names, given):
            return lost_join(c, p, w, m, k, past, s, v, on, rewrite(at, here), there, none, no_join, p.phi(k)(s), Refl(), held)
        case Store(_, _):
            return impossible(here)
        case Load(_, _):
            return not_known(c, p, w, k, past, v, rewrite(at, here), none, stored(c, p, w, k, past, s, v, on, held))


def lost[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], n: Q, m: Q, rest: list[Q], s: Nat, v: Nat, ok: Eq[walk(c, m, rest), True],
         leads: Eq[c.leads(m)(n), True], held: Eq[p.at(n)(s), Has(v)], no_join: Eq[p.phi(m)(s), Nothing()],
         wrote_it: Eq[writes(c, p, m, v), True]) -> Empty:
    """A slot does not hold the name that an instruction is about to write anew."""
    match first(c, p, m, rest, v, ok, wrote_it):
        case Found(k, past, on, here, none):
            leads_too = w.single(m)(k)(n)(v)(wrote_it)(here)(leads)
            return lost_at(c, p, w, m, k, past, s, v, on, c.item(k), Refl(), here, wrote_it, none, no_join, w.flows(k)(n)(s)(v)(reached_at(c, p, w, k, past, on))(leads_too)(held))


def step_reads[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, rest: list[Q], old: Slots, new: Registers, names: list[Nat], given: Fn[Nat, Bool],
               here: Eq[c.item(m), Step(names, given)], ok: Eq[walk(c, m, rest), True], now: Agree[c, p, m, rest, old, new]) -> Eq[
        append(values(old.env, names), old.seen), append(values(replaced(p, new.env), names), new.seen)]:
    """An instruction reads the same with and without the slots."""
    alike = same_values(replaced(p, new.env), old.env, names, lambda y: lambda there: reads_same(
        c, p, w, m, rest, old, new, y, ok, now, rewrite(here, there)))
    return cong2(lambda read: lambda seen: append(read, seen), sym(alike), now.seen)


def joined_slot[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], m: Q, come: Eq[p.reached(m), True], rest: list[Q], old: Slots, new: Registers,
                names: list[Nat], given: Fn[Nat, Bool], seen: list[Nat], here: Eq[c.item(m), Step(names, given)],
                now: Agree[c, p, m, rest, old, new], s: Nat, v: Nat, joins: Eq[p.phi(m)(s), Has(v)],
                had: Held, same: Eq[p.at(m)(s), had]) -> Eq[old.mem(s), joining(p, m, given, tells, seen, new.env)(p.final(v))]:
    """The new name of a slot takes the value that the slot has on the way taken."""
    takes = w.joined(m)(s)(v)(come)(joins)
    match had:
        case Nothing():
            none: Eq[False, True] = subst(lambda held: Eq[some(held), True], same, takes.right)
            return impossible(none)
        case Has(u):
            itself = w.stays(m)(v)(rewrite(here, Refl()))(joined_writes(c, p, w, m, s, v, names, given, come, here, joins))
            comes: Eq[p.comes(m)(v), Has(u)] = trans(takes.left, same)
            return rewrite(itself, rewrite(comes, now.slots(s)(u)(same)))


def step_slot[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], n: Q, m: Q, rest: list[Q], old: Slots, new: Registers,
              names: list[Nat], given: Fn[Nat, Bool], seen: list[Nat], here: Eq[c.item(m), Step(names, given)], ok: Eq[walk(c, m, rest), True],
              leads: Eq[c.leads(m)(n), True], now: Agree[c, p, m, rest, old, new], s: Nat, v: Nat, held: Eq[p.at(n)(s), Has(v)],
              phi: Held, same: Eq[p.phi(m)(s), phi], over_it: Eq[over(phi, p.at(m)(s)), Has(v)]) -> Eq[
        old.mem(s), joining(p, m, given, tells, seen, new.env)(p.final(v))]:
    match phi:
        case Has(name):
            joins: Eq[p.phi(m)(s), Has(v)] = trans(same, over_it)
            return joined_slot(c, p, w, tells, m, reached_at(c, p, w, m, rest, ok), rest, old, new, names, given, seen, here, now, s, v, joins, p.at(m)(s), Refl())
        case Nothing():
            kept_value = now.slots(s)(v)(over_it)
            match known(writes(c, p, m, p.final(v))):
                case Inr(free):
                    return trans(kept_value, sym(untouched(c, p, m, names, given, tells, seen, new.env, p.final(v), here, free)))
                case Inl(wrote_it):
                    match known(p.final(v) == v):
                        case Inl(itself):
                            own_name: Eq[writes(c, p, m, v), True] = subst(lambda k: Eq[writes(c, p, m, k), True], nat_eq_true(p.final(v), v, itself), wrote_it)
                            return absurd(lost(c, p, w, n, m, rest, s, v, ok, leads, held, same, own_name))
                        case Inr(other):
                            return absurd(not_over(c, p, w, n, m, rest, v, other, leads, ok, lambda way: lambda there: not_constant(
                                c, p, w, v, way, other, stored(c, p, w, n, way, s, v, there, held)), wrote_it))


def not_new[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], m: Q, y: Nat, old_name: Eq[c.new(y), False]) -> Eq[p.comes(m)(y), Nothing()]:
    match known(some(p.comes(m)(y))):
        case Inl(joins):
            return absurd(clash(c.new(y), w.fresh_names(m)(y)(joins), old_name))
        case Inr(none):
            return none_comes(p.comes(m)(y), none)


def final_untouched[Q: Type](c: Program[Q], p: Plan[Q], m: Q, rest: list[Q], y: Nat, not_here: Eq[writes(c, p, m, y), False],
                    still: Eq[fresh(c, p, y, [m, *rest]), True]) -> Eq[writes(c, p, m, p.final(y)), False]:
    both_parts = fresh_rest(c, p, m, rest, y, not_here, still)
    match or_cases(p.final(y) == y, not writes(c, p, m, p.final(y)), band_left(
            p.final(y) == y or not writes(c, p, m, p.final(y)), fresh(c, p, y, rest), both_parts)):
        case Inl(itself):
            return subst(lambda k: Eq[writes(c, p, m, k), False], sym(nat_eq_true(p.final(y), y, itself)), not_here)
        case Inr(free):
            return not_true(writes(c, p, m, p.final(y)), free)


def step_name[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], m: Q, rest: list[Q], old: Slots, new: Registers,
              names: list[Nat], given: Fn[Nat, Bool], seen: list[Nat], here: Eq[c.item(m), Step(names, given)],
              now: Agree[c, p, m, rest, old, new], y: Nat, old_name: Eq[c.new(y), False], still: Eq[fresh(c, p, y, [m, *rest]), True]) -> Eq[
        joining(p, m, given, tells, seen, new.env)(p.final(y)), told(given, tells, seen, old.env)(y)]:
    no_join = not_new(c, p, w, m, y, old_name)
    match known(given(y)):
        case Inl(gives):
            wrote_it: Eq[writes(c, p, m, y), True] = rewrite(here, or_right(some(p.comes(m)(y)), given(y), gives))
            itself = w.stays(m)(y)(rewrite(here, Refl()))(wrote_it)
            return rewrite(itself, rewrite(no_join, rewrite(gives, Refl())))
        case Inr(keeps):
            not_here: Eq[writes(c, p, m, y), False] = rewrite(here, rewrite(no_join, keeps))
            before_it_was = now.names(y)(old_name)(still_fresh(c, p, m, rest, y, not_here, still))
            return rewrite(keeps, trans(untouched(c, p, m, names, given, tells, seen, new.env, p.final(y), here,
                                                  final_untouched(c, p, m, rest, y, not_here, still)), before_it_was))


def after_step[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], n: Q, m: Q, rest: list[Q], old: Slots, new: Registers,
               names: list[Nat], given: Fn[Nat, Bool], here: Eq[c.item(m), Step(names, given)], ok: Eq[walk(c, m, rest), True],
               leads: Eq[c.leads(m)(n), True], now: Agree[c, p, m, rest, old, new]) -> Agree[
        c, p, n, [m, *rest], with_slots(Step(names, given), tells, old), without_slots(p, m, Step(names, given), tells, new)]:
    same = step_reads(c, p, w, m, rest, old, new, names, given, here, ok, now)
    seen = append(values(replaced(p, new.env), names), new.seen)
    come = reached_at(c, p, w, m, rest, ok)
    return Agreed(
        lambda s: lambda v: lambda held: step_slot(
            c, p, w, tells, n, m, rest, old, new, names, given, seen, here, ok, leads, now, s, v, held, p.phi(m)(s), Refl(),
            subst(lambda item: Eq[left(item, p.phi(m), p.at(m)(s), s), Has(v)], here, w.flows(m)(n)(s)(v)(come)(leads)(held))),
        lambda y: lambda old_name: lambda still: subst(
            lambda read: Eq[joining(p, m, given, tells, seen, new.env)(p.final(y)), told(given, tells, read, old.env)(y)], sym(same),
            step_name(c, p, w, tells, m, rest, old, new, names, given, seen, here, now, y, old_name, still)),
        same)


def after[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], n: Q, m: Q, rest: list[Q], old: Slots, new: Registers,
          item: Item, here: Eq[c.item(m), item], ok: Eq[walk(c, m, rest), True], leads: Eq[c.leads(m)(n), True],
          now: Agree[c, p, m, rest, old, new]) -> Agree[c, p, n, [m, *rest], with_slots(item, tells, old), without_slots(p, m, item, tells, new)]:
    match item:
        case Step(names, given):
            return after_step(c, p, w, tells, n, m, rest, old, new, names, given, here, ok, leads, now)
        case Store(t, u):
            return after_store(c, p, w, tells, n, m, rest, old, new, t, u, here, ok, leads, now)
        case Load(t, r):
            return after_load(c, p, w, tells, n, m, reached_at(c, p, w, m, rest, ok), rest, old, new, t, r, here, leads, now)


def first_value[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], env: Fn[Nat, Nat], n: Q, s: Nat, v: Nat, ok: Eq[c.starts(n), True],
                held: Eq[p.at(n)(s), Has(v)]) -> Eq[env(c.undefined), env(p.final(v))]:
    this = w.begins(n)(s)(v)(ok)(held)
    itself = w.constant(c.undefined)(w.nowhere)
    return subst(lambda k: Eq[env(c.undefined), env(p.final(k))], sym(this), rewrite(itself, Refl()))


def agrees[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], env: Fn[Nat, Nat], n: Q, past: list[Q],
           ok: Eq[walk(c, n, past), True]) -> Agree[c, p, n, past, before_it(c, tells, env, past), after_it(c, p, tells, env, past)]:
    match past:
        case []:
            return Agreed(
                lambda s: lambda v: lambda held: first_value(c, p, w, env, n, s, v, ok, held),
                lambda y: lambda old_name: lambda itself: rewrite(nat_eq_true(p.final(y), y, itself), Refl()),
                Refl())
        case [m, *rest]:
            on = rest_of(c, n, m, rest, ok)
            return after(c, p, w, tells, n, m, rest, before_it(c, tells, env, rest), after_it(c, p, tells, env, rest), c.item(m), Refl(),
                         on, leads_of(c, n, m, rest, ok), agrees(c, p, w, tells, env, m, rest, on))


# -- the theorem --------------------------------------------------------------------

def last_reads[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], n: Q, past: list[Q], old: Slots, new: Registers,
               item: Item, here: Eq[c.item(n), item], ok: Eq[walk(c, n, past), True], now: Agree[c, p, n, past, old, new]) -> Eq[
        with_slots(item, tells, old).seen, without_slots(p, n, item, tells, new).seen]:
    match item:
        case Step(names, given):
            return step_reads(c, p, w, n, past, old, new, names, given, here, ok, now)
        case Store(_, _):
            return now.seen
        case Load(_, _):
            return now.seen


def same_reads[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], env: Fn[Nat, Nat], n: Q, past: list[Q],
               ok: Eq[walk(c, n, past), True]) -> Eq[before_it(c, tells, env, [n, *past]).seen, after_it(c, p, tells, env, [n, *past]).seen]:
    """Every instruction on the way, the last one included, read the same values."""
    return last_reads(c, p, w, tells, n, past, before_it(c, tells, env, past), after_it(c, p, tells, env, past), c.item(n), Refl(), ok,
                      agrees(c, p, w, tells, env, n, past, ok))


def onward[Q: Type](c: Program[Q], goes: Fn[list[Nat], Q], seen: list[Nat], way: list[Q]) -> list[Q]:
    match way:
        case []:
            return []
        case [n, *past]:
            return [goes(seen), n, *past] if c.leads(n)(goes(seen)) else [n, *past]


def way_with[Q: Type](c: Program[Q], tells: Fn[list[Nat], Nat, Nat], goes: Fn[list[Nat], Q], env: Fn[Nat, Nat], start: Q, rounds: Nat) -> list[Q]:
    """The positions that the program with slots comes to. Where it goes from one depends on all that was read."""
    match rounds:
        case 0:
            return [start]
        case _:
            return onward(c, goes, before_it(c, tells, env, way_with(c, tells, goes, env, start, rounds - 1)).seen,
                          way_with(c, tells, goes, env, start, rounds - 1))


def way_without[Q: Type](c: Program[Q], p: Plan[Q], tells: Fn[list[Nat], Nat, Nat], goes: Fn[list[Nat], Q], env: Fn[Nat, Nat], start: Q, rounds: Nat) -> list[Q]:
    match rounds:
        case 0:
            return [start]
        case _:
            return onward(c, goes, after_it(c, p, tells, env, way_without(c, p, tells, goes, env, start, rounds - 1)).seen,
                          way_without(c, p, tells, goes, env, start, rounds - 1))


def is_way[Q: Type](c: Program[Q], way: list[Q]) -> Bool:
    match way:
        case []:
            return False
        case [n, *past]:
            return walk(c, n, past)


def onward_is[Q: Type](c: Program[Q], goes: Fn[list[Nat], Q], seen: list[Nat], way: list[Q], ok: Eq[is_way(c, way), True]) -> Eq[
        is_way(c, onward(c, goes, seen, way)), True]:
    match way:
        case []:
            return impossible(ok)
        case [n, *past]:
            match known(c.leads(n)(goes(seen))):
                case Inl(leads):
                    return rewrite(leads, both(leads, ok))
                case Inr(ends):
                    return rewrite(ends, ok)


def with_is[Q: Type](c: Program[Q], tells: Fn[list[Nat], Nat, Nat], goes: Fn[list[Nat], Q], env: Fn[Nat, Nat], start: Q, rounds: Nat,
                     begins: Eq[c.starts(start), True]) -> Eq[
        is_way(c, way_with(c, tells, goes, env, start, rounds)), True]:
    match rounds:
        case 0:
            return begins
        case _:
            way = way_with(c, tells, goes, env, start, rounds - 1)
            return onward_is(c, goes, before_it(c, tells, env, way).seen, way, with_is(c, tells, goes, env, start, rounds - 1, begins))


def same_seen[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], env: Fn[Nat, Nat], way: list[Q],
              ok: Eq[is_way(c, way), True]) -> Eq[before_it(c, tells, env, way).seen, after_it(c, p, tells, env, way).seen]:
    match way:
        case []:
            return impossible(ok)
        case [n, *past]:
            return same_reads(c, p, w, tells, env, n, past, ok)


def same_way[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], goes: Fn[list[Nat], Q], env: Fn[Nat, Nat], start: Q, rounds: Nat,
                      begins: Eq[c.starts(start), True]) -> Eq[
        way_with(c, tells, goes, env, start, rounds), way_without(c, p, tells, goes, env, start, rounds)]:
    """Without the slots the program comes to the same positions, whatever its instructions do and whenever it is looked at."""
    match rounds:
        case 0:
            return Refl()
        case _:
            way = way_with(c, tells, goes, env, start, rounds - 1)
            less = same_way(c, p, w, tells, goes, env, start, rounds - 1, begins)
            seen = same_seen(c, p, w, tells, env, way, with_is(c, tells, goes, env, start, rounds - 1, begins))
            return subst(lambda other: Eq[onward(c, goes, before_it(c, tells, env, way).seen, way),
                                          onward(c, goes, after_it(c, p, tells, env, other).seen, other)], less,
                         cong(lambda read: onward(c, goes, read, way), seen))


def same_program[Q: Type](c: Program[Q], p: Plan[Q], w: Fits[c, p], tells: Fn[list[Nat], Nat, Nat], goes: Fn[list[Nat], Q], env: Fn[Nat, Nat], start: Q, rounds: Nat,
                          begins: Eq[c.starts(start), True]) -> Eq[
        before_it(c, tells, env, way_with(c, tells, goes, env, start, rounds)).seen,
        after_it(c, p, tells, env, way_without(c, p, tells, goes, env, start, rounds)).seen]:
    """And its instructions read the same there: what it stores elsewhere, what it calls with and what it returns."""
    return subst(lambda way: Eq[before_it(c, tells, env, way_with(c, tells, goes, env, start, rounds)).seen, after_it(c, p, tells, env, way).seen],
                 same_way(c, p, w, tells, goes, env, start, rounds, begins),
                 same_seen(c, p, w, tells, env, way_with(c, tells, goes, env, start, rounds), with_is(c, tells, goes, env, start, rounds, begins)))
