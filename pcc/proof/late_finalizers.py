"""Finite late-finalizer selection; all remaining pending graph roots retained."""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true, nat_eq_refl, band_right, monus_back
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.late_finalizers_source import search, retry_allowed, retry_count, fallback_next, retain_scan
from pcc.proof.lock_handoff_source import table_level
from pcc.proof.table_callback_handoff_source import unlock_steps, lock_steps, world_release_steps, world_stop_steps
from pcc.proof.table_callback_handoff import releases_every_level, world_releases_every_level, callback_restores_depth, world_restores_depth
from pcc.proof.deferred_drop_scope_source import Event, Close, Open, RunUser, Disposal, Drain, allowed, next_scope
from pcc.proof.deferred_drop_scope import allowed_run
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, linear, rewrite


def search_bounds(p: Fn[Nat,Bool],start: Nat,left: Nat) -> And[
        Eq[start<=search(p,start,left),True],Eq[search(p,start,left)<=start+left,True]]:
    match left:
        case 0:
            return Both(linear(),linear())
        case _:
            match look(p(start)):
                case Inl(yes):
                    return rewrite(yes,Both(linear(),linear()))
                case Inr(no):
                    r=search_bounds(p,start+1,left-1)
                    return rewrite(no,Both(linear(r.left),linear(r.right)))


def selected_is_pending(p: Fn[Nat,Bool],start: Nat,left: Nat,
        inside: Eq[search(p,start,left)<start+left,True]) -> Eq[p(search(p,start,left)),True]:
    match left:
        case 0:
            return absurd(linear(inside))
        case _:
            match look(p(start)):
                case Inl(yes):
                    return rewrite(yes,yes)
                case Inr(no):
                    rest: Eq[search(p,start+1,left-1)<start+left,True] = trans(sym(cong(lambda b: (start if b else search(p,start+1,left-1))<start+left,no)),inside)
                    return rewrite(no,selected_is_pending(p,start+1,left-1,linear(rest)))


def skipped_not_pending(p: Fn[Nat,Bool],start: Nat,left: Nat,q: Nat,
        low: Eq[start<=q,True],high: Eq[q<search(p,start,left),True]) -> Eq[p(q),False]:
    match left:
        case 0:
            return absurd(linear(low,high))
        case _:
            match look(p(start)):
                case Inl(yes):
                    short: Eq[q<start,True] = trans(sym(cong(lambda b: q<(start if b else search(p,start+1,left-1)),yes)),high)
                    return absurd(linear(low,short))
                case Inr(no):
                    match look(q==start):
                        case Inl(same):
                            return rewrite(nat_eq_true(q,start,same),no)
                        case Inr(other):
                            match look(q<start+1):
                                case Inl(short):
                                    same_index: Eq[q,start] = linear(low,short)
                                    return absurd(true_is_false(q==start,trans(cong(lambda x:x==start,same_index),nat_eq_refl(start)),other))
                                case Inr(long):
                                    later: Eq[start+1<=q,True] = linear(long)
                                    before: Eq[q<search(p,start+1,left-1),True] = trans(sym(cong(lambda b:q<(start if b else search(p,start+1,left-1)),no)),high)
                                    return skipped_not_pending(p,start+1,left-1,q,later,before)


def retry_stays_bounded(index: Nat,count: Nat,attempts: Nat,
        bound: Eq[attempts<=count,True]) -> Eq[retry_count(index,count,attempts)<=count,True]:
    match look(retry_allowed(index,count,attempts)):
        case Inl(yes):
            return rewrite(yes,linear(band_right(index<count,attempts<count,yes)))
        case Inr(no):
            return rewrite(no,bound)


def retry_fuel_decreases(index: Nat,count: Nat,attempts: Nat,
        admitted: Eq[retry_allowed(index,count,attempts),True]) -> Eq[
        monus(count,retry_count(index,count,attempts))+1,monus(count,attempts)]:
    room=band_right(index<count,attempts<count,admitted)
    return rewrite(admitted,linear(monus_back(count,attempts,linear(room)),
        monus_back(count,attempts+1,linear(room))))


def fallback_advances(index: Nat,count: Nat,inside: Eq[index<count,True]) -> And[
        Eq[index<fallback_next(index),True],Eq[fallback_next(index)<=count,True]]:
    return Both(linear(),linear(inside))


def callback_open(table: Nat,world: Nat) -> And[
        Eq[unlock_steps(table,table),0],And[Eq[world_release_steps(world,world),0],
        Eq[allowed(next_scope(True,Close()),RunUser()),True]]]:
    return Both(releases_every_level(table),Both(world_releases_every_level(world),Refl()))


def callback_restored(table: Nat,world: Nat) -> And[
        Eq[lock_steps(table,unlock_steps(table,table)),table],
        And[Eq[world_stop_steps(world,world_release_steps(world,world)),world],
        Eq[next_scope(next_scope(True,Close()),Open()),True]]]:
    return Both(callback_restores_depth(table),Both(world_restores_depth(world),Refl()))



def Mark() -> Type:
    return Fn[Fn[Nat,Bool],Nat,Nat,Bool]


def KeepsClear(mark: Mark()) -> Type:
    return Pi[Fn[Nat,Bool],lambda p: Pi[Nat,lambda i: Pi[Nat,lambda q:
        Fn[Eq[p(q),False],Eq[mark(p)(i)(q),False]]]]]


def ClearsTarget(mark: Mark()) -> Type:
    return Pi[Fn[Nat,Bool],lambda p: Pi[Nat,lambda i:
        Eq[mark(p)(i)(i),False]]]


