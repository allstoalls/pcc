"""A thread that is alone reads and counts a field without its owner's lock.

A reader of a field takes the lock of the field's owner, loads the value and
counts one more reference, because a writer in another thread can drop the
last reference between the two. ``pcc_gc_retain_alone`` counts without the
lock when ``pcc_sole_thread`` says that the process has one thread.

``one_thread_until_then``: if a thread reads that word, the process had one
thread at every moment before, also when the value was loaded. From then on
only that thread could start another, and the few loads and the store of the
count start none (``nobody_else``). So the load and the count are one step.

``same_count``: for the objects that ``pcc_gc_retain_alone`` answers, it counts
exactly when the reader under the lock does. ``lone_reader_source.py`` has both
functions as the runtime has them. An object that it does not answer goes to
the lock, and nothing was counted for it (``no_answer_no_count``).
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.lone_reader_source import alone, not_admitted, prepared, refused, unknown_task
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Or, Refl, absurd
from pcc.proof.runtime import Bool, Nat, Type, linear
from pcc.proof.sole_thread import Good, Kept, Leave, Load, Move, Process, Run, Start, Stop, Store, Swap, Test, Then, after, entered, run_good


# -- one thread, and no other step between -------------------------------------

def not_yet_left(s: Process, m: Move, yes: Eq[after(s, m).alone, True]) -> Eq[s.alone, True]:
    match m:
        case Leave(_):
            return not_both(False, yes, Refl())
        case Test(_):
            return yes
        case Load(_):
            return yes
        case Store(_, _):
            return yes
        case Swap(_, _):
            return yes
        case Start():
            return yes


def said_one_before(s: Process, v: Process, run: Run[s, v], yes: Eq[v.alone, True]) -> Eq[s.alone, True]:
    match run:
        case Stop():
            return yes
        case Then(move, _, rest):
            return not_yet_left(s, move, said_one_before(after(s, move), v, rest, yes))


def from_entry(cell: Nat, s: Process, run: Run[entered(cell), s]) -> Good[s]:
    return run_good(entered(cell), s, run, Kept(
        lambda _: Refl(), lambda _: lambda no: not_both(False, no, Refl()), lambda _: lambda no: not_both(False, no, Refl()),
        lambda _: lambda no: lambda _: not_both(False, no, Refl()),
    ))


def one_thread_until_then(cell: Nat, s: Process, v: Process, before: Run[entered(cell), s], run: Run[s, v], yes: Eq[v.alone, True]) -> Eq[
    s.threads, 1
]:
    """The word says one thread at ``v``: there was one at every earlier ``s``."""
    match from_entry(cell, s, before):
        case Kept(single, _, _, _):
            return single(said_one_before(s, v, run, yes))


def only_this(n: Nat, t: Nat, u: Nat, one: Eq[n, 1], mine: Eq[t < n, True], other: Eq[u < n, True]) -> Eq[u, t]:
    return linear(one, mine, other)


def nobody_else(cell: Nat, v: Process, run: Run[entered(cell), v], t: Nat, u: Nat, runs: Eq[v.plain(t), True], exists: Eq[
    u < v.threads, True
]) -> Eq[u, t]:
    """While a thread is in such a stretch every thread is that thread."""
    match from_entry(cell, v, run):
        case Kept(single, here, _, _):
            match here(t)(runs):
                case Both(yes, mine):
                    return only_this(v.threads, t, u, single(yes), mine, exists)


# -- the same count ------------------------------------------------------------

def first(p: And[Bool, Bool]) -> Bool:
    match p:
        case Both(a, _):
            return a


def second(p: And[Bool, Bool]) -> Bool:
    match p:
        case Both(_, b):
            return b


def neither(a: Bool, b: Bool, p: Eq[a, False], q: Eq[b, False]) -> Eq[a or b, False]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def not_first(a: Bool, b: Bool, p: Eq[a, False]) -> Eq[a and b, False]:
    match p:
        case Refl():
            return Refl()


def not_second(a: Bool, b: Bool, q: Eq[b, False]) -> Eq[a and b, False]:
    match q:
        case Refl():
            if a:
                return Refl()
            return Refl()


def turned(b: Bool, yes: Eq[b, True]) -> Eq[not b, False]:
    match yes:
        case Refl():
            return Refl()


def negated(b: Bool, no: Eq[b, False]) -> Eq[not b, True]:
    match no:
        case Refl():
            return Refl()


def may_be_refused(tag: Nat, foreign: Bool, low: Eq[tag < 0, False], gap: Eq[(35 < tag) and (tag < 100), False], high: Eq[
    tag < 65536, True
]) -> Eq[refused(tag, foreign), False]:
    return neither(
        (tag < 0) or ((35 < tag) and (tag < 100)), (not (tag < 65536)) and foreign,
        neither(tag < 0, (35 < tag) and (tag < 100), low, gap), not_first(not (tag < 65536), foreign, turned(tag < 65536, high)),
    )


def differs(tag: Nat, n: Nat, apart: Or[Eq[tag < n, True], Eq[n < tag, True]]) -> Eq[tag == n, False]:
    match look(tag == n):
        case Inl(e):
            match apart:
                case Inl(less):
                    return absurd(linear(nat_eq_true(tag, n, e), less))
                case Inr(more):
                    return absurd(linear(nat_eq_true(tag, n, e), more))
        case Inr(e):
            return e


def no_task(tag: Nat, untracked: Bool, unknown: Bool, a: Eq[tag == 29, False], b: Eq[tag == 30, False], c: Eq[
    tag == 31, False
]) -> Eq[unknown_task(tag, untracked, unknown), False]:
    return not_first(
        ((tag == 29) or (tag == 30) or (tag == 31)) and untracked, unknown,
        not_first((tag == 29) or (tag == 30) or (tag == 31), untracked, neither(
            (tag == 29) or (tag == 30), tag == 31, neither(tag == 29, tag == 30, a, b), c
        )),
    )


def counted_there(tag: Nat, foreign: Bool, untracked: Bool, unknown: Bool) -> Type:
    """The reader under the lock neither refuses the tag nor asks for the task object."""
    return And[Eq[refused(tag, foreign), False], Eq[unknown_task(tag, untracked, unknown), False]]


def built_in(tag: Nat, foreign: Bool, untracked: Bool, unknown: Bool, small: Eq[tag < 29, True]) -> counted_there(tag, foreign, untracked, unknown):
    return Both(
        may_be_refused(tag, foreign, Refl(), not_first(35 < tag, tag < 100, linear(small)), linear(small)),
        no_task(tag, untracked, unknown, differs(tag, 29, Inl(small)), differs(tag, 30, Inl(linear(small))), differs(tag, 31, Inl(linear(small)))),
    )


def handle(tag: Nat, foreign: Bool, untracked: Bool, unknown: Bool, e: Eq[tag, 32]) -> counted_there(tag, foreign, untracked, unknown):
    return Both(
        may_be_refused(tag, foreign, Refl(), not_first(35 < tag, tag < 100, linear(e)), linear(e)),
        no_task(tag, untracked, unknown, differs(tag, 29, Inr(linear(e))), differs(tag, 30, Inr(linear(e))), differs(tag, 31, Inr(linear(e)))),
    )


def of_a_class(tag: Nat, foreign: Bool, untracked: Bool, unknown: Bool, big: Eq[tag < 100, False], high: Eq[tag < 65536, True]) -> counted_there(
    tag, foreign, untracked, unknown
):
    return Both(
        may_be_refused(tag, foreign, Refl(), not_second(35 < tag, tag < 100, big), high),
        no_task(tag, untracked, unknown, differs(tag, 29, Inr(linear(big))), differs(tag, 30, Inr(linear(big))), differs(tag, 31, Inr(linear(big)))),
    )


def refuses(z: Bool, a: Bool, b: Bool, c: Bool, d: Bool, p: Eq[a, False], q: Eq[b, False], r: Eq[(not c) and d, False]) -> Eq[
    not (((not z) and a) or b or ((not c) and d)), True
]:
    match p, q:
        case (Refl(), Refl()):
            if z:
                return negated((not c) and d, r)
            return negated((not c) and d, r)


def admitted(tag: Nat, foreign: Bool, untracked: Bool, unknown: Bool, yes: Eq[not_admitted(tag), False]) -> counted_there(
    tag, foreign, untracked, unknown
):
    match look(tag < 29):
        case Inl(small):
            return built_in(tag, foreign, untracked, unknown, small)
        case Inr(past):
            match look(tag == 32):
                case Inl(e):
                    return handle(tag, foreign, untracked, unknown, nat_eq_true(tag, 32, e))
                case Inr(other):
                    match look(tag < 100), look(tag < 65536):
                        case (Inr(big), Inl(high)):
                            return of_a_class(tag, foreign, untracked, unknown, big, high)
                        case (Inl(low), _):
                            return not_both(not_admitted(tag), refuses(
                                tag < 0, tag < 29, tag == 32, tag < 100, tag < 65536, past, other, not_first(not (tag < 100), tag < 65536, turned(tag < 100, low))
                            ), yes)
                        case (_, Inr(beyond)):
                            return not_both(not_admitted(tag), refuses(
                                tag < 0, tag < 29, tag == 32, tag < 100, tag < 65536, past, other, not_second(not (tag < 100), tag < 65536, beyond)
                            ), yes)


def counts_alike(no: Bool, r: Bool, k: Bool, immortal: Bool, freed: Bool, n: Eq[no, False], p: Eq[r, False], q: Eq[k, False]) -> Eq[
    second(Both(False, False) if r else Both(False, False) if k else Both(False, False) if immortal else Both(False, False) if freed else Both(False, True)),
    second(Both(False, False) if no else Both(True, False) if immortal else Both(False, False) if freed else Both(True, True)),
]:
    match n, p, q:
        case (Refl(), Refl(), Refl()):
            if immortal:
                return Refl()
            if freed:
                return Refl()
            return Refl()


def silent(no: Bool, immortal: Bool, freed: Bool, n: Eq[no, True]) -> Eq[
    first(Both(False, False) if no else Both(True, False) if immortal else Both(False, False) if freed else Both(True, True)), False
]:
    match n:
        case Refl():
            return Refl()


def uncounted(no: Bool, immortal: Bool, freed: Bool, e: Eq[
    first(Both(False, False) if no else Both(True, False) if immortal else Both(False, False) if freed else Both(True, True)), False
]) -> Eq[second(Both(False, False) if no else Both(True, False) if immortal else Both(False, False) if freed else Both(True, True)), False]:
    if no:
        return Refl()
    if immortal:
        return Refl()
    if freed:
        return Refl()
    return not_both(True, Refl(), e)


def same_count(tag: Nat, immortal: Bool, freed: Bool, foreign: Bool, untracked: Bool, unknown: Bool, answers: Eq[
    first(alone(tag, immortal, freed, foreign, untracked, unknown)), True
]) -> Eq[second(prepared(tag, immortal, freed, foreign, untracked, unknown)), second(alone(tag, immortal, freed, foreign, untracked, unknown))]:
    """Where the reader without the lock answers, both count one reference, or neither does."""
    match look(not_admitted(tag)):
        case Inl(no):
            return not_both(first(alone(tag, immortal, freed, foreign, untracked, unknown)), answers, silent(not_admitted(tag), immortal, freed, no))
        case Inr(yes):
            match admitted(tag, foreign, untracked, unknown, yes):
                case Both(p, q):
                    return counts_alike(
                        not_admitted(tag), refused(tag, foreign), unknown_task(tag, untracked, unknown), immortal, freed, yes, p, q
                    )


def no_answer_no_count(tag: Nat, immortal: Bool, freed: Bool, foreign: Bool, untracked: Bool, unknown: Bool, unanswered: Eq[
    first(alone(tag, immortal, freed, foreign, untracked, unknown)), False
]) -> Eq[second(alone(tag, immortal, freed, foreign, untracked, unknown)), False]:
    """An object that goes on to the lock has not been counted yet."""
    return uncounted(not_admitted(tag), immortal, freed, unanswered)
