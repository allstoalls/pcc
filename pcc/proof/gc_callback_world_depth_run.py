"""Relate all-depth callback release/restore to the concrete world protocol.

The last release is resume, not just a counter decrement. A successful
first reacquisition is still the actual stop/admission run, with its
parking premises. The source's remaining nested acquisitions are the
Deepens transitions, with the exact saved depth.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,linear,suc
from pcc.proof.prelude import Eq,Refl,And,Both,cong,trans,sym
from pcc.proof.world_stop import World,Running,lessen,resume,deepen
from pcc.proof.world_sight import Sight,held,sync
from pcc.proof.world_runs import Run,Then,Stop,Lessens,Resumes,Deepens
from pcc.proof.table_callback_handoff_source import world_release_steps,world_stop_steps
from pcc.proof.table_callback_handoff import world_releases_every_level,world_acquires_every_level
from pcc.proof.arithmetic import suc_add


def released(w:World,extra:Nat)->World:
    match extra:
        case 0:return resume(w)
        case _:return released(lessen(w),extra-1)


def released_sight(w:World,s:Sight,extra:Nat)->Sight:
    match extra:
        case 0:return sync(s,w.owner)
        case _:return released_sight(lessen(w),sync(s,w.owner),extra-1)


def release_run(w:World,s:Sight,extra:Nat,depth:Eq[w.depth,suc(extra)],
        runs:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True])->Run[
        w,s,released(w,extra),released_sight(w,s,extra)]:
    match extra:
        case 0:return Then(Resumes(),runs,Stop())
        case _:return Then(Lessens(),runs,release_run(lessen(w),sync(s,w.owner),extra-1,linear(depth),runs,stopped))


def released_open(w:World,extra:Nat)->And[Eq[held(released(w,extra)),False],Eq[released(w,extra).depth,0]]:
    match extra:
        case 0:return Both(Refl(),Refl())
        case _:return released_open(lessen(w),extra-1)


def nested_restore(w:World,extra:Nat)->World:
    match extra:
        case 0:return w
        case _:return nested_restore(deepen(w),extra-1)


def restored_sight(w:World,s:Sight,extra:Nat)->Sight:
    match extra:
        case 0:return s
        case _:return restored_sight(deepen(w),sync(s,w.owner),extra-1)


def restore_run(w:World,s:Sight,extra:Nat,runs:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True])->Run[
        w,s,nested_restore(w,extra),restored_sight(w,s,extra)]:
    match extra:
        case 0:return Stop()
        case _:return Then(Deepens(),runs,restore_run(deepen(w),sync(s,w.owner),extra-1,runs,stopped))


def restored_depth(w:World,extra:Nat)->Eq[nested_restore(w,extra).depth,w.depth+extra]:
    match extra:
        case 0:return Refl()
        case _:return trans(restored_depth(deepen(w),extra-1),suc_add(w.depth,extra-1))


def restored_held(w:World,extra:Nat,stopped:Eq[held(w),True])->Eq[held(nested_restore(w,extra)),True]:
    match extra:
        case 0:return stopped
        case _:return restored_held(deepen(w),extra-1,stopped)


def release_source_depth(w:World,s:Sight,extra:Nat,depth:Eq[w.depth,suc(extra)],
        runs:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True])->And[
        Run[w,s,released(w,extra),released_sight(w,s,extra)],
        And[Eq[held(released(w,extra)),False],Eq[released(w,extra).depth,world_release_steps(w.depth,w.depth)]]]:
    actual=released_open(w,extra)
    return Both(release_run(w,s,extra,depth,runs,stopped),Both(actual.left,trans(actual.right,sym(world_releases_every_level(w.depth)))))


def restored_source_depth(first:World,s:Sight,extra:Nat,depth:Eq[first.depth,1],
        runs:Eq[first.status(first.owner),Running()],stopped:Eq[held(first),True])->And[
        Run[first,s,nested_restore(first,extra),restored_sight(first,s,extra)],
        And[Eq[held(nested_restore(first,extra)),True],Eq[nested_restore(first,extra).depth,world_stop_steps(extra,1)]]]:
    exact=trans(restored_depth(first,extra),cong(lambda n:n+extra,depth))
    return Both(restore_run(first,s,extra,runs,stopped),Both(restored_held(first,extra,stopped),
        trans(exact,sym(world_acquires_every_level(extra,1)))))
