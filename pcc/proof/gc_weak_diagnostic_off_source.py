"""The actual weak-clear diagnostic tag read and disabled fast return.

The selected source executes load_i32(target,8) before calling the
actual diagnostic entry. That entry reads the relaxed fast-state global
and returns without writes when it is zero. The enabled branch is not
projected. The admitted source tag word and current fast state are
physical reads, not an arbitrary diagnostic memory frame.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import World,Memory,Ptr,Global,At,Link,Null,Out,Done,Fault,Unfinished,bind,load_number,load_ptr,store,is_null,is_tagged
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query


def diagnostic_fast_off(m:Memory,fast_state:Nat)->Out[Unit]:
    return bind(load_number(m,Global(fast_state),0),lambda image:lambda enabled:
        Done(image,Tt()) if enabled==nonneg(0) else Fault())


def weak_clear_diagnostic_off(m:Memory,target:Ptr,fast_state:Nat)->Out[Unit]:
    return bind(load_number(m,target,8),lambda image:lambda tag:diagnostic_fast_off(image,fast_state))


def late_row_diag_off(w:World,m:Memory,collecting:Nat,fast_state:Nat,wr:Ptr)->Out[Unit]:
    return bind(load_ptr(m,wr,16),lambda image:lambda target:
        Done(image,Tt()) if is_null(target) or is_tagged(target) else
        bind(weak_candidate_query(w,image,Global(collecting),target),lambda after:lambda hit:
            Done(after,Tt()) if hit==nonneg(0) else bind(store(after,wr,16,Link(Null())),lambda cleared:lambda _:
                weak_clear_diagnostic_off(cleared,target,fast_state))))


def late_walk_diag_off(fuel:Nat,w:World,m:Memory,collecting:Nat,fast_state:Nat,head:Ptr)->Out[Unit]:
    match fuel:
        case 0:return Unfinished()
        case _:
            return Done(m,Tt()) if is_null(head) else bind(late_row_diag_off(w,m,collecting,fast_state,head),lambda after:lambda _:
                bind(load_ptr(after,head,40),lambda image:lambda following:late_walk_diag_off(fuel-1,w,image,collecting,fast_state,following)))
