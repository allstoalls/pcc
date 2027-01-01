"""Carry allocated logical object identities through the released window.

Each completed ordinary or slab-cell birth/return advances the exact
object roster of the mixed source event. A quiet world transition or
cached root edit preserves that roster. Root edits change Link words,
not physical liveness, and reclassification can be treated separately
without inventing a new object universe.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data
from pcc.proof.prelude import Eq,List,Maybe,trans,sym,cong,subst
from pcc.proof.memory import At,Null,Flags
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Root,perform
from pcc.proof.world_stop import World
from pcc.proof.world_sight import Sight,act
from pcc.proof.world_runs import perform as world_step,learn
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.scheduler_roster import registered_other,registered_link,unregistered_other,unregistered_link
from pcc.proof.gc_scheduler_alias_registration_history import CachedRegistration
from pcc.proof.gc_scheduler_alias_history import CachedWithdrawal,after_withdrawal
from pcc.proof.gc_scheduler_alias_withdrawal import handles_changed
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_source_mutator_history import effect
from pcc.proof.gc_mixed_cell_lifecycle import mixed_observed
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster,mixed_live
from pcc.proof.gc_cached_root_physical_history import (
    frame_link,withdraw_lives,add_memory,remove_memory,register_current,withdraw_current,register_cell_frame,withdraw_cell_frame,
)
from pcc.proof.gc_mixed_callback_window import Window,WEnd,WQuiet,WMutation,WRegister,WWithdraw


def register_objects(h:Heap,r:Registry,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedRegistration[h,v,roots,own,roster],same:Eq[r.memory,proof.m],
        objects:Fn[Nat,Bool],prior:ObjectLive(h,r.memory,objects))->ObjectLive(
            perform(h,Root(v)),add_memory(h,v,roots,own,roster,proof),objects):
    before:ObjectLive(h,proof.m,objects)=subst(lambda m:ObjectLive(h,m,objects),same,prior)
    nxt=add_memory(h,v,roots,own,roster,proof)
    slot=At(proof.sb,proof.so)
    other=registered_other(proof.m,proof.node,proof.following,proof.n,slot,proof.pending)
    return lambda q:trans(before(q),sym(cong(lambda alive:objects(q) and alive,
        frame_link(proof.m,nxt,proof.node,Null(),slot,proof.vacant,
            registered_link(proof.m,proof.node,proof.following,proof.n,slot,proof.pending),other,lambda x:x,q))))


def withdraw_objects(h:Heap,r:Registry,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedWithdrawal[h,v,roots,own,roster],same:Eq[r.memory,proof.m],
        objects:Fn[Nat,Bool],prior:ObjectLive(h,r.memory,objects))->ObjectLive(
            after_withdrawal(h,v,roots,own,roster),remove_memory(h,v,roots,own,roster,proof),objects):
    before:ObjectLive(h,proof.m,objects)=subst(lambda m:ObjectLive(h,m,objects),same,prior)
    nxt=remove_memory(h,v,roots,own,roster,proof)
    slot=At(proof.sb,proof.so)
    other=unregistered_other(proof.m,proof.node,proof.cache,proof.n,proof.pending)
    still=is_root(handles_changed(roots,roster),own,v)
    return lambda q:trans(withdraw_lives(h,v,still,q),trans(before(q),sym(cong(lambda alive:objects(q) and alive,
        frame_link(proof.m,nxt,proof.node,slot,Null(),proof.registered,
            unregistered_link(proof.m,proof.node,proof.cache,proof.n,proof.pending),other,lambda x:x,q)))))


class Roster[h:Heap,r:Registry](Data):pass


@dataclass(frozen=True)
class ObservedRoster[h:Heap,r:Registry](Roster[h,r]):
    objects:Fn[Nat,Bool]
    live:ObjectLive(h,r.memory,objects)


def callback_objects(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out],
        objects:Fn[Nat,Bool],prior:ObjectLive(h,r.memory,objects))->Roster[j,final]:
    match window:
        case WEnd():return ObservedRoster(objects,prior)
        case WQuiet(move,quiet,allowed,rest):
            return callback_objects(world_step(w,move),learn(w,s,move),h,r,edges,cells,initial,agreement,
                end,seen,j,final,last,out,rest,objects,prior)
        case WMutation(thread,serial,opened,allowed,event,admitted,nxt,es,cs,actual,one,rest):
            middle=effect(h,event)
            proof=mixed_observed(h,r,edges,cells,middle,nxt,es,cs,initial,agreement,actual)
            now=mixed_roster(h,r,edges,cells,middle,nxt,es,cs,actual,objects)
            live=mixed_live(h,r,edges,cells,middle,nxt,es,cs,actual,initial,agreement,objects,prior)
            return callback_objects(w,act(w,s,thread,serial),middle,nxt,es,cs,proof.left,proof.right.left,
                end,seen,j,final,last,out,rest,now,live)
        case WRegister(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=perform(h,Root(obj))
            nxt=Image(add_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=register_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=register_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            live=register_objects(h,r,obj,roots,own,roster,proof,same,objects,prior)
            return callback_objects(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,
                end,seen,j,final,last,out,rest,objects,live)
        case WWithdraw(thread,serial,opened,allowed,obj,roots,own,roster,proof,same,rest):
            middle=after_withdrawal(h,obj,roots,own,roster)
            nxt=Image(remove_memory(h,obj,roots,own,roster,proof),r.block_of,r.read)
            actual=withdraw_current(h,r,edges,obj,roots,own,roster,proof,same,initial)
            cell=withdraw_cell_frame(h,r,cells,obj,roots,own,roster,proof,same,agreement)
            live=withdraw_objects(h,r,obj,roots,own,roster,proof,same,objects,prior)
            return callback_objects(w,act(w,s,thread,serial),middle,nxt,edges,cells,actual.left,cell,
                end,seen,j,final,last,out,rest,objects,live)
