"""Take a mixed physical heap history through a released-world callback.

A write is either one admitted mixed lifecycle event (including exact
cell birth/return) or one actual cached scheduler-root registration or
withdrawal. Quiet world transitions cannot change the heap or registry.
Each admission advances the same physical observation and cell map.
The projected world trace has exactly the projected source history;
reacquisition establishes visibility of every write, not an independent
final heap assumption. Cold/foreign handle changes and other callback
operations still require their own admitted actual cuts.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data
from pcc.proof.prelude import Eq,Refl,And,Both,List,Maybe,cong,trans
from pcc.proof.memory import Flags
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Root,perform
from pcc.proof.world_stop import World,Fair,acts
from pcc.proof.world_sight import Sight,Clear,held,act
from pcc.proof.world_runs import Move,Writes,Allowed,perform as world_step,learn
from pcc.proof.collector_runtime import Roots
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Stop
from pcc.proof.gc_source_mutator_history import Event,Admitted,effect,SourceHistory,NoSteps,NextStep,CachedBorrowRegistration,CachedBorrowWithdrawal
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_sources,join_registries
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_scheduler_alias_registration_history import CachedRegistration
from pcc.proof.gc_scheduler_alias_history import CachedWithdrawal,after_withdrawal
from pcc.proof.gc_cached_root_physical_history import add_memory,remove_memory,register_current,withdraw_current,register_cell_frame,withdraw_cell_frame
from pcc.proof.gc_callback_mutator_world_history import CallbackTrace,End,Quiet,Mutation,Register,Withdraw,writes,callback_history,callback_reacquired


def source_of(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),history:Mixed[h,r,edges,cells,j,final,last,out])->SourceHistory[h,j]:
    return mixed_observed(h,r,edges,cells,j,final,last,out,initial,agreement,history).right.right.left


class Window[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable](Data):pass


@dataclass(frozen=True)
class WEnd[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells)](
        Window[w,s,h,r,edges,cells,initial,agreement,w,s,h,r,edges,cells]):pass


@dataclass(frozen=True)
class WQuiet[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable](
        Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out]):
    move:Move
    quiet:Eq[writes(move),False]
    allowed:Allowed(w,move)
    rest:Window[world_step(w,move),learn(w,s,move),h,r,edges,cells,initial,agreement,end,seen,j,final,last,out]


@dataclass(frozen=True)
class WMutation[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable](
        Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out]):
    thread:Nat
    serial:Nat
    opened:Eq[held(w),False]
    allowed:Allowed(w,Writes(thread,serial))
    event:Event
    admitted:Admitted(h,event)
    next_registry:Registry
    next_edges:List[Edge]
    next_cells:CellTable
    actual:Mixed[h,r,edges,cells,effect(h,event),next_registry,next_edges,next_cells]
    one:Eq[source_of(h,r,edges,cells,effect(h,event),next_registry,next_edges,next_cells,initial,agreement,actual),
        NextStep(event,admitted,NoSteps())]
    rest:Window[w,act(w,s,thread,serial),effect(h,event),next_registry,next_edges,next_cells,
        mixed_observed(h,r,edges,cells,effect(h,event),next_registry,next_edges,next_cells,initial,agreement,actual).left,
        mixed_observed(h,r,edges,cells,effect(h,event),next_registry,next_edges,next_cells,initial,agreement,actual).right.left,
        end,seen,j,final,last,out]


@dataclass(frozen=True)
class WRegister[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable](
        Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out]):
    thread:Nat
    serial:Nat
    opened:Eq[held(w),False]
    allowed:Allowed(w,Writes(thread,serial))
    obj:Nat
    roots:Roots
    own:Fn[Nat,Flags]
    new_roster:List[Maybe[Nat]]
    proof:CachedRegistration[h,obj,roots,own,new_roster]
    same:Eq[r.memory,proof.m]
    rest:Window[w,act(w,s,thread,serial),perform(h,Root(obj)),
        Image(add_memory(h,obj,roots,own,new_roster,proof),r.block_of,r.read),edges,cells,
        register_current(h,r,edges,obj,roots,own,new_roster,proof,same,initial).left,
        register_cell_frame(h,r,cells,obj,roots,own,new_roster,proof,same,agreement),end,seen,j,final,last,out]


@dataclass(frozen=True)
class WWithdraw[w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable](
        Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out]):
    thread:Nat
    serial:Nat
    opened:Eq[held(w),False]
    allowed:Allowed(w,Writes(thread,serial))
    obj:Nat
    roots:Roots
    own:Fn[Nat,Flags]
    new_roster:List[Maybe[Nat]]
    proof:CachedWithdrawal[h,obj,roots,own,new_roster]
    same:Eq[r.memory,proof.m]
    rest:Window[w,act(w,s,thread,serial),after_withdrawal(h,obj,roots,own,new_roster),
        Image(remove_memory(h,obj,roots,own,new_roster,proof),r.block_of,r.read),edges,cells,
        withdraw_current(h,r,edges,obj,roots,own,new_roster,proof,same,initial).left,
        withdraw_cell_frame(h,r,cells,obj,roots,own,new_roster,proof,same,agreement),end,seen,j,final,last,out]


class Projection[w:World,s:Sight,h:Heap,r:Registry,end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable](Data):pass


@dataclass(frozen=True)
class Projected[w:World,s:Sight,h:Heap,r:Registry,end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable](
        Projection[w,s,h,r,end,seen,j,final,last,out]):
    trace:CallbackTrace[w,s,h,end,seen,j]
    observed:JointObservation[j,final,last]
    cells:CellAgreement(j,final.memory,out)
    registry:RegistryHistory[r,final]
    source:SourceHistory[h,j]
    same:Eq[source,callback_history(w,s,h,end,seen,j,trace)]


def project(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out])->Projection[w,s,h,r,end,seen,j,final,last,out]:
    match window:
        case WEnd():return Projected(End(),initial,agreement,Stop(),NoSteps(),Refl())
        case WQuiet(move,quiet,allowed,rest):
            after=project(world_step(w,move),learn(w,s,move),h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,rest)
            return Projected(Quiet(move,quiet,allowed,after.trace),after.observed,after.cells,after.registry,after.source,after.same)
        case WMutation(thread,serial,opened,allowed,event,admitted,nxt,es,cs,actual,one,rest):
            middle=effect(h,event)
            proof=mixed_observed(h,r,edges,cells,middle,nxt,es,cs,initial,agreement,actual)
            after=project(w,act(w,s,thread,serial),middle,nxt,es,cs,proof.left,proof.right.left,end,seen,j,final,last,out,rest)
            prefix:Fn[SourceHistory[h,middle],SourceHistory[h,j]]=lambda x:join_sources(h,middle,j,x,after.source)
            tail:Fn[SourceHistory[middle,j],SourceHistory[h,j]]=lambda x:NextStep(event,admitted,x)
            same=trans(cong(prefix,one),cong(tail,after.same))
            return Projected(Mutation(thread,serial,opened,allowed,event,admitted,after.trace),
                after.observed,after.cells,join_registries(r,nxt,final,proof.right.right.right,after.registry),
                join_sources(h,middle,j,proof.right.right.left,after.source),same)
        case WRegister(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=perform(h,Root(obj))
            nxt=Image(add_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=register_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=register_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            after=project(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,end,seen,j,final,last,out,rest)
            tail:Fn[SourceHistory[middle,j],SourceHistory[h,j]]=lambda x:CachedBorrowRegistration(obj,roots,own,roster,proof,x)
            return Projected(Register(thread,serial,opened,allowed,obj,roots,own,roster,proof,after.trace),after.observed,after.cells,
                join_registries(r,nxt,final,actual.right.right,after.registry),tail(after.source),cong(tail,after.same))
        case WWithdraw(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=after_withdrawal(h,obj,roots,own,roster)
            nxt=Image(remove_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=withdraw_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=withdraw_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            after=project(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,end,seen,j,final,last,out,rest)
            tail:Fn[SourceHistory[middle,j],SourceHistory[h,j]]=lambda x:CachedBorrowWithdrawal(obj,roots,own,roster,proof,x)
            return Projected(Withdraw(thread,serial,opened,allowed,obj,roots,own,roster,proof,after.trace),after.observed,after.cells,
                join_registries(r,nxt,final,actual.right.right,after.registry),tail(after.source),cong(tail,after.same))


def reacquired(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out],
        fair:Fair[w],clear:Clear[w,s],closed:Eq[held(end),True])->And[
            Projection[w,s,h,r,end,seen,j,final,last,out],
            And[Pi[Nat,lambda t:Fn[Eq[t==end.owner,False],Eq[acts(end.status(t)),False]]],
                Pi[Nat,lambda t:Pi[Nat,lambda e:Fn[Eq[seen.by(t)(e),True],Eq[seen.knows(end.owner)(e),True]]]]]]:
    actual=project(w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,window)
    proof=callback_reacquired(w,s,h,end,seen,j,actual.trace,fair,clear,initial.heap.good,closed)
    return Both(actual,proof.right)
