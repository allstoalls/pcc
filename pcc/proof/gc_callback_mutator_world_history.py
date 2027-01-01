"""One source history for callback heap writes and stopped-world publication.

Each mutator ownership event is paired with a real allowed world write,
and its source state advances only in the released-world window. The
same trace derives the heap SourceHistory and the world mutex Run.
At reacquisition every recorded callback write is visible to the new
collector owner, and the modeled heap remains Sound. Initial physical
state and actual source event coverage are explicit premises.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,And,Both,trans
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import bor_left,or_right
from pcc.proof.world_stop import World,Fair,acts
from pcc.proof.world_sight import Sight,Clear,Clears,held,act,rests_of
from pcc.proof.world_runs import (Move,Writes,Allowed,Run as WorldRun,Stop as WorldEnd,Then as WorldThen,
    perform as world_step,learn,run_good as world_good)
from pcc.proof.heap_safety import Heap,Sound,Root,perform as heap_step
from pcc.proof.gc_source_mutator_history import (Event,Admitted,effect,SourceHistory,NoSteps,NextStep,
    CachedBorrowRegistration,CachedBorrowWithdrawal,source_sound)
from pcc.proof.collector_runtime import Roots
from pcc.proof.memory import Flags
from pcc.proof.gc_scheduler_alias_history import CachedWithdrawal,after_withdrawal
from pcc.proof.gc_scheduler_alias_registration_history import CachedRegistration


def writes(m:Move)->Bool:
    match m:
        case Writes(_, _):return True
        case _:return False


class CallbackTrace[w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap](Data):pass


@dataclass(frozen=True)
class End[w:World,s:Sight,h:Heap](CallbackTrace[w,s,h,w,s,h]):pass


@dataclass(frozen=True)
class Quiet[w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap](CallbackTrace[w,s,h,v,z,j]):
    move:Move
    quiet:Eq[writes(move),False]
    allowed:Allowed(w,move)
    rest:CallbackTrace[world_step(w,move),learn(w,s,move),h,v,z,j]


@dataclass(frozen=True)
class Mutation[w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap](CallbackTrace[w,s,h,v,z,j]):
    thread:Nat
    serial:Nat
    opened:Eq[held(w),False]
    allowed:Allowed(w,Writes(thread,serial))
    event:Event
    admitted:Admitted(h,event)
    rest:CallbackTrace[w,act(w,s,thread,serial),effect(h,event),v,z,j]


@dataclass(frozen=True)
class Register[w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap](CallbackTrace[w,s,h,v,z,j]):
    thread:Nat
    serial:Nat
    opened:Eq[held(w),False]
    allowed:Allowed(w,Writes(thread,serial))
    obj:Nat
    roots:Roots
    own:Fn[Nat,Flags]
    new_roster:List[Maybe[Nat]]
    actual:CachedRegistration[h,obj,roots,own,new_roster]
    rest:CallbackTrace[w,act(w,s,thread,serial),heap_step(h,Root(obj)),v,z,j]


@dataclass(frozen=True)
class Withdraw[w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap](CallbackTrace[w,s,h,v,z,j]):
    thread:Nat
    serial:Nat
    opened:Eq[held(w),False]
    allowed:Allowed(w,Writes(thread,serial))
    obj:Nat
    roots:Roots
    own:Fn[Nat,Flags]
    new_roster:List[Maybe[Nat]]
    actual:CachedWithdrawal[h,obj,roots,own,new_roster]
    rest:CallbackTrace[w,act(w,s,thread,serial),after_withdrawal(h,obj,roots,own,new_roster),v,z,j]


def callback_world(w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap,run:CallbackTrace[w,s,h,v,z,j])->WorldRun[w,s,v,z]:
    match run:
        case End():return WorldEnd()
        case Quiet(move,_,allowed,rest):
            return WorldThen(move,allowed,callback_world(world_step(w,move),learn(w,s,move),h,v,z,j,rest))
        case Mutation(t,e,_,allowed,event,_,rest):
            return WorldThen(Writes(t,e),allowed,callback_world(w,act(w,s,t,e),effect(h,event),v,z,j,rest))
        case Register(t,e,_,allowed,obj,_,_,_,_,rest):
            return WorldThen(Writes(t,e),allowed,callback_world(w,act(w,s,t,e),heap_step(h,Root(obj)),v,z,j,rest))
        case Withdraw(t,e,_,allowed,obj,roots,own,new_roster,_,rest):
            return WorldThen(Writes(t,e),allowed,callback_world(w,act(w,s,t,e),after_withdrawal(h,obj,roots,own,new_roster),v,z,j,rest))


def callback_history(w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap,run:CallbackTrace[w,s,h,v,z,j])->SourceHistory[h,j]:
    match run:
        case End():return NoSteps()
        case Quiet(move,_,_,rest):
            return callback_history(world_step(w,move),learn(w,s,move),h,v,z,j,rest)
        case Mutation(t,e,_,_,event,admitted,rest):
            return NextStep(event,admitted,callback_history(w,act(w,s,t,e),effect(h,event),v,z,j,rest))
        case Register(t,e,_,_,obj,roots,own,new_roster,actual,rest):
            return CachedBorrowRegistration(obj,roots,own,new_roster,actual,
                callback_history(w,act(w,s,t,e),heap_step(h,Root(obj)),v,z,j,rest))
        case Withdraw(t,e,_,_,obj,roots,own,new_roster,actual,rest):
            return CachedBorrowWithdrawal(obj,roots,own,new_roster,actual,
                callback_history(w,act(w,s,t,e),after_withdrawal(h,obj,roots,own,new_roster),v,z,j,rest))


def callback_good(w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap,run:CallbackTrace[w,s,h,v,z,j],
        fair:Fair[w],clear:Clear[w,s],safe:Sound[h])->And[Sound[j],And[Fair[v],Clear[v,z]]]:
    return Both(source_sound(h,j,callback_history(w,s,h,v,z,j,run),safe),
        world_good(w,s,v,z,callback_world(w,s,h,v,z,j,run),Both(fair,clear)))


def old_write_kept(w:World,s:Sight,m:Move,t:Nat,e:Nat,made:Eq[s.by(t)(e),True])->Eq[learn(w,s,m).by(t)(e),True]:
    match m:
        case Writes(a,b):return bor_left(s.by(t)(e),not held(w) and (t==a and e==b),made)
        case _:return made


def trace_keeps_write(w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap,run:CallbackTrace[w,s,h,v,z,j],
        t:Nat,e:Nat,made:Eq[s.by(t)(e),True])->Eq[z.by(t)(e),True]:
    match run:
        case End():return made
        case Quiet(m,_,_,rest):
            return trace_keeps_write(world_step(w,m),learn(w,s,m),h,v,z,j,rest,t,e,old_write_kept(w,s,m,t,e,made))
        case Mutation(a,b,_,_,event,_,rest):
            return trace_keeps_write(w,act(w,s,a,b),effect(h,event),v,z,j,rest,t,e,old_write_kept(w,s,Writes(a,b),t,e,made))
        case Register(a,b,_,_,obj,_,_,_,_,rest):
            return trace_keeps_write(w,act(w,s,a,b),heap_step(h,Root(obj)),v,z,j,rest,t,e,old_write_kept(w,s,Writes(a,b),t,e,made))
        case Withdraw(a,b,_,_,obj,roots,own,new_roster,_,rest):
            return trace_keeps_write(w,act(w,s,a,b),after_withdrawal(h,obj,roots,own,new_roster),v,z,j,rest,t,e,
                old_write_kept(w,s,Writes(a,b),t,e,made))


def made_open(w:World,s:Sight,t:Nat,e:Nat,opened:Eq[held(w),False])->Eq[act(w,s,t,e).by(t)(e),True]:
    return or_right(s.by(t)(e),not held(w) and (t==t and e==e),
        rewrite(opened,rewrite(nat_eq_refl(t),rewrite(nat_eq_refl(e),Refl()))))


def callback_reacquired(w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap,run:CallbackTrace[w,s,h,v,z,j],
        fair:Fair[w],clear:Clear[w,s],safe:Sound[h],closed:Eq[held(v),True])->And[
        Sound[j],And[Pi[Nat,lambda t:Fn[Eq[t==v.owner,False],Eq[acts(v.status(t)),False]]],
        Pi[Nat,lambda t:Pi[Nat,lambda e:Fn[Eq[z.by(t)(e),True],Eq[z.knows(v.owner)(e),True]]]]]]:
    result=callback_good(w,s,h,v,z,j,run,fair,clear,safe)
    return Both(result.left,Both(lambda t:lambda no:rests_of(v,result.right.left,closed,t,no),
        result.right.right.sees(closed)))


def mutation_seen_after_reacquire(w:World,s:Sight,h:Heap,v:World,z:Sight,j:Heap,t:Nat,e:Nat,
        opened:Eq[held(w),False],allowed:Allowed(w,Writes(t,e)),event:Event,admitted:Admitted(h,event),
        rest:CallbackTrace[w,act(w,s,t,e),effect(h,event),v,z,j],
        fair:Fair[w],clear:Clear[w,s],safe:Sound[h],closed:Eq[held(v),True])->And[
        Sound[j],Eq[z.knows(v.owner)(e),True]]:
    seen_in_trace=trace_keeps_write(w,act(w,s,t,e),effect(h,event),v,z,j,rest,t,e,made_open(w,s,t,e,opened))
    result=callback_reacquired(w,s,h,v,z,j,Mutation(t,e,opened,allowed,event,admitted,rest),fair,clear,safe,closed)
    return Both(result.left,result.right.right(t)(e)(seen_in_trace))
