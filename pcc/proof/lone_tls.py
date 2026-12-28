"""The address that the runtime kept for a thread-local variable is the asking thread's own.

On macOS the resolver of a thread-local variable costs a call. A lookup keeps
its answer in an ordinary word while ``pcc_counts_alone`` is 1, and the next
one takes the address from there. The word is shared, and each thread has a
variable of its own, so an address of another thread there would be wrong.

It cannot be. The word says 1 only while nobody has said that another thread
may come (``counts_word.py``), a thread says so before it starts another, and
it is then not inside a lookup. ``finds_its_own``: in every run, the answer of
a lookup is the address of the thread that asks, whether it is kept or not.
``writes_after_seeing``: a lookup keeps an address only when its last read of
the word was 1, as the move ``Keep`` says.

``lone_tls_source.py`` has the lookup, translated from the blocks that
pcc/ir/optimization/lone_tls_address.py puts into the runtime, and
``as_modelled`` checks the places where the words are written.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_refinement import look
from pcc.proof.counts_word_source import nobody_else_writes, off_before_a_thread, published
from pcc.proof.darwin_threads_source import main_says_one_before_all, runtime_start_says_more_first
from pcc.proof.lone_tls_source import answer, writes, written
from pcc.proof.orders import at_nat, not_both, off_nat
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, linear, suc
from pcc.proof.sole_thread import only_one, right_of_both, same_answer
from pcc.proof.world_stop import setting


class Process(Data):
    pass


@dataclass(frozen=True)
class State(Process):
    threads: Nat
    one: Bool
    """Nobody has said that another thread may come."""
    word: Bool
    """``pcc_counts_alone`` is 1."""
    saw: Fn[Nat, Bool]
    """The thread is inside a lookup, and its last read of the word was 1."""
    known: Nat
    """The kept address, or 0."""


def own(t: Nat) -> Nat:
    """The address of a thread's variable: never null, and another one for each thread."""
    return suc(t)


class Move(Data):
    pass


@dataclass(frozen=True)
class Ask(Move):
    """A lookup reads the word."""
    thread: Nat


@dataclass(frozen=True)
class Keep(Move):
    """A lookup writes the address that the resolver gave."""
    thread: Nat


@dataclass(frozen=True)
class Done(Move):
    """A lookup ends."""
    thread: Nat


@dataclass(frozen=True)
class Publish(Move):
    """A setting has its value, and the word follows."""
    counted: Bool
    quiet: Bool
    unchecked: Bool


@dataclass(frozen=True)
class Leave(Move):
    """A thread writes the words before it starts another, or lets foreign code run."""
    thread: Nat


@dataclass(frozen=True)
class Start(Move):
    """A thread that runs code of pcc comes to be."""


def Allowed(s: Process, m: Move) -> Type:
    match m:
        case Ask(t):
            return Eq[t < s.threads, True]
        case Keep(t):
            return Eq[s.saw(t), True]
        case Done(_):
            return Eq[True, True]
        case Publish(_, _, _):
            return Eq[True, True]
        case Leave(t):
            return And[Eq[t < s.threads, True], Eq[s.saw(t), False]]
        case Start():
            return Eq[s.one, False]


def after(s: Process, m: Move) -> Process:
    match m:
        case Ask(t):
            return State(s.threads, s.one, s.word, setting(s.saw, t, s.word), s.known)
        case Keep(t):
            return State(s.threads, s.one, s.word, s.saw, written(own(t)))
        case Done(t):
            return State(s.threads, s.one, s.word, setting(s.saw, t, False), s.known)
        case Publish(counted, quiet, unchecked):
            return State(s.threads, s.one, published(s.one, counted, quiet, unchecked), s.saw, s.known)
        case Leave(_):
            return State(s.threads, False, False, s.saw, s.known)
        case Start():
            return State(suc(s.threads), s.one, s.word, s.saw, s.known)


class Good[s: Process](Data):
    pass


@dataclass(frozen=True)
class Kept[s: Process](Good[s]):
    single: Fn[Eq[s.one, True], Eq[s.threads, 1]]
    means: Fn[Eq[s.word, True], Eq[s.one, True]]
    here: Pi[Nat, lambda t: Fn[Eq[s.saw(t), True], And[Eq[s.one, True], Eq[t < s.threads, True]]]]
    first: Fn[Eq[s.one, True], Eq[s.known < 2, True]]
    """The kept address is that of the first thread, the only one."""


