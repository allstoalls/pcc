"""Pair actual physical lifecycle events with the released-world trace.

Each physical write has a witness that its admitted source history is
exactly the single event recorded at that authorized world write.
Quiet world steps cannot change the physical heap/registry observation.
Reacquisition derives both the same source history and the final
physical observation. Root alias registration/withdrawal and callback
events outside the admitted lifecycle still need their own physical cuts.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data
from pcc.proof.prelude import Eq,Refl,And,Both,List,cong,trans
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.world_stop import World,Fair,acts
from pcc.proof.world_sight import Sight,Clear,held,act
from pcc.proof.world_runs import Move,Writes,Allowed,perform as world_step,learn
from pcc.proof.gc_source_mutator_history import Event,Admitted,effect,SourceHistory,NoSteps,NextStep
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory,Stop
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,Lifecycle,lifecycle_observed,join_sources,join_registries
from pcc.proof.gc_callback_mutator_world_history import (
    CallbackTrace,End,Quiet,Mutation,writes,callback_history,callback_reacquired,
)


def source_of(h:Heap,r:Registry,edges:List[Edge],j:Heap,final:Registry,last:List[Edge],
        initial:JointObservation[h,r,edges],history:Lifecycle[h,r,edges,j,final,last])->SourceHistory[h,j]:
    return lifecycle_observed(h,r,edges,j,final,last,initial,history).right.left


class ActualWindow[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],initial:JointObservation[h,r,edges],
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge]](Data):
    pass


@dataclass(frozen=True)
class ActualEnd[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],initial:JointObservation[h,r,edges]](
        ActualWindow[w,s,h,r,edges,initial,w,s,h,r,edges]):
    pass


@dataclass(frozen=True)
class ActualQuiet[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],initial:JointObservation[h,r,edges],
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge]](
        ActualWindow[w,s,h,r,edges,initial,end,seen,j,final,last]):
    move:Move
    quiet:Eq[writes(move),False]
    allowed:Allowed(w,move)
    rest:ActualWindow[world_step(w,move),learn(w,s,move),h,r,edges,initial,end,seen,j,final,last]


@dataclass(frozen=True)
class ActualWrite[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],initial:JointObservation[h,r,edges],
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge]](
        ActualWindow[w,s,h,r,edges,initial,end,seen,j,final,last]):
    thread:Nat
    serial:Nat
    opened:Eq[held(w),False]
    allowed:Allowed(w,Writes(thread,serial))
    event:Event
    admitted:Admitted(h,event)
    next_registry:Registry
    next_edges:List[Edge]
    physical:Lifecycle[h,r,edges,effect(h,event),next_registry,next_edges]
    one:Eq[source_of(h,r,edges,effect(h,event),next_registry,next_edges,initial,physical),
        NextStep(event,admitted,NoSteps())]
    rest:ActualWindow[w,act(w,s,thread,serial),effect(h,event),next_registry,next_edges,
        lifecycle_observed(h,r,edges,effect(h,event),next_registry,next_edges,initial,physical).left,
        end,seen,j,final,last]


class WindowProjection[w:World,s:Sight,h:Heap,r:Registry,end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge]](Data):
    pass


@dataclass(frozen=True)
class Projected[w:World,s:Sight,h:Heap,r:Registry,end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge]](
        WindowProjection[w,s,h,r,end,seen,j,final,last]):
    trace:CallbackTrace[w,s,h,end,seen,j]
    observed:JointObservation[j,final,last]
    registry:RegistryHistory[r,final]
    source:SourceHistory[h,j]
    same:Eq[source,callback_history(w,s,h,end,seen,j,trace)]


def project_window(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],initial:JointObservation[h,r,edges],
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],
        window:ActualWindow[w,s,h,r,edges,initial,end,seen,j,final,last])->WindowProjection[w,s,h,r,end,seen,j,final,last]:
    match window:
        case ActualEnd():return Projected(End(),initial,Stop(),NoSteps(),Refl())
        case ActualQuiet(move,quiet,allowed,rest):
            after=project_window(world_step(w,move),learn(w,s,move),h,r,edges,initial,end,seen,j,final,last,rest)
            return Projected(Quiet(move,quiet,allowed,after.trace),after.observed,after.registry,after.source,after.same)
        case ActualWrite(thread,serial,opened,allowed,event,admitted,nxt,next_edges,part,one,rest):
            middle=effect(h,event)
            actual=lifecycle_observed(h,r,edges,middle,nxt,next_edges,initial,part)
            after=project_window(w,act(w,s,thread,serial),middle,nxt,next_edges,actual.left,end,seen,j,final,last,rest)
            prefix:Fn[SourceHistory[h,middle],SourceHistory[h,j]]=lambda x:join_sources(h,middle,j,x,after.source)
            tail:Fn[SourceHistory[middle,j],SourceHistory[h,j]]=lambda x:NextStep(event,admitted,x)
            same=trans(cong(prefix,one),cong(tail,after.same))
            return Projected(Mutation(thread,serial,opened,allowed,event,admitted,after.trace),
                after.observed,join_registries(r,nxt,final,actual.right.right,after.registry),
                join_sources(h,middle,j,actual.right.left,after.source),same)


def physical_reacquired(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],initial:JointObservation[h,r,edges],
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],
        window:ActualWindow[w,s,h,r,edges,initial,end,seen,j,final,last],
        fair:Fair[w],clear:Clear[w,s],closed:Eq[held(end),True])->And[
            WindowProjection[w,s,h,r,end,seen,j,final,last],
            And[Pi[Nat,lambda t:Fn[Eq[t==end.owner,False],Eq[acts(end.status(t)),False]]],
                Pi[Nat,lambda t:Pi[Nat,lambda e:Fn[Eq[seen.by(t)(e),True],Eq[seen.knows(end.owner)(e),True]]]]]]:
    actual=project_window(w,s,h,r,edges,initial,end,seen,j,final,last,window)
    proof=callback_reacquired(w,s,h,end,seen,j,actual.trace,fair,clear,initial.heap.good,closed)
    return Both(actual,proof.right)
