"""Every run of the stop protocol, and what holds in each of its states."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, suc
from pcc.proof.world_sight import Clear, Clears, Section, Sections, Seen, Sight, act, act_clear, fork_clear, held, rests_of, section_clear, sync
from pcc.proof.world_steps import (
    admit_fair, begin_fair, can_sleep, can_wake, come_back_fair, deepen_fair, fork_fair, join_fair, lessen_fair, may_return, park_fair, part_fair,
    pick, resume_fair, set_here, set_there, step_out_fair, total_zero, wake_fair,
)
from pcc.proof.world_stop import (
    Asleep, Away, Counts, Fair, Outside, Running, Status, Stopping, Threads, World, acts, admit, begin, come_back, deepen, fork, join, lessen,
    moved, park, part, ready, resume, step_out, waits, wake,
)


def nobody() -> World:
    return Threads(False, False, 0, 0, 0, 0, 0, 0, 1, lambda _: Away())


def unseen() -> Sight:
    return Seen(lambda _: lambda _: False, lambda _: False, lambda _: lambda _: False, lambda _: False)


class Move(Data):
    """One section under the mutex, or one write."""


@dataclass(frozen=True)
class Reads(Move):
    """A section that changes nothing, such as a sleeper that wakes too early."""
    thread: Nat


@dataclass(frozen=True)
class Writes(Move):
    thread: Nat
    event: Nat


@dataclass(frozen=True)
class Parks(Move):
    thread: Nat


@dataclass(frozen=True)
class Wakes(Move):
    thread: Nat


@dataclass(frozen=True)
class Begins(Move):
    thread: Nat


@dataclass(frozen=True)
class Admits(Move):
    pass


@dataclass(frozen=True)
class Deepens(Move):
    pass


@dataclass(frozen=True)
class Lessens(Move):
    pass


@dataclass(frozen=True)
class Resumes(Move):
    pass


@dataclass(frozen=True)
class StepsOut(Move):
    thread: Nat


@dataclass(frozen=True)
class ComesBack(Move):
    thread: Nat


@dataclass(frozen=True)
class Joins(Move):
    pass


@dataclass(frozen=True)
class Parts(Move):
    thread: Nat


@dataclass(frozen=True)
class Forks(Move):
    """The run goes on in the new process. In the old one a fork changes nothing."""


def Allowed(w: World, m: Move) -> Type:
    """What the thread has checked, or knows of itself, when it takes the step."""
    match m:
        case Reads(_):
            return Eq[True, True]
        case Writes(t, _):
            return Eq[w.status(t), Running()]
        case Parks(t):
            return And[And[Eq[w.stop, True], Eq[w.owner == t, False]], And[Eq[t < w.next, True], Eq[can_sleep(w.epoch, w.status(t)), True]]]
        case Wakes(t):
            return And[Eq[w.stop, False], And[Eq[t < w.next, True], Eq[can_wake(w.status(t)), True]]]
        case Begins(t):
            return And[Eq[w.stop, False], And[Eq[t < w.next, True], Eq[w.status(t), Running()]]]
        case Admits():
            return And[Eq[w.stop, True], And[Eq[w.status(w.owner), Stopping()], Eq[ready(w), True]]]
        case Deepens():
            return Eq[w.status(w.owner), Running()]
        case Lessens():
            return Eq[w.status(w.owner), Running()]
        case Resumes():
            return Eq[w.status(w.owner), Running()]
        case StepsOut(t):
            return And[Eq[t < w.next, True], Eq[w.status(t), Running()]]
        case ComesBack(t):
            return And[Eq[t < w.next, True], And[Eq[w.status(t), Outside()], Eq[may_return(w, t), True]]]
        case Joins():
            return Eq[w.stop, False]
        case Parts(t):
            return And[Eq[t < w.next, True], Eq[w.status(t), Running()]]
        case Forks():
            return And[Eq[w.stop, True], Eq[w.status(w.owner), Running()]]


def perform(w: World, m: Move) -> World:
    match m:
        case Reads(_):
            return w
        case Writes(_, _):
            return w
        case Parks(t):
            return park(w, t)
        case Wakes(t):
            return wake(w, t)
        case Begins(t):
            return begin(w, t)
        case Admits():
            return admit(w, w.owner)
        case Deepens():
            return deepen(w)
        case Lessens():
            return lessen(w)
        case Resumes():
            return resume(w)
        case StepsOut(t):
            return step_out(w, t)
        case ComesBack(t):
            return come_back(w, t)
        case Joins():
            return join(w)
        case Parts(t):
            return part(w, t)
        case Forks():
            return fork(w)


def learn(w: World, s: Sight, m: Move) -> Sight:
    match m:
        case Reads(t):
            return sync(s, t)
        case Writes(t, e):
            return act(w, s, t, e)
        case Parks(t):
            return sync(s, t)
        case Wakes(t):
            return sync(s, t)
        case Begins(t):
            return sync(s, t)
        case Admits():
            return sync(s, w.owner)
        case Deepens():
            return sync(s, w.owner)
        case Lessens():
            return sync(s, w.owner)
        case Resumes():
            return sync(s, w.owner)
        case StepsOut(t):
            return sync(s, t)
        case ComesBack(t):
            return sync(s, t)
        case Joins():
            return sync(s, w.next)
        case Parts(t):
            return sync(s, t)
        case Forks():
            return sync(s, w.owner)


class Run[w: World, s: Sight, v: World, z: Sight](Data):
    """Any number of steps of any threads, in any order."""


@dataclass(frozen=True)
class Stop[w: World, s: Sight](Run[w, s, w, s]):
    pass


@dataclass(frozen=True)
class Then[w: World, s: Sight, v: World, z: Sight](Run[w, s, v, z]):
    move: Move
    allowed: Allowed(w, move)
    rest: Run[perform(w, move), learn(w, s, move), v, z]


# -- each section is one thread's --------------------------------------------


def still(w: World, t: Nat, v: World, others: Pi[Nat, lambda u: Fn[Eq[u == t, False], Eq[v.status(u), w.status(u)]]], same: Eq[
    held(v), held(w)
], owner: Eq[v.owner, w.owner]) -> Section[w, t, v]:
    return Sections(
        others, lambda yes: lambda no: absurd(true_is_false(held(v), yes, trans(same, no))),
        lambda no: lambda yes: absurd(true_is_false(held(v), trans(same, yes), no)), lambda _: lambda _: owner,
    )


def loose(w: World, t: Nat, v: World, others: Pi[Nat, lambda u: Fn[Eq[u == t, False], Eq[v.status(u), w.status(u)]]], after: Eq[
    held(v), False
], before: Eq[held(w), False]) -> Section[w, t, v]:
    return Sections(
        others, lambda yes: lambda _: absurd(true_is_false(held(v), yes, after)), lambda _: lambda yes: absurd(true_is_false(held(w), yes, before)),
        lambda yes: lambda _: absurd(true_is_false(held(v), yes, after)),
    )


def no_hold(stop: Bool, b: Bool, e: Eq[stop, False]) -> Eq[stop and b, False]:
    match e:
        case Refl():
            return Refl()


def hold_waits(stop: Bool, b: Bool, e: Eq[b, True]) -> Eq[stop and not b, False]:
    match stop, e:
        case (True, Refl()):
            return Refl()
        case (False, Refl()):
            return Refl()


def waits_same(w: World, t: Nat, x: Status, e: Eq[waits(x), waits(w.status(t))]) -> Eq[waits(moved(w, t, x)(w.owner)), waits(w.status(w.owner))]:
    match look(w.owner == t):
        case Inl(same):
            return trans(cong(lambda s: waits(s), pick(w.owner == t, x, w.status(w.owner), same)), trans(e, cong(
                lambda u: waits(w.status(u)), sym(nat_eq_true(w.owner, t, same))
            )))
        case Inr(no):
            return cong(lambda s: waits(s), set_there(w.status, t, x, w.owner, no))


def sleeper_quiet(epoch: Nat, s: Status, e: Eq[can_sleep(epoch, s), True]) -> Eq[False, waits(s)]:
    match s:
        case Running():
            return Refl()
        case Asleep(_):
            return Refl()
        case Away():
            return impossible(e)
        case Stopping():
            return impossible(e)
        case Outside():
            return impossible(e)


def status_quiet(s: Status, x: Status, e: Eq[s, x], q: Eq[waits(x), False]) -> Eq[False, waits(s)]:
    match e:
        case Refl():
            return sym(q)


def at_thread(f: Fn[Nat, Status], g: Fn[Nat, Status], t: Nat, e: Eq[f, g]) -> Eq[f(t), g(t)]:
    match e:
        case Refl():
            return Refl()


def moved_section(w: World, t: Nat, v: World, x: Status, status: Eq[v.status, moved(w, t, x)], stop: Eq[v.stop, w.stop], owner: Eq[
    v.owner, w.owner
], e: Eq[waits(x), waits(w.status(t))]) -> Section[w, t, v]:
    return still(
        w, t, v, lambda u: lambda no: trans(at_thread(v.status, moved(w, t, x), u, status), set_there(w.status, t, x, u, no)), trans(
            cong(lambda b: b and not waits(v.status(v.owner)), stop), cong(lambda b: w.stop and not b, trans(
                cong(lambda s: waits(s), at_thread(v.status, moved(w, t, x), v.owner, status)), trans(cong(lambda u: waits(moved(w, t, x)(u)), owner), waits_same(w, t, x, e))
            ))
        ), owner,
    )


def admit_section(w: World, waiting: Eq[w.status(w.owner), Stopping()]) -> Section[w, w.owner, admit(w, w.owner)]:
    return Sections(
        lambda u: lambda no: set_there(w.status, w.owner, Running(), u, no), lambda _: lambda _: Refl(),
        lambda _: lambda yes: absurd(true_is_false(held(w), yes, hold_waits(w.stop, waits(w.status(w.owner)), cong(lambda s: waits(s), waiting)))),
        lambda _: lambda _: Refl(),
    )


def resume_section(w: World) -> Section[w, w.owner, resume(w)]:
    return Sections(
        lambda u: lambda _: Refl(), lambda yes: absurd(true_is_false(False, yes, Refl())), lambda _: lambda _: Refl(),
        lambda yes: absurd(true_is_false(False, yes, Refl())),
    )


def here_is(w: World, t: Nat) -> Eq[moved(w, t, Stopping())(t), Stopping()]:
    return set_here(w.status, t, Stopping())


# -- every state of every run ------------------------------------------------


def begin_section(w: World, t: Nat, stop: Eq[w.stop, False]) -> Section[w, t, begin(w, t)]:
    return loose(
        w, t, begin(w, t), lambda u: lambda no: set_there(w.status, t, Stopping(), u, no),
        cong(lambda s: not waits(s), here_is(w, t)), no_hold(w.stop, not waits(w.status(w.owner)), stop),
    )


def never(e: Nat, same: Eq[Away(), Asleep(e)]) -> Eq[e <= 0, True]:
    return impossible(same)


def start_fair() -> Fair[nobody()]:
    return Counts(
        Refl(), Refl(), lambda _: Refl(), lambda _: lambda _: Refl(), lambda _: Refl(), lambda t: lambda e: lambda same: never(e, same),
        lambda _: lambda no: absurd(true_is_false(False, no, Refl())), lambda _: Refl(), lambda _: lambda _: lambda _: lambda _: Refl(),
        lambda _: Refl(),
    )


def start_clear() -> Clear[nobody(), unseen()]:
    return Clears(
        lambda _: lambda _: lambda no: no, lambda _: lambda _: lambda _: lambda no: no, lambda _: lambda _: lambda _: lambda no: no,
        lambda _: lambda _: lambda no: no, lambda _: lambda _: lambda no: no, lambda _: lambda _: lambda _: lambda _: lambda no: no,
    )


def runs_act(s: Status, e: Eq[s, Running()]) -> Eq[acts(s), True]:
    match e:
        case Refl():
            return Refl()


def goes(w: World, t: Nat, v: World, s: Sight, sec: Section[w, t, v], was: Fair[w], fair: Fair[v], clear: Clear[w, s]) -> And[
    Fair[v], Clear[v, sync(s, t)]
]:
    return Both(fair, section_clear(w, t, v, s, sec, was, fair, clear))


def waker_quiet(s: Status, e: Eq[can_wake(s), True]) -> Eq[False, waits(s)]:
    match s:
        case Running():
            return Refl()
        case Asleep(_):
            return Refl()
        case Away():
            return impossible(e)
        case Stopping():
            return impossible(e)
        case Outside():
            return impossible(e)


def runs_held(stop: Bool, s: Status, e: Eq[stop, True], f: Eq[s, Running()]) -> Eq[stop and not waits(s), True]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def step_good(w: World, s: Sight, m: Move, allowed: Allowed(w, m), good: And[Fair[w], Clear[w, s]]) -> And[
    Fair[perform(w, m)], Clear[perform(w, m), learn(w, s, m)]
]:
    match good:
        case Both(fair, clear):
            match m:
                case Reads(t):
                    return goes(w, t, w, s, still(w, t, w, lambda _: lambda _: Refl(), Refl(), Refl()), fair, fair, clear)
                case Writes(t, e):
                    return Both(fair, act_clear(w, s, t, e, fair, runs_act(w.status(t), allowed), clear))
                case Parks(t):
                    match allowed:
                        case Both(Both(stop, other), Both(known, can)):
                            return goes(w, t, park(w, t), s, moved_section(
                                w, t, park(w, t), Asleep(w.epoch), Refl(), Refl(), Refl(), sleeper_quiet(w.epoch, w.status(t), can)
                            ), fair, park_fair(w, t, fair, stop, other, known, can), clear)
                case Wakes(t):
                    match allowed:
                        case Both(stop, Both(known, can)):
                            return goes(w, t, wake(w, t), s, moved_section(
                                w, t, wake(w, t), Running(), Refl(), Refl(), Refl(), waker_quiet(w.status(t), can)
                            ), fair, wake_fair(w, t, fair, stop, known, can), clear)
                case Begins(t):
                    match allowed:
                        case Both(stop, Both(known, runs)):
                            return goes(w, t, begin(w, t), s, begin_section(w, t, stop), fair, begin_fair(w, t, fair, stop, known, runs), clear)
                case Admits():
                    match allowed:
                        case Both(stop, Both(waiting, enough)):
                            return goes(
                                w, w.owner, admit(w, w.owner), s, admit_section(w, waiting), fair, admit_fair(w, fair, stop, waiting, enough), clear
                            )
                case Deepens():
                    return goes(w, w.owner, deepen(w), s, still(
                        w, w.owner, deepen(w), lambda _: lambda _: Refl(), Refl(), Refl()
                    ), fair, deepen_fair(w, fair), clear)
                case Lessens():
                    return goes(w, w.owner, lessen(w), s, still(
                        w, w.owner, lessen(w), lambda _: lambda _: Refl(), Refl(), Refl()
                    ), fair, lessen_fair(w, fair), clear)
                case Resumes():
                    return goes(w, w.owner, resume(w), s, resume_section(w), fair, resume_fair(
                        w, fair, sym(status_quiet(w.status(w.owner), Running(), allowed, Refl()))
                    ), clear)
                case StepsOut(t):
                    match allowed:
                        case Both(known, runs):
                            return goes(w, t, step_out(w, t), s, moved_section(
                                w, t, step_out(w, t), Outside(), Refl(), Refl(), Refl(), status_quiet(w.status(t), Running(), runs, Refl())
                            ), fair, step_out_fair(w, t, fair, known, runs), clear)
                case ComesBack(t):
                    match allowed:
                        case Both(known, Both(out, may)):
                            return goes(w, t, come_back(w, t), s, moved_section(
                                w, t, come_back(w, t), Running(), Refl(), Refl(), Refl(), status_quiet(w.status(t), Outside(), out, Refl())
                            ), fair, come_back_fair(w, t, fair, known, out, may), clear)
                case Joins():
                    return goes(w, w.next, join(w), s, loose(
                        w, w.next, join(w), lambda u: lambda no: set_there(w.status, w.next, Running(), u, no),
                        no_hold(w.stop, not waits(moved(w, w.next, Running())(w.owner)), allowed), no_hold(w.stop, not waits(w.status(w.owner)), allowed),
                    ), fair, join_fair(w, fair, allowed), clear)
                case Parts(t):
                    match allowed:
                        case Both(known, runs):
                            return goes(w, t, part(w, t), s, moved_section(
                                w, t, part(w, t), Away(), Refl(), Refl(), Refl(), status_quiet(w.status(t), Running(), runs, Refl())
                            ), fair, part_fair(w, t, fair, known, runs), clear)
                case Forks():
                    match allowed:
                        case Both(stop, runs):
                            return Both(fork_fair(w, fair, stop), fork_clear(w, s, runs_held(w.stop, w.status(w.owner), stop, runs), clear))


def run_good(w: World, s: Sight, v: World, z: Sight, run: Run[w, s, v, z], good: And[Fair[w], Clear[w, s]]) -> And[Fair[v], Clear[v, z]]:
    match run:
        case Stop():
            return good
        case Then(move, allowed, rest):
            return run_good(perform(w, move), learn(w, s, move), v, z, rest, step_good(w, s, move, allowed, good))


def always(v: World, z: Sight, run: Run[nobody(), unseen(), v, z]) -> And[Fair[v], Clear[v, z]]:
    """The counts are right and every write is known where it has to be, in every state of every run."""
    return run_good(nobody(), unseen(), v, z, run, Both(start_fair(), start_clear()))


def nobody_else(v: World, z: Sight, run: Run[nobody(), unseen(), v, z], h: Eq[held(v), True], t: Nat, no: Eq[t == v.owner, False]) -> Eq[
    acts(v.status(t)), False
]:
    """While a thread holds the world, no other thread runs."""
    match always(v, z, run):
        case Both(fair, _):
            return rests_of(v, fair, h, t, no)


def collector_sees(v: World, z: Sight, run: Run[nobody(), unseen(), v, z], h: Eq[held(v), True], t: Nat, e: Nat, made: Eq[
    z.by(t)(e), True
]) -> Eq[z.knows(v.owner)(e), True]:
    """The thread that holds the world has seen every write that any thread made while the world ran."""
    match always(v, z, run):
        case Both(_, Clears(_, _, sees, _, _, _)):
            return sees(h)(t)(e)(made)


def others_see(v: World, z: Sight, run: Run[nobody(), unseen(), v, z], h: Eq[held(v), False], t: Nat, e: Nat, runs: Eq[
    acts(v.status(t)), True
], made: Eq[z.inside(e), True]) -> Eq[z.knows(t)(e), True]:
    """A thread that runs has seen every write that was made while the world was held."""
    match always(v, z, run):
        case Both(_, Clears(_, _, _, _, _, told)):
            return told(h)(t)(e)(runs)(made)


def one_more_next(n: Nat) -> Eq[1 <= suc(n), True]:
    return linear()


def next_some(w: World, m: Move, first: Eq[1 <= w.next, True]) -> Eq[1 <= perform(w, m).next, True]:
    match m:
        case Joins():
            return one_more_next(w.next)
        case Reads(_):
            return first
        case Writes(_, _):
            return first
        case Parks(_):
            return first
        case Wakes(_):
            return first
        case Begins(_):
            return first
        case Admits():
            return first
        case Deepens():
            return first
        case Lessens():
            return first
        case Resumes():
            return first
        case StepsOut(_):
            return first
        case ComesBack(_):
            return first
        case Parts(_):
            return first
        case Forks():
            return first


def numbered(w: World, s: Sight, v: World, z: Sight, run: Run[w, s, v, z], first: Eq[1 <= w.next, True]) -> Eq[1 <= v.next, True]:
    """No thread has the number 0, which stands for a thread that is not registered."""
    match run:
        case Stop():
            return first
        case Then(move, allowed, rest):
            return numbered(perform(w, move), learn(w, s, move), v, z, rest, next_some(w, move, first))
