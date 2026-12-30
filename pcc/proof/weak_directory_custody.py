"""Connect the exact callback selection to actual terminal ownership."""
from __future__ import annotations
from pcc.proof.weak_directory_selection import directory_or_fallback
from pcc.proof.weak_directory_selection_source import select
from pcc.proof.lists import append,kept,length
from pcc.proof.prelude import Eq,And,Both,cong,trans
from pcc.proof.runtime import Nat,Bool,Fn
from pcc.proof.terminal_weakref_custody import all_detached
from pcc.proof.terminal_weakref_custody_source import fields,queues,holds,prepare,detach_all

def selected_holds(main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,test:Fn[Nat,Bool],
        exact:Eq[kept(bucket,test),kept(main,test)])->And[
        Eq[fields(detach_all(prepare(length(select(main,late,bucket,enabled,test))))),0],
        And[Eq[queues(detach_all(prepare(length(select(main,late,bucket,enabled,test))))),length(kept(append(late,main),test))],
            Eq[holds(detach_all(prepare(length(select(main,late,bucket,enabled,test))))),length(kept(append(late,main),test))]]]:
    n=length(select(main,late,bucket,enabled,test))
    same=cong(lambda rows:length(rows),directory_or_fallback(main,late,bucket,enabled,test,exact))
    match all_detached(n):
        case Both(a,Both(b,c)): return Both(a,Both(trans(b,same),trans(c,same)))
