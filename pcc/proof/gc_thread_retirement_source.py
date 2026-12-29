"""Thread-specific projection of counted survivor release.

The actual constructor tracks before returning, start retains a
handoff reference until its callback returns, and direct-disposal
classification defers Thread. The existing collector tail releases all
held world/table levels before the selected survivor drop.
The watch is local and initially zero; only its matching typed
deallocator notes completion after retiring the handle/cond/mutex,
then the owned storage retirement runs. This is resource retirement,
not evidence of allocator physical freeing or arbitrary OS failure.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.memory import Done,Memory,Out,Ptr,World
from pcc.proof.ordinary_func_tracking_source import ordinary_positive_func_track
from pcc.proof.prelude import Tt,Unit

def thread_registration(w:World,m:Memory,obj:Ptr,complete:Bool)->Out[Unit]:
    return ordinary_positive_func_track(w,m,obj) if complete else Done(m,Tt())

def thread_mark(unreachable:Bool,thread:Bool)->Bool:
    return unreachable and thread

def handoff_count(other:Nat,active:Bool)->Nat:
    return other+(1 if active else 0)

def thread_note(target:Nat,actual:Nat,old:Nat)->Nat:
    return 1 if target==actual else old

def thread_count(marked:Bool,terminal:Nat)->Nat:
    return 1 if marked and terminal==1 else 0
