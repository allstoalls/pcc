"""An exact-depth source callback window builds one synchronized heap trace.

The source release prefix performs only nested lessen/final resume. The
source re-acquisition performs the first successful stopped admission
(the actual thread protocol run remains a witness), then exactly the
saved number of nested acquisitions. No user mutation is part of either
prefix/suffix; the middle carries the admitted ownership history.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,suc,linear
from pcc.proof.prelude import Eq,Refl,And,Both,trans
from pcc.proof.world_stop import World,Running,Fair,resume,lessen,deepen,acts
from pcc.proof.world_sight import Sight,Clear,held,sync,act
from pcc.proof.world_runs import Lessens,Resumes,Deepens,perform as world_step,learn
from pcc.proof.heap_safety import Heap,Sound,Root,perform as heap_step
from pcc.proof.gc_source_mutator_history import effect
from pcc.proof.gc_scheduler_alias_history import after_withdrawal
from pcc.proof.gc_callback_mutator_world_history import (
    CallbackTrace,End,Quiet,Mutation,Register,Withdraw,callback_reacquired,
)
from pcc.proof.gc_callback_world_depth_run import (
    released,released_sight,nested_restore,restored_sight,restored_depth,restored_held,
)


def append_history(w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap,end:World,final:Sight,last:Heap,
        a:CallbackTrace[w,s,h,v,z,j],b:CallbackTrace[v,z,j,end,final,last])->CallbackTrace[w,s,h,end,final,last]:
    match a:
        case End():return b
        case Quiet(move,quiet,allowed,rest):
            return Quiet(move,quiet,allowed,append_history(world_step(w,move),learn(w,s,move),h,v,z,j,end,final,last,rest,b))
        case Mutation(t,e,opened,allowed,event,admitted,rest):
            return Mutation(t,e,opened,allowed,event,admitted,append_history(w,act(w,s,t,e),effect(h,event),v,z,j,end,final,last,rest,b))
        case Register(t,e,opened,allowed,obj,roots,own,new_roster,actual,rest):
            return Register(t,e,opened,allowed,obj,roots,own,new_roster,actual,
                append_history(w,act(w,s,t,e),heap_step(h,Root(obj)),v,z,j,end,final,last,rest,b))
        case Withdraw(t,e,opened,allowed,obj,roots,own,new_roster,actual,rest):
            return Withdraw(t,e,opened,allowed,obj,roots,own,new_roster,actual,
                append_history(w,act(w,s,t,e),after_withdrawal(h,obj,roots,own,new_roster),v,z,j,end,final,last,rest,b))


def release_history(w:World,s:Sight,h:Heap,extra:Nat,depth:Eq[w.depth,suc(extra)],
        running:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True])->CallbackTrace[
        w,s,h,released(w,extra),released_sight(w,s,extra),h]:
    match extra:
        case 0:return Quiet(Resumes(),Refl(),running,End())
        case _:return Quiet(Lessens(),Refl(),running,
            release_history(lessen(w),sync(s,w.owner),h,extra-1,linear(depth),running,stopped))


def restore_history(first:World,s:Sight,h:Heap,extra:Nat,running:Eq[first.status(first.owner),Running()],
        stopped:Eq[held(first),True])->CallbackTrace[first,s,h,nested_restore(first,extra),restored_sight(first,s,extra),h]:
    match extra:
        case 0:return End()
        case _:return Quiet(Deepens(),Refl(),running,
            restore_history(deepen(first),sync(s,first.owner),h,extra-1,running,stopped))


def restore_owner(first:World,extra:Nat)->Eq[nested_restore(first,extra).owner,first.owner]:
    match extra:
        case 0:return Refl()
        case _:return restore_owner(deepen(first),extra-1)


def actual_window(w:World,s:Sight,h:Heap,extra:Nat,depth:Eq[w.depth,suc(extra)],
        running:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True],
        first:World,first_seen:Sight,j:Heap,first_depth:Eq[first.depth,1],
        first_running:Eq[first.status(first.owner),Running()],first_held:Eq[held(first),True],
        same_owner:Eq[first.owner,w.owner],
        middle:CallbackTrace[released(w,extra),released_sight(w,s,extra),h,first,first_seen,j])->And[
        CallbackTrace[w,s,h,nested_restore(first,extra),restored_sight(first,first_seen,extra),j],
        And[Eq[nested_restore(first,extra).depth,w.depth],Eq[nested_restore(first,extra).owner,w.owner]]]:
    closed=nested_restore(first,extra)
    seen=restored_sight(first,first_seen,extra)
    after=append_history(released(w,extra),released_sight(w,s,extra),h,first,first_seen,j,closed,seen,j,middle,
        restore_history(first,first_seen,j,extra,first_running,first_held))
    full=append_history(w,s,h,released(w,extra),released_sight(w,s,extra),h,closed,seen,j,
        release_history(w,s,h,extra,depth,running,stopped),after)
    return Both(full,Both(linear(restored_depth(first,extra),depth,first_depth),trans(restore_owner(first,extra),same_owner)))


def actual_window_rechecked(w:World,s:Sight,h:Heap,extra:Nat,depth:Eq[w.depth,suc(extra)],
        running:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True],
        first:World,first_seen:Sight,j:Heap,first_depth:Eq[first.depth,1],
        first_running:Eq[first.status(first.owner),Running()],first_held:Eq[held(first),True],
        same_owner:Eq[first.owner,w.owner],
        middle:CallbackTrace[released(w,extra),released_sight(w,s,extra),h,first,first_seen,j],
        fair:Fair[w],clear:Clear[w,s],safe:Sound[h])->And[
        Sound[j],And[Eq[nested_restore(first,extra).depth,w.depth],
        Pi[Nat,lambda t:Pi[Nat,lambda e:Fn[
            Eq[restored_sight(first,first_seen,extra).by(t)(e),True],
            Eq[restored_sight(first,first_seen,extra).knows(nested_restore(first,extra).owner)(e),True]]]]]]:
    window=actual_window(w,s,h,extra,depth,running,stopped,first,first_seen,j,first_depth,first_running,first_held,same_owner,middle)
    good=callback_reacquired(w,s,h,nested_restore(first,extra),restored_sight(first,first_seen,extra),j,window.left,
        fair,clear,safe,restored_held(first,extra,first_held))
    return Both(good.left,Both(window.right.left,good.right.right))