def in_range(n: Nat, t: Nat, u: Nat, e: Eq[u, t], known: Eq[t < n, True]) -> Eq[u < n, True]:
    return linear(e, known)


def nat_same(u: Nat, t: Nat, e: Eq[u == t, True]) -> Eq[u, t]:
    return linear(e)


def ask_here(s: Process, t: Nat, u: Nat, inside: Eq[t < s.threads, True], good: Good[s], saw: Eq[setting(s.saw, t, s.word)(u), True]) -> And[
    Eq[s.one, True], Eq[u < s.threads, True]
]:
    match good:
        case Kept(_, means, here, _):
            match look(u == t):
                case Inl(e):
                    return Both(means(trans(sym(at_nat(s.saw, t, s.word, u, e)), saw)), in_range(s.threads, t, u, nat_same(u, t, e), inside))
                case Inr(e):
                    return here(u)(trans(sym(off_nat(s.saw, t, s.word, u, e)), saw))


def after_ask(s: Process, t: Nat, inside: Eq[t < s.threads, True], good: Good[s]) -> Good[after(s, Ask(t))]:
    match good:
        case Kept(single, means, _, first):
            return Kept(single, means, lambda u: lambda saw: ask_here(s, t, u, inside, good, saw), first)


def the_first(n: Nat, t: Nat, one: Eq[n, 1], inside: Eq[t < n, True]) -> Eq[written(own(t)) < 2, True]:
    return linear(one, inside)


def after_keep(s: Process, t: Nat, saw: Eq[s.saw(t), True], good: Good[s]) -> Good[after(s, Keep(t))]:
    match good:
        case Kept(single, means, here, _):
            return Kept(single, means, here, lambda one: the_first(s.threads, t, single(one), right_of_both(here(t)(saw))))


def still_saw(s: Process, t: Nat, u: Nat, saw: Eq[setting(s.saw, t, False)(u), True]) -> Eq[s.saw(u), True]:
    match look(u == t):
        case Inl(e):
            return not_both(setting(s.saw, t, False)(u), saw, at_nat(s.saw, t, False, u, e))
        case Inr(e):
            return trans(sym(off_nat(s.saw, t, False, u, e)), saw)


def after_done(s: Process, t: Nat, good: Good[s]) -> Good[after(s, Done(t))]:
    match good:
        case Kept(single, means, here, first):
            return Kept(single, means, lambda u: lambda saw: here(u)(still_saw(s, t, u, saw)), first)


def published_means(one: Bool, counted: Bool, quiet: Bool, unchecked: Bool, yes: Eq[published(one, counted, quiet, unchecked), True]) -> Eq[one, True]:
    match one:
        case True:
            return Refl()
        case False:
            return not_both(False, yes, Refl())


def after_publish(s: Process, counted: Bool, quiet: Bool, unchecked: Bool, good: Good[s]) -> Good[after(s, Publish(counted, quiet, unchecked))]:
    match good:
        case Kept(single, _, here, first):
            return Kept(single, lambda yes: published_means(s.one, counted, quiet, unchecked, yes), here, first)


def nobody_saw[A: Type](s: Process, t: Nat, u: Nat, inside: Eq[t < s.threads, True], out: Eq[s.saw(t), False], good: Good[s], saw: Eq[
    s.saw(u), True
]) -> A:
    """The thread that says so is the only one, and it is between two lookups."""
    match good:
        case Kept(single, _, here, _):
            match here(u)(saw):
                case Both(one, known):
                    return not_both(s.saw(t), same_answer(s.saw, t, u, only_one(s.threads, t, u, single(one), inside, known), True, saw), out)


def after_leave(s: Process, t: Nat, inside: Eq[t < s.threads, True], out: Eq[s.saw(t), False], good: Good[s]) -> Good[after(s, Leave(t))]:
    return Kept(
        lambda yes: not_both(False, yes, Refl()), lambda yes: not_both(False, yes, Refl()),
        lambda u: lambda saw: nobody_saw(s, t, u, inside, out, good, saw), lambda yes: not_both(False, yes, Refl()),
    )


def nobody_asks(s: Process, u: Nat, more: Eq[s.one, False], p: And[Eq[s.one, True], Eq[u < s.threads, True]]) -> And[
    Eq[s.one, True], Eq[u < suc(s.threads), True]
]:
    match p:
        case Both(yes, _):
            return not_both(s.one, yes, more)


