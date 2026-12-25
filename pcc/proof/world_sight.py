"""What one thread wrote is seen by the next that may touch it, in every run.

Unlocking the world mutex publishes what a thread has seen, and locking it
takes that over. Nothing else passes between threads here, so the theorems hold
for a machine that delays every other write as long as it likes.

``Reached`` holds every state of every run with any number of threads.
``collector_sees`` says that a thread that holds the world has seen all that the
others did, and ``others_see`` that a thread that runs has seen all that was
done while the world was held.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Or, Refl, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, suc
from pcc.proof.world_steps import (
    admit_fair, begin_fair, can_sleep, can_wake, come_back_fair, deepen_fair, join_fair, lessen_fair, may_return, park_fair,
    part_fair, resume_fair, running_quiet, set_here, set_there, step_out_fair, wake_fair,
)
from pcc.proof.world_stop import (
    Away, Counts, Fair, Outside, Running, Status, Stopping, Threads, World, acts, admit, begin, come_back, deepen, fork, join, lessen, moved, only, park,
    part, ready, resume, setting, step_out, waits, wake,
)


# -- what is seen ------------------------------------------------------------


class Sight(Data):
    pass


@dataclass(frozen=True)
class Seen(Sight):
    knows: Fn[Nat, Nat, Bool]
    """The writes that a thread has seen."""
    mail: Fn[Nat, Bool]
    """The writes that the last holder of the mutex had seen."""
    by: Fn[Nat, Nat, Bool]
    """The writes of a thread while the world ran."""
    inside: Fn[Nat, Bool]
    """The writes made while the world was held."""


def sync(s: Sight, t: Nat) -> Sight:
    """Thread ``t`` locks and unlocks the mutex."""
    return Seen(
        lambda u: lambda e: s.knows(u)(e) or (u == t and s.mail(e)), lambda e: s.mail(e) or s.knows(t)(e), s.by, s.inside
    )


def held(w: World) -> Bool:
    return w.stop and not waits(w.status(w.owner))


def act(w: World, s: Sight, t: Nat, e: Nat) -> Sight:
    """Thread ``t`` makes the write ``e``."""
    return Seen(
        lambda u: lambda x: s.knows(u)(x) or (u == t and x == e), s.mail,
        lambda u: lambda x: s.by(u)(x) or (not held(w) and (u == t and x == e)), lambda x: s.inside(x) or (held(w) and x == e),
    )


class Clear[w: World, s: Sight](Data):
    pass


@dataclass(frozen=True)
class Clears[w: World, s: Sight](Clear[w, s]):
    own: Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[Eq[s.by(t)(e), True], Eq[s.knows(t)(e), True]]]]
    posted: Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[Eq[acts(w.status(t)), False], Eq[s.by(t)(e), True], Eq[s.mail(e), True]]]]
    sees: Fn[Eq[held(w), True], Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[Eq[s.by(t)(e), True], Eq[s.knows(w.owner)(e), True]]]]]
    keeps: Fn[Eq[held(w), True], Pi[Nat, lambda e: Fn[Eq[s.inside(e), True], Eq[s.knows(w.owner)(e), True]]]]
    left: Fn[Eq[held(w), False], Pi[Nat, lambda e: Fn[Eq[s.inside(e), True], Eq[s.mail(e), True]]]]
    told: Fn[Eq[held(w), False], Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[
        Eq[acts(w.status(t)), True], Eq[s.inside(e), True], Eq[s.knows(t)(e), True]
    ]]]]


# -- a section of one thread -------------------------------------------------


class Section[w: World, t: Nat, v: World](Data):
    """From ``w`` to ``v`` only thread ``t`` changes, and the world is taken and given back by its owner."""


@dataclass(frozen=True)
class Sections[w: World, t: Nat, v: World](Section[w, t, v]):
    others: Pi[Nat, lambda u: Fn[Eq[u == t, False], Eq[v.status(u), w.status(u)]]]
    takes: Fn[Eq[held(v), True], Eq[held(w), False], Eq[v.owner, t]]
    gives: Fn[Eq[held(v), False], Eq[held(w), True], Eq[t, w.owner]]
    stays: Fn[Eq[held(v), True], Eq[held(w), True], Eq[v.owner, w.owner]]


def or_first(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def or_second(a: Bool, b: Bool, e: Eq[b, True]) -> Eq[a or b, True]:
    match a:
        case True:
            return Refl()
        case False:
            return e


def both_true(a: Bool, b: Bool, p: Eq[a, True], q: Eq[b, True]) -> Eq[a and b, True]:
    match p:
        case Refl():
            return q


def one_of(a: Bool, b: Bool, e: Eq[a or b, True]) -> Or[Eq[a, True], Eq[b, True]]:
    match a:
        case True:
            return Inl(Refl())
        case False:
            return Inr(e)


def left_of(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(e)


def right_of(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[b, True]:
    match a:
        case True:
            return e
        case False:
            return impossible(e)


def not_waiting(a: Bool, b: Bool, e: Eq[a and not b, True]) -> Eq[b, False]:
    match a, b:
        case (True, False):
            return Refl()
        case (True, True):
            return sym(e)
        case (False, _):
            return impossible(e)


def rests_of(v: World, fair: Fair[v], h: Eq[held(v), True], t: Nat, no: Eq[t == v.owner, False]) -> Eq[acts(v.status(t)), False]:
    """While the world is held, only its owner acts."""
    match fair:
        case Counts(_, _, _, _, _, _, _, _, alone, _):
            return alone(left_of(v.stop, not waits(v.status(v.owner)), h))(not_waiting(v.stop, waits(v.status(v.owner)), h))(t)(no)


def takes_mail(s: Sight, t: Nat, u: Nat, e: Nat, same: Eq[u, t], m: Eq[s.mail(e), True]) -> Eq[sync(s, t).knows(u)(e), True]:
    return or_second(s.knows(u)(e), u == t and s.mail(e), both_true(u == t, s.mail(e), trans(cong(lambda x: x == t, same), nat_eq_refl(t)), m))


def posts(w: World, t: Nat, v: World, s: Sight, sec: Section[w, t, v], clear: Clear[w, s], u: Nat, e: Nat, rests: Eq[
    acts(v.status(u)), False
], made: Eq[s.by(u)(e), True]) -> Eq[sync(s, t).mail(e), True]:
    match look(u == t), sec, clear:
        case (Inl(same), _, Clears(own, _, _, _, _, _)):
            return or_second(s.mail(e), s.knows(t)(e), trans(cong(lambda x: s.knows(x)(e), sym(nat_eq_true(u, t, same))), own(u)(e)(made)))
        case (Inr(no), Sections(others, _, _, _), Clears(_, posted, _, _, _, _)):
            return or_first(s.mail(e), s.knows(t)(e), posted(u)(e)(trans(cong(lambda x: acts(x), sym(others(u)(no))), rests))(made))


def holder_sees(w: World, t: Nat, v: World, s: Sight, sec: Section[w, t, v], fair: Fair[v], clear: Clear[w, s], h: Eq[held(v), True], u: Nat,
                e: Nat, made: Eq[s.by(u)(e), True]) -> Eq[sync(s, t).knows(v.owner)(e), True]:
    match look(held(w)), sec, clear:
        case (Inl(before), Sections(_, _, _, stays), Clears(_, _, sees, _, _, _)):
            return or_first(s.knows(v.owner)(e), v.owner == t and s.mail(e), trans(
                cong(lambda x: s.knows(x)(e), stays(h)(before)), sees(before)(u)(e)(made)
            ))
        case (Inr(before), Sections(others, takes, _, _), Clears(own, posted, _, _, _, _)):
            match look(u == v.owner):
                case Inl(same):
                    return or_first(s.knows(v.owner)(e), v.owner == t and s.mail(e), trans(
                        cong(lambda x: s.knows(x)(e), sym(nat_eq_true(u, v.owner, same))), own(u)(e)(made)
                    ))
                case Inr(no):
                    return takes_mail(s, t, v.owner, e, takes(h)(before), posted(u)(e)(
                        trans(cong(lambda x: acts(x), sym(others(u)(trans(cong(lambda x: u == x, sym(takes(h)(before))), no)))), rests_of(v, fair, h, u, no))
                    )(made))


def holder_keeps(w: World, t: Nat, v: World, s: Sight, sec: Section[w, t, v], clear: Clear[w, s], h: Eq[held(v), True], e: Nat, made: Eq[
    s.inside(e), True
]) -> Eq[sync(s, t).knows(v.owner)(e), True]:
    match look(held(w)), sec, clear:
        case (Inl(before), Sections(_, _, _, stays), Clears(_, _, _, keeps, _, _)):
            return or_first(s.knows(v.owner)(e), v.owner == t and s.mail(e), trans(
                cong(lambda x: s.knows(x)(e), stays(h)(before)), keeps(before)(e)(made)
            ))
        case (Inr(before), Sections(_, takes, _, _), Clears(_, _, _, _, left, _)):
            return takes_mail(s, t, v.owner, e, takes(h)(before), left(before)(e)(made))


def leaves(w: World, t: Nat, v: World, s: Sight, sec: Section[w, t, v], clear: Clear[w, s], h: Eq[held(v), False], e: Nat, made: Eq[
    s.inside(e), True
]) -> Eq[sync(s, t).mail(e), True]:
    match look(held(w)), sec, clear:
        case (Inl(before), Sections(_, _, gives, _), Clears(_, _, _, keeps, _, _)):
            return or_second(s.mail(e), s.knows(t)(e), trans(cong(lambda x: s.knows(x)(e), gives(h)(before)), keeps(before)(e)(made)))
        case (Inr(before), _, Clears(_, _, _, _, left, _)):
            return or_first(s.mail(e), s.knows(t)(e), left(before)(e)(made))


def tells(w: World, t: Nat, v: World, s: Sight, sec: Section[w, t, v], fair: Fair[w], clear: Clear[w, s], h: Eq[held(v), False], u: Nat,
          e: Nat, active: Eq[acts(v.status(u)), True], made: Eq[s.inside(e), True]) -> Eq[sync(s, t).knows(u)(e), True]:
    match look(held(w)), look(u == t), sec, clear:
        case (Inl(before), Inl(same), Sections(_, _, gives, _), Clears(_, _, _, keeps, _, _)):
            return or_first(s.knows(u)(e), u == t and s.mail(e), trans(
                cong(lambda x: s.knows(x)(e), trans(nat_eq_true(u, t, same), gives(h)(before))), keeps(before)(e)(made)
            ))
        case (Inl(before), Inr(no), Sections(others, _, gives, _), _):
            return absurd(true_is_false(
                acts(w.status(u)), trans(cong(lambda x: acts(x), sym(others(u)(no))), active),
                rests_of(w, fair, before, u, trans(cong(lambda x: u == x, sym(gives(h)(before))), no)),
            ))
        case (Inr(before), Inl(same), _, Clears(_, _, _, _, left, _)):
            return takes_mail(s, t, u, e, nat_eq_true(u, t, same), left(before)(e)(made))
        case (Inr(before), Inr(no), Sections(others, _, _, _), Clears(_, _, _, _, _, told)):
            return or_first(s.knows(u)(e), u == t and s.mail(e), told(before)(u)(e)(
                trans(cong(lambda x: acts(x), sym(others(u)(no))), active)
            )(made))


def section_clear(w: World, t: Nat, v: World, s: Sight, sec: Section[w, t, v], was: Fair[w], fair: Fair[v], clear: Clear[w, s]) -> Clear[
    v, sync(s, t)
]:
    match clear:
        case Clears(own, posted, sees, keeps, left, told):
            return Clears(
                lambda u: lambda e: lambda made: or_first(s.knows(u)(e), u == t and s.mail(e), own(u)(e)(made)),
                lambda u: lambda e: lambda rests: lambda made: posts(w, t, v, s, sec, Clears(own, posted, sees, keeps, left, told), u, e, rests, made),
                lambda h: lambda u: lambda e: lambda made: holder_sees(
                    w, t, v, s, sec, fair, Clears(own, posted, sees, keeps, left, told), h, u, e, made
                ),
                lambda h: lambda e: lambda made: holder_keeps(w, t, v, s, sec, Clears(own, posted, sees, keeps, left, told), h, e, made),
                lambda h: lambda e: lambda made: leaves(w, t, v, s, sec, Clears(own, posted, sees, keeps, left, told), h, e, made),
                lambda h: lambda u: lambda e: lambda active: lambda made: tells(
                    w, t, v, s, sec, was, Clears(own, posted, sees, keeps, left, told), h, u, e, active, made
                ),
            )


# -- a write -----------------------------------------------------------------


def new_write(w: World, s: Sight, t: Nat, e: Nat, u: Nat, x: Nat, same: Eq[u, t], is_e: Eq[x == e, True]) -> Eq[act(w, s, t, e).knows(u)(x), True]:
    return or_second(s.knows(u)(x), u == t and x == e, both_true(u == t, x == e, trans(cong(lambda a: a == t, same), nat_eq_refl(t)), is_e))


def owns(w: World, fair: Fair[w], t: Nat, h: Eq[held(w), True], active: Eq[acts(w.status(t)), True]) -> Eq[t, w.owner]:
    match look(t == w.owner):
        case Inl(same):
            return nat_eq_true(t, w.owner, same)
        case Inr(no):
            return absurd(true_is_false(acts(w.status(t)), active, rests_of(w, fair, h, t, no)))


def not_held(h: Bool, a: Bool, e: Eq[not h and a, True]) -> Eq[h, False]:
    match h:
        case True:
            return impossible(e)
        case False:
            return Refl()


def act_own(w: World, s: Sight, t: Nat, e: Nat, own: Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[Eq[s.by(t)(e), True], Eq[
    s.knows(t)(e), True
]]]], u: Nat, x: Nat, made: Eq[act(w, s, t, e).by(u)(x), True]) -> Eq[act(w, s, t, e).knows(u)(x), True]:
    match one_of(s.by(u)(x), not held(w) and (u == t and x == e), made):
        case Inl(old):
            return or_first(s.knows(u)(x), u == t and x == e, own(u)(x)(old))
        case Inr(new):
            return or_second(s.knows(u)(x), u == t and x == e, right_of(not held(w), u == t and x == e, new))


def act_keeps(w: World, s: Sight, t: Nat, e: Nat, fair: Fair[w], active: Eq[acts(w.status(t)), True], h: Eq[held(w), True], keeps: Fn[Eq[
    held(w), True
], Pi[Nat, lambda e: Fn[Eq[s.inside(e), True], Eq[s.knows(w.owner)(e), True]]]], x: Nat, made: Eq[act(w, s, t, e).inside(x), True]) -> Eq[
    act(w, s, t, e).knows(w.owner)(x), True
]:
    match one_of(s.inside(x), held(w) and x == e, made):
        case Inl(old):
            return or_first(s.knows(w.owner)(x), w.owner == t and x == e, keeps(h)(x)(old))
        case Inr(new):
            return new_write(w, s, t, e, w.owner, x, sym(owns(w, fair, t, h, active)), right_of(held(w), x == e, new))


def act_posted(w: World, s: Sight, t: Nat, e: Nat, active: Eq[acts(w.status(t)), True], posted: Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[
    Eq[acts(w.status(t)), False], Eq[s.by(t)(e), True], Eq[s.mail(e), True]
]]], u: Nat, x: Nat, rests: Eq[acts(w.status(u)), False], made: Eq[act(w, s, t, e).by(u)(x), True]) -> Eq[s.mail(x), True]:
    match one_of(s.by(u)(x), not held(w) and (u == t and x == e), made):
        case Inl(old):
            return posted(u)(x)(rests)(old)
        case Inr(new):
            return absurd(true_is_false(acts(w.status(u)), trans(cong(lambda v: acts(w.status(v)), nat_eq_true(
                u, t, left_of(u == t, x == e, right_of(not held(w), u == t and x == e, new))
            )), active), rests))


def act_sees(w: World, s: Sight, t: Nat, e: Nat, h: Eq[held(w), True], sees: Fn[Eq[held(w), True], Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[
    Eq[s.by(t)(e), True], Eq[s.knows(w.owner)(e), True]
]]]], u: Nat, x: Nat, made: Eq[act(w, s, t, e).by(u)(x), True]) -> Eq[act(w, s, t, e).knows(w.owner)(x), True]:
    match one_of(s.by(u)(x), not held(w) and (u == t and x == e), made):
        case Inl(old):
            return or_first(s.knows(w.owner)(x), w.owner == t and x == e, sees(h)(u)(x)(old))
        case Inr(new):
            return absurd(true_is_false(held(w), h, not_held(held(w), u == t and x == e, new)))


def act_inside(w: World, s: Sight, e: Nat, h: Eq[held(w), False], x: Nat, made: Eq[s.inside(x) or (held(w) and x == e), True]) -> Eq[
    s.inside(x), True
]:
    match one_of(s.inside(x), held(w) and x == e, made):
        case Inl(old):
            return old
        case Inr(new):
            return absurd(true_is_false(held(w), left_of(held(w), x == e, new), h))


def act_clear(w: World, s: Sight, t: Nat, e: Nat, fair: Fair[w], active: Eq[acts(w.status(t)), True], clear: Clear[w, s]) -> Clear[w, act(w, s, t, e)]:
    match clear:
        case Clears(own, posted, sees, keeps, left, told):
            return Clears(
                lambda u: lambda x: lambda made: act_own(w, s, t, e, own, u, x, made),
                lambda u: lambda x: lambda rests: lambda made: act_posted(w, s, t, e, active, posted, u, x, rests, made),
                lambda h: lambda u: lambda x: lambda made: act_sees(w, s, t, e, h, sees, u, x, made),
                lambda h: lambda x: lambda made: act_keeps(w, s, t, e, fair, active, h, keeps, x, made),
                lambda h: lambda x: lambda made: left(h)(x)(act_inside(w, s, e, h, x, made)),
                lambda h: lambda u: lambda x: lambda runs: lambda made: or_first(
                    s.knows(u)(x), u == t and x == e, told(h)(u)(x)(runs)(act_inside(w, s, e, h, x, made))
                ),
            )


# -- a fork ------------------------------------------------------------------


def only_acts(t: Nat, u: Nat, runs: Eq[acts(only(t)(u)), True]) -> Eq[u, t]:
    match look(u == t):
        case Inl(same):
            return nat_eq_true(u, t, same)
        case Inr(no):
            return absurd(true_is_false(acts(only(t)(u)), runs, cong(lambda s: acts(s), set_there(lambda _: Away(), t, Running(), u, no))))


def fork_told(w: World, s: Sight, h: Eq[held(w), True], keeps: Fn[Eq[held(w), True], Pi[Nat, lambda e: Fn[
    Eq[s.inside(e), True], Eq[s.knows(w.owner)(e), True]
]]], u: Nat, e: Nat, runs: Eq[acts(only(w.owner)(u)), True], made: Eq[s.inside(e), True]) -> Eq[sync(s, w.owner).knows(u)(e), True]:
    return or_first(s.knows(u)(e), u == w.owner and s.mail(e), trans(
        cong(lambda v: s.knows(v)(e), only_acts(w.owner, u, runs)), keeps(h)(e)(made)
    ))


def fork_clear(w: World, s: Sight, h: Eq[held(w), True], clear: Clear[w, s]) -> Clear[fork(w), sync(s, w.owner)]:
    """The only thread of the new process has seen all that the threads of the old one wrote."""
    match clear:
        case Clears(own, _, sees, keeps, _, _):
            return Clears(
                lambda u: lambda e: lambda made: or_first(s.knows(u)(e), u == w.owner and s.mail(e), own(u)(e)(made)),
                lambda u: lambda e: lambda _: lambda made: or_second(s.mail(e), s.knows(w.owner)(e), sees(h)(u)(e)(made)),
                lambda yes: absurd(true_is_false(False, yes, Refl())), lambda yes: absurd(true_is_false(False, yes, Refl())),
                lambda _: lambda e: lambda made: or_second(s.mail(e), s.knows(w.owner)(e), keeps(h)(e)(made)),
                lambda _: lambda u: lambda e: lambda runs: lambda made: fork_told(w, s, h, keeps, u, e, runs, made),
            )
