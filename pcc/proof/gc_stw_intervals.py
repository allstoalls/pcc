"""Formal accounting for the source-bound GC0 stopped interval samples."""
from __future__ import annotations

from pcc.proof.gc_stw_intervals_source import (
    Windows, Last, Before, measured, samples, stopped_sum, gap_sum, elapsed, windows,
)
from pcc.proof.lists import length
from pcc.proof.prelude import And,Both,Eq,Refl
from pcc.proof.runtime import Nat,linear


def total(values:list[Nat])->Nat:
    match values:
        case []:
            return 0
        case [first,*rest]:
            return first+total(rest)


def max_value(values:list[Nat])->Nat:
    match values:
        case []:
            return 0
        case [first,*rest]:
            m=max_value(rest)
            return first if m<=first else m


def elapsed_partition(w:Windows)->Eq[elapsed(w),stopped_sum(w)+gap_sum(w)]:
    match w:
        case Last(_):
            return linear()
        case Before(_,_,rest):
            return linear(elapsed_partition(rest))


def interval_count(w:Windows)->Eq[length(samples(w)),windows(w)+1]:
    match w:
        case Last(_):
            return Refl()
        case Before(_,_,rest):
            return linear(interval_count(rest))


def clamp_bounds(duration:Nat)->And[Eq[duration<=measured(duration),True],
                                   Eq[measured(duration)<=duration+1,True]]:
    match duration:
        case 0:
            return Both(Refl(),Refl())
        case _:
            return Both(linear(),linear())


def sum_bounds(w:Windows)->And[Eq[stopped_sum(w)<=total(samples(w)),True],
    Eq[total(samples(w))<=stopped_sum(w)+length(samples(w)),True]]:
    """Only zero-duration clamp can add at most one tick per interval."""
    match w:
        case Last(duration):
            one=clamp_bounds(duration)
            return Both(linear(one.left),linear(one.right))
        case Before(duration,_,rest):
            one=clamp_bounds(duration)
            tail=sum_bounds(rest)
            return Both(linear(one.left,tail.left),linear(one.right,tail.right))


def max_le_sum(values:list[Nat])->Eq[max_value(values)<=total(values),True]:
    match values:
        case []:
            return Refl()
        case [first,*rest]:
            match max_value(rest)<=first:
                case True:
                    return linear()
                case False:
                    return linear(max_le_sum(rest))


def maximum_bounded(w:Windows)->Eq[max_value(samples(w))<=stopped_sum(w)+length(samples(w)),True]:
    return linear(max_le_sum(samples(w)),sum_bounds(w).right)


def changing_unlocked_gap_is_invisible(d:Nat,gap1:Nat,gap2:Nat,w:Windows)->Eq[
        samples(Before(d,gap1,w)),samples(Before(d,gap2,w))]:
    """No amount of callback/rendezvous delay is a measured stopped interval."""
    return Refl()


def no_callback_one_sample(d:Nat)->Eq[samples(Last(d)),[measured(d)]]:
    return Refl()


def one_callback_two_samples(before:Nat,gap:Nat,after:Nat)->Eq[
        samples(Before(before,gap,Last(after))),[measured(before),measured(after)]]:
    return Refl()


# Compose an externally established per-stop soft bound with the actual
# maximum metric. It is a bound on all *recorded* stops, not on gate waits.
from pcc.proof.runtime import Bool
from pcc.proof.arithmetic import band_left,band_right

def each_stop_within(w:Windows,bound:Nat)->Bool:
    match w:
        case Last(d):
            return d<=bound
        case Before(d,_,rest):
            return d<=bound and each_stop_within(rest,bound)


def bounded_maximum(w:Windows,bound:Nat,within:Eq[each_stop_within(w,bound),True])->Eq[
        max_value(samples(w))<=bound+1,True]:
    match w:
        case Last(d):
            return linear(within,clamp_bounds(d).right)
        case Before(d,_,rest):
            first=band_left(d<=bound,each_stop_within(rest,bound),within)
            later=band_right(d<=bound,each_stop_within(rest,bound),within)
            tail=bounded_maximum(rest,bound,later)
            match max_value(samples(rest))<=measured(d):
                case True:
                    return linear(first,clamp_bounds(d).right)
                case False:
                    return tail