def after_start(s: Process, more: Eq[s.one, False], good: Good[s]) -> Good[after(s, Start())]:
    match good:
        case Kept(_, means, here, _):
            return Kept(
                lambda yes: not_both(s.one, yes, more), means, lambda u: lambda saw: nobody_asks(s, u, more, here(u)(saw)),
                lambda yes: not_both(s.one, yes, more),
            )


def step(s: Process, m: Move, allowed: Allowed(s, m), good: Good[s]) -> Good[after(s, m)]:
    match m, allowed:
        case (Ask(t), inside):
            return after_ask(s, t, inside, good)
        case (Keep(t), saw):
            return after_keep(s, t, saw, good)
        case (Done(t), _):
            return after_done(s, t, good)
        case (Publish(counted, quiet, unchecked), _):
            return after_publish(s, counted, quiet, unchecked, good)
        case (Leave(t), Both(inside, out)):
            return after_leave(s, t, inside, out, good)
        case (Start(), more):
            return after_start(s, more, good)


class Run[s: Process, v: Process](Data):
    pass


@dataclass(frozen=True)
class Stop[s: Process](Run[s, s]):
    pass


@dataclass(frozen=True)
class Then[s: Process, v: Process](Run[s, v]):
    move: Move
    allowed: Allowed(s, move)
    rest: Run[after(s, move), v]


def run_good(s: Process, v: Process, run: Run[s, v], good: Good[s]) -> Good[v]:
    match run:
        case Stop():
            return good
        case Then(move, allowed, rest):
            return run_good(after(s, move), v, rest, step(s, move, allowed, good))


def begun() -> Process:
    """``main`` says that it is alone. Until then the word was 0, so no lookup kept an address."""
    return State(1, True, False, lambda _: False, 0)


def begun_good() -> Good[begun()]:
    return Kept(lambda _: Refl(), lambda no: not_both(False, no, Refl()), lambda _: lambda no: not_both(False, no, Refl()), lambda _: Refl())


def kept_is_own(known: Nat, t: Nat, first: Eq[known < 2, True], alone: Eq[t, 0]) -> Eq[own(t) if known == 0 else known, own(t)]:
    match known:
        case 0:
            return Refl()
        case _:
            return linear(first, alone)


def answer_is_own(saw: Bool, again: Bool, known: Nat, t: Nat, if_seen: Fn[Eq[saw, True], Eq[own(t) if known == 0 else known, own(t)]]) -> Eq[
    answer(saw, again, known, own(t)), own(t)
]:
    match saw:
        case True:
            return if_seen(Refl())
        case False:
            return Refl()


def the_only_one(n: Nat, t: Nat, one: Eq[n, 1], inside: Eq[t < n, True]) -> Eq[t, 0]:
    return linear(one, inside)


def seen_is_own(v: Process, t: Nat, good: Good[v], saw: Eq[v.saw(t), True]) -> Eq[own(t) if v.known == 0 else v.known, own(t)]:
    match good:
        case Kept(single, _, here, first):
            match here(t)(saw):
                case Both(one, inside):
                    return kept_is_own(v.known, t, first(one), the_only_one(v.threads, t, single(one), inside))


def finds_its_own(v: Process, run: Run[begun(), v], t: Nat, again: Bool) -> Eq[answer(v.saw(t), again, v.known, own(t)), own(t)]:
    """In every run, a lookup gives a thread the address of its own variable."""
    return answer_is_own(v.saw(t), again, v.known, t, lambda saw: seen_is_own(v, t, run_good(begun(), v, run, begun_good()), saw))


def writes_after_seeing(word: Bool, again: Bool, known: Nat, does: Eq[writes(word, again, known), True]) -> Eq[again, True]:
    match word, known:
        case (False, _):
            return does
        case (True, 0):
            return does
        case (True, _):
            return not_both(False, does, Refl())


def as_modelled() -> And[
    And[Eq[off_before_a_thread(), True], Eq[nobody_else_writes(), True]],
    And[Eq[main_says_one_before_all(), True], Eq[runtime_start_says_more_first(), True]],
]:
    """The words are written where the moves say."""
    return Both(Both(Refl(), Refl()), Both(Refl(), Refl()))
