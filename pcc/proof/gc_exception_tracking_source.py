"""Registration effect of actual exception constructor finish.

The owner is the initialized, still-rooted result on success. We project
only the registration call, not the surrounding diagnostics/root operations.
The ordinary existing-log, positive-young, fresh-header, exclusive carrier
premises are identical to the previously checked tracking child.
"""
from __future__ import annotations
from pcc.proof.memory import Done, Memory, Out, Ptr, World
from pcc.proof.ordinary_func_tracking_source import ordinary_positive_func_track
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Bool

def exception_finish_registration(w:World,m:Memory,obj:Ptr,complete:Bool)->Out[Unit]:
    return ordinary_positive_func_track(w,m,obj) if complete else Done(m,Tt())
