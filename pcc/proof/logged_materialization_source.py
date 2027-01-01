"""The build_view branch of the actual logged-item loop.

Under a stopped, stable current index, the log supplies only address
hints. The current managed-start/large-index test and the required object
flags decide which entries reach _materialize_one. Successful insertion
or duplication is modeled by the existing materialized census relation;
a failure exits rather than publishing a successful view.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn
from pcc.proof.gc_handover_sync_source import admitted

def logged_input(hints:list[Nat],cell:Fn[Nat,Bool],large:Fn[Nat,Bool],flags:Fn[Nat,Bool])->list[Nat]:
    match hints:
        case []:return []
        case [obj,*rest]:
            tail=logged_input(rest,cell,large,flags)
            return [obj,*tail] if admitted(cell(obj),large(obj),flags(obj)) else tail
