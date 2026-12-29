"""Counted C-extension survivor marker and exact terminal-completion count."""
from __future__ import annotations
from pcc.proof.arithmetic import nat_eq_refl, lt_false, nat_eq_true, suc_add
from pcc.proof.collector_refinement import or_right, differ
from pcc.proof.cext_terminal_source import (
    marked_entries, selected_entries, count_outcome, completed, marked_count,
    record_result, restore_watch, mark_at, apply_markers, empty_marks,
)
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.prelude import Eq, Refl, trans
from pcc.proof.runtime import Int, Nat, Bool, Fn, linear, nonneg, rewrite


def marker_fits(items: list[Bool]) -> Eq[marked_entries(items)<=selected_entries(items),True]:
    match items:
        case []:
            return Refl()
        case [mark,*rest]:
            match mark:
                case True:
                    return linear(marker_fits(rest))
                case False:
                    return linear(marker_fits(rest))


def completed_only_marked(items: list[tuple[Bool,Nat]]) -> Eq[completed(items)<=marked_count(items),True]:
    match items:
        case []:
            return Refl()
        case [(mark,status),*rest]:
            match mark:
                case False:
                    return linear(completed_only_marked(rest))
                case True:
                    match status:
                        case 0:
                            return linear(completed_only_marked(rest))
                        case _:
                            match status-1:
                                case 0:
                                    return linear(completed_only_marked(rest))
                                case _:
                                    return linear(completed_only_marked(rest))


def no_terminal_completion_not_counted() -> Eq[count_outcome(True,0),0]:
    return Refl()


def resurrection_not_counted() -> Eq[count_outcome(True,2),0]:
    return Refl()


def count_terminal_completion() -> Eq[count_outcome(True,1),1]:
    return Refl()


def count_unmarked_never(status: Nat) -> Eq[count_outcome(False,status),0]:
    return Refl()


def own_watch_records(target: Nat,old: Nat,result: Nat) -> Eq[
        record_result(target,target,old,result),result]:
    return rewrite(nat_eq_refl(target),Refl())


def different_watch_unchanged(target: Nat,other: Nat,old: Nat,result: Nat,
        distinct: Eq[target==other,False]) -> Eq[record_result(target,other,old,result),old]:
    return rewrite(distinct,Refl())


def nested_watch_restored(before: Nat,inner: Nat) -> Eq[restore_watch(before,inner),before]:
    return Refl()


def actual_extension_is_deferred(tag: Nat,high: Eq[65536<=tag,True]) -> Eq[
        deferred_kind(nonneg(tag)),True]:
    # For registered extension tags the direct-disposal predicate is false.
    return or_right(nonneg(tag)==nonneg(10) or nonneg(tag)==nonneg(27),not (nonneg(tag)<nonneg(65536)),
                    rewrite(lt_false(tag,65536,high),Refl()))

def mark_exact(old: Fn[Nat,Bool],index: Nat) -> Eq[mark_at(old,index)(index),True]:
    return rewrite(nat_eq_refl(index),Refl())


def marker_other(old: Fn[Nat,Bool],index: Nat,other: Nat,
        distinct: Eq[other==index,False]) -> Eq[mark_at(old,index)(other),old(other)]:
    return rewrite(distinct,Refl())


def future_slots_unchanged(items: list[Bool],start: Nat,old: Fn[Nat,Bool],index: Nat,
        future: Eq[start+selected_entries(items)<=index,True]) -> Eq[
        apply_markers(items,start,old)(index),old(index)]:
    match items:
        case []:
            return Refl()
        case [mark,*rest]:
            next_future: Eq[start+1+selected_entries(rest)<=index,True] = linear(future)
            match mark:
                case False:
                    return future_slots_unchanged(rest,start+1,old,index,next_future)
                case True:
                    distinct: Eq[index==start,False] = differ(index,start,lambda same:linear(future,same))
                    return trans(future_slots_unchanged(rest,start+1,mark_at(old,start),index,next_future),
                        marker_other(old,start,index,distinct))


def dropped_entries_stay_unmarked(valid: list[Bool],index: Nat,
        later: Eq[selected_entries(valid)<=index,True]) -> Eq[
        apply_markers(valid,0,empty_marks())(index),False]:
    return future_slots_unchanged(valid,0,empty_marks(),index,linear(later))