def scan_keeps_clear(p: Fn[Nat,Bool],mark: Mark(),start: Nat,left: Nat,q: Nat,
        keep: KeepsClear(mark),before: Eq[p(q),False]) -> Eq[retain_scan(p,mark,start,left)(q),False]:
    match left:
        case 0:
            return before
        case _:
            match look(p(start)):
                case Inl(yes):
                    return rewrite(yes,scan_keeps_clear(mark(p)(start),mark,start+1,left-1,q,keep,
                        keep(p)(start)(q)(before)))
                case Inr(no):
                    return rewrite(no,scan_keeps_clear(p,mark,start+1,left-1,q,keep,before))


def scan_clears_all(p: Fn[Nat,Bool],mark: Mark(),start: Nat,left: Nat,q: Nat,
        keep: KeepsClear(mark),clears: ClearsTarget(mark),
        low: Eq[start<=q,True],high: Eq[q<start+left,True]) -> Eq[retain_scan(p,mark,start,left)(q),False]:
    match left:
        case 0:
            return absurd(linear(low,high))
        case _:
            match look(q<start+1):
                case Inl(first):
                    same_index: Eq[q,start] = linear(low,first)
                    match look(p(start)):
                        case Inl(yes):
                            here: Eq[mark(p)(start)(q),False] = rewrite(same_index,clears(p)(start))
                            return rewrite(yes,scan_keeps_clear(mark(p)(start),mark,start+1,left-1,q,keep,here))
                        case Inr(no):
                            here: Eq[p(q),False] = rewrite(same_index,no)
                            return rewrite(no,scan_keeps_clear(p,mark,start+1,left-1,q,keep,here))
                case Inr(later):
                    match look(p(start)):
                        case Inl(yes):
                            return rewrite(yes,scan_clears_all(mark(p)(start),mark,start+1,left-1,q,keep,clears,linear(later),linear(high)))
                        case Inr(no):
                            return rewrite(no,scan_clears_all(p,mark,start+1,left-1,q,keep,clears,linear(later),linear(high)))


def source_retains_pending_after_budget(p: Fn[Nat,Bool],mark: Mark(),count: Nat,q: Nat,
        keep: KeepsClear(mark),clears: ClearsTarget(mark),inside: Eq[q<count,True]) -> Eq[
        retain_scan(p,mark,0,count)(q),False]:
    return scan_clears_all(p,mark,0,count,q,keep,clears,linear(),linear(inside))


def repeat_then_close(retries: Nat) -> list[Event]:
    match retries:
        case 0:
            return [Disposal(),Close(),Drain()]
        case _:
            return [Close(),RunUser(),Open(),*repeat_then_close(retries-1)]


def every_late_window_closes_and_restores_scope(retries: Nat) -> Eq[
        allowed_run(True,repeat_then_close(retries)),True]:
    match retries:
        case 0:
            return Refl()
        case _:
            return every_late_window_closes_and_restores_scope(retries-1)


# The existing mark traversal supplies monotone marks and closure of
# its enlarged graph. This lifts the exact recheck's safety invariant
# through the conservative mark-only fallback.
from pcc.proof.collection import Edge, Member, Ref, reclaimed
from pcc.proof.collector_safety import Marked, Marks, disposal_is_safe
from pcc.proof.heap_safety import Sound, State, retire
from pcc.proof.prelude import List


def retained_marks_still_cover_verdict(batch: Fn[Nat,Bool],edges: List[Edge],
        counts: Fn[Nat,Nat],held: Fn[Nat,Bool],rooted: Fn[Nat,Bool],finalized: Fn[Nat,Bool],
        before: Fn[Nat,Bool],after: Fn[Nat,Bool],
        original: Marked[batch,edges,counts,held,rooted,finalized,before],
        grows: Pi[Nat,lambda v:Fn[Eq[before(v),True],Eq[after(v),True]]],
        closed: Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],
            Eq[batch(u),True],Eq[batch(v),True],Eq[after(u),True],Eq[after(v),True]]]]) -> Marked[
        batch,edges,counts,held,rooted,finalized,after]:
    match original:
        case Marks(seeds,_):
            return Marks(lambda v:lambda chosen:lambda seed:grows(v)(seeds(v)(chosen)(seed)),closed)


def retained_graph_disposal_safe(live: Fn[Nat,Bool],owners: Fn[Nat,Nat],batch: Fn[Nat,Bool],
        edges: List[Edge],counts: Fn[Nat,Nat],held: Fn[Nat,Bool],rooted: Fn[Nat,Bool],
        finalized: Fn[Nat,Bool],before: Fn[Nat,Bool],after: Fn[Nat,Bool],
        exact: Sound[State(live,owners,counts,held,rooted,edges)],
        original: Marked[batch,edges,counts,held,rooted,finalized,before],
        grows: Pi[Nat,lambda v:Fn[Eq[before(v),True],Eq[after(v),True]]],
        closed: Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),edges],
            Eq[batch(u),True],Eq[batch(v),True],Eq[after(u),True],Eq[after(v),True]]]]) -> Sound[
        retire(State(live,owners,counts,held,rooted,edges),lambda v:reclaimed(batch,after,v))]:
    return disposal_is_safe(live,owners,counts,held,rooted,edges,batch,finalized,after,
        exact,retained_marks_still_cover_verdict(batch,edges,counts,held,rooted,finalized,before,after,
            original,grows,closed))
