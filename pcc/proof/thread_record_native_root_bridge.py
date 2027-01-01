"""Join the live-thread identity invariant to the native root witness."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Pi,Fn
from pcc.proof.prelude import Eq,And,Both,List,Nil,Cons,cong,trans
from pcc.proof.memory import Memory,Ptr
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_frames import StackFrames
from pcc.proof.world_stop import World,registered
from pcc.proof.thread_record_world_roster import Roster,member
from pcc.proof.native_root_thread_snapshot import ThreadRow,ThreadChain,all_ptrs,all_groups,native_roster


def owner_ids(rows:List[ThreadRow])->List[Nat]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):return Cons(row.owner,owner_ids(rest))


def observed_live_threads(w:World,roster:Roster[w],rows:List[ThreadRow],same_ids:Eq[owner_ids(rows),roster.ids],
        t:Nat)->Eq[member(owner_ids(rows),t),0<registered(w)(t)]:
    return trans(cong(lambda ids:member(ids,t),same_ids),roster.members(t))


def native_root_roster_of_live_threads(k:Layout,m:Memory,head:Ptr,rows:List[ThreadRow],
        observed:ThreadChain[k,m,head,rows],w:World,roster:Roster[w],same_ids:Eq[owner_ids(rows),roster.ids])->And[
        StackFrames[k,m,all_ptrs(rows),all_groups(rows)],
        Pi[Nat,lambda t:Eq[member(owner_ids(rows),t),0<registered(w)(t)]]]:
    return Both(native_roster(k,m,head,rows,observed),lambda t:observed_live_threads(w,roster,rows,same_ids,t))
